"""Local Linux caller build evidence, not a signed attestation or hermetic build proof."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import xml.etree.ElementTree as ET

from qualify import engine_call
from native_sdk import sdk_pin


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args],
                                   env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})


def record_hash(records):
    canonical = json.dumps(records, ensure_ascii=True, sort_keys=True,
                           separators=(",", ":")).encode("ascii")
    return hashlib.sha256(canonical).hexdigest()


def entry(root, name):
    path = root / name
    info = path.lstat()
    if not path.parent.resolve().is_relative_to(root):
        raise ValueError(f"Path leaves observed tree: {name}")
    mode = stat.S_IMODE(info.st_mode)
    if stat.S_ISLNK(info.st_mode):
        if not path.resolve(strict=True).is_relative_to(root):
            raise ValueError(f"External link in observed tree: {name}")
        return [name, "link", mode, os.readlink(path)]
    if stat.S_ISREG(info.st_mode):
        return [name, "file", mode, digest(path)]
    if stat.S_ISDIR(info.st_mode):
        return [name, "directory", mode, ""]
    raise ValueError(f"Unsupported file type in observed tree: {name}")


def source_state(root):
    root = root.resolve(strict=True)
    if Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel").rstrip(b"\r\n"))).resolve() != root:
        raise ValueError("Expected repository root")
    revision = git(root, "rev-parse", "HEAD").decode().strip()
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Expected full Git commit identity")
    index = git(root, "ls-files", "--stage", "-z")
    records = []
    for item in index.split(b"\0"):
        if not item:
            continue
        meta, name = item.split(b"\t", 1)
        mode, oid, stage = meta.decode("ascii").split()
        if stage != "0" or mode == "160000":
            raise ValueError("Unmerged index or submodule not supported by this evidence mode")
        name = os.fsdecode(name)
        value = entry(root, name)
        if value[1] not in ("file", "link"):
            raise ValueError("Tracked source is not a file")
        records.append([mode, oid, value])
    if not records:
        raise ValueError("Empty tracked source")
    return {"revision": revision, "tracked_sha256": record_hash(records),
            "tracked_entries": len(records),
            "dirty": bool(git(root, "status", "--porcelain", "--untracked-files=normal"))}


def sdk_state(root, version, origin):
    root = root.resolve(strict=True)
    configs = list(root.rglob("libobsConfigVersion.cmake"))
    if len(configs) != 1:
        raise ValueError("Expected one installed libobs version config")
    match = re.search(r'set\(PACKAGE_VERSION "([^"]+)"\)', configs[0].read_text(encoding="utf-8"))
    if not match or match.group(1) != version:
        raise ValueError("Installed libobs config version differs from selected SDK")
    marker = root / "OBS_SDK_VERSION"
    if marker.exists() and marker.read_text().strip() != version:
        raise ValueError("SDK version marker differs from selected SDK")
    # Snapshot installed bytes and links independently of the engine's SDK
    # receipt. No follow of directory symlinks and no external tree traversal.
    paths = sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix())
    records = [entry(root, path.relative_to(root).as_posix()) for path in paths]
    observed_receipt = root.parent / "SDK-RECEIPT.json"
    return {"version": version, "origin": origin,
            "declared_source_pin_sha256": sdk_pin(version)["source_sha256"],
            "tree_sha256": record_hash(records), "entries": len(records),
            "observed_sdk_receipt_sha256": digest(observed_receipt) if not observed_receipt.is_symlink() and observed_receipt.is_file() else None,
            "declared_sdk_receipt_verified_by_driver": origin == "shared-verified-cache"}


def snapshot(source, sdk, engine_root, engine, module, version, origin):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", module):
        raise ValueError("Invalid module")
    if origin not in ("local-sdk", "shared-prepared", "shared-verified-cache"):
        raise ValueError("Invalid SDK origin")
    engine_source = source_state(engine_root)
    return {"schema": 1, "scope": "linux-caller-observed-inputs", "target": "linux-x86_64",
            "module": module, "source": source_state(source), "sdk": sdk_state(sdk, version, origin),
            "engine": {"source": engine_source, "binary_sha256": digest(engine)}}


def require_same_inputs(before, after):
    if before != after:
        raise ValueError("Observed source, SDK or engine changed during build")


def tests(path, minimum):
    cases = ET.parse(path).findall(".//testcase")
    names = [case.get("name") for case in cases]
    if (minimum < 1 or len(cases) < minimum or any(not name for name in names)
            or len(names) != len(set(names)) or any(
                case.get("status") != "run"
                or any(case.find(tag) is not None for tag in ("failure", "error", "skipped"))
                for case in cases)):
        raise ValueError("Required named CTests missing, skipped, duplicated or failed")
    return {"passed": sorted(names), "minimum": minimum, "junit_sha256": digest(path)}


def cmake_state(build, source, sdk):
    cache = build / "CMakeCache.txt"
    values = {}
    for line in cache.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([^#/:][^:#=]*):[^=]+=(.*)", line)
        if match:
            values[match[1]] = match[2]
    if Path(values.get("CMAKE_HOME_DIRECTORY", "")).resolve() != source.resolve():
        raise ValueError("CMake cache belongs to a different source tree")
    package = values.get("libobs_DIR")
    if not package or not (Path(package) / "libobsConfig.cmake").is_file() or not Path(package).resolve().is_relative_to(sdk.resolve()):
        raise ValueError("Build did not select observed libobs package")
    tools = {}
    for key in ("CMAKE_C_COMPILER", "CMAKE_CXX_COMPILER", "CMAKE_COMMAND", "CMAKE_MAKE_PROGRAM"):
        if values.get(key):
            tool = Path(values[key]).resolve(strict=True)
            tools[key] = {"name": tool.name, "sha256": digest(tool)}
    if not any(k in tools for k in ("CMAKE_C_COMPILER", "CMAKE_CXX_COMPILER")):
        raise ValueError("No CMake compiler identity")
    commands = build / "compile_commands.json"
    return {"cache_sha256": digest(cache),
            "compile_commands_sha256": digest(commands) if commands.is_file() else None,
            "generator": values.get("CMAKE_GENERATOR"), "build_type": values.get("CMAKE_BUILD_TYPE"),
            "tools": tools}


def receipt(before, after, source, sdk, build, junit, archive, engine, minimum):
    require_same_inputs(before, after)
    module, version = before["module"], before["sdk"]["version"]
    expected = f"{module}-linux-x86_64-obs{version}-test.tar.gz"
    if archive.name != expected:
        raise ValueError("Archive name does not match observed build")
    package = engine_call(engine, "inspect-module", archive, "--module", module,
                          "--target", "linux-x86_64", "--obs-version", version)
    if package["sha256"] != digest(archive):
        raise ValueError("Archive changed during inspection")
    return {"schema": 1, "scope": "observed-linux-caller-build",
            "inputs": before, "cmake": cmake_state(build, source, sdk),
            "ctest": tests(junit, minimum), "package": package,
            "signed_attestation": False, "hermetic_build": False,
            "reproducible_compilation_verified": False,
            "limitations": ["Only tracked source files observed; ignored/untracked inputs not hashed",
                            "System dependencies outside SDK and selected tools not fully captured",
                            "Local SDK source pin is declared, not authenticated by this snapshot",
                            "Engine binary observed; compiler-to-engine-revision relationship not independently established",
                            "CTest report and package inspection do not certify full OBS host runtime"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("snapshot", "receipt"))
    for flag in ("source", "sdk", "engine-root", "engine", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--module", required=True)
    parser.add_argument("--obs-version", required=True)
    parser.add_argument("--sdk-origin", required=True)
    for flag in ("before", "build", "junit", "archive"):
        parser.add_argument("--" + flag, type=Path)
    parser.add_argument("--minimum-tests", type=int)
    args = parser.parse_args()
    try:
        current = snapshot(args.source, args.sdk, args.engine_root, args.engine,
                           args.module, args.obs_version, args.sdk_origin)
        if args.mode == "receipt":
            if any(value is None for value in (args.before, args.build, args.junit, args.archive, args.minimum_tests)):
                raise ValueError("Receipt requires before, build, junit, archive and minimum-tests")
            before = json.loads(args.before.read_text(encoding="utf-8"))
            current = receipt(before, current, args.source, args.sdk, args.build,
                              args.junit, args.archive, args.engine, args.minimum_tests)
        with args.output.open("x", encoding="utf-8", newline="\n") as out:
            json.dump(current, out, indent=2, sort_keys=True)
            out.write("\n")
        print(f"Observed build {args.mode}: {digest(args.output)}")
    except (OSError, ValueError, ET.ParseError, subprocess.CalledProcessError) as exc:
        print(f"Build evidence failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
