"""Check the package-to-runtime boundary without installing a plugin."""
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from runtime_smoke import extract_verified, check_version, parse_expected


class RuntimeBoundary(unittest.TestCase):
    def test_registry_requirements_are_typed_and_explicit(self):
        from runtime_smoke import registry_requirements, registry_delta
        expected = registry_requirements(["example"], ["filter=example", "output=stream"])
        self.assertEqual(expected, {"source": ["example"], "filter": ["example"], "output": ["stream"]})
        for source, typed in (([], []), ([], ["invalid=x"]), ([], ["filter="]),
                              ([], ["input=x", "input=x"]), (["x"], ["source=x"])):
            with self.assertRaises(ValueError):
                registry_requirements(source, typed)
        before = {"source": {"built-in"}, "filter": set(), "output": {"old"}}
        after = {"source": {"built-in", "example"}, "filter": {"example"}, "output": {"old", "stream"}}
        self.assertEqual(registry_delta(before, after, expected),
                         {"source": ["example"], "filter": ["example"], "output": ["stream"]})
        with self.assertRaisesRegex(ValueError, "output"):
            registry_delta(before, after, {"output": ["old"]})
        with self.assertRaisesRegex(ValueError, "input"):
            registry_delta({"input": set()}, {"input": {"x"}}, {"input": ["example"]})

    @unittest.skipUnless(os.getenv("OBS_CI_REGISTRY_SDK") and sys.platform == "linux",
                         "explicit real Linux OBS SDK required")
    def test_real_registry_package(self):
        sdk = Path(os.environ["OBS_CI_REGISTRY_SDK"]).resolve()
        engine = ROOT / "target/debug/obs-ci"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stage = root / "stage"
            module = stage / "registry/bin/64bit/registry.so"
            module.parent.mkdir(parents=True)
            subprocess.run(["cc", "-shared", "-fPIC", "-I", str(sdk / "include/obs"),
                            "-I", str(sdk / "include"), str(ROOT / "fixtures/runtime-registry.c"),
                            "-L", str(sdk / "lib"), "-lobs", "-o", str(module)], check=True)
            output = root / "package"
            archive = output / "registry-test.tar.gz"
            subprocess.run([str(engine), "pack", "--stage", str(stage), "--output", str(output),
                            "--archive-name", archive.name], check=True, capture_output=True)
            receipt = json.loads(subprocess.check_output([str(engine), "inspect-module", str(archive),
                        "--module", "registry", "--target", "linux-x86_64", "--obs-version", "32.2.0"]))
            qualification = root / "qualification.json"
            qualification.write_text(json.dumps({"schema": 1, "scope": "downloaded-package-static-audit",
                "module": "registry", "modules": [{"target": "linux-x86_64", "obs_layout": "32.2.0",
                                                    "receipt": receipt}]}))
            command = [sys.executable, str(ROOT / "scripts/runtime_smoke.py"), "--archive", str(archive),
                       "--qualification", str(qualification), "--engine", str(engine),
                       "--libobs", str(sdk / "lib/libobs.so"), "--module", "registry",
                       "--obs-version", "32.2.0"]
            good = root / "good"
            result = subprocess.run([*command, "--source-id", "registry_input",
                                     "--registry-id", "input=registry_input", "--registry-id", "filter=registry_filter",
                                     "--registry-id", "output=registry_output", "--output", str(good)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr + (good / "runtime.log").read_text())
            report = json.loads((good / "runtime.json").read_text())
            self.assertEqual(report["registry"]["added"]["input"], ["registry_input"])
            self.assertEqual(report["registry"]["added"]["filter"], ["registry_filter"])
            self.assertEqual(report["registry"]["added"]["output"], ["registry_output"])
            self.assertEqual(report["registered_source_ids"], ["registry_filter", "registry_input"])
            self.assertTrue(report["shutdown_completed"])
            self.assertFalse(report["frontend_verified"])
            self.assertEqual({x["display_name"] for x in report["registry"]["source_metadata"]}, {"Registry probe"})
            bad = root / "bad"
            denied = subprocess.run([*command, "--registry-id", "output=registry_input", "--output", str(bad)],
                                    capture_output=True, text=True)
            self.assertNotEqual(denied.returncode, 0)
            self.assertFalse((bad / "runtime.json").exists())
            self.assertIn("Expected new output IDs not observed", (bad / "runtime.log").read_text())

    def test_version_is_exact(self):
        check_version("32.2.0", "32.2.0")
        for version in ("32.0.1", "33.0.3", "32.2.0-beta1"):
            with self.assertRaises(ValueError):
                check_version(version, "32.2.0")

    def test_receipt_hash_and_layout(self):
        import hashlib
        import io
        import tarfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "package.tar.gz"
            with tarfile.open(archive, "w:gz") as package:
                for name in ("example/bin/64bit/example.so", "example/data/locale/en-US.ini"):
                    entry = tarfile.TarInfo(name)
                    entry.size = 4
                    package.addfile(entry, io.BytesIO(b"data"))
            receipt = {"archive": archive.name, "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                       "module_path": "example/bin/64bit/example.so"}
            dest = root / "stage"
            dest.mkdir()
            binary, data = extract_verified(archive, receipt, dest, "example", "32.2.0")
            self.assertEqual(binary.read_bytes(), b"data")
            self.assertEqual(data, dest / "example/data")
            bad = root / "bad"
            bad.mkdir()
            with self.assertRaises(ValueError):
                extract_verified(archive, {**receipt, "sha256": "0"*64}, bad, "example", "32.2.0")
            self.assertEqual(list(bad.iterdir()), [])
            with self.assertRaises(ValueError):
                extract_verified(archive, receipt, bad, "example", "33.0.3")

    def test_receipt_selection_is_unique_and_explicit(self):
        entry = {"target": "linux-x86_64", "obs_layout": "32.2.0", "receipt": {"sha256": "a"*64}}
        report = {"schema": 1, "scope": "downloaded-package-static-audit",
                  "module": "example", "modules": [entry]}
        self.assertEqual(parse_expected(report, "example", "32.2.0"), entry["receipt"])
        for changed in ({**report, "modules": [entry, entry]}, {**report, "module": "other"}):
            with self.assertRaises(ValueError):
                parse_expected(changed, "example", "32.2.0")


if __name__ == "__main__":
    unittest.main()
