"""Explicitly load one trusted Linux test package in isolated libobs.

This executes caller code; use only packages you trust. Temporary home/config
and a separate Xvfb process avoid modifying the normal OBS profile. This is
not a security sandbox, a full frontend, or a rendering/ABI certification.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_version(actual, expected):
    if actual != expected:
        raise ValueError(f"Exact libobs version mismatch: {actual} != {expected}")


def parse_expected(report, module, version):
    if (report.get("schema") != 1 or report.get("scope") != "downloaded-package-static-audit"
            or report.get("module") != module):
        raise ValueError("Unexpected qualification report identity")
    entries = [e["receipt"] for e in report["modules"]
               if e["target"] == "linux-x86_64" and e["obs_layout"] == version]
    if len(entries) != 1:
        raise ValueError("Expected one exact Linux package receipt")
    return entries[0]


def extract_verified(archive, receipt, stage, module, version, *, preserve_file_modes=False):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", module):
        raise ValueError("Invalid module name")
    if version not in ("32.2.0", "33.0.3"):
        raise ValueError("Unsupported OBS version")
    expected = f"{module}/bin/64bit/{module}.so" if version == "32.2.0" else f"{module}/{module}.so"
    if (archive.name != receipt["archive"] or digest(archive) != receipt["sha256"]
            or receipt["module_path"] != expected):
        raise ValueError("Archive digest/name/layout mismatch")
    if any(stage.iterdir()):
        raise ValueError("Expected empty extraction directory")
    seen = set()
    with tarfile.open(archive, "r:gz") as package:
        for info in package:
            parts = info.name.split("/")
            if (parts[0] != module or any(p in ("", ".", "..") for p in parts)
                    or any(c in info.name for c in ("\\", ":"))
                    or info.name.casefold() in seen or not (info.isfile() or info.isdir())):
                raise ValueError("Unsafe archive entry")
            seen.add(info.name.casefold())
            path = stage.joinpath(*PurePosixPath(info.name).parts)
            if info.isdir():
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                with package.extractfile(info) as src, path.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                if preserve_file_modes:
                    mode = info.mode & 0o777
                    if not mode & 0o400:
                        raise ValueError("Package file must be owner-readable")
                    path.chmod(mode)
    binary = stage / expected
    if not binary.is_file():
        raise ValueError("Missing packaged module")
    data = stage / module / ("data" if version == "32.2.0" else "")
    data.mkdir(exist_ok=True)
    return binary, data


def bind(lib, name, restype, *argtypes):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = restype, argtypes
    return fn


def worker(library, version, binary, data, config, expected_ids, output):
    lib = ctypes.CDLL(str(library), mode=ctypes.RTLD_GLOBAL)
    string = ctypes.c_char_p
    ptr = ctypes.c_void_p
    get_version = bind(lib, "obs_get_version_string", string)
    actual = get_version().decode("utf-8")
    check_version(actual, version)
    startup = bind(lib, "obs_startup", ctypes.c_bool, string, string, ptr)
    shutdown = bind(lib, "obs_shutdown", None)
    open_module = bind(lib, "obs_open_module", ctypes.c_int, ctypes.POINTER(ptr), string, string)
    init_module = bind(lib, "obs_init_module", ctypes.c_bool, ptr)
    enum_types = bind(lib, "obs_enum_source_types", ctypes.c_bool, ctypes.c_size_t, ctypes.POINTER(string))
    def source_ids():
        result = set()
        for idx in range(10000):
            value = string()
            if not enum_types(idx, ctypes.byref(value)):
                return result
            if value.value:
                result.add(value.value.decode("utf-8"))
        raise ValueError("Source enumeration exceeded bound")
    if not startup(b"en-US", os.fsencode(config), None):
        raise ValueError("obs_startup failed")
    try:
        before = source_ids()
        module = ptr()
        status = open_module(ctypes.byref(module), os.fsencode(binary), os.fsencode(data))
        if status != 0 or not module:
            raise ValueError(f"obs_open_module failed: {status}")
        if not init_module(module):
            raise ValueError("obs_init_module failed")
        added = source_ids() - before
        if not set(expected_ids) <= added:
            raise ValueError(f"Expected registered source IDs not observed: {sorted(added)}")
    finally:
        shutdown()
    output.write_text(json.dumps({"libobs_version": actual, "registered_source_ids": sorted(added),
                                  "module_opened": True, "module_initialized": True,
                                  "shutdown_completed": True}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--qualification", type=Path, required=True)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--libobs", type=Path, required=True)
    parser.add_argument("--dependency-dir", action="append", type=Path, default=[],
                        help="Explicit trusted additional shared-library directory (repeatable)")
    parser.add_argument("--module", required=True)
    parser.add_argument("--obs-version", required=True)
    parser.add_argument("--source-id", action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "linux" or os.uname().machine != "x86_64":
        raise ValueError("Linux x86_64 runtime required")
    root = args.output.absolute()
    root.mkdir(parents=True, exist_ok=False)
    library = args.libobs.resolve(strict=True)
    dependencies = [path.resolve(strict=True) for path in args.dependency_dir]
    if any(not path.is_dir() or ":" in str(path) for path in [library.parent, *dependencies]):
        raise ValueError("Invalid runtime dependency directory")
    report = json.loads(args.qualification.read_text())
    receipt = parse_expected(report, args.module, args.obs_version)
    engine = args.engine.resolve(strict=True)
    engine_hash = digest(engine)
    with tempfile.TemporaryDirectory(prefix="obs-ci-runtime-") as tmp:
        work = Path(tmp)
        archive = work / args.archive.name
        shutil.copyfile(args.archive, archive)
        shutil.copyfile(args.archive.parent / "SHA256SUMS", work / "SHA256SUMS")
        actual = json.loads(subprocess.check_output([str(engine),
            "inspect-module", str(archive), "--module", args.module, "--target", "linux-x86_64",
            "--obs-version", args.obs_version], text=True))
        if actual != receipt:
            raise ValueError("Independent module inspection differs from qualification receipt")
        stage = work / "stage"
        stage.mkdir()
        binary, data = extract_verified(archive, receipt, stage, args.module, args.obs_version)
        for name in ("home", "config", "cache", "data", "runtime"):
            (work / name).mkdir(mode=0o700)
        env = {**os.environ, "HOME": str(work / "home"), "XDG_CONFIG_HOME": str(work / "config"),
               "XDG_CACHE_HOME": str(work / "cache"), "XDG_DATA_HOME": str(work / "data"),
               "XDG_RUNTIME_DIR": str(work / "runtime"), "LIBGL_ALWAYS_SOFTWARE": "1"}
        # Prevent inherited injection or library overrides, use the explicit library's directory.
        for name in ("LD_PRELOAD", "LD_AUDIT", "OBS_PLUGINS_PATH", "OBS_PLUGINS_DATA_PATH", "QT_PLUGIN_PATH",
                     "DBUS_SESSION_BUS_ADDRESS", "WAYLAND_DISPLAY", "SESSION_MANAGER"):
            env.pop(name, None)
        env["LD_LIBRARY_PATH"] = os.pathsep.join(map(str, [library.parent, *dependencies]))
        result_path = work / "worker.json"
        lib_hash = digest(library)
        command = ["xvfb-run", "-a", sys.executable, str(Path(__file__).resolve()), "--worker",
                   str(library), args.obs_version, str(binary), str(data), str(work / "config"),
                   json.dumps(args.source_id), str(result_path)]
        with (root / "runtime.log").open("wb") as log:
            subprocess.run(command, env=env, cwd=work, stdout=log, stderr=subprocess.STDOUT,
                           timeout=60, check=True)
        result = json.loads(result_path.read_text())
        if digest(library) != lib_hash or digest(engine) != engine_hash:
            raise ValueError("Runtime library or audit engine changed during qualification")
        result.update(schema=1, scope="isolated-libobs-module-initialization",
                      archive_sha256=receipt["sha256"], module=args.module,
                      declared_caller_repository=report.get("declared_caller_repository"),
                      declared_run_id=report.get("declared_run_id"),
                      declared_run_attempt=report.get("declared_run_attempt"),
                      declared_caller_revision=report.get("declared_caller_revision"),
                      declared_engine_revision=report.get("declared_engine_revision"),
                      local_audit_engine_sha256=engine_hash,
                      target="linux-x86_64", expected_source_ids=args.source_id,
                      libobs_path=str(library), libobs_sha256=lib_hash,
                      dependency_directories=[str(p) for p in dependencies],
                      frontend_verified=False, rendering_verified=False, abi_certified=False)
        (root / "runtime.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        if len(sys.argv) == 9 and sys.argv[1] == "--worker":
            _, _, library, version, binary, data, config, ids, output = sys.argv
            worker(Path(library), version, Path(binary), Path(data), Path(config), json.loads(ids), Path(output))
        else:
            main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"Runtime smoke failed: {exc}", file=sys.stderr)
        sys.exit(1)
