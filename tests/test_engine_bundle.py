"""Exercise engine artifact transport without executing unverified downloads."""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/engine_bundle.py"
EXE = ROOT / "target/debug" / ("obs-ci.exe" if os.name == "nt" else "obs-ci")
TARGET = {
    ("Linux", "x86_64"): "linux-x86_64",
    ("Windows", "amd64"): "windows-x64",
    ("Windows", "x86_64"): "windows-x64",
    ("Darwin", "arm64"): "macos-arm64",
    ("Darwin", "x86_64"): "macos-x86_64",
}[(platform.system(), platform.machine().lower())]


class EngineBundle(unittest.TestCase):
    def test_matrix_deduplicates_obs_versions_and_omits_linux(self):
        def matrix(targets):
            rows = [{"target": target, "obs": obs} for target in targets
                    for obs in ("32.2.0", "33.0.3")]
            result = subprocess.check_output([sys.executable, str(SCRIPT), "matrix",
                "--matrix-json", json.dumps({"include": rows})], text=True, stderr=subprocess.PIPE)
            return json.loads(result)["include"]
        self.assertEqual(matrix(["linux-x86_64"]), [])
        self.assertEqual([row["target"] for row in matrix(
            ["macos-arm64", "linux-x86_64", "windows-x64", "macos-x86_64"])],
            ["windows-x64", "macos-arm64", "macos-x86_64"])
        with self.assertRaises(subprocess.CalledProcessError):
            matrix(["bogus"])

    @unittest.skipUnless(platform.system() == "Linux", "Execute actual Linux workflow restore step")
    def test_production_restore_executes_verified_engine_and_rejects_tampering(self):
        workflow = yaml.load((ROOT / ".github/workflows/build.yml").read_text(), Loader=yaml.BaseLoader)
        step = next(s for s in workflow["jobs"]["build"]["steps"]
                    if s.get("name") == "Restore verified shared engine")
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bundle = root / "bundle"
            subprocess.run([sys.executable, str(SCRIPT), "pack", "--target", TARGET,
                            "--revision", revision, "--binary", str(EXE),
                            "--directory", str(bundle)], check=True)
            for tamper in (False, True):
                work = root / ("tampered" if tamper else "valid")
                work.mkdir()
                received = work / "engine-received"
                shutil.copytree(bundle, received)
                if tamper:
                    with (received / "obs-ci").open("ab") as stream:
                        stream.write(b"tampered")
                env_file = work / "env"
                env = {**os.environ, "TARGET": TARGET, "ENGINE_REVISION": revision,
                       "RUNNER_TEMP": str(work), "GITHUB_ENV": str(env_file),
                       "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{ROOT.as_uri()}.insteadOf",
                       "GIT_CONFIG_VALUE_0": "https://github.com/myrqyry/obs-plugin-ci.git"}
                result = subprocess.run(["bash", "-c", step["run"]], env=env,
                                        capture_output=True, text=True)
                executable = work / "obs-ci-engine/target/release/obs-ci"
                if tamper:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Engine receipt mismatch", result.stderr)
                    self.assertFalse(executable.exists())
                    self.assertFalse(env_file.exists())
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(env_file.read_text().strip(), f"OBS_CI_ENGINE_ROOT={work / 'obs-ci-engine'}")
                    self.assertEqual(executable.read_bytes(), EXE.read_bytes())
                    self.assertEqual(subprocess.run([str(executable), "--version"], capture_output=True).returncode, 0)

    @unittest.skipUnless(platform.system() == "Linux", "Execute actual Linux workflow restore step")
    def test_retry_restore_runs_pinned_selector_and_refuses_corrupt_latest(self):
        workflow = yaml.load((ROOT / ".github/workflows/build.yml").read_text(), Loader=yaml.BaseLoader)
        step = next(s for s in workflow["jobs"]["build"]["steps"]
                    if s.get("name") == "Restore verified shared engine")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pinned = root / "pinned"
            (pinned / "scripts").mkdir(parents=True)
            shutil.copyfile(SCRIPT, pinned / "scripts/engine_bundle.py")
            shutil.copyfile(ROOT / "Cargo.lock", pinned / "Cargo.lock")
            subprocess.run(["git", "init", "-q", str(pinned)], check=True)
            subprocess.run(["git", "-C", str(pinned), "add", "."], check=True)
            subprocess.run(["git", "-C", str(pinned), "-c", "user.name=Fixture",
                            "-c", "user.email=fixture@example.invalid", "commit",
                            "-qm", "Pin current selector"], check=True)
            revision = subprocess.check_output(["git", "-C", str(pinned), "rev-parse", "HEAD"], text=True).strip()
            base = f"obs-ci-engine-example-example-{revision}-{TARGET}"
            bundle = root / "bundle"
            subprocess.run([sys.executable, str(pinned / "scripts/engine_bundle.py"),
                            "pack", "--target", TARGET, "--revision", revision,
                            "--binary", str(EXE), "--directory", str(bundle)], check=True)
            for mode in ("flat", "partial", "corrupt-latest"):
                work = root / mode
                work.mkdir()
                received = work / "engine-received"
                if mode == "flat":
                    shutil.copytree(bundle, received)
                else:
                    received.mkdir()
                    shutil.copytree(bundle, received / base)
                    shutil.copytree(bundle, received / (base + "-attempt-2"))
                    if mode == "corrupt-latest":
                        (received / (base + "-attempt-2") / EXE.name).write_bytes(b"bad")
                env_file = work / "env"
                env = {**os.environ, "TARGET": TARGET, "ENGINE_REVISION": revision,
                       "RUNNER_TEMP": str(work), "GITHUB_ENV": str(env_file),
                       "RETRY_ENGINE": "true", "ENGINE_ARTIFACT_BASE": base, "RUN_ATTEMPT": "3",
                       "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{pinned.as_uri()}.insteadOf",
                       "GIT_CONFIG_VALUE_0": "https://github.com/myrqyry/obs-plugin-ci.git"}
                result = subprocess.run(["bash", "-c", step["run"]], env=env, capture_output=True, text=True)
                executable = work / "obs-ci-engine/target/release/obs-ci"
                if mode == "corrupt-latest":
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Engine receipt mismatch", result.stderr)
                    self.assertFalse(env_file.exists())
                    self.assertFalse(executable.exists())
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(env_file.exists())
                    self.assertEqual(executable.read_bytes(), EXE.read_bytes())
                    self.assertEqual(subprocess.run([str(executable), "--version"], capture_output=True).returncode, 0)

    def test_retry_selection_handles_flat_and_multiple_downloads(self):
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        base = f"obs-ci-engine-example-example-{revision}-{TARGET}"
        common = ["--target", TARGET, "--revision", revision]
        def run(*args):
            return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                                  capture_output=True, text=True)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flat = root / "flat"
            self.assertEqual(run("pack", *common, "--binary", EXE, "--directory", flat).returncode, 0)
            def select(directory, attempt):
                return run("select", *common, "--directory", directory,
                           "--artifact-base", base, "--run-attempt", attempt)
            result = select(flat, 4)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(result.stdout), (flat / EXE.name).resolve())
            multi = root / "multi"
            multi.mkdir()
            for name in (base, base + "-attempt-2", base + "-attempt-10"):
                shutil.copytree(flat, multi / name)
            result = select(multi, 10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(result.stdout).parent.name, base + "-attempt-10")
            self.assertNotEqual(select(multi, 9).returncode, 0)
            (multi / (base + "-attempt-10") / EXE.name).write_bytes(b"bad")
            self.assertNotEqual(select(multi, 10).returncode, 0)
            shutil.rmtree(multi / (base + "-attempt-10"))
            result = select(multi, 4)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(result.stdout).parent.name, base + "-attempt-2")
            (multi / (base + "-attempt-02")).mkdir()
            self.assertNotEqual(select(multi, 4).returncode, 0)

    @unittest.skipUnless(platform.system() == "Linux", "Reproduce aliased temporary directory without Windows symlink privileges")
    def test_selected_engine_path_is_canonical_through_aliased_parent(self):
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / "real"
            real.mkdir()
            alias = root / "alias"
            alias.symlink_to(real, target_is_directory=True)
            bundle = alias / "bundle"
            common = ["--target", TARGET, "--revision", revision]
            subprocess.run([sys.executable, str(SCRIPT), "pack", *common,
                            "--binary", str(EXE), "--directory", str(bundle)], check=True, capture_output=True)
            result = subprocess.check_output([sys.executable, str(SCRIPT), "select", *common,
                "--directory", str(bundle), "--artifact-base", f"obs-ci-engine-example-example-{revision}-{TARGET}",
                "--run-attempt", "1"], text=True)
            # Identical observed failure class as macOS /var vs /private/var and
            # Windows short/long TEMP path aliases, not an integrity failure.
            self.assertEqual(Path(result.strip()), (bundle / EXE.name).resolve())
            self.assertTrue(Path(result.strip()).samefile(bundle / EXE.name))

    def test_transport_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bundle = root / "bundle"
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
            common = ["--target", TARGET, "--revision", revision]
            def run(*args):
                return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                                      cwd=ROOT, capture_output=True, text=True)
            packed = run("pack", *common, "--binary", EXE, "--directory", bundle)
            self.assertEqual(packed.returncode, 0, packed.stderr)
            received = root / "received"
            shutil.copytree(bundle, received)
            verified = run("verify", *common, "--directory", received)
            self.assertEqual(verified.returncode, 0, verified.stderr)
            binary = Path(verified.stdout.strip())
            other = "windows-x64" if TARGET != "windows-x64" else "linux-x86_64"
            self.assertNotEqual(run("verify", "--target", other, "--revision", revision,
                                    "--directory", received).returncode, 0)
            self.assertNotEqual(run("verify", "--target", TARGET, "--revision", "0" * 40,
                                    "--directory", received).returncode, 0)
            self.assertEqual(binary.read_bytes(), EXE.read_bytes())
            self.assertTrue(subprocess.run([str(binary), "--version"], capture_output=True).returncode == 0)
            receipt = received / "ENGINE.json"
            before = receipt.read_bytes()
            for key, value in [("revision", "0" * 40), ("target", "other"),
                               ("lock_sha256", "0" * 64), ("sha256", "0" * 64),
                               ("bytes", 0), ("rustc", "wrong")]:
                data = json.loads(before)
                data[key] = value
                receipt.write_text(json.dumps(data), encoding="utf-8")
                self.assertNotEqual(run("verify", *common, "--directory", received).returncode, 0, key)
            receipt.write_bytes(before)
            (received / "extra").write_bytes(b"x")
            self.assertNotEqual(run("verify", *common, "--directory", received).returncode, 0)
            (received / "extra").unlink()
            binary.write_bytes(binary.read_bytes() + b"tampered")
            self.assertNotEqual(run("verify", *common, "--directory", received).returncode, 0)
            self.assertNotEqual(run("pack", *common, "--binary", EXE, "--directory", bundle).returncode, 0)


if __name__ == "__main__":
    unittest.main()
