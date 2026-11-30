"""Read-only file-byte verification for an isolated installer destination.

Use caller-approved old-owned and expected-new manifests mapped to the actual
destination layout. This does not run installers, delete files or prove ABI.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys


def validate(files):
    if not isinstance(files, dict):
        raise ValueError("Expected file digest mapping")
    spellings = {}
    for name, digest in files.items():
        if not isinstance(name, str) or not isinstance(digest, str):
            raise ValueError("Invalid manifest entry")
        parts = name.split("/")
        if (any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in parts)
                or any(ord(c) < 32 or c in "\\:" for c in name)
                or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise ValueError(f"Unsafe or invalid manifest entry: {name!r}")
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            if spellings.setdefault(prefix.casefold(), prefix) != prefix:
                raise ValueError(f"Case-colliding paths: {name!r}")
            if i < len(parts) and prefix in files:
                raise ValueError(f"File used as directory: {name!r}")
    return files


def snapshot(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected a real fixture directory")
    files = {}
    # Walk manually so symlinked directories are rejected rather than skipped.
    pending = [root]
    while pending:
        folder = pending.pop()
        for path in folder.iterdir():
            mode = path.lstat().st_mode
            if stat.S_ISDIR(mode):
                pending.append(path)
            elif stat.S_ISREG(mode):
                with path.open("rb") as stream:
                    files[path.relative_to(root).as_posix()] = hashlib.file_digest(
                        stream, "sha256").hexdigest()
            else:
                raise ValueError(f"Unsupported fixture entry: {path.relative_to(root)}")
    return {"schema": 1, "files": validate(files)}


def read_manifest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular manifest file")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key!r}")
            result[key] = value
        return result
    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise ValueError("Unsupported manifest schema")
    return validate(value.get("files"))


def differences(expected, actual):
    return {"missing": sorted(expected.keys() - actual.keys()),
            "extra": sorted(actual.keys() - expected.keys()),
            "changed": sorted(k for k in expected.keys() & actual.keys()
                              if expected[k] != actual[k])}


def require_exact(expected, actual):
    diff = differences(expected, actual)
    if any(diff.values()):
        raise ValueError(json.dumps(diff, sort_keys=True))


def verify(before, owned, new, after):
    if not owned or not new:
        raise ValueError("Old-owned and expected-new manifests must be nonempty")
    if any(before.get(name) != digest for name, digest in owned.items()):
        raise ValueError("Old-owned files are absent or changed; ownership is ambiguous")
    user = {name: digest for name, digest in before.items() if name not in owned}
    if not user:
        raise ValueError("Upgrade fixture must contain at least one unowned sentinel file")
    if {name.casefold() for name in user} & {name.casefold() for name in new}:
        raise ValueError("New package would overwrite an unowned file")
    expected = validate({**user, **new})
    require_exact(expected, after)
    return {"scope": "isolated-installer-file-bytes", "old_owned_files": len(owned),
            "new_owned_files": len(new), "preserved_user_files": len(user),
            "stale_owned_files_removed": len(owned.keys() - new.keys()),
            "runtime_verified": False, "installer_execution_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    snap = commands.add_parser("snapshot")
    snap.add_argument("root", type=Path)
    for name in ("verify", "verify-rejected"):
        command = commands.add_parser(name)
        command.add_argument("--before", type=Path, required=True)
        command.add_argument("--after", type=Path, required=True)
        if name == "verify":
            command.add_argument("--old-owned", type=Path, required=True)
            command.add_argument("--expected-new", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "snapshot":
            result = snapshot(args.root)
        elif args.command == "verify":
            result = verify(*(read_manifest(path) for path in (
                args.before, args.old_owned, args.expected_new, args.after)))
        else:
            require_exact(read_manifest(args.before), read_manifest(args.after))
            result = {"scope": "isolated-rejected-installer-file-bytes",
                      "unchanged": True, "installer_execution_verified": False}
        print(json.dumps(result, indent=2, sort_keys=True))
    except (OSError, ValueError) as exc:
        print(f"Install upgrade verification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
