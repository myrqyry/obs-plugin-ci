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
import faulthandler
import shutil
import subprocess
import sys
import tarfile
import tempfile

from runtime_diagnostics import Journal, run_worker
from runtime_lifecycle import load_plan, inspect_lifecycle, inspect_repeated_lifecycle
from runtime_audio import load_audio_plan, start_audio, inspect_audio
from runtime_resources import load_resource_plan, inspect_resources, verify_resource_result, snapshot_resources, verify_packaged_resources
from runtime_video import load_video_plan, start_video, inspect_video, graphics_paths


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


REGISTRY_KINDS = ("source", "input", "filter", "transition", "output", "encoder", "service")


def registry_requirements(source_ids, typed):
    expected = {}
    for kind, value in [("source", v) for v in source_ids] + [tuple(v.split("=", 1)) if "=" in v else ("", v) for v in typed]:
        if kind not in REGISTRY_KINDS or not value.strip() or len(value) > 512 or any(ord(c) < 32 for c in value):
            raise ValueError(f"Invalid registry requirement: {kind}={value}")
        values = expected.setdefault(kind, [])
        if value in values:
            raise ValueError(f"Duplicate registry requirement: {kind}={value}")
        values.append(value)
    if not expected or sum(map(len, expected.values())) > 1000:
        raise ValueError("Specify 1 to 1000 registry requirements")
    return {kind: sorted(values) for kind, values in sorted(expected.items())}


def registry_delta(before, after, expected):
    if before.keys() != after.keys():
        raise ValueError("Registry enumeration categories changed")
    added = {kind: sorted(after[kind] - before[kind]) for kind in before}
    for kind, values in expected.items():
        missing = set(values) - set(added.get(kind, []))
        if missing:
            raise ValueError(f"Expected new {kind} IDs not observed: {sorted(missing)}; observed: {added.get(kind, [])}")
    return added


def registry_snapshot(lib):
    result = {}
    for kind in REGISTRY_KINDS:
        enum = bind(lib, f"obs_enum_{kind}_types", ctypes.c_bool, ctypes.c_size_t, ctypes.POINTER(ctypes.c_char_p))
        ids = set()
        for index in range(10000):
            value = ctypes.c_char_p()
            if not enum(index, ctypes.byref(value)):
                break
            if not value.value:
                raise ValueError(f"Empty {kind} registry ID")
            name = value.value.decode("utf-8")
            if name in ids:
                raise ValueError(f"Duplicate {kind} registry ID: {name}")
            ids.add(name)
        else:
            raise ValueError(f"{kind} enumeration exceeded bound")
        result[kind] = ids
    return result


