"""Run failure boundaries are evidence-based, not inferred from red jobs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/run_report.py"


class Report(unittest.TestCase):
    def test_distinguishes_budget_failure_boundary_and_unknown(self):
        jobs = [
            {"databaseId": 1, "name": "plan", "status": "completed", "conclusion": "failure", "steps": []},
            {"databaseId": 2, "name": "OBS33", "status": "completed", "conclusion": "failure",
             "steps": [{"name": "Prepare Linux SDK cache key", "status": "completed", "conclusion": "success"},
                       {"name": "Restore or prepare Linux SDK", "status": "completed", "conclusion": "failure"}]},
            {"databaseId": 3, "name": "unknown", "status": "completed", "conclusion": "failure", "steps": []},
            {"databaseId": 4, "name": "green", "status": "completed", "conclusion": "success",
             "steps": [{"name": "Upload verified test package", "status": "completed", "conclusion": "success"}]},
            {"databaseId": 5, "name": "skipped", "status": "completed", "conclusion": "skipped", "steps": []},
            {"databaseId": 6, "name": "collect", "status": "completed", "conclusion": "failure",
             "steps": [{"name": "Independently audit caller packages", "status": "completed", "conclusion": "failure"}]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.json"
            annotations = Path(tmp) / "annotations.json"
            path.write_text(json.dumps({"databaseId": 88, "headSha": "a" * 40, "status": "completed",
                                        "conclusion": "failure", "jobs": jobs}))
            annotations.write_text(json.dumps({"1": [{"message": "The job was not started because the spending limit was reached."}]}))
            result = subprocess.run([sys.executable, str(SCRIPT), str(path), "--annotations", str(annotations)],
                                    check=True, capture_output=True, text=True)
            report = json.loads(result.stdout)
            self.assertEqual([job["category"] for job in report["jobs"]],
                             ["infrastructure-budget-blocked", "sdk-cache", "unstarted-unknown", "job-success", "skipped", "artifact-qualification"])
            self.assertFalse(report["qualification_verified"])
            self.assertEqual(report["jobs"][1]["failed_step"], "Restore or prepare Linux SDK")

    def test_newer_workflow_steps_are_mapped(self):
        step_names = [
            "Verify shared runtime pins",
            "Install pinned engine toolchain",
            "Prepare Linux engine cache key",
            "Require engine capabilities",
            "Verify native CTest evidence",
            "Upload native CTest evidence",
        ]
        jobs = [
            {
                "databaseId": idx + 1,
                "name": f"job-{idx + 1}",
                "status": "completed",
                "conclusion": "failure",
                "steps": [{"name": step_name, "status": "completed", "conclusion": "failure"}],
            }
            for idx, step_name in enumerate(step_names)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.json"
            path.write_text(json.dumps({
                "databaseId": 89, "headSha": "b" * 40,
                "status": "completed", "conclusion": "failure", "jobs": jobs,
            }))
            result = subprocess.run([sys.executable, str(SCRIPT), str(path)],
                                    check=True, capture_output=True, text=True)
            report = json.loads(result.stdout)
            for job in report["jobs"]:
                self.assertNotEqual(job["category"], "failed-step-unknown", job["failed_step"])


if __name__ == "__main__":
    unittest.main()
