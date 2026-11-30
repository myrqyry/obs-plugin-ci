"""Plan or apply a managed, trusted Linux OBS package to an explicit stopped profile.

Uses the shared archive auditor, extractor and byte-manifest verifier. Only
managed installs can be upgraded; never infer ownership of an existing tree.
Linux x86_64, OBS 32.2.0/33.0.3; no privilege escalation, live install default,
automatic rollback deletion or claim of ABI/runtime verification.
"""
import argparse
from contextlib import contextmanager, nullcontext
import ctypes
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

from runtime_smoke import extract_verified
from verify_install_upgrade import read_manifest, require_exact, snapshot, validate

STATE = ".obs-ci-owned.json"
VERSIONS = ("32.2.0", "33.0.3")


def binary_paths(module):
    return {f"{module}.so", f"bin/64bit/{module}.so"}


def expected_binary(module, version):
    return f"bin/64bit/{module}.so" if version == "32.2.0" else f"{module}.so"


def safe_inventory(root):
    # Copying would change hardlink relationships; reject rather than guess.
    files = snapshot(root)["files"]
    for name in files:
        if (root / name).stat().st_nlink != 1:
            raise ValueError(f"Hardlinked installed file is not supported: {name}")
    return files


def package_files(engine, archive, work, module, version):
    checksum = archive.with_name("SHA256SUMS")
    for source in (archive, checksum):
        if source.is_symlink() or not source.is_file():
            raise ValueError("Archive and adjacent checksum must be regular files")
    copied = work / archive.name
    shutil.copyfile(archive, copied)
    shutil.copyfile(checksum, work / "SHA256SUMS")
    receipt = json.loads(subprocess.check_output(
        [str(engine), "inspect-module", str(copied), "--module", module,
         "--target", "linux-x86_64", "--obs-version", version], text=True, timeout=120))
    manifest = subprocess.check_output([str(engine), "payload-manifest", str(copied)],
                                       text=True, timeout=120)
    files = {}
    for line in manifest.splitlines():
        digest, name = line.split("  ", 1)
        if not name.startswith(module + "/"):
            raise ValueError("Package contains files outside its module root")
        relative = name[len(module) + 1:]
        if relative in files:
            raise ValueError("Duplicate package file")
        files[relative] = digest
    validate_owned(files, module, version)
    stage = work / "stage"
    stage.mkdir()
    extract_verified(copied, receipt, stage, module, version, preserve_file_modes=True)
    source = stage / module
    require_exact(files, safe_inventory(source))
    return source, {"schema": 1, "module": module, "obs_version": version,
                    "archive_sha256": receipt["sha256"], "files": files}


def validate_owned(files, module, version):
    validate(files)
    if any(name.split("/")[0].casefold() == STATE.casefold() for name in files):
        raise ValueError("Package uses reserved ownership manifest path")
    if set(files) & binary_paths(module) != {expected_binary(module, version)}:
        raise ValueError("Package must contain exactly the selected OBS module layout")


