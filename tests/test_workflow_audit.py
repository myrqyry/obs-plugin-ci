"""Deterministic workflow audit checks, without Gradle or network."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/audit_workflows.py"


def audit(directory):
    proc = subprocess.run([sys.executable, str(SCRIPT), str(directory)],
                          capture_output=True, text=True)
    return proc.returncode, json.loads(proc.stdout)


class WorkflowAudit(unittest.TestCase):
    def test_real_workflows(self):
        status, result = audit(ROOT / ".github/workflows")
        self.assertEqual(status, 0, result)
        expected = {p.name for p in (ROOT / ".github/workflows").iterdir()
                    if p.is_file() and p.suffix in (".yml", ".yaml")}
        self.assertEqual(set(result["inventory"]), expected)
        self.assertEqual(set(result["parsed"]), expected)
        self.assertTrue(result["parse_coverage_complete"])

    def test_bad_yaml_and_duplicate_keys_are_not_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "bad.yml").write_text("jobs: [broken\n")
            (directory / "dup.yaml").write_text("jobs: {}\njobs: {}\n")
            status, result = audit(directory)
            self.assertNotEqual(status, 0)
            self.assertFalse(result["parse_coverage_complete"])
            self.assertEqual({f["file"] for f in result["findings"]}, {"bad.yml", "dup.yaml"})

    def test_execution_boundaries_and_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "caller.yml").write_text("""name: sample
on: workflow_dispatch
permissions:
  contents: read
jobs:
  reusable:
    uses: owner/repo/.github/workflows/build.yml@main
  missing-timeout:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
  publish:
    permissions:
      contents: write
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: ./local-action
      - run: echo ok
""")
            status, result = audit(directory)
            self.assertNotEqual(status, 0)
            self.assertTrue(result["parse_coverage_complete"])
            codes = {(f["job"], f["code"], f["severity"]) for f in result["findings"]}
            self.assertIn(("reusable", "unpinned-reference", "error"), codes)
            self.assertNotIn(("reusable", "missing-timeout", "error"), codes)
            self.assertIn(("missing-timeout", "missing-timeout", "error"), codes)
            self.assertIn(("missing-timeout", "unpinned-reference", "error"), codes)
            self.assertIn(("publish", "write-permissions", "review"), codes)

    def test_digest_pinned_container_and_invalid_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "container.yml").write_text(
                "jobs:\n  run:\n    timeout-minutes: 0\n    steps:\n"
                "      - uses: docker://alpine@sha256:" + "a" * 64 + "\n"
                "      - uses: ./../outside\n")
            status, result = audit(directory)
            self.assertNotEqual(status, 0)
            codes = {f["code"] for f in result["findings"]}
            self.assertIn("invalid-timeout", codes)
            self.assertIn("invalid-reference", codes)
            self.assertNotIn("unpinned-reference", codes)

    def test_empty_inventory_is_not_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, result = audit(Path(tmp))
            self.assertNotEqual(status, 0)
            self.assertFalse(result["parse_coverage_complete"])

    def test_trailing_newline_references_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            sha = "a" * 40
            digest = "b" * 64
            (directory / "newline.yml").write_text(
                "jobs:\n"
                "  run:\n"
                "    runs-on: ubuntu-latest\n"
                "    timeout-minutes: 5\n"
                "    steps:\n"
                f'      - uses: "actions/checkout@{sha}\\n"\n'
                f'      - uses: "docker://alpine@sha256:{digest}\\n"\n'
            )
            status, result = audit(directory)
            self.assertNotEqual(status, 0)
            self.assertTrue(result["parse_coverage_complete"])
            findings = [(f["step"], f["code"]) for f in result["findings"] if f["severity"] == "error"]
            self.assertEqual(findings, [(0, "unpinned-reference"), (1, "unpinned-reference")])


if __name__ == "__main__":
    unittest.main()
