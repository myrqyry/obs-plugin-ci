"""Shared standard Linux CMake caller; project declares options and payload."""
import gzip
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

import native_caller as caller
import native_sdk as sdk


def source_package(root, output, public_name, binary, cli, *, exporter=None):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", public_name):
        raise ValueError("Invalid source package name")
    subprocess.run(["git", "-C", str(root), "diff", "--quiet", "HEAD", "--", "."], check=True)
    output.mkdir()
    archive = output / (public_name + "-source.tar.gz")
    if exporter is not None:
        exporter(root, archive, public_name)
    else:
        with tempfile.TemporaryFile() as raw:
            subprocess.run(["git", "-C", str(root), "-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive", "--format=tar", "--prefix=" + public_name + "/", "HEAD"], stdout=raw, check=True)
            raw.seek(0)
            with archive.open("xb") as dst, gzip.GzipFile(filename="", fileobj=dst, mode="wb", mtime=0) as gz:
                shutil.copyfileobj(raw, gz)
    if archive.is_symlink() or not archive.is_file() or archive.stat().st_size == 0:
        raise ValueError("Missing source archive")
    (output / "SHA256SUMS").write_text(f"{sdk.digest(archive)}  {archive.name}\n", encoding="ascii", newline="\n")
    manifest = subprocess.check_output([str(cli), "payload-manifest", str(binary)])
    (output / "PAYLOAD-SHA256SUMS").write_bytes(manifest)
    sdk.run(cli, "audit-source", archive, "--binary", binary)
    return archive


def build_configuration(hook):
    config = getattr(hook, "LINUX_BUILD_CONFIG", "Release")
    if config not in ("Release", "RelWithDebInfo"):
        raise ValueError("Unsupported Linux build configuration")
    return config


def run_project_tests(hook, root, work, build, binary, prefix, env, minimum, config):
    if hasattr(hook, "linux_test"):
        hook.linux_test(root, work, build, binary, prefix, env, minimum, config)
    else:
        sdk.run(sys.executable, Path(__file__).with_name("native_ctest.py"), "run", "--build", build,
                "--output", work / "ctest-evidence", "--config", config,
                "--minimum-tests", minimum, env=env)


def extract_archive_for_runtime(work, archive, module, version, *, cli=None):
    """Return verified module and data paths from a fresh, enclosed Linux package.

    Use the existing Rust inspector, safe runtime extractor and file-byte
    manifest checker. Caller owns functional test commands and assertions.
    Flat legacy archives are intentionally not supported by this helper.
    """
    from runtime_smoke import extract_verified
    from verify_install_upgrade import require_exact, snapshot

    if cli is None:
        cli = Path(__file__).resolve().parents[1] / "target/release/obs-ci"
    expected = snapshot(work / "stage")["files"]
    receipt = json.loads(subprocess.check_output(
        [str(cli), "inspect-module", str(archive), "--module", module,
         "--target", "linux-x86_64", "--obs-version", version],
        text=True, timeout=120))
    destination = work / "archive-runtime"
    destination.mkdir()
    try:
        binary, data = extract_verified(archive, receipt, destination, module, version, preserve_file_modes=True)
        require_exact(expected, snapshot(destination)["files"])
    except Exception:
        shutil.rmtree(destination)
        raise
    return binary, data


def verify_project_archive(hook, root, work, build, archive, version, env):
    if hasattr(hook, "verify_archive"):
        hook.verify_archive(root, work, build, archive, version, env)


def verify_exports(symbols):
    # obs_module_unload is optional in OBS, as in the Rust archive inspector.
    for name in ("obs_module_load", "obs_module_ver", "obs_module_set_pointer"):
        if not re.search(rf" [TW] {name}$", symbols, re.M):
            raise ValueError(f"Missing OBS export: {name}")


def post_stage_environment(env, prefix):
    env = env.copy()
    env["PKG_CONFIG_PATH"] = os.pathsep.join(filter(None, (str(prefix / "lib/pkgconfig"), str(prefix / "lib/x86_64-linux-gnu/pkgconfig"), env.get("PKG_CONFIG_PATH"))))
    env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    return env