def worker(library, version, binary, data, config, expected, output, plan=None, audio_plan=None, video_plan=None, journal=None, resource_plan=None):
    journal.enter("library-load")
    lib = ctypes.CDLL(str(library), mode=ctypes.RTLD_GLOBAL)
    string = ctypes.c_char_p
    ptr = ctypes.c_void_p
    get_version = bind(lib, "obs_get_version_string", string)
    actual = get_version().decode("utf-8")
    journal.enter("version")
    check_version(actual, version)
    startup = bind(lib, "obs_startup", ctypes.c_bool, string, string, ptr)
    shutdown = bind(lib, "obs_shutdown", None)
    open_module = bind(lib, "obs_open_module", ctypes.c_int, ctypes.POINTER(ptr), string, string)
    init_module = bind(lib, "obs_init_module", ctypes.c_bool, ptr)
    callbacks = []
    lifecycle = None
    audio = None
    video = None
    resources = None
    journal.enter("startup")
    if not startup((resource_plan["locale"] if resource_plan else "en-US").encode(), os.fsencode(config), None):
        raise ValueError("obs_startup failed")
    try:
        repeated = plan is not None and "repeat" in plan
        if audio_plan is not None or repeated:
            journal.enter("audio-initialization")
            start_audio(lib, bind)
        if video_plan is not None or repeated:
            journal.enter("video-initialization")
            start_video(lib, bind, library, video_plan if video_plan is not None else {"width":64,"height":64})
        journal.enter("registry-before")
        before = registry_snapshot(lib)
        module = ptr()
        journal.enter("module-open")
        status = open_module(ctypes.byref(module), os.fsencode(binary), os.fsencode(data))
        if status != 0 or not module:
            raise ValueError(f"obs_open_module failed: {status}")
        journal.enter("module-init")
        if not init_module(module):
            raise ValueError("obs_init_module failed")
        journal.enter("registry")
        after = registry_snapshot(lib)
        added = registry_delta(before, after, expected)
        flags = bind(lib, "obs_get_source_output_flags", ctypes.c_uint32, string)
        display = bind(lib, "obs_source_get_display_name", string, string)
        source_metadata = []
        for name in added["source"]:
            value = display(name.encode("utf-8"))
            source_metadata.append({"id": name, "display_name": value.decode("utf-8") if value else None,
                                    "output_flags": flags(name.encode("utf-8")),
                                    "kinds": [kind for kind in ("input", "filter", "transition") if name in added[kind]]})
        if plan is not None:
            journal.enter("lifecycle")
            lifecycle = (inspect_repeated_lifecycle if repeated else inspect_lifecycle)(lib, bind, added, plan, callbacks)
        if audio_plan is not None:
            journal.enter("audio")
            audio = inspect_audio(lib, bind, added, audio_plan)
        if video_plan is not None:
            journal.enter("video")
            video = inspect_video(lib, bind, added, video_plan)
        if resource_plan is not None:
            journal.enter("resources")
            resources = inspect_resources(lib, bind, module, data, resource_plan)
    except Exception as exc:
        journal.fail(exc)
        raise
    finally:
        journal.enter("shutdown")
        shutdown()
    result = {"libobs_version": actual, "registered_source_ids": added["source"],
                                  "registry": {"schema": 1, "expected_new_ids": expected,
                                               "before": {k: sorted(v) for k, v in before.items()},
                                               "after": {k: sorted(v) for k, v in after.items()},
                                               "added": added, "source_metadata": source_metadata},
                                  "module_opened": True, "module_initialized": True,
                                  "shutdown_completed": True}
    if lifecycle is not None:
        result["lifecycle"] = lifecycle
    if audio is not None:
        result["audio"] = audio
    if video is not None:
        result["video"] = video
    if resources is not None:
        result["resources"] = resources
    output.write_text(json.dumps(result, indent=2))
    journal.enter("complete")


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
    parser.add_argument("--source-id", action="append", default=[])
    parser.add_argument("--registry-id", action="append", default=[],
                        help="Require newly registered KIND=ID (input/filter/transition/output/encoder/service/source)")
    probe = parser.add_mutually_exclusive_group()
    probe.add_argument("--resource-plan", type=Path, help="Explicit module resource and locale expectations")
    probe.add_argument("--video-plan", type=Path, help="Explicit offscreen video filter plan")
    probe.add_argument("--audio-plan", type=Path, help="Explicit deterministic source audio filter plan")
    probe.add_argument("--lifecycle-plan", type=Path, help="Explicit private non-video source lifecycle plan")
    parser.add_argument("--timeout-seconds", type=int, default=60, choices=range(1,301), metavar="1..300")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "linux" or os.uname().machine != "x86_64":
        raise ValueError("Linux x86_64 runtime required")
    expected = registry_requirements(args.source_id, args.registry_id)
    plan = load_plan(args.lifecycle_plan) if args.lifecycle_plan else None
    audio_plan = load_audio_plan(args.audio_plan) if args.audio_plan else None
    video_plan = load_video_plan(args.video_plan) if args.video_plan else None
    resource_plan = load_resource_plan(args.resource_plan) if args.resource_plan else None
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
        for name in ("home", "config", "cache", "data", "runtime", "tmp"):
            (work / name).mkdir(mode=0o700)
        env = {**os.environ, "HOME": str(work / "home"), "XDG_CONFIG_HOME": str(work / "config"),
               "XDG_CACHE_HOME": str(work / "cache"), "XDG_DATA_HOME": str(work / "data"),
               "XDG_RUNTIME_DIR": str(work / "runtime"), "TMPDIR": str(work / "tmp"), "LIBGL_ALWAYS_SOFTWARE": "1"}
        # Prevent inherited injection or library overrides, use the explicit library's directory.
        for name in ("LD_PRELOAD", "LD_AUDIT", "OBS_PLUGINS_PATH", "OBS_PLUGINS_DATA_PATH", "QT_PLUGIN_PATH",
                     "DBUS_SESSION_BUS_ADDRESS", "WAYLAND_DISPLAY", "SESSION_MANAGER"):
            env.pop(name, None)
        env["LD_LIBRARY_PATH"] = os.pathsep.join(map(str, [library.parent, *dependencies]))
        result_path = work / "worker.json"
        lib_hash = digest(library)
        command = ["xvfb-run", "-a", sys.executable, str(Path(__file__).resolve()), "--worker",
                   str(library), args.obs_version, str(binary), str(data), str(work / "config"),
                   json.dumps(expected), str(result_path)]
        if plan is not None:
            plan_path = work / "lifecycle-plan.json"
            plan_path.write_text(json.dumps(plan, sort_keys=True))
            command.append(str(plan_path))
        if audio_plan is not None:
            audio_path = work / "audio-plan.json"
            audio_path.write_text(json.dumps(audio_plan, sort_keys=True))
            command.extend(["", str(audio_path)])
        if plan is not None and "repeat" in plan:
            graphics, _ = graphics_paths(library)
            graphics_hash = digest(graphics)
        if video_plan is not None:
            graphics, _ = graphics_paths(library)
            graphics_hash = digest(graphics)
            video_path = work / "video-plan.json"
            video_path.write_text(json.dumps(video_plan, sort_keys=True))
            command.extend(["", "", str(video_path)])
        if resource_plan is not None:
            packaged_resources = snapshot_resources(data, resource_plan)
            resource_path = work / "resource-plan.json"
            resource_path.write_text(json.dumps(resource_plan, sort_keys=True))
            command.extend(["", "", "", str(resource_path)])
        diagnostics = run_worker(command, env, work, root / "runtime.log",
                                 result_path.with_name("worker-status.json"), timeout=args.timeout_seconds)
        selected_plan = resource_plan or video_plan or audio_plan or plan
        mode = ("resources" if resource_plan else "video" if video_plan else "audio" if audio_plan else
                "repetition" if plan and "repeat" in plan else "lifecycle" if plan else "registry")
        diagnostics.update(module=args.module, obs_version=args.obs_version, target="linux-x86_64",
                           archive_sha256=receipt["sha256"], libobs_sha256=lib_hash,
                           local_audit_engine_sha256=engine_hash, mode=mode,
                           plan_sha256=hashlib.sha256(json.dumps(selected_plan, sort_keys=True).encode()).hexdigest() if selected_plan else None,
                           expected_new_ids=expected, dependency_directories=[str(p) for p in dependencies])
        if diagnostics["outcome"] == "success" and (
                not diagnostics["worker"] or diagnostics["worker"].get("phase") != "complete" or
                diagnostics["worker"].get("failure") or not result_path.is_file()):
            diagnostics["outcome"] = "incomplete-worker"
        (root / "runtime-diagnostics.json").write_text(json.dumps(diagnostics, indent=2) + "\n")
        if diagnostics["outcome"] != "success":
            raise ValueError(f"Worker {diagnostics['outcome']}; see runtime-diagnostics.json and runtime.log")
        try:
            result = json.loads(result_path.read_text())
            if plan is not None:
                lifecycle = result.get("lifecycle", {})
                if lifecycle.get("scope") != "private-source-non-video-lifecycle" or len(lifecycle.get("cases", [])) != len(plan["cases"]):
                    raise ValueError("Missing or incomplete lifecycle evidence")
                lifecycle["plan_sha256"] = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
                if "repeat" in plan:
                    repetition = lifecycle.get("repetition", {})
                    if any(repetition.get(key) != value for key, value in plan["repeat"].items()) or len(repetition.get("samples", [])) != plan["repeat"]["iterations"] or digest(graphics) != graphics_hash:
                        raise ValueError("Missing or incomplete repetition evidence")
                    repetition["graphics_module_sha256"] = graphics_hash

            if audio_plan is not None:
                audio = result.get("audio", {})
                if audio.get("plan_sha256") != hashlib.sha256(json.dumps(audio_plan, sort_keys=True).encode()).hexdigest() or set(audio.get("stages", {})) != {"baseline", "filtered", "detached"}:
                    raise ValueError("Missing or incomplete audio evidence")
            if video_plan is not None:
                video = result.get("video", {})
                if video.get("plan_sha256") != hashlib.sha256(json.dumps(video_plan, sort_keys=True).encode()).hexdigest() or set(video.get("stages", {})) != {"baseline", "filtered", "detached"} or digest(graphics) != graphics_hash:
                    raise ValueError("Missing, incomplete or changed video evidence")
                video["graphics_module_sha256"] = graphics_hash
            if resource_plan is not None:
                verify_resource_result(result.get("resources", {}), resource_plan)
                verify_packaged_resources(packaged_resources, data, resource_plan)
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
                          target="linux-x86_64", expected_source_ids=expected.get("source", []),
                          libobs_path=str(library), libobs_sha256=lib_hash,
                          dependency_directories=[str(p) for p in dependencies],
                          frontend_verified=False, rendering_verified=False, abi_certified=False)
            result["diagnostics_sha256"] = digest(root / "runtime-diagnostics.json")
            pending = root / "runtime.pending"
            pending.write_text(json.dumps(result, indent=2) + "\n")
            pending.replace(root / "runtime.json")
        except Exception as exc:
            diagnostics["outcome"] = "parent-rejected"
            diagnostics["parent_failure"] = {"type": type(exc).__name__, "message": str(exc)[:4096]}
            (root / "runtime-diagnostics.json").write_text(json.dumps(diagnostics, indent=2) + "\n")
            raise
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        if len(sys.argv) in (9, 10, 11, 12, 13) and sys.argv[1] == "--worker":
            _, _, library, version, binary, data, config, ids, output, *plan = sys.argv
            import resource
            resource.setrlimit(resource.RLIMIT_CORE, (0,0))
            faulthandler.enable()
            journal = Journal(Path(output).with_name("worker-status.json"))
            try:
                worker(Path(library), version, Path(binary), Path(data), Path(config), json.loads(ids), Path(output),
                       load_plan(Path(plan[0])) if plan and plan[0] else None,
                       load_audio_plan(Path(plan[1])) if len(plan) >= 2 and plan[1] else None,
                       load_video_plan(Path(plan[2])) if len(plan) >= 3 and plan[2] else None, journal,
                       load_resource_plan(Path(plan[3])) if len(plan) == 4 else None)
            except Exception as exc:
                journal.fail(exc)
                raise
        else:
            main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"Runtime smoke failed: {exc}", file=sys.stderr)
        sys.exit(1)
