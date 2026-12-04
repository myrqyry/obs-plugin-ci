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


def observe_trace(logs, scratch):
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
    used = 0
    for path in paths:
        data = read_regular(path, MAX_TRACE_BYTES - used)
        used += len(data)
        for line in data.decode("utf-8", errors="surrogateescape").splitlines():
            match = OPEN.fullmatch(line)
            if match:
                found[match[1]].add("strace-successful-open")
            else:
                match = EXEC.fullmatch(line)
                if match:
                    found[match[1]].add("strace-successful-exec")
            if len(found) > MAX_PATHS:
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
        records.append({"path": name, "resolved": str(resolved),
                        "observed_by": sorted(sources)})
    if not records:
        raise ValueError("No matching current regular external paths")
    return {"schema": 1, "scope": "observed-sdk-strace-open-exec-paths",
            "cache_authoritative": False, "external_files": records,
            "inventory_sha256": record_hash(records), "skipped_paths": dict(skips),
            "trace_files": len(paths), "exclude_root": str(scratch)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("--exclude-root", required=True, type=Path,
                        help="Scratch directory containing source/build/cache files")
    args = parser.parse_args()
    try:
        print(json.dumps(observe_trace(args.logs, args.exclude_root), sort_keys=True, indent=2))
    except (OSError, ValueError) as error:
        print(f"SDK trace evidence: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
