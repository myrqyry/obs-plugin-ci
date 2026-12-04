"""Observe a limited subset of successful opens/execs in trusted strace logs.

Requires per-PID logs from strace -ff -qq -yy -s 4096. Not a complete
syscall parser, proof of input consumption, or cache key.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

from sdk_dependencies import MAX_PATHS, record_hash
from sdk_dependency_packages import read_regular

MAX_TRACE_FILES = 8192
MAX_TRACE_BYTES = 256 * 1024 * 1024
OPEN = re.compile(r'^open(?:at2?)?\(.*\) += \d+<(/[^<>\\]+)>$')
EXEC = re.compile(r'^execve\("(/[^"\\]+)",.*\) += 0$')


# Recognize only simple, unescaped path operands and explicitly observed
# execve transitions. Do not guess the identity of fork-only processes.
OPEN_ARGUMENTS = re.compile(
    r'^open(?:at)?\((?:[^,]+, )?"([^"\\]*)", (O_[A-Z0-9_|]+)(?:, [^)]*)?\) += ')
NEGATIVE = re.compile(r' = -1 (ENOENT|ENOTDIR)\b')
EXEC_SUCCESS = re.compile(r'^execve(?:at)?\(.*\) += 0$')


def process_role(executable):
    name = Path(executable).name
    if name in {"cc1", "cc1plus", "lto1", "lto-wrapper"} or re.fullmatch(
            r"(?:[a-z0-9_]+-linux-gnu-)?(?:gcc|g\+\+|cc|c\+\+)(?:-\d+)?", name):
        return "compiler"
    if name == "collect2" or re.fullmatch(
            r"(?:[a-z0-9_]+-linux-gnu-)?(?:ld(?:\.bfd|\.gold|\.lld)?|as|ar|ranlib)", name):
        return "linker-assembler"
    if name in {"cmake", "pkg-config", "pkgconf"}:
        return "discovery"
    if name in {"ninja", "make", "sh", "bash", "dash"}:
        return "orchestration"
    return "other-executable"


def access_mode(line):
    match = OPEN_ARGUMENTS.match(line)
    if not match:
        return "unknown-access"
    flags = set(match[2].split("|"))
    if flags & {"O_PATH", "O_DIRECTORY"}:
        return "path-or-directory"
    for flag, mode in (("O_RDWR", "read-write"), ("O_WRONLY", "write-only"),
                       ("O_RDONLY", "read-only")):
        if flag in flags:
            return mode
    return "unknown-access"


def is_external(path, scratch):
    return not (path.is_relative_to(scratch) or
                (len(path.parts) > 1 and path.parts[1] in ("proc", "sys", "dev")))


def observe_trace(logs, scratch, roles=False):
    logs = logs.resolve(strict=True)
    scratch = scratch.resolve(strict=True)
    if scratch == Path("/"):
        raise ValueError("Refusing to exclude the entire filesystem")
    if not logs.is_dir() or not scratch.is_dir():
        raise ValueError("Expected trace and scratch directories")
    paths = sorted(p for p in logs.iterdir() if re.fullmatch(r"trace\.\d+", p.name))
    if not paths or len(paths) > MAX_TRACE_FILES:
        raise ValueError("Missing or excessive per-PID trace files")
    found = defaultdict(set)
    role_opens = defaultdict(lambda: defaultdict(set))
    negative = defaultdict(lambda: defaultdict(set))
    counters = Counter()
    used = 0
    for path in paths:
        data = read_regular(path, MAX_TRACE_BYTES - used)
        used += len(data)
        role = "unknown"
        for line in data.decode("utf-8", errors="surrogateescape").splitlines():
            if roles and EXEC_SUCCESS.fullmatch(line):
                explicit = EXEC.fullmatch(line)
                role = process_role(explicit[1]) if explicit else "unknown"
                counters["exec_transitions"] += 1
            match = OPEN.fullmatch(line)
            if match:
                found[match[1]].add("strace-successful-open")
                if roles:
                    role_opens[match[1]][role].add(access_mode(line))
            else:
                match = EXEC.fullmatch(line)
                if match:
                    found[match[1]].add("strace-successful-exec")
            if roles and line.startswith(("open(", "openat(", "openat2(")):
                failure = NEGATIVE.search(line)
                if failure:
                    operand = OPEN_ARGUMENTS.match(line)
                    if not operand or not operand[1].startswith("/"):
                        counters["unresolved_negative_open"] += 1
                    elif is_external(Path(operand[1]), scratch):
                        negative[operand[1]][role].add(failure[1])
                    else:
                        counters["excluded_negative_open"] += 1
                elif not OPEN.fullmatch(line):
                    counters["other_or_unsupported_open"] += 1
            if len(found) > MAX_PATHS or len(negative) > MAX_PATHS:
                raise ValueError("Trace path count exceeded")
    records = []
    skips = Counter()
    for name, sources in sorted(found.items()):
        path = Path(name)
        if path.is_relative_to(scratch):
            skips["scratch"] += 1
            continue
        if len(path.parts) > 1 and path.parts[1] in ("proc", "sys", "dev"):
            skips["pseudo"] += 1
            continue
        try:
            resolved = path.resolve(strict=True)
        except (OSError, RuntimeError):
            skips["unresolved-now"] += 1
            continue
        if not resolved.is_file():
            skips["non-regular-now"] += 1
            continue
        entry = {"path": name, "resolved": str(resolved),
                 "observed_by": sorted(sources)}
        if roles:
            entry["open_roles"] = {role: sorted(modes)
                                   for role, modes in sorted(role_opens[name].items())}
        records.append(entry)
    if not records:
        raise ValueError("No matching current regular external paths")
    report = {"schema": 1, "scope": "observed-sdk-strace-open-exec-paths",
            "cache_authoritative": False, "external_files": records,
            "inventory_sha256": record_hash(records), "skipped_paths": dict(skips),
            "trace_files": len(paths), "exclude_root": str(scratch)}
    if roles:
        candidates = [{"path": path, "roles": {role: sorted(errors)
                       for role, errors in sorted(by_role.items())}}
                      for path, by_role in sorted(negative.items())]
        report["negative_open_candidates"] = candidates
        report["negative_candidates_sha256"] = record_hash(candidates)
        report["role_counters"] = dict(sorted(counters.items()))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("--exclude-root", required=True, type=Path,
                        help="Scratch directory containing source/build/cache files")
    parser.add_argument("--roles", action="store_true", help="Include observed opener roles and negative absolute opens")
    args = parser.parse_args()
    try:
        print(json.dumps(observe_trace(args.logs, args.exclude_root, args.roles), sort_keys=True, indent=2))
    except (OSError, ValueError) as error:
        print(f"SDK trace evidence: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
