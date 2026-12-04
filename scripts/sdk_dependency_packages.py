"""Attribute observed SDK inputs to current Debian package file lists.

This is read-only diagnostic evidence, not package provenance or cache identity.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import sys

from sdk_dependencies import MAX_PATHS, record_hash

MAX_REPORT_BYTES = 64 * 1024 * 1024
MAX_LIST_BYTES = 16 * 1024 * 1024
PACKAGE_NAME = re.compile(r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9-]+)?")


def read_regular(path, limit):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"Expected regular file: {path}")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"File size limit exceeded: {path}")
    return data


def load_inventory(path):
    report = json.loads(read_regular(path, MAX_REPORT_BYTES))
    if (not isinstance(report, dict) or report.get("schema") != 1 or
            report.get("scope") not in ("observed-cmake-ninja-dependencies",
                                        "observed-sdk-strace-open-exec-paths") or
            report.get("cache_authoritative") is not False):
        raise ValueError("Expected non-authoritative SDK dependency inventory")
    files = report["external_files"]
    if not isinstance(files, list) or len(files) > MAX_PATHS:
        raise ValueError("Invalid dependency path inventory")
    if record_hash(files) != report.get("inventory_sha256"):
        raise ValueError("SDK dependency inventory digest mismatch")
    seen = set()
    for entry in files:
        if not isinstance(entry, dict):
            raise ValueError("Invalid dependency record")
        path = entry["path"]
        resolved = entry["resolved"]
        if (not isinstance(path, str) or not path.startswith("/") or path in seen or
                (resolved is not None and
                 (not isinstance(resolved, str) or not resolved.startswith("/")))):
            raise ValueError("Invalid or duplicate dependency path")
        seen.add(path)
    return report


def merged_usr_aliases():
    aliases = {}
    for name in ("bin", "sbin", "lib", "lib32", "lib64", "libx32"):
        path = Path("/") / name
        target = Path("/usr") / name
        if path.is_symlink() and path.resolve() == target:
            aliases[str(path)] = str(target)
    return aliases


def normalize(path, aliases):
    for prefix, target in aliases.items():
        if path == prefix or path.startswith(prefix + "/"):
            return target + path[len(prefix):]
    return path


def package_owners(files, packages, info, aliases):
    """Match exact dpkg file-list names, including verified merged-/usr aliases."""
    paths = {normalize(path, aliases): set() for path in files}
    missing = []
    for name, package in sorted(packages.items()):
        candidates = [info / (name + ".list")]
        if ":" not in name:
            candidates.append(info / (name + ":" + package["architecture"] + ".list"))
        listed = next((p for p in candidates if p.is_file()), None)
        if listed is None:
            missing.append(name)
            continue
        for line in read_regular(listed, MAX_LIST_BYTES).decode("utf-8", errors="surrogateescape").splitlines():
            key = normalize(line, aliases)
            if key in paths:
                paths[key].add(name)
    return {path: sorted(paths[normalize(path, aliases)]) for path in files}, missing


def current_packages():
    result = subprocess.run(
        ["/usr/bin/dpkg-query", "-W",
         "-f=${binary:Package}\\t${Version}\\t${Architecture}\\t${db:Status-Status}\\n"],
        check=True, capture_output=True, text=True, timeout=30,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    packages = {}
    for line in result.stdout.splitlines():
        name, version, arch, status = line.split("\t")
        if status != "installed":
            continue
        if not PACKAGE_NAME.fullmatch(name) or not re.fullmatch(r"[a-z0-9-]+", arch):
            raise ValueError("Unexpected installed package identity")
        packages[name] = {"version": version, "architecture": arch}
    if not packages:
        raise ValueError("No installed Debian packages")
    return packages


def attribute(report):
    if not sys.platform.startswith("linux"):
        raise ValueError("Linux Debian package attribution only")
    status = Path("/var/lib/dpkg/status")
    before = hashlib.sha256(read_regular(status, MAX_REPORT_BYTES)).hexdigest()
    packages = current_packages()
    files = report["external_files"]
    paths = {p for f in files for p in (f["path"], f["resolved"]) if p is not None}
    owners, missing = package_owners(paths, packages, Path("/var/lib/dpkg/info"), merged_usr_aliases())
    records = []
    counts = {"attributed": 0, "unattributed": 0, "multiple_owners": 0}
    selected = set()
    for entry in files:
        path_owners = owners[entry["path"]]
        resolved_owners = owners.get(entry["resolved"], [])
        combined = set(path_owners) | set(resolved_owners)
        selected.update(combined)
        counts["attributed" if combined else "unattributed"] += 1
        if len(combined) > 1:
            counts["multiple_owners"] += 1
        records.append({"path": entry["path"], "resolved": entry["resolved"],
                        "path_owners": path_owners, "resolved_owners": resolved_owners})
    after = hashlib.sha256(read_regular(status, MAX_REPORT_BYTES)).hexdigest()
    if before != after:
        raise ValueError("Debian package status changed during attribution")
    return {"schema": 1, "scope": "current-dpkg-file-list-attribution",
            "cache_authoritative": False, "inventory_sha256": report["inventory_sha256"],
            "package_db_sha256": before, "installed_package_count": len(packages),
            "missing_package_lists": missing, "counts": counts,
            "packages": {name: packages[name] for name in sorted(selected)},
            "files": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path, help="SDK dependency inventory JSON")
    args = parser.parse_args()
    try:
        print(json.dumps(attribute(load_inventory(args.inventory)), sort_keys=True, indent=2))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f"SDK package attribution: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
