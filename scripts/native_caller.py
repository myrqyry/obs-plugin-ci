"""Build native caller modules with the shared pinned SDK and audited packaging.

Callers explicitly own configure options and the installed payload policy.
Linux runtime tests remain in their existing caller. Native legs optionally
run named CTests before installing and inspecting the production module.
"""
import importlib.util
import os
from pathlib import Path
import plistlib
import re
import shutil
import sys

import native_sdk as sdk


def layout(stage, module, target, version, *, flat_linux_legacy=False):
    sdk.sdk_pin(version)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", module):
        raise ValueError("Invalid module name")
    if target in ("windows-x64", "linux-x86_64"):
        flat = target == "linux-x86_64" and version == "32.2.0" and flat_linux_legacy
        root = stage if flat else stage / module
        extension = ".dll" if target == "windows-x64" else ".so"
        binary = root / "bin/64bit" / (module + extension) if version == "32.2.0" else root / (module + extension)
        return binary, root / "data", root / "LICENSE"
    if target in ("macos-arm64", "macos-x86_64"):
        contents = stage / (module + ".plugin") / "Contents"
        return contents / "MacOS" / module, contents / "Resources", contents / "Resources/LICENSE"
    raise ValueError("Unsupported native target")


def verify_payload(stage, module, target, version, assets, license_bytes, *, license_name="LICENSE", notices=None, flat_linux_legacy=False):
    binary, data, notice = layout(stage, module, target, version, flat_linux_legacy=flat_linux_legacy)
    notice = notice.with_name(license_name)
    if not binary.is_file() or binary.stat().st_size == 0:
        raise ValueError("Missing native module")
    if license_bytes is not None and (not notice.is_file() or notice.read_bytes() != license_bytes):
        raise ValueError("Missing or changed license")
    expected = {binary}
    if license_bytes is not None:
        expected.add(notice)
    for name, value in (notices or {}).items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or name == license_name:
            raise ValueError(f"Invalid notice filename: {name}")
        path = notice.with_name(name)
        if not path.is_file() or path.read_bytes() != value:
            raise ValueError(f"Missing or changed notice: {name}")
        expected.add(path)
    for name, value in assets.items():
        path = data / name
        if not path.is_file() or path.read_bytes() != value:
            raise ValueError(f"Missing or changed asset: {name}")
        expected.add(path)
    if target.startswith("macos-"):
        info = binary.parent.parent / "Info.plist"
        values = plistlib.loads(info.read_bytes())
        if values.get("CFBundleExecutable") != module or values.get("CFBundlePackageType") != "BNDL":
            raise ValueError("Incorrect bundle metadata")
        expected.add(info)
    entries = list(stage.rglob("*"))
    if any(p.is_symlink() for p in entries):
        raise ValueError("Unexpected symlink")
    actual = {p for p in entries if p.is_file()}
    if actual != expected:
        raise ValueError(f"Unexpected native package files: {actual ^ expected}")
    return binary


def stage_standard_install(installed, stage, module, target, version, license_bytes, *, notices=None, assets=None, flat_linux_legacy=False):
    """Preserve CMake's installed files, adding the required Windows/Linux module enclosure."""
    layout(stage, module, target, version, flat_linux_legacy=flat_linux_legacy)  # validate before writing
    if stage.exists() or stage.is_symlink():
        raise ValueError("Stage already exists")
    enclosed = target == "windows-x64" or (target == "linux-x86_64" and not (version == "32.2.0" and flat_linux_legacy))
    destination = stage / module if enclosed else stage
    shutil.copytree(installed, destination, symlinks=True)
    return verify_payload(stage, module, target, version, assets or {}, license_bytes, notices=notices, flat_linux_legacy=flat_linux_legacy)


def load_hook(root):
    path = root / ".github/scripts/ci-native.py"
    spec = importlib.util.spec_from_file_location("project_native", path)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    return hook


def configure_args(hook, root, work, target, version):
    """Validate the caller hook result before passing it to CMake."""
    value = hook.configure(root, work, target, version)
    if isinstance(value, (str, bytes, dict)):
        raise ValueError("Caller configure hook must return an iterable of argument strings")
    try:
        args = list(value)
    except TypeError as exc:
        raise ValueError("Caller configure hook must return an iterable of argument strings") from exc
    if any(not isinstance(arg, str) or not arg or chr(0) in arg for arg in args):
        raise ValueError("Caller configure hook returned an invalid argument string")
    return args


def preflight_tests(hook, root, build, target, version, config):
    """Optional full test contract, checked after configure and before compile."""
    if not hasattr(hook, "test_inventory"):
        return None
    import native_ctest
    required = hook.test_inventory(root, target, version)
    if isinstance(required, (str, bytes, dict)) or required is None:
        raise ValueError("Caller test_inventory must return unique test names")
    required = native_ctest.validate_required(required)
    registered = native_ctest.preflight(build, config, len(required), required)
    print(f"Caller CTest inventory preflight: {len(registered)} exact names ({config})", flush=True)
    return registered