def owned_tree(root, module):
    before = safe_inventory(root)
    if STATE not in before:
        raise ValueError("Existing installation is unmanaged; refusing to infer ownership")
    files = read_manifest(root / STATE)
    state = json.loads((root / STATE).read_text(encoding="utf-8"))
    version = state.get("obs_version")
    if (state.get("module") != module or version not in VERSIONS
            or not isinstance(state.get("archive_sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", state["archive_sha256"])):
        raise ValueError("Unexpected ownership manifest identity")
    validate_owned(files, module, version)
    state["files"] = files
    if any(before.get(name) != value for name, value in files.items()):
        raise ValueError("Owned files are missing or modified; refusing replacement")
    user = {name: value for name, value in before.items() if name not in files and name != STATE}
    if {name.casefold() for name in user} & {name.casefold() for name in binary_paths(module)}:
        raise ValueError("Unmanaged stale module binary; explicit reconciliation required")
    return before, state, user


def reject_mapped(paths):
    identities = set()
    for path in paths:
        info = path.stat()
        identities.add((os.major(info.st_dev), os.minor(info.st_dev), info.st_ino))
    if not identities:
        return
    # Best effort for accessible process maps. The caller still must stop OBS
    # and exclude other writers; this cannot prove another process won't load it.
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            with (process / "maps").open(encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    parts = line.split(None, 5)
                    if len(parts) < 5 or parts[4] == "0":
                        continue
                    major, minor = parts[3].split(":")
                    if (int(major, 16), int(minor, 16), int(parts[4])) in identities:
                        raise ValueError(f"Installed module is mapped by PID {process.name}; stop it first")
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue


def rename_directory(source, destination, *, exchange):
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise OSError("Atomic renameat2 unavailable; refusing non-atomic fallback")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 2 if exchange else 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(destination))


@contextmanager
def install_lock(root, module):
    path = root.parent / f".obs-ci-{module}.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise ValueError("Unsafe installer lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def publish(root, module, source, new, apply, *, rollback=False):
    destination = root / module
    exists = os.path.lexists(destination)
    if rollback and not exists:
        raise ValueError("Rollback requires a current managed installation")
    if exists:
        before, old, user = owned_tree(destination, module)
        old_files = old["files"]
    else:
        before, old_files, user = {}, {}, {}
    files = new["files"]
    if {name.casefold() for name in user} & {name.casefold() for name in files}:
        raise ValueError("New package would overwrite an unowned file")
    expected = validate({**user, **files})
    receipt = {"schema": 1, "scope": "managed-linux-install-file-bytes", "module": module,
               "obs_version": new["obs_version"], "archive_sha256": new["archive_sha256"],
               "destination": str(destination), "applied": False, "backup": None,
               "preserved_user_files": len(user),
               "stale_owned_files_removed": len(old_files.keys() - files.keys()),
               "owned_files": len(files), "runtime_verified": False}
    # Private sibling workspace outside OBS's plugin search root. The old tree
    # stays there after exchange; no gap or overwrite of a working directory.
    work = Path(tempfile.mkdtemp(prefix=f".obs-ci-{module}-", dir=root.parent))
    candidate = work / "previous"
    retain = False
    try:
        if exists:
            shutil.copytree(destination, candidate, symlinks=True)
            require_exact(before, safe_inventory(candidate))
            for name in old_files:
                (candidate / name).unlink()
            (candidate / STATE).unlink()
        else:
            candidate.mkdir()
        for name in files:
            path = candidate / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(path):
                raise ValueError(f"New package conflicts with existing path: {name}")
            shutil.copy2(source / name, path)
        require_exact(expected, safe_inventory(candidate))
        (candidate / STATE).write_text(json.dumps(new, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if not apply:
            return receipt
        if exists:
            require_exact(before, safe_inventory(destination))
            reject_mapped([destination / name for name in binary_paths(module) if name in old_files])
            # Set retention before exchange; an interrupted call must never
            # clean up a potentially swapped-out working installation.
            retain = True
            rename_directory(candidate, destination, exchange=True)
            receipt["backup"] = str(candidate)
        else:
            rename_directory(candidate, destination, exchange=False)
        receipt["applied"] = True
        return receipt
    finally:
        if not retain:
            shutil.rmtree(work)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("install", "rollback"):
        command = sub.add_parser(name)
        command.add_argument("--plugins-root", type=Path, required=True,
                             help="Existing explicit plugin directory; no default")
        command.add_argument("--module", required=True)
        command.add_argument("--obs-version", choices=VERSIONS, required=True)
        command.add_argument("--apply", action="store_true", help="Otherwise only plan")
        command.add_argument("--obs-stopped", action="store_true",
                             help="Confirm the destination profile and other writers are stopped")
        if name == "install":
            command.add_argument("--engine", type=Path, required=True)
            command.add_argument("--archive", type=Path, required=True)
        else:
            command.add_argument("--backup", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "linux" or os.uname().machine != "x86_64":
        raise ValueError("Only Linux x86_64 is supported")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.module):
        raise ValueError("Invalid module identifier")
    if args.apply and not args.obs_stopped:
        raise ValueError("--apply requires explicit --obs-stopped confirmation")
    if args.plugins_root.is_symlink() or not args.plugins_root.is_dir():
        raise ValueError("Expected an existing real plugin directory")
    root = args.plugins_root.resolve(strict=True)
    with install_lock(root, args.module) if args.apply else nullcontext():
        if args.command == "install":
            with tempfile.TemporaryDirectory(prefix="obs-ci-package-") as temporary:
                source, new = package_files(args.engine.resolve(strict=True), args.archive.absolute(),
                                            Path(temporary), args.module, args.obs_version)
                result = publish(root, args.module, source, new, args.apply)
        else:
            if args.backup.is_symlink():
                raise ValueError("Backup must be a real directory")
            source = args.backup.resolve(strict=True)
            if source.is_relative_to(root) or root.is_relative_to(source):
                raise ValueError("Backup must be outside the live plugin root")
            _, new, _ = owned_tree(source, args.module)
            if new["obs_version"] != args.obs_version:
                raise ValueError("Backup does not match selected OBS version")
            result = publish(root, args.module, source, new, args.apply, rollback=True)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"Managed install refused: {exc}", file=sys.stderr)
        sys.exit(1)