def main():
    root = Path(sys.argv[1]).resolve(strict=True)
    module, public, target, version, archive = (os.environ[k] for k in ("MODULE", "PUBLIC_NAME", "TARGET", "OBS_VERSION", "ARCHIVE"))
    floor = os.environ["MINIMUM_TESTS"]
    sdk.sdk_pin(version)
    if target != "linux-x86_64" or platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("Host or target does not match Linux caller")
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", value) for value in (module, public)) or archive != f"{module}-{target}-obs{version}-test.tar.gz":
        raise ValueError("Invalid module, public name or archive")
    if not re.fullmatch(r"[1-9][0-9]{0,5}", floor) or int(floor) > 100000:
        raise ValueError("Invalid CTest minimum")
    engine = Path(__file__).resolve().parents[1]
    cli = engine / "target/release/obs-ci"
    if not cli.is_file():
        raise ValueError("Shared Rust engine was not built")
    hook = caller.load_hook(root)
    config_name = build_configuration(hook)
    flat = getattr(hook, "FLAT_LINUX_LEGACY", False)
    source = getattr(hook, "SOURCE_PACKAGE", False)
    if hook.MODULE != module or type(flat) is not bool or type(source) is not bool:
        raise ValueError("Invalid caller declaration")
    local = os.environ.get("OBS_CI_LOCAL_SDK")
    if local and os.environ.get("GITHUB_ACTIONS") == "true":
        raise ValueError("Local SDK override prohibited on hosted runners")
    work = Path(os.environ["RUNNER_TEMP"]).resolve() / "linux-caller"
    work.mkdir()
    prefix = Path(local).resolve(strict=True) if local else work / "obs-sdk/sdk"
    if not local:
        sdk.run("bash", engine / "scripts/prepare-linux-sdk.sh", work / "obs-sdk", version)
        if (prefix / "OBS_SDK_VERSION").read_text().strip() != version:
            raise ValueError("SDK version mismatch")
    config = (prefix / "include/obs/obs-config.h").read_text()
    major, minor, _ = version.split(".")
    for name, value in (("MAJOR", major), ("MINOR", minor)):
        if not re.search(rf"^#define LIBOBS_API_{name}_VER {value}$", config, re.M):
            raise ValueError("SDK API version mismatch")
    build, installed, stage = (work / p for p in ("build", "installed", "stage"))
    sdk.run("cmake", "-S", root, "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=" + config_name,
            "-Dlibobs_DIR=" + str(sdk.config_dir(prefix, "libobs")),
            "-Dobs-frontend-api_DIR=" + str(sdk.config_dir(prefix, "obs-frontend-api")),
            *caller.configure_args(hook, root, work, target, version))
    caller.preflight_tests(hook, root, build, target, version, config_name)
    sdk.run("cmake", "--build", build, "--parallel", "2")
    env = os.environ.copy()
    env["LD_LIBRARY_PATH"] = os.pathsep.join([str(prefix / "lib"), str(prefix / "lib/x86_64-linux-gnu"), env.get("LD_LIBRARY_PATH", "")]).rstrip(os.pathsep)
    if not hasattr(hook, "linux_test"):
        run_project_tests(hook, root, work, build, None, prefix, env, int(floor), config_name)
    sdk.run("cmake", "--install", build, "--prefix", installed)
    binary = hook.stage(root, installed, stage, target, version)
    if binary != caller.layout(stage, module, target, version, flat_linux_legacy=flat)[0]:
        raise ValueError("Unexpected staged module path")
    if hasattr(hook, "linux_test"):
        env = post_stage_environment(env, prefix)
        home = work / "test-home"
        home.mkdir()
        env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / "config"), XDG_DATA_HOME=str(home / "data"), XDG_CACHE_HOME=str(home / "cache"))
        run_project_tests(hook, root, work, build, binary, prefix, env, int(floor), config_name)
    dependencies = subprocess.check_output(["ldd", str(binary)], env=env, text=True)
    (work / "ldd.txt").write_text(dependencies)
    if "not found" in dependencies:
        raise ValueError("Unresolved module dependencies")
    symbols = subprocess.check_output(["nm", "-D", "--defined-only", str(binary)], text=True)
    (work / "symbols.txt").write_text(symbols)
    verify_exports(symbols)
    output = work.parent / "plugin-ci"
    sdk.run(cli, "pack", "--stage", stage, "--output", output, "--archive-name", archive)
    # Historical flat OBS32 packages retain their established paths. The
    # archive inspector currently expects an enclosing module directory.
    if not (flat and version == "32.2.0"):
        sdk.run(cli, "inspect-module", output / archive, "--module", module, "--target", target, "--obs-version", version)
    verify_project_archive(hook, root, work, build, output / archive, version, env)
    if source and version == "32.2.0":
        source_package(root, work.parent / "plugin-ci-source", public, output / archive, cli, exporter=getattr(hook, "source_export", None))


if __name__ == "__main__":
    main()