def native_test_timeout(hook):
    value = getattr(hook, "NATIVE_TEST_TIMEOUT", 120)
    if type(value) is not int or not 1 <= value <= 900:
        raise ValueError("Invalid native CTest per-case timeout")
    return value


def main():
    root = Path(sys.argv[1]).resolve()
    module, target, version, archive = (os.environ[k] for k in ("MODULE", "TARGET", "OBS_VERSION", "ARCHIVE"))
    minimum = os.environ.get("OBS_CI_NATIVE_MINIMUM_TESTS", "0")
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,5})", minimum) or int(minimum) > 100000:
        raise ValueError("Invalid native CTest minimum")
    sdk.sdk_pin(version)
    host, generator = sdk.native_config()
    if host != target or archive != f"{module}-{target}-obs{version}-test.zip":
        raise ValueError("Host or archive does not match matrix")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", module):
        raise ValueError("Invalid module")
    engine = Path(__file__).resolve().parents[1]
    cli = engine / "target/release" / ("obs-ci.exe" if os.name == "nt" else "obs-ci")
    if not cli.is_file():
        raise ValueError("Shared Rust engine was not built")
    hook = load_hook(root)
    if hook.MODULE != module:
        raise ValueError("Caller module mismatch")
    timeout = native_test_timeout(hook)
    graphics = getattr(hook, "GRAPHICS_TESTS", False)
    if type(graphics) is not bool or (graphics and not int(minimum)):
        raise ValueError("GRAPHICS_TESTS requires a positive native CTest minimum")
    work = Path(os.environ["RUNNER_TEMP"]).resolve() / "native-caller"
    work.mkdir()
    obs = sdk.source_archive(work, version)
    sdk.patch_obs_sdk(obs, target, version)
    prefix = work / "sdk"
    obs_build = work / "obs-build"
    sdk.run("cmake", "-S", obs, "-B", obs_build, *generator,
        "-DOBS_CMAKE_VERSION:STRING=3.0.0", f"-DOBS_VERSION_OVERRIDE:STRING={version}",
        "-DENABLE_PLUGINS=OFF", "-DENABLE_FRONTEND=OFF",
        "-DENABLE_SCRIPTING=OFF", "-DENABLE_BROWSER=OFF")
    sdk.run("cmake", "--build", obs_build, "--config", "Release",
            "--target", *sdk.build_targets(target, graphics), "--parallel", "4")
    sdk.run("cmake", "--install", obs_build, "--config", "Release",
            "--component", "Development", "--prefix", prefix)
    deps = sdk.dependency_dirs(obs, target, version)
    build = work / "build"
    stage = work / "stage"
    installed = work / "installed"
    sdk.run("cmake", "-S", root, "-B", build, *generator,
            "-DCMAKE_BUILD_TYPE=RelWithDebInfo",
            "-DCMAKE_PREFIX_PATH=" + ";".join(p.as_posix() for p in [prefix, *deps]),
            "-Dlibobs_DIR=" + sdk.config_dir(prefix, "libobs").as_posix(),
            "-Dobs-frontend-api_DIR=" + sdk.config_dir(prefix, "obs-frontend-api").as_posix(),
            *configure_args(hook, root, work, target, version))
    preflight_tests(hook, root, build, target, version, "RelWithDebInfo")
    sdk.run("cmake", "--build", build, "--config", "RelWithDebInfo", "--parallel", "4")
    if int(minimum):
        env = sdk.test_environment(prefix, deps, target, obs, obs_build, graphics=graphics)
        sdk.run(sys.executable, engine / "scripts/native_ctest.py", "run",
                "--build", build, "--output", work / "ctest-evidence",
                "--config", "RelWithDebInfo", "--minimum-tests", minimum, "--test-timeout", str(timeout), env=env)

    sdk.run("cmake", "--install", build, "--config", "RelWithDebInfo", "--prefix", installed)
    binary = hook.stage(root, installed, stage, target, version)
    if binary != layout(stage, module, target, version)[0]:
        raise ValueError("Wrong native binary layout")
    if target.startswith("macos-"):
        sdk.run(*sdk.mac_arch_command(binary, target))
        sdk.run("otool", "-L", binary)
        sdk.run("codesign", "--force", "--sign", "-", stage / f"{module}.plugin")
        sdk.run("codesign", "--verify", "--strict", stage / f"{module}.plugin")
    output = Path(os.environ["RUNNER_TEMP"]) / "plugin-ci"
    sdk.run(cli, "pack", "--stage", stage, "--output", output, "--archive-name", archive)
    sdk.run(cli, "inspect-module", output / archive, "--module", module, "--target", target, "--obs-version", version)
    print(f"{target} OBS {version}: native compile and verified package; "
          + ("named CTests verified; full OBS runtime remains separate." if int(minimum)
             else "runtime tests are separate."))


if __name__ == "__main__":
    # Let caller hooks import this module without creating a second instance.
    sys.modules["native_caller"] = sys.modules[__name__]
    main()
