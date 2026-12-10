import importlib.util
import hashlib
import http.server
import threading
import time
from contextlib import contextmanager
import json
import os
import shutil
import subprocess
import platform
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import native_caller as caller

@contextmanager
def local_server(payload, *, delay_first=False):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.requests += 1
            if delay_first and self.server.requests == 1:
                # Let the client's real socket read time out before retry.
                time.sleep(0.5)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.requests = 0
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()

class NativeCallerTests(unittest.TestCase):
    def test_download_retries_timeout_and_checks_digest(self):
        payload = b"pinned archive"
        expected = hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as temp, local_server(payload, delay_first=True) as server:
            target = Path(temp) / "source.tar.gz"
            caller.sdk.download(f"http://127.0.0.1:{server.server_port}/source", target, expected, timeout=0.2)
            self.assertEqual(server.requests, 2)
            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(list(Path(temp).iterdir()), [target])

    def test_download_does_not_publish_corrupt_bytes(self):
        with tempfile.TemporaryDirectory() as temp, local_server(b"bad") as server:
            target = Path(temp) / "source.tar.gz"
            with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
                caller.sdk.download(f"http://127.0.0.1:{server.server_port}/source", target, "0" * 64)
            self.assertEqual(server.requests, 1)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(temp).iterdir()), [])


    @unittest.skipUnless(platform.system() == "Linux", "Linux caller entrypoint")
    def test_linux_public_alias_preserves_module_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = root / "engine"
            script = engine / "scripts/run-linux-caller.sh"
            script.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / "scripts/run-linux-caller.sh", script)
            binary = engine / "target/release/obs-ci"
            binary.parent.mkdir(parents=True)
            binary.write_text("#!/bin/sh\n")
            binary.chmod(0o755)
            caller_root = root / "caller"
            hook = caller_root / ".github/scripts/ci-project.sh"
            hook.parent.mkdir(parents=True)
            hook.write_text('ci_dependencies(){ printf "%s|%s|%s" "$MODULE" "$PUBLIC_NAME" "$ARCHIVE"; exit 42; }\n')
            env = {**os.environ, "TARGET": "linux-x86_64", "MODULE": "example",
                   "PUBLIC_NAME": "public-example", "ARCHIVE": "example-linux-x86_64-obs32.2.0-test.tar.gz",
                   "MINIMUM_TESTS": "1", "OBS_VERSION": "32.2.0", "RUNNER_TEMP": str(root)}
            env.pop("OBS_CI_LOCAL_SDK", None)
            result = subprocess.run(["bash", str(script), str(caller_root)], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 42, result.stderr)
            self.assertEqual(result.stdout, "example|public-example|example-linux-x86_64-obs32.2.0-test.tar.gz")
            (root / "invalid").mkdir()
            result = subprocess.run(["bash", str(script), str(caller_root)],
                                    env={**env, "PUBLIC_NAME": "../bad", "RUNNER_TEMP": str(root / "invalid")}, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 42)

    @unittest.skipUnless(platform.system() == "Linux", "Linux SDK fingerprint")
    def test_sdk_cache_key_uses_caller_dependency_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = root / "engine"
            script = engine / "scripts/run-linux-caller.sh"
            script.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / "scripts/run-linux-caller.sh", script)
            binary = engine / "target/release/obs-ci"
            binary.parent.mkdir(parents=True)
            binary.symlink_to(ROOT / "target/debug/obs-ci")
            caller_root = root / "caller"
            hook = caller_root / ".github/scripts/ci-project.sh"
            hook.parent.mkdir(parents=True)
            hook.write_text('ci_dependencies(){ touch "$CI_WORK/dependencies-ran"; }\n'
                            'ci_build(){ touch "$CI_WORK/unexpected-build"; }\n')
            env = {**os.environ, "TARGET": "linux-x86_64", "MODULE": "example",
                   "PUBLIC_NAME": "example", "ARCHIVE": "example-linux-x86_64-obs32.2.0-test.tar.gz",
                   "MINIMUM_TESTS": "1", "OBS_VERSION": "32.2.0", "RUNNER_TEMP": str(root),
                   "OBS_CI_LINUX_SDK_CACHE": "true", "ENGINE_REVISION": "a" * 40,
                   "GITHUB_OUTPUT": str(root / "output")}
            for key in ("OBS_CI_LOCAL_SDK", "OBS_CI_LOCAL_BUILD"):
                env.pop(key, None)
            cmd = ["bash", str(script), str(caller_root)]
            result = subprocess.run([*cmd, "--sdk-cache-key"], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            work = root / "caller-work"
            self.assertTrue((work / "dependencies-ran").is_file())
            fingerprint = subprocess.check_output([str(binary), "sdk-fingerprint", "--obs-version", "32.2.0",
                          "--recipe", "legacy-core", "--work", str(work / "obs")], text=True)
            key = json.loads(fingerprint)["cache_key"]
            observed = [line.removeprefix("OBS_CI_SDK_FINGERPRINT ")
                        for line in result.stdout.splitlines()
                        if line.startswith("OBS_CI_SDK_FINGERPRINT ")]
            self.assertEqual(len(observed), 1)
            self.assertEqual(json.loads(observed[0]), json.loads(fingerprint))
            outputs = dict(line.split("=", 1) for line in (root / "output").read_text().splitlines())
            self.assertEqual(outputs["key"], f"obs-ci-sdk-v1-{'a' * 40}-{key}")
            self.assertEqual(outputs["repair-key"], f"obs-ci-sdk-repair-v1-{'a' * 40}-{key}")
            # Generation is a namespace, not a relaxed fingerprint.
            another = root / "generation"
            another.mkdir()
            result = subprocess.run([*cmd, "--sdk-cache-key"],
                                    env={**env, "RUNNER_TEMP": str(another), "SDK_CACHE_GENERATION": "repair-2",
                                         "GITHUB_OUTPUT": str(another / "output")},
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            new_fingerprint = json.loads((another / "caller-work/sdk-fingerprint.json").read_text())["cache_key"]
            new_outputs = dict(line.split("=", 1) for line in (another / "output").read_text().splitlines())
            self.assertEqual(new_outputs["key"], f"obs-ci-sdk-v1-gen-repair-2-{'a' * 40}-{new_fingerprint}")
            self.assertEqual(new_outputs["repair-key"], f"obs-ci-sdk-repair-v1-gen-repair-2-{'a' * 40}-{new_fingerprint}")
            invalid = root / "invalid"
            invalid.mkdir()
            result = subprocess.run([*cmd, "--sdk-cache-key"],
                                    env={**env, "RUNNER_TEMP": str(invalid), "SDK_CACHE_GENERATION": "bad key"},
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((invalid / "caller-work").exists())
            # A valid but different planned fingerprint must fail before any
            # restored SDK can be used, and explain the actual changed field.
            planned = work / "sdk-fingerprint.json"
            original = planned.read_bytes()
            other_recipe = subprocess.check_output([str(binary), "sdk-fingerprint", "--obs-version", "32.2.0",
                            "--recipe", "streaming-minimal", "--work", str(work / "obs")])
            planned.write_bytes(other_recipe)
            rejected = subprocess.run([*cmd, "--sdk-only"], env=env, capture_output=True, text=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("recipe_sha256", rejected.stderr)
            self.assertFalse((work / "unexpected-build").exists())
            self.assertFalse((work / "obs").exists())
            self.assertEqual(planned.read_bytes(), other_recipe)
            planned.write_bytes(original)
            # A partial restored cache must fail closed before compiling a plugin.
            (work / "obs/sdk").mkdir(parents=True)
            (work / "obs/SDK-RECEIPT.json").write_text("{}")
            result = subprocess.run(cmd, env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((work / "unexpected-build").exists())
            self.assertEqual((work / "obs/SDK-RECEIPT.json").read_text(), "{}")

    @unittest.skipUnless(platform.system() == "Linux", "Linux SDK-only adapter")
    def test_sdk_only_preserves_specialized_verifier_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = root / "engine"
            script = engine / "scripts/run-linux-caller.sh"
            script.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / "scripts/run-linux-caller.sh", script)
            binary = engine / "target/release/obs-ci"
            binary.parent.mkdir(parents=True)
            # Stub only the SDK acquisition boundary; the shell driver and
            # caller hooks are real. Actual SDK builds are separate pilots.
            binary.write_text("""#!/usr/bin/env bash
set -eu
if [[ "$1" == sdk-fingerprint ]]; then
  echo '{"cache_key":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}'
elif [[ "$1" == sdk-prepare ]]; then
  if [[ -e "$RUNNER_TEMP/caller-work/obs/rejected" ]]; then
    echo "fixture invalid restored SDK" >&2; exit 82
  fi
  sdk="$RUNNER_TEMP/caller-work/obs/sdk"
  mkdir -p "$sdk/lib/cmake/libobs" "$sdk/include/obs"
  touch "$sdk/lib/cmake/libobs/libobsConfig.cmake"
  printf '32.2.0\n' > "$sdk/OBS_SDK_VERSION"
  printf '#define LIBOBS_API_MAJOR_VER 32\n#define LIBOBS_API_MINOR_VER 2\n' > "$sdk/include/obs/obs-config.h"
  echo '{}'
else
  exit 80
fi
""")
            binary.chmod(0o755)
            caller_root = root / "caller"
            hook = caller_root / ".github/scripts/ci-project.sh"
            hook.parent.mkdir(parents=True)
            hook.write_text('ci_dependencies(){ touch "$CI_WORK/dependencies-ran"; }\n'
                            'ci_build(){ touch "$CI_WORK/unexpected-build"; exit 81; }\n')
            env = {**os.environ, "TARGET": "linux-x86_64", "MODULE": "example",
                   "PUBLIC_NAME": "example", "ARCHIVE": "example-linux-x86_64-obs32.2.0-test.tar.gz",
                   "MINIMUM_TESTS": "1", "OBS_VERSION": "32.2.0", "RUNNER_TEMP": str(root),
                   "OBS_CI_LINUX_SDK_CACHE": "true", "ENGINE_REVISION": "a" * 40,
                   "GITHUB_OUTPUT": str(root / "output")}
            for key in ("OBS_CI_LOCAL_SDK", "OBS_CI_LOCAL_BUILD"):
                env.pop(key, None)
            cmd = ["bash", str(script), str(caller_root)]
            subprocess.run([*cmd, "--sdk-cache-key"], env=env, check=True, capture_output=True)
            result = subprocess.run([*cmd, "--sdk-only"], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            work = root / "caller-work"
            self.assertTrue((work / "obs/sdk/OBS_SDK_VERSION").is_file())
            self.assertFalse((work / "unexpected-build").exists())
            self.assertFalse((root / "plugin-ci").exists())
            # A rejected restore is quarantined; a fresh build replaces it
            # only in the explicit cache preparation phase.
            (work / "obs/rejected").write_text("bad restored bytes")
            result = subprocess.run([*cmd, "--sdk-cache-restore"], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("recovered=true", (root / "output").read_text().splitlines())
            quarantined = list(work.glob("rejected-sdk.*/rejected"))
            self.assertEqual(len(quarantined), 1)
            self.assertEqual(quarantined[0].read_text(), "bad restored bytes")
            self.assertFalse((work / "obs/rejected").exists())
            self.assertFalse((work / "unexpected-build").exists())
            # Reusing the repaired slot on a future run does not request another repair.
            (root / "output").write_text("")
            result = subprocess.run([*cmd, "--sdk-cache-restore"], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((root / "output").read_text().strip(), "recovered=false")
            # A modified preflight fingerprint must block SDK use.
            (work / "sdk-fingerprint.json").write_text("{}")
            self.assertNotEqual(subprocess.run([*cmd, "--sdk-only"], env=env,
                                              capture_output=True).returncode, 0)
            self.assertFalse((work / "unexpected-build").exists())

    @unittest.skipUnless(platform.system() == "Linux", "Local FFmpeg override")
    def test_local_ffmpeg_override_fails_before_sdk_download(self):
        script = ROOT / "scripts/prepare-linux-sdk.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {**os.environ, "OBS_CI_LOCAL_FFMPEG_PREFIX": str(root / "missing")}
            for version, hosted, reason in (
                ("32.2.0", "false", "only supported for local OBS33"),
                ("33.0.3", "true", "only supported for local OBS33"),
                ("33.0.3", "false", "Invalid local FFmpeg prefix"),
            ):
                with self.subTest(version=version, hosted=hosted):
                    work = root / "sdk-work"
                    result = subprocess.run(["bash", str(script), str(work), version],
                        env={**env, "GITHUB_ACTIONS": hosted}, capture_output=True, text=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(reason, result.stderr)
                    self.assertFalse(work.exists())

    def test_isolated_headless_sdk_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            prefix, dep, qt, profile = (root / p for p in ("sdk", "dep", "qt", "profile"))
            for p in (prefix / "bin/64bit", dep / "lib", qt / "lib", prefix / "Frameworks", profile):
                p.mkdir(parents=True, exist_ok=True)
            env = caller.sdk.library_environment(prefix, (dep, qt), "windows-x64", profile=profile)
            self.assertEqual(env["HOME"], str(profile))
            self.assertEqual(env["APPDATA"], str(profile / "appdata"))
            self.assertIn(str(dep / "lib"), env["PATH"].split(os.pathsep))
            mac = caller.sdk.library_environment(prefix, (dep, qt), "macos-arm64", profile=profile)
            self.assertIn(str(prefix / "Frameworks"), mac["DYLD_FRAMEWORK_PATH"].split(os.pathsep))
            self.assertIn(str(qt / "lib"), mac["DYLD_LIBRARY_PATH"].split(os.pathsep))

    def test_graphics_sdk_environment(self):
        for target, renderer, filename, qpa in (
            ("windows-x64", "libobs-d3d11", "libobs-d3d11.dll", "minimal"),
            ("macos-arm64", "libobs-opengl", "libobs-opengl.dylib", "offscreen"),
            ("macos-x86_64", "libobs-opengl", "libobs-opengl.dylib", "offscreen"),
        ):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                build, source, prefix = root / "build", root / "obs", root / "sdk"
                dep, qt = root / "dep", root / "qt"
                self.assertEqual(caller.sdk.build_targets(target, False), ["obs-frontend-api"])
                self.assertEqual(caller.sdk.build_targets(target, True), ["obs-frontend-api", renderer])
                module = build / renderer / "Release" / filename
                module.parent.mkdir(parents=True)
                # A macOS dSYM contains a same-named DWARF file, not a renderer.
                debug = module.parent / (filename + ".dSYM") / "Contents/Resources/DWARF" / filename
                debug.parent.mkdir(parents=True)
                debug.write_bytes(b"debug")
                with self.assertRaises(RuntimeError):
                    caller.sdk.graphics_binary(build, target)
                module.write_bytes(b"native")
                self.assertEqual(caller.sdk.graphics_binary(build, target), module.resolve())
                effects = source / "libobs/data"
                effects.mkdir(parents=True)
                platforms = qt / "plugins/platforms"
                platforms.mkdir(parents=True)
                (platforms / "qminimal.dll").touch()
                with self.assertRaises(RuntimeError):
                    caller.sdk.test_environment(prefix, (dep, qt), target, source, build, graphics=True)
                (effects / "default.effect").write_text("fixture")
                env = caller.sdk.test_environment(prefix, (dep, qt), target, source, build, graphics=True)
                self.assertEqual(env["QT_QPA_PLATFORM"], qpa)
                self.assertEqual(env["OBS_CI_TEST_GRAPHICS_MODULE"], module.resolve().as_posix())
                self.assertEqual(env["OBS_CI_TEST_CORE_DATA"], effects.resolve().as_posix() + "/")
                self.assertNotIn("OBS_CI_TEST_GRAPHICS_MODULE", caller.sdk.test_environment(prefix, (dep, qt), target, source, build, graphics=False))

    def test_configure_hook_contract(self):
        from types import SimpleNamespace
        args = (Path("caller"), Path("work"), "windows-x64", "32.2.0")
        for value in (None, "-DFOO=ON", b"-DFOO=ON", ["-DFOO=ON", 42], [""], ["bad" + chr(0)], {"-DFOO=ON": True}):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "configure"):
                caller.configure_args(SimpleNamespace(configure=lambda *a: value), *args)
        hook = SimpleNamespace(configure=lambda *a: iter(["-DFOO=ON", "-DBAR=OFF"]))
        self.assertEqual(caller.configure_args(hook, *args), ["-DFOO=ON", "-DBAR=OFF"])

    def test_precompile_inventory_hook_rejects_stale_configured_tree(self):
        from types import SimpleNamespace
        import native_ctest
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "CMakeLists.txt").write_text(
                "cmake_minimum_required(VERSION 3.21)\nproject(fixture LANGUAGES NONE)\nenable_testing()\n"
                "add_test(NAME base COMMAND ${CMAKE_COMMAND} -E true)\n"
                "add_test(NAME extra COMMAND ${CMAKE_COMMAND} -E true)\n")
            build = root / "build"
            subprocess.run(["cmake", "-S", str(root), "-B", str(build),
                            "-DCMAKE_BUILD_TYPE=Release"], check=True, capture_output=True)
            args = (root, build, "linux-x86_64", "32.2.0", "Release")
            caller.preflight_tests(SimpleNamespace(), *args)
            hook = SimpleNamespace(test_inventory=lambda *a: ("base",))
            with self.assertRaisesRegex(ValueError, "extra=.*extra"):
                caller.preflight_tests(hook, *args)
            hook.test_inventory = lambda *a: ("base", "extra")
            self.assertEqual(caller.preflight_tests(hook, *args), ["base", "extra"])
            hook.test_inventory = lambda *a: "base"
            with self.assertRaises(ValueError):
                caller.preflight_tests(hook, *args)

    def test_both_drivers_preflight_before_project_compile(self):
        for path in ("native_caller.py", "standard_linux.py"):
            source = (ROOT / "scripts" / path).read_text()
            configure = source.index("*configure_args(hook" if path == "native_caller.py" else "*caller.configure_args(hook")
            preflight = source.index("preflight_tests(hook", configure)
            compile = source.index('sdk.run("cmake", "--build", build', configure)
            self.assertLess(configure, preflight)
            self.assertLess(preflight, compile)

    def test_standard_install_notices(self):
        for target in ("windows-x64", "macos-arm64", "macos-x86_64"):
            for version in ("32.2.0", "33.0.3"):
                with self.subTest(target=target, version=version), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp).resolve()
                    installed, stage = root / "installed", root / "stage"
                    binary, _, notice = caller.layout(installed, "example", target, version)
                    if target == "windows-x64":
                        binary = installed / binary.relative_to(installed / "example")
                        notice = installed / "LICENSE"
                    binary.parent.mkdir(parents=True)
                    binary.write_bytes(b"fixture")
                    notice.parent.mkdir(parents=True, exist_ok=True)
                    notice.write_bytes(b"license")
                    extra = notice.with_name("NOTICE.md")
                    extra.write_bytes(b"notice")
                    if target.startswith("macos-"):
                        (binary.parent.parent / "Info.plist").write_bytes(plistlib.dumps(
                            {"CFBundleExecutable": "example", "CFBundlePackageType": "BNDL"}))
                    expected = caller.layout(stage, "example", target, version)[0]
                    self.assertEqual(caller.stage_standard_install(installed, stage, "example", target, version,
                        b"license", notices={"NOTICE.md": b"notice"}), expected)
                    self.assertEqual(expected.read_bytes(), b"fixture")
                    extra.write_bytes(b"altered")
                    with self.assertRaises(ValueError):
                        caller.stage_standard_install(installed, root / "bad", "example", target, version,
                            b"license", notices={"NOTICE.md": b"notice"})
                    extra.write_bytes(b"notice")
                    (installed / "unwanted.pdb").touch()
                    with self.assertRaises(ValueError):
                        caller.stage_standard_install(installed, root / "extra", "example", target, version,
                            b"license", notices={"NOTICE.md": b"notice"})

    def test_standard_linux_layout_preserves_flat_legacy(self):
        for version, module_path in (("32.2.0", "bin/64bit/example.so"),
                                     ("33.0.3", "example/example.so")):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                installed, stage = root / "installed", root / "stage"
                binary = installed / ("bin/64bit/example.so" if version == "32.2.0" else "example.so")
                binary.parent.mkdir(parents=True)
                binary.write_bytes(b"native")
                (installed / "LICENSE").write_bytes(b"license")
                (installed / "NOTICE.md").write_bytes(b"notice")
                result = caller.stage_standard_install(installed, stage, "example", "linux-x86_64", version,
                    b"license", notices={"NOTICE.md": b"notice"}, flat_linux_legacy=True)
                self.assertEqual(result.relative_to(stage).as_posix(), module_path)
                self.assertEqual(len(list(p for p in stage.rglob("*") if p.is_file())), 3)
                (installed / "unexpected").touch()
                with self.assertRaises(ValueError):
                    caller.stage_standard_install(installed, root / "bad", "example", "linux-x86_64", version,
                        b"license", notices={"NOTICE.md": b"notice"}, flat_linux_legacy=True)

    @unittest.skipUnless(platform.system() == "Linux", "Linux source package")
    def test_standard_linux_source_matches_flat_binary(self):
        import standard_linux as linux
        import tarfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo, stage, output = root / "repo", root / "stage", root / "out"
            repo.mkdir(); stage.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "LICENSE").write_bytes(b"license")
            (repo / "main.c").write_bytes(b"code\n")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "core.autocrlf", "true"], check=True)
            (repo / "untracked").write_bytes(b"not source")
            (stage / "bin/64bit").mkdir(parents=True)
            (stage / "bin/64bit/example.so").write_bytes(b"native")
            (stage / "LICENSE").write_bytes(b"license")
            cli = ROOT / "target/debug/obs-ci"
            binary = output / "example-linux-x86_64-obs32.2.0-test.tar.gz"
            subprocess.run([str(cli), "pack", "--stage", str(stage), "--output", str(output), "--archive-name", binary.name], check=True, capture_output=True)
            source = linux.source_package(repo, root / "source", "example", binary, cli)
            with tarfile.open(source) as package:
                self.assertEqual({m.name for m in package if m.isfile()}, {"example/LICENSE", "example/main.c"})
                self.assertEqual(package.extractfile("example/main.c").read(), b"code\n")
            report = json.loads(subprocess.check_output([str(cli), "audit-source", str(source), "--binary", str(binary)]))
            self.assertTrue(report["payload_verified"])
            self.assertEqual(report["payload_entries"], 2)
            (repo / "main.c").write_bytes(b"dirty")
            with self.assertRaises(subprocess.CalledProcessError):
                linux.source_package(repo, root / "dirty", "example", binary, cli)
            self.assertFalse((root / "dirty").exists())

    @unittest.skipUnless(platform.system() == "Linux", "Linux custom source policy")
    def test_custom_source_export_preserves_policy_and_payload_audit(self):
        import standard_linux as linux
        import tarfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo, stage, output = root / "repo", root / "stage", root / "out"
            repo.mkdir(); stage.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            (repo / "LICENSE").write_bytes(b"license")
            (repo / "AGENTS.md").write_bytes(b"internal")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture"], check=True)
            (stage / "LICENSE").write_bytes(b"license")
            cli = ROOT / "target/debug/obs-ci"
            binary = output / "example-linux-x86_64-obs32.2.0-test.tar.gz"
            subprocess.run([str(cli), "pack", "--stage", str(stage), "--output", str(output), "--archive-name", binary.name], check=True, capture_output=True)
            def exporter(source, archive, public):
                subprocess.run(["git", "-C", str(source), "archive", "--format=tar.gz", "--prefix="+public+"/", "-o", str(archive), "HEAD", "--", "LICENSE"], check=True)
            source = linux.source_package(repo, root / "source", "example", binary, cli, exporter=exporter)
            with tarfile.open(source) as package:
                self.assertEqual({m.name for m in package if m.isfile()}, {"example/LICENSE"})
            self.assertTrue(json.loads(subprocess.check_output([str(cli), "audit-source", str(source), "--binary", str(binary)]))["payload_verified"])

    def test_custom_linux_test_dispatch(self):
        from types import SimpleNamespace
        import standard_linux as linux
        seen = []
        args = (Path("root"), Path("work"), Path("build"), Path("module.so"), Path("sdk"), {"ENV": "test"}, 37, "RelWithDebInfo")
        hook = SimpleNamespace(linux_test=lambda *v: seen.append(v))
        linux.run_project_tests(hook, *args)
        self.assertEqual(seen, [args])
        self.assertEqual(linux.build_configuration(SimpleNamespace(LINUX_BUILD_CONFIG="RelWithDebInfo")), "RelWithDebInfo")
        with self.assertRaises(ValueError):
            linux.build_configuration(SimpleNamespace(LINUX_BUILD_CONFIG="unknown"))

    def test_post_archive_verification_receives_exact_artifact(self):
        from types import SimpleNamespace
        import standard_linux as linux
        seen = []
        args = (Path("root"), Path("work"), Path("build"), Path("package.tar.gz"), "32.2.0", {"SDK": "pinned"})
        linux.verify_project_archive(SimpleNamespace(verify_archive=lambda *v: seen.append(v)), *args)
        self.assertEqual(seen, [args])
        linux.verify_project_archive(SimpleNamespace(), *args)
        def reject(*args):
            raise ValueError("package runtime failed")
        with self.assertRaisesRegex(ValueError, "package runtime failed"):
            linux.verify_project_archive(SimpleNamespace(verify_archive=reject), *args)

    @unittest.skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64", "Linux package runtime staging")
    def test_extract_archive_for_runtime_checks_staged_payload(self):
        import standard_linux as linux
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            stage = work / "stage"
            binary = stage / "example/bin/64bit/example.so"
            binary.parent.mkdir(parents=True)
            source = work / "fixture.c"
            source.write_text("int obs_module_load(void){return 1;} unsigned obs_module_ver(void){return 0;} void obs_module_set_pointer(void *p){}")
            subprocess.run(["cc", "-shared", "-fPIC", str(source), "-o", str(binary)], check=True)
            license = stage / "example/LICENSE"
            license.write_bytes(b"license")
            asset = stage / "example/data/test.txt"
            asset.parent.mkdir()
            asset.write_bytes(b"asset")
            helper = stage / "example/data/helper"
            helper.write_text("#!/bin/sh\nprintf 'packaged helper ran'\n")
            helper.chmod(0o755)
            cli = ROOT / "target/debug/obs-ci"
            output = work / "out"
            archive = output / "example-linux-x86_64-obs32.2.0-test.tar.gz"
            subprocess.run([str(cli), "pack", "--stage", str(stage), "--output", str(output),
                            "--archive-name", archive.name], check=True, capture_output=True)
            extracted, data = linux.extract_archive_for_runtime(work, archive, "example", "32.2.0", cli=cli)
            self.assertEqual(extracted.read_bytes(), binary.read_bytes())
            self.assertNotEqual(extracted, binary)
            self.assertEqual((data / "test.txt").read_bytes(), b"asset")
            self.assertEqual((data / "helper").stat().st_mode & 0o777, 0o755)
            self.assertEqual(subprocess.check_output([str(data / "helper")]), b"packaged helper ran")
            with self.assertRaises(FileExistsError):
                linux.extract_archive_for_runtime(work, archive, "example", "32.2.0", cli=cli)
            shutil.rmtree(work / "archive-runtime")
            for path, changed in ((license, b"changed license"), (asset, b"changed asset"),
                                  (binary, b"changed module")):
                original = path.read_bytes()
                path.write_bytes(changed)
                with self.assertRaisesRegex(ValueError, "changed"):
                    linux.extract_archive_for_runtime(work, archive, "example", "32.2.0", cli=cli)
                self.assertFalse((work / "archive-runtime").exists())
                path.write_bytes(original)
            extra = stage / "example/unexpected"
            extra.touch()
            with self.assertRaisesRegex(ValueError, "missing"):
                linux.extract_archive_for_runtime(work, archive, "example", "32.2.0", cli=cli)
            self.assertFalse((work / "archive-runtime").exists())
            extra.unlink()
            asset.unlink()
            with self.assertRaisesRegex(ValueError, "extra"):
                linux.extract_archive_for_runtime(work, archive, "example", "32.2.0", cli=cli)
            self.assertFalse((work / "archive-runtime").exists())

    def test_standard_linux_optional_unload_and_pkg_config_path(self):
        import standard_linux as linux
        symbols = "0001 T obs_module_load\n0002 T obs_module_set_pointer\n0003 T obs_module_ver\n"
        linux.verify_exports(symbols)
        with self.assertRaisesRegex(ValueError, "obs_module_ver"):
            linux.verify_exports(symbols.replace("obs_module_ver", "unrelated"))
        prefix = Path("sdk")
        env = linux.post_stage_environment({"PKG_CONFIG_PATH": "existing"}, prefix)
        self.assertEqual(env["PKG_CONFIG_PATH"].split(os.pathsep), [str(prefix / "lib/pkgconfig"), str(prefix / "lib/x86_64-linux-gnu/pkgconfig"), "existing"])

    def test_native_timeout_contract(self):
        from types import SimpleNamespace
        self.assertEqual(caller.native_test_timeout(SimpleNamespace()), 120)
        self.assertEqual(caller.native_test_timeout(SimpleNamespace(NATIVE_TEST_TIMEOUT=90)), 90)
        for invalid in (0, 901, True, "90"):
            with self.assertRaises(ValueError):
                caller.native_test_timeout(SimpleNamespace(NATIVE_TEST_TIMEOUT=invalid))

    def test_native_layouts(self):
        for version in ("32.2.0", "33.0.3"):
            for target in ("windows-x64", "macos-arm64", "macos-x86_64"):
                with self.subTest(version=version, target=target), tempfile.TemporaryDirectory() as tmp:
                    stage = Path(tmp)
                    binary, data, notice = caller.layout(stage, "example", target, version)
                    binary.parent.mkdir(parents=True)
                    binary.write_bytes(b"native fixture")
                    data.mkdir(parents=True)
                    (data / "locale.ini").write_bytes(b"locale")
                    notice.write_bytes(b"license")
                    if target.startswith("macos"):
                        info = stage / "example.plugin/Contents/Info.plist"
                        info.write_bytes(plistlib.dumps({"CFBundleExecutable": "example", "CFBundlePackageType": "BNDL"}))
                    expected = {"locale.ini": b"locale"}
                    self.assertEqual(caller.verify_payload(stage, "example", target, version, expected, b"license"), binary)
                    (data / "unexpected").write_bytes(b"extra")
                    with self.assertRaises(ValueError):
                        caller.verify_payload(stage, "example", target, version, expected, b"license")
    def test_reject_wrong_layout_and_plist(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            binary, data, notice = caller.layout(stage, "example", "windows-x64", "32.2.0")
            self.assertEqual(binary.relative_to(stage).as_posix(), "example/bin/64bit/example.dll")
            self.assertEqual(caller.layout(stage, "example", "windows-x64", "33.0.3")[0].relative_to(stage).as_posix(), "example/example.dll")
            with self.assertRaises(ValueError):
                caller.layout(stage, "../escape", "windows-x64", "33.0.3")
            with self.assertRaises(ValueError):
                caller.layout(stage, "example", "linux-arm64", "32.2.0")
            with self.assertRaises(ValueError):
                caller.layout(stage, "example", "windows-x64", "31.0.0")
            binary, data, notice = caller.layout(stage, "example", "macos-arm64", "33.0.3")
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"native")
            data.mkdir(parents=True)
            notice.write_bytes(b"license")
            (binary.parent.parent / "Info.plist").write_bytes(plistlib.dumps({"CFBundleExecutable": "other", "CFBundlePackageType": "BNDL"}))
            with self.assertRaises(ValueError):
                caller.verify_payload(stage, "example", "macos-arm64", "33.0.3", {}, b"license")

if __name__ == "__main__":
    unittest.main()
