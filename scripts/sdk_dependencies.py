"""Observe selected external inputs in a trusted completed CMake/Ninja build.

This is diagnostic evidence, not a complete build dependency closure or cache key.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

RECORD = re.compile(r"^(.+): #deps (\d+), deps mtime \d+ \((VALID|STALE)\)$")
MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_HASH_BYTES = 2 * 1024 * 1024 * 1024
MAX_PATHS = 100_000


def record_hash(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def observe(build):
    if not sys.platform.startswith("linux"):
        raise ValueError("Linux CMake/Ninja evidence only")
    build = build.resolve(strict=True)
    for name in ("CMakeCache.txt", "build.ninja", ".ninja_deps"):
        path = build / name
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Expected completed CMake/Ninja build: missing regular {name}")
    cache = {}
    for line in (build / "CMakeCache.txt").read_text().splitlines():
        match = re.fullmatch(r"([^#/:][^:]*):([^=]+)=(.*)", line)
        if match:
            key, kind, value = match.groups()
            cache[key] = (kind, value)
    if cache.get("CMAKE_GENERATOR", ("", ""))[1] != "Ninja":
        raise ValueError("Expected CMake Ninja generator")
    source = Path(cache["CMAKE_HOME_DIRECTORY"][1]).resolve(strict=True)
    if not source.is_dir() or source == build:
        raise ValueError("Expected separate source and build directories")
    paths = {}
    skipped_cache_values = 0

    def add(value, origin):
        path = Path(os.path.abspath(build / value))
        paths.setdefault(path, set()).add(origin)
        if len(paths) > MAX_PATHS:
            raise ValueError("Dependency path count exceeded")

    for kind, value in cache.values():
        if kind != "FILEPATH":
            continue
        if not value or value.endswith("-NOTFOUND"):
            continue
        if not Path(value).is_absolute() or ";" in value:
            skipped_cache_values += 1
            continue
        add(value, "cmake-cache")

    result = subprocess.run(["/usr/bin/ninja", "-C", str(build), "-t", "deps"],
                            check=True, capture_output=True, text=True, timeout=60,
                            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    counts = {"valid": 0, "stale": 0}
    remaining = 0
    for line in result.stdout.splitlines():
        if not line:
            continue
        match = RECORD.fullmatch(line)
        if match:
            if remaining:
                raise ValueError("Truncated Ninja dependency record")
            remaining = int(match[2])
            counts[match[3].lower()] += 1
        elif line.startswith("    ") and remaining:
            add(line[4:], "ninja-deps")
            remaining -= 1
        else:
            raise ValueError("Unexpected Ninja dependency record")
    if remaining or not sum(counts.values()):
        raise ValueError("No complete Ninja dependency records")

    external = []
    internal = 0
    hashed = 0
    def inside(path):
        return path.is_relative_to(source) or path.is_relative_to(build)
    for path, origins in sorted(paths.items(), key=lambda entry: str(entry[0])):
        try:
            resolved = path.resolve(strict=True)
        except (FileNotFoundError, RuntimeError, OSError):
            resolved = None
        if inside(path) and (resolved is None or inside(resolved)):
            internal += 1
            continue
        entry = {"path": str(path), "resolved": str(resolved) if resolved else None,
                 "observed_by": sorted(origins), "sha256": None}
        if resolved is None:
            entry["status"] = "missing" if not path.exists() else "unresolved"
        else:
            try:
                info = resolved.stat()
                if not stat.S_ISREG(info.st_mode):
                    entry["status"] = "not-regular"
                elif info.st_size > MAX_FILE_BYTES or hashed + info.st_size > MAX_HASH_BYTES:
                    entry["status"] = "hash-budget"
                else:
                    with resolved.open("rb") as stream:
                        entry["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
                    hashed += info.st_size
                    after = resolved.stat()
                    if (info.st_ino, info.st_size, info.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
                        entry["sha256"] = None
                        entry["status"] = "changed-during-read"
                    else:
                        entry["status"] = "observed"
            except OSError:
                entry["status"] = "unreadable"
                entry["sha256"] = None
        external.append(entry)
    return {"schema": 1, "scope": "observed-cmake-ninja-dependencies",
            "cache_authoritative": False, "build": str(build), "source": str(source),
            "dependency_records": counts, "internal_paths": internal,
            "skipped_cache_values": skipped_cache_values, "external_files": external,
            "inventory_sha256": record_hash(external)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="Trusted completed CMake/Ninja build directory")
    args = parser.parse_args()
    try:
        print(json.dumps(observe(args.build), sort_keys=True, indent=2))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"SDK dependency evidence: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
