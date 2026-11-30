"""Exercise evidence capture with real packages and a controlled GitHub boundary."""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from capture_run import capture, select_artifact
from qualify import build, artifact_name
from test_dashboard_export import run_data

ENGINE = ROOT / "target/debug" / ("obs-ci.exe" if os.name == "nt" else "obs-ci")
TARGET = {"Linux": "linux-x86_64", "Windows": "windows-x64",
          "Darwin": "macos-arm64" if platform.machine().lower() == "arm64" else "macos-x86_64"}[platform.system()]


class FakeGitHub:
    def __init__(self, root):
        self.root = root
        self.run = run_data()
        self.downloaded = []
        self.artifacts = {}

    def get_run(self, repo, run_id, attempt):
        return self.run

    def list_artifacts(self, repo, run_id):
        return [{"id": i, "name": name, "expired": False} for i, name in enumerate(self.artifacts, 1)]

    def download(self, repo, run_id, name, dest):
        self.downloaded.append(name)
        shutil.copytree(self.artifacts[name], dest)


class Capture(unittest.TestCase):
    def test_pending_capture_and_existing_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gh = FakeGitHub(root)
            gh.run.update(status="in_progress", conclusion="", jobs=[])
            dest = root / "evidence"
            result = capture(Namespace(repo="example/plugin", run_id=42, attempt=2,
                                       output=dest, engine=None), gh)
            self.assertEqual(result["scope"], "run-status-only")
            self.assertFalse(gh.downloaded)
            self.assertTrue((dest / "loam-ci-import.json").is_file())
            with self.assertRaises(FileExistsError):
                capture(Namespace(repo="example/plugin", run_id=42, attempt=2,
                                  output=dest, engine=None), gh)

    def test_actual_packages_reaudited_and_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gh = FakeGitHub(root)
            downloads = root / "fixture"
            build(ENGINE, downloads, TARGET, "32.2.0", False)
            name = artifact_name(TARGET, "32.2.0")
            directory = downloads / name
            module = json.loads((directory / "MODULE-RECEIPT.json").read_text())
            (directory / "MODULE-RECEIPT.json").unlink()
            report = root / "report"
            report.mkdir()
            qualification = {
                "schema": 1, "scope": "downloaded-package-static-audit",
                "declared_caller_repository": "example/plugin", "declared_run_id": "42",
                "declared_run_attempt": 2, "declared_caller_revision": "a"*40,
                "declared_engine_revision": "b"*40, "declared_workflow_pin": None,
                "declared_feature_variant": "unknown", "requested_minimum_tests": 1,
                "module": "fixture", "package_name": "rust-fixture",
                "selection": {"profile": "full", "targets": [TARGET], "obs_versions": ["32.2.0"]},
                "matrix_cross_checked": True, "runtime_verified": False, "abi_verified": False,
                "test_execution_verified": False, "hosted_provenance_verified": False,
                "modules": [{"target": TARGET, "obs_layout": "32.2.0", "artifact": name,
                             "artifact_attempt": 1, "receipt": module}], "source": None,
            }
            (report / "qualification.json").write_text(json.dumps(qualification))
            report_name = "obs-ci-qualification-fixture-rust-fixture-attempt-2"
            gh.artifacts = {name: directory, report_name: report}
            def args(dest):
                return Namespace(repo="example/plugin", run_id=42, attempt=2,
                                 output=root / dest, engine=ENGINE)
            result = capture(args("valid"), gh)
            self.assertEqual(result["scope"], "downloaded-package-reaudit")
            self.assertEqual(result["package_legs"], 1)
            self.assertFalse(result["runtime_verified"])
            self.assertRegex(result["local_engine_sha256"], r"^[a-f0-9]{64}$")
            self.assertTrue((root / "valid/capture.json").exists())
            # Singleton has no recorded name; resolve only a unique eligible artifact.
            qualification["modules"][0].update(artifact=None, artifact_attempt=None)
            (report / "qualification.json").write_text(json.dumps(qualification))
            self.assertEqual(capture(args("singleton"), gh)["package_legs"], 1)
            gh.artifacts[name + "-attempt-2"] = directory
            with self.assertRaises(ValueError):
                capture(args("ambiguous"), gh)
            del gh.artifacts[name + "-attempt-2"]
            archive = directory / module["archive"]
            archive.write_bytes(archive.read_bytes() + b"tampered")
            with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                capture(args("tampered"), gh)
            self.assertFalse((root / "tampered/capture.json").exists())
            self.assertFalse((root / "tampered/loam-ci-import.json").exists())

    def test_named_selection_rejects_stale_and_ambiguous_candidates(self):
        base = "plugin-linux-x86_64-obs32.2.0-test"
        available = [base, base + "-attempt-2", base + "-attempt-10"]
        self.assertEqual(select_artifact(available, base, {"artifact": base + "-attempt-2",
                                                          "artifact_attempt": 2}, 2), base + "-attempt-2")
        with self.assertRaises(ValueError):
            select_artifact(available, base, {"artifact": base, "artifact_attempt": 1}, 2)
        with self.assertRaises(ValueError):
            select_artifact(available, base, {"artifact": base + "-attempt-10", "artifact_attempt": 10}, 2)
        with self.assertRaises(ValueError):
            select_artifact(available, base, {"artifact": base + "-attempt-2", "artifact_attempt": 1}, 2)

    def test_wrong_attempt_and_missing_success_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gh = FakeGitHub(root)
            args = Namespace(repo="example/plugin", run_id=42, attempt=2,
                             output=root / "wrong", engine=None)
            gh.run["attempt"] = 1
            with self.assertRaises(ValueError):
                capture(args, gh)
            gh.run["attempt"] = 2
            args.output = root / "missing"
            with self.assertRaises(ValueError):
                capture(args, gh)
            self.assertFalse((args.output / "capture.json").exists())


if __name__ == "__main__":
    unittest.main()
