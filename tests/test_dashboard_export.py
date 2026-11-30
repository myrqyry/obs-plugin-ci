"""Loam workspace import contract for current-run CI evidence."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/dashboard_export.py"


def run_data():
    return {"databaseId": 42, "attempt": 2, "headSha": "a" * 40,
            "headBranch": "ci/pilot", "url": "https://github.com/example/plugin/actions/runs/42",
            "status": "completed", "conclusion": "success", "updatedAt": "2026-11-30T09:00:00Z",
            "jobs": [{"databaseId": 1, "name": "build / collect", "status": "completed",
                      "conclusion": "success", "steps": [
                          {"name": "Independently audit caller packages", "status": "completed", "conclusion": "success"},
                          {"name": "Upload caller qualification report", "status": "completed", "conclusion": "success"}]}]}


def qualification():
    return {"schema": 1, "scope": "downloaded-package-static-audit",
            "declared_caller_repository": "example/plugin", "declared_run_id": "42",
            "declared_run_attempt": 2, "declared_caller_revision": "a" * 40,
            "declared_engine_revision": "b" * 40, "matrix_cross_checked": True,
            "runtime_verified": False, "abi_verified": False, "test_execution_verified": False,
            "hosted_provenance_verified": False,
            "modules": [{"target": "linux-x86_64", "obs_layout": "32.2.0",
                         "artifact_attempt": None, "receipt": {"sha256": "c" * 64}}],
            "source": None}


class Dashboard(unittest.TestCase):
    def export(self, run, receipt=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.json"
            path.write_text(json.dumps(run))
            args = [sys.executable, str(SCRIPT), str(path)]
            if receipt is not None:
                path = Path(tmp) / "qualification.json"
                path.write_text(json.dumps(receipt))
                args += ["--qualification", str(path)]
            return subprocess.run(args, capture_output=True, text=True)

    def test_success_requires_current_report_and_never_claims_runtime(self):
        run = run_data()
        no_report = json.loads(self.export(run).stdout)["items"][0]
        self.assertNotEqual(no_report["status"], "Verified")
        self.assertIn("not supplied", no_report["verificationNotes"])
        result = self.export(run, qualification())
        self.assertEqual(result.returncode, 0, result.stderr)
        workspace = json.loads(result.stdout)
        self.assertEqual(workspace["schemaVersion"], 1)
        item = workspace["items"][0]
        self.assertEqual(item["id"], no_report["id"])
        self.assertEqual(item["project"], "plugin")
        self.assertEqual(item["status"], "Verified")
        self.assertEqual(item["verification"], "Partial")
        self.assertIn("runtime", item["uncertainty"])
        self.assertEqual(json.loads(item["originalFields"]["qualification"])["declared_run_attempt"], 2)
        self.assertTrue(item["evidence"][0]["target"].endswith("/42"))
        self.assertEqual(item["history"], [])

    def test_old_or_wrong_report_fails_closed(self):
        for key, value in (("declared_caller_repository", "example/other"),
                           ("declared_run_attempt", 1), ("declared_run_id", "43"),
                           ("declared_caller_revision", "d" * 40), ("matrix_cross_checked", False),
                           ("runtime_verified", True), ("modules", [])):
            with self.subTest(key=key):
                receipt = qualification()
                receipt[key] = value
                self.assertNotEqual(self.export(run_data(), receipt).returncode, 0)
        run = run_data()
        run["jobs"] = []
        self.assertNotEqual(self.export(run, qualification()).returncode, 0)

    def test_in_progress_and_failed_runs_do_not_become_verified(self):
        run = run_data()
        run.update(status="in_progress", conclusion="", jobs=[])
        item = json.loads(self.export(run).stdout)["items"][0]
        self.assertEqual(item["status"], "Active")
        self.assertNotEqual(item["verification"], "Verified")
        self.assertNotEqual(self.export(run, qualification()).returncode, 0)
        run.update(status="completed", conclusion="failure",
                   jobs=[{"databaseId": 1, "name": "build / collect", "status": "completed",
                          "conclusion": "failure", "steps": [
                              {"name": "Independently audit caller packages", "conclusion": "failure"}]}])
        item = json.loads(self.export(run).stdout)["items"][0]
        self.assertEqual(item["status"], "Blocked")
        self.assertEqual(item["verification"], "Failed")
        self.assertIn("artifact-qualification", item["verificationNotes"])
        self.assertNotEqual(self.export(run, qualification()).returncode, 0)

    def test_attempt_specific_run_url(self):
        run = run_data()
        run["url"] += "/attempts/2"
        result = self.export(run, qualification())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["items"][0]["evidence"][0]["target"], run["url"])
        run["url"] = run["url"].replace("/attempts/2", "/attempts/1")
        self.assertNotEqual(self.export(run, qualification()).returncode, 0)

    def test_invalid_run_identity_is_rejected(self):
        for key, value in (("url", "https://evil.invalid/example/plugin/actions/runs/42"),
                           ("headSha", "main"), ("attempt", 0), ("databaseId", 43)):
            run = run_data()
            run[key] = value
            self.assertNotEqual(self.export(run).returncode, 0)


if __name__ == "__main__":
    unittest.main()
