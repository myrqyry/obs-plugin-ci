"""Bounded parent-side worker diagnostics; native module execution is trusted."""
import hashlib
import json
import os
import re
import selectors
import signal
import subprocess
import time


class Journal:
    def __init__(self, path):
        self.path = path
        self.record = {"schema": 1, "phase": "starting", "failure": None}
        self.write()

    def write(self):
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.record), encoding="utf-8")
        temp.replace(self.path)

    def enter(self, phase):
        self.record["phase"] = phase
        self.write()

    def fail(self, exc):
        if self.record["failure"] is None:
            self.record["failure"] = {"phase": self.record["phase"],
                                      "type": type(exc).__name__, "message": str(exc)[:4096]}
        self.write()


def read_journal(path):
    try:
        with path.open("rb") as stream:
            raw = stream.read(16385)
        if len(raw) > 16384:
            return None
        record = json.loads(raw)
        if not isinstance(record, dict) or record.get("schema") != 1 or not isinstance(record.get("phase"), str):
            return None
        return record
    except (OSError, ValueError):
        return None


def run_worker(command, env, cwd, log_path, journal_path, *, timeout=60, log_limit=8*1024*1024):
    start = time.monotonic()
    deadline = start + timeout
    timed_out = False
    seen = stored = 0
    digest = hashlib.sha256()
    with log_path.open("xb") as log:
        with subprocess.Popen(command, env=env, cwd=cwd, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, start_new_session=True) as process:
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(command, timeout)
                        if not selector.select(remaining):
                            raise subprocess.TimeoutExpired(command, timeout)
                        chunk = os.read(process.stdout.fileno(), 65536)
                        if not chunk:
                            break
                        seen += len(chunk)
                        retained = chunk[:max(0, log_limit-stored)]
                        log.write(retained)
                        digest.update(retained)
                        stored += len(retained)
                process.wait(timeout=max(0, deadline-time.monotonic()))
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                # The wrapper may have exited while a descendant still holds
                # the pipe. Terminate only the private process group we made.
                if timed_out or process.poll() is None:
                    try:
                        os.killpg(process.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                    time.sleep(0.1)
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
            code = process.returncode
    worker = read_journal(journal_path)
    observed_signal = -code if code < 0 else None
    if timed_out:
        outcome = "timeout"
    elif observed_signal is not None:
        outcome = "signal-exit"
    elif code == 0:
        outcome = "success"
    elif worker and worker.get("failure"):
        outcome = "worker-rejected"
    elif 129 <= code <= 192:
        # xvfb-run is a shell wrapper. 128+n is only a conventional
        # signal-shaped exit status, not proof of a native crash.
        outcome = "possible-signal-exit"
    else:
        outcome = "worker-exit"
    levels = {}
    with log_path.open("rb") as log:
        for line in log:
            match = re.match(rb"^(debug|info|warning|error):", line)
            if match:
                level = match[1].decode()
                levels[level] = levels.get(level, 0) + 1
    return {"schema": 1, "scope": "isolated-worker-process-diagnostics",
            "outcome": outcome, "exit_code": code, "signal": observed_signal,
            "possible_wrapper_signal": code-128 if outcome == "possible-signal-exit" else None,
            "elapsed_seconds": round(time.monotonic()-start, 3),
            "timeout_seconds": timeout, "worker": worker,
            "log_bytes_observed": seen, "log_bytes_retained": stored,
            "log_truncated": seen > stored, "log_sha256": digest.hexdigest(),
            "log_levels": levels}
