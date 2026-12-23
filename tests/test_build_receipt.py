"""Build evidence checks on real Git trees and real shared archive inspection."""
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_receipt as evidence

ENGINE = ROOT / "target/debug/obs-ci"

@unittest.skipUnless(sys.platform == "linux", "Linux caller build evidence")
class BuildReceipt(unittest.TestCase):
    def fixture(self, root):
        source = root / "source"
        source.mkdir()
        (source / "CMakeLists.txt").write_text("fixture input")
        subprocess.run(["git", "init", "-q", source], check=True)
        subprocess.run(["git", "-C", source, "add", "."], check=True)
        subprocess.run(["git", "-C", source, "-c", "user.name=Fixture", "-c",
                        "user.email=fixture@example.invalid", "commit", "-qm", "Fixture"], check=True)
        sdk = root / "sdk"
        config = sdk / "lib/cmake/libobs"
        config.mkdir(parents=True)
        (config / "libobsConfig.cmake").write_text("fixture config")
        (config / "libobsConfigVersion.cmake").write_text('set(PACKAGE_VERSION "32.2.0")')
        (sdk / "OBS_SDK_VERSION").write_text("32.2.0\n")
        lib = sdk / "lib/libobs.so.30"
        lib.write_bytes(b"fixture libobs bytes")
        (sdk / "lib/libobs.so").symlink_to(lib.name)
        return source, sdk, config, lib

    def snapshot(self, source, sdk):
        return evidence.snapshot(source, sdk, ROOT, ENGINE, "fixture", "32.2.0", "local-sdk")

    def test_shared_linux_and_native_source_pins_agree(self):
        pins = json.loads((ROOT / "scripts/obs-sdk-pins.json").read_text())
        legacy = (ROOT / "scripts/prepare-linux-sdk.sh").read_text()
        for version, recipe in (("32.2.0", "legacy-core"), ("33.0.3", "streaming-minimal")):
            plan = evidence.engine_call(ENGINE, "sdk-plan", "--obs-version", version, "--recipe", recipe)
            self.assertEqual(plan["source_sha256"], pins[version]["source_sha256"])
            match = re.search(r'(?m)^\s*' + re.escape(version) + r'\) sha=([a-f0-9]{64});', legacy)
            self.assertIsNotNone(match)
            self.assertEqual(match.group(1), pins[version]["source_sha256"])

    def test_source_and_sdk_bytes_bound_before_after(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, sdk, _, lib = self.fixture(Path(tmp))
            first = self.snapshot(source, sdk)
            self.assertEqual(first, self.snapshot(source, sdk))
            self.assertFalse(first["source"]["dirty"])
            (source / "CMakeLists.txt").write_text("modified tracked file")
            changed = self.snapshot(source, sdk)
            self.assertNotEqual(changed["source"]["tracked_sha256"], first["source"]["tracked_sha256"])
            self.assertTrue(changed["source"]["dirty"])
            self.assertEqual(changed["sdk"], first["sdk"])
            lib.write_bytes(b"other bytes")
            self.assertNotEqual(self.snapshot(source, sdk)["sdk"]["tree_sha256"], first["sdk"]["tree_sha256"])
            with self.assertRaises(ValueError):
                evidence.require_same_inputs(first, self.snapshot(source, sdk))

    def test_sdk_mismatch_and_external_link_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, sdk, config, lib = self.fixture(root)
            (config / "libobsConfigVersion.cmake").write_text('set(PACKAGE_VERSION "33.0.3")')
            with self.assertRaises(ValueError):
                self.snapshot(source, sdk)
            (config / "libobsConfigVersion.cmake").write_text('set(PACKAGE_VERSION "32.2.0")')
            (sdk / "lib/libobs.so").unlink()
            (sdk / "lib/libobs.so").symlink_to(source / "CMakeLists.txt")
            with self.assertRaises(ValueError):
                self.snapshot(source, sdk)

    def test_junit_requires_actual_named_tests_and_no_skips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tests.xml"
            path.write_text('<testsuite><testcase name="runtime" status="run"/></testsuite>')
            self.assertEqual(evidence.tests(path, 1)["passed"], ["runtime"])
            for content, floor in [
                ('<testsuite/>', 1),
                ('<testsuite><testcase name="runtime" status="notrun"/></testsuite>', 1),
                ('<testsuite><testcase name="runtime"><skipped/></testcase></testsuite>', 1),
                ('<testsuite><testcase name="runtime"/><testcase name="runtime"/></testsuite>', 2),
                ('<testsuite><testcase name="runtime"><failure/></testcase></testsuite>', 1),
                ('<testsuite><testcase name="runtime"/></testsuite>', 2),
            ]:
                path.write_text(content)
                with self.assertRaises(ValueError):
                    evidence.tests(path, floor)

    def test_pack_repeatability_and_receipt_binds_verified_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, sdk, config, _ = self.fixture(root)
            stage = root / "stage"
            binary = stage / "fixture/bin/64bit/fixture.so"
            binary.parent.mkdir(parents=True)
            src = root / "fixture.c"
            src.write_text("int obs_module_load(void){return 1;} void obs_module_set_pointer(void *p){(void)p;} int obs_module_ver(void){return 0;}\n")
            subprocess.run(["cc", "-shared", "-fPIC", src, "-o", binary], check=True)
            (stage / "fixture/LICENSE").write_text("fixture license")
            (stage / "fixture/data").mkdir()
            (stage / "fixture/data/fixture.txt").write_text("fixture resource")
            archive_name = "fixture-linux-x86_64-obs32.2.0-test.tar.gz"
            for name in ("first", "second"):
                subprocess.run([ENGINE, "pack", "--stage", stage, "--output", root / name,
                                "--archive-name", archive_name], check=True, capture_output=True)
                # Archive metadata intentionally ignores input mtime.
                os.utime(binary, None)
            archive = root / "first" / archive_name
            self.assertEqual(archive.read_bytes(), (root / "second" / archive_name).read_bytes())
            build = root / "build"
            build.mkdir()
            (build / "CMakeCache.txt").write_text(
                f"CMAKE_HOME_DIRECTORY:INTERNAL={source}\nlibobs_DIR:PATH={config}\n"
                f"CMAKE_C_COMPILER:FILEPATH={shutil.which('cc')}\nCMAKE_GENERATOR:INTERNAL=Ninja\n")
            junit = root / "ctest.xml"
            junit.write_text('<testsuite><testcase name="runtime" status="run"/></testsuite>')
            before = self.snapshot(source, sdk)
            receipt = evidence.receipt(before, before, source, sdk, build, junit, archive, ENGINE, 1)
            self.assertEqual(receipt["package"]["sha256"], evidence.digest(archive))
            self.assertEqual(receipt["ctest"]["passed"], ["runtime"])
            self.assertFalse(receipt["signed_attestation"])
            with archive.open("ab") as f:
                f.write(b"changed")
            with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                evidence.receipt(before, before, source, sdk, build, junit, archive, ENGINE, 1)

    def test_sdk_state_ignores_symlinked_receipt_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, sdk, _, _ = self.fixture(root)
            target = root / "external-receipt.json"
            target.write_text('{"schema": 1}\n')
            receipt_path = sdk.parent / "SDK-RECEIPT.json"
            receipt_path.symlink_to(target)
            state = evidence.sdk_state(sdk, "32.2.0", "local-sdk")
            self.assertIsNone(state["observed_sdk_receipt_sha256"])
            receipt_path.unlink()
            receipt_path.write_text('{"schema": 1}\n')
            state = evidence.sdk_state(sdk, "32.2.0", "local-sdk")
            self.assertEqual(state["observed_sdk_receipt_sha256"], evidence.digest(receipt_path))

    def test_cmake_state_excludes_leading_slash_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, sdk, config, _ = self.fixture(root)
            build = root / "build"
            build.mkdir()
            compiler = shutil.which("cc")
            (build / "CMakeCache.txt").write_text(
                f"//Comment about home dir\n"
                f"/CMAKE_HOME_DIRECTORY:INTERNAL={root / 'other'}\n"
                f"CMAKE_HOME_DIRECTORY:INTERNAL={source}\n"
                f"libobs_DIR:PATH={config}\n"
                f"CMAKE_C_COMPILER:FILEPATH={compiler}\n"
                f"CMAKE_GENERATOR:INTERNAL=Ninja\n"
            )
            state = evidence.cmake_state(build, source, sdk)
            self.assertEqual(state["generator"], "Ninja")
            self.assertIn("CMAKE_C_COMPILER", state["tools"])

if __name__ == "__main__":
    unittest.main()
