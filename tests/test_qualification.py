"""End-to-end qualification fixture, without GitHub or an OBS SDK."""
import json
import os
from pathlib import Path
import platform
import shutil
import yaml
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "target/debug" / ("obs-ci.exe" if os.name == "nt" else "obs-ci")
SCRIPT = ROOT / "scripts/qualify.py"
TARGETS = {
    ("Linux", "x86_64"): "linux-x86_64",
    ("Windows", "amd64"): "windows-x64",
    ("Windows", "x86_64"): "windows-x64",
    ("Darwin", "arm64"): "macos-arm64",
    ("Darwin", "x86_64"): "macos-x86_64",
}


def run(*args, check=True):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True, check=check)


class Qualification(unittest.TestCase):
    def test_matrix_source_host_and_selection(self):
        args = ["--engine", ENGINE]
        full = json.loads(run("plan", *args).stdout)["include"]
        self.assertEqual(len(full), 8)
        self.assertEqual([(r["target"], r["obs"]) for r in full if r["emit_source"]],
                         [("linux-x86_64", "32.2.0")])
        filtered = json.loads(run("plan", *args, "--obs-versions", "33.0.3").stdout)["include"]
        self.assertEqual(len(filtered), 4)
        self.assertEqual([(r["target"], r["obs"]) for r in filtered if r["emit_source"]],
                         [("linux-x86_64", "33.0.3")])
        windows = json.loads(run("plan", *args, "--targets", "windows-x64").stdout)["include"]
        self.assertFalse(any(r["emit_source"] for r in windows))
        self.assertNotEqual(run("plan", *args, "--targets", "unknown", check=False).returncode, 0)

    def test_production_contract_collects_downloads_and_rejects_ambiguity(self):
        target = TARGETS[(platform.system(), platform.machine().lower())]
        with tempfile.TemporaryDirectory() as temp:
            downloads = Path(temp) / "downloads"
            # Produce the same archive/checksum layout as the production workflow,
            # using a genuine native library (not an OBS runtime build).
            plan = json.loads(run("plan", "--engine", ENGINE, "--targets", target).stdout)
            for row in plan["include"]:
                args = ["build", "--engine", ENGINE, "--work", downloads,
                        "--target", target, "--obs-version", row["obs"]]
                if row["emit_source"]:
                    args.append("--emit-source")
                run(*args)
            for path in downloads.rglob("*-RECEIPT.json"):
                path.unlink()
            second = downloads / f"rust-fixture-{target}-obs33.0.3-test"
            second.rename(second.with_name(second.name + "-attempt-2"))
            command = [sys.executable, str(ROOT / "scripts/collect_caller.py"),
                       "--engine", str(ENGINE), "--downloads", str(downloads),
                       "--module", "fixture", "--package-name", "rust-fixture",
                       "--minimum-tests", "1", "--target", target,
                       "--caller-revision", "a" * 40, "--workflow-pin", "b" * 40]
            if target == "linux-x86_64":
                command.append("--source-package")
            def collect():
                return subprocess.run(command, capture_output=True, text=True)
            result = collect()
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)
            self.assertEqual(receipt["scope"], "downloaded-package-static-audit")
            self.assertEqual(receipt["runtime_verified"], False)
            self.assertEqual([row["artifact_attempt"] for row in receipt["modules"]], [1, 2])
            self.assertEqual(receipt["source"] is not None, target == "linux-x86_64")
            second.mkdir()
            self.assertNotEqual(collect().returncode, 0)
            second.rmdir()
            if target == "linux-x86_64":
                payload = downloads / "rust-fixture-source/PAYLOAD-SHA256SUMS"
                original = payload.read_bytes()
                payload.write_bytes(b"0" * 64 + original[64:])
                self.assertNotEqual(collect().returncode, 0)
                payload.write_bytes(original)
            archive = next((downloads / f"rust-fixture-{target}-obs32.2.0-test").glob("rust-fixture-*"))
            archive.write_bytes(archive.read_bytes() + b"tamper")
            self.assertNotEqual(collect().returncode, 0)

    def test_hosted_selection_picks_latest_and_never_falls_back(self):
        target = TARGETS[(platform.system(), platform.machine().lower())]
        with tempfile.TemporaryDirectory() as tmp:
            downloads = Path(tmp) / "downloads"
            for obs in ("32.2.0", "33.0.3"):
                run("build", "--engine", ENGINE, "--work", downloads, "--target", target,
                    "--obs-version", obs)
            for path in downloads.rglob("*-RECEIPT.json"):
                path.unlink()
            base = f"rust-fixture-{target}-obs32.2.0-test"
            for attempt in (2, 10):
                shutil.copytree(downloads / base, downloads / f"{base}-attempt-{attempt}")
            command = [sys.executable, str(ROOT / "scripts/collect_caller.py"),
                       "--engine", str(ENGINE), "--downloads", str(downloads),
                       "--module", "fixture", "--package-name", "rust-fixture",
                       "--minimum-tests", "1", "--target", target,
                       "--caller-revision", "a" * 40, "--engine-pin", "b" * 40,
                       "--select-latest", "--run-attempt", "10"]
            def collect(*extra):
                return subprocess.run([*command, *extra], capture_output=True, text=True)
            result = collect()
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)
            self.assertEqual([row["artifact_attempt"] for row in receipt["modules"]], [10, 1])
            self.assertIsNone(receipt["declared_workflow_pin"])
            self.assertEqual(receipt["declared_engine_revision"], "b" * 40)
            self.assertFalse(receipt["hosted_provenance_verified"])
            self.assertEqual(len(receipt["modules"][0]["artifact_candidates"]), 3)
            self.assertNotEqual(collect("--run-attempt", "9").returncode, 0)
            latest = downloads / f"{base}-attempt-10"
            archive = next(latest.glob("rust-fixture-*"))
            archive.write_bytes(archive.read_bytes() + b"tamper")
            self.assertNotEqual(collect().returncode, 0)
            flat = Path(tmp) / "flat"
            shutil.copytree(downloads / base, flat)
            result = collect("--downloads", str(flat), "--obs-version", "32.2.0")
            self.assertEqual(result.returncode, 0, result.stderr)
            module = json.loads(result.stdout)["modules"][0]
            self.assertIsNone(module["artifact_attempt"])
            self.assertIsNone(module["artifact"])
            self.assertNotEqual(collect("--downloads", str(flat)).returncode, 0)

    def test_source_and_binary_attempts_must_match(self):
        if platform.system() != "Linux":
            self.skipTest("Linux source package fixture")
        with tempfile.TemporaryDirectory() as tmp:
            downloads = Path(tmp) / "downloads"
            run("build", "--engine", ENGINE, "--work", downloads, "--target", "linux-x86_64",
                "--obs-version", "32.2.0", "--emit-source")
            for path in downloads.rglob("*-RECEIPT.json"):
                path.unlink()
            binary = downloads / "rust-fixture-linux-x86_64-obs32.2.0-test"
            source = downloads / "rust-fixture-source"
            shutil.copytree(binary, binary.with_name(binary.name + "-attempt-2"))
            command = [sys.executable, str(ROOT / "scripts/collect_caller.py"),
                       "--engine", str(ENGINE), "--downloads", str(downloads),
                       "--module", "fixture", "--package-name", "rust-fixture",
                       "--minimum-tests", "1", "--profile", "linux-obs32", "--source-package",
                       "--caller-revision", "a" * 40, "--engine-pin", "b" * 40,
                       "--select-latest", "--run-attempt", "2"]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("attempt", result.stderr.lower())
            shutil.copytree(source, source.with_name(source.name + "-attempt-2"))
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)["source"]["receipt"]["payload_verified"])

    @unittest.skipUnless(platform.system() == "Linux", "Replay Linux collector workflow")
    def test_actual_collector_job_audits_downloads_and_publishes_no_failed_report(self):
        workflow = yaml.load((ROOT / ".github/workflows/build.yml").read_text(), Loader=yaml.BaseLoader)
        job = workflow["jobs"]["collect"]
        step = next(s for s in job["steps"] if s.get("name") == "Independently audit caller packages")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pinned = root / "pinned"
            (pinned / "scripts").mkdir(parents=True)
            for name in ("engine_bundle.py", "collect_caller.py", "qualify.py"):
                shutil.copyfile(ROOT / "scripts" / name, pinned / "scripts" / name)
            shutil.copyfile(ROOT / "Cargo.lock", pinned / "Cargo.lock")
            subprocess.run(["git", "init", "-q", str(pinned)], check=True)
            subprocess.run(["git", "-C", str(pinned), "add", "."], check=True)
            subprocess.run(["git", "-C", str(pinned), "-c", "user.name=Fixture",
                            "-c", "user.email=fixture@example.invalid", "commit",
                            "-qm", "Pin collector scripts"], check=True)
            revision = subprocess.check_output(["git", "-C", str(pinned), "rev-parse", "HEAD"], text=True).strip()
            engine_bundle = root / "engine"
            subprocess.run([sys.executable, str(pinned / "scripts/engine_bundle.py"),
                            "pack", "--target", "linux-x86_64", "--revision", revision,
                            "--binary", str(ENGINE), "--directory", str(engine_bundle)], check=True)
            downloads = root / "downloads"
            run("build", "--engine", ENGINE, "--work", downloads, "--target", "linux-x86_64",
                "--obs-version", "32.2.0", "--emit-source")
            for path in downloads.rglob("*-RECEIPT.json"):
                path.unlink()
            binary_name = "rust-fixture-linux-x86_64-obs32.2.0-test"
            matrix = json.loads(run("plan", "--engine", ENGINE, "--targets", "linux-x86_64",
                                    "--obs-versions", "32.2.0").stdout)
            for row in matrix["include"]:
                row.pop("emit_source")
            engine_base = f"obs-ci-engine-fixture-rust-fixture-{revision}-linux-x86_64"
            for mode in ("success", "singleton", "subset", "matrix-drift", "tampered"):
                with self.subTest(mode=mode):
                    work = root / mode
                    work.mkdir()
                    received = work / "qualification-engine"
                    received.mkdir()
                    shutil.copytree(engine_bundle, received / engine_base)
                    shutil.copytree(engine_bundle, received / (engine_base + "-attempt-2"))
                    if mode == "singleton":
                        shutil.copytree(downloads / binary_name, work / "qualification-downloads")
                    else:
                        shutil.copytree(downloads, work / "qualification-downloads")
                    if mode == "tampered":
                        archive = next((work / "qualification-downloads" / binary_name).glob("*.tar.gz"))
                        archive.write_bytes(archive.read_bytes() + b"tampered")
                    summary = work / "summary"
                    env = {**os.environ, "RUNNER_TEMP": str(work), "ENGINE_REVISION": revision,
                           "MODULE": "fixture", "PUBLIC_NAME": "rust-fixture", "PROFILE": "full" if mode == "subset" else "linux-obs32",
                           "TARGETS": "linux-x86_64" if mode == "subset" else "",
                           "OBS_VERSIONS": "32.2.0" if mode == "subset" else "",
                           "MINIMUM_TESTS": "1", "SOURCE_PACKAGE": "false" if mode == "singleton" else "true",
                           "RETRY_ENGINE": "true", "ENGINE_ARTIFACT_BASE": engine_base,
                           "PLANNED_MATRIX": json.dumps({"include": []} if mode == "matrix-drift" else matrix),
                           "GITHUB_SHA": "a" * 40, "GITHUB_REPOSITORY": "fixture/example",
                           "GITHUB_RUN_ID": "1234", "GITHUB_RUN_ATTEMPT": "3",
                           "GITHUB_STEP_SUMMARY": str(summary)}
                    result = subprocess.run(["bash", "-c", step["run"]], cwd=pinned, env=env,
                                            capture_output=True, text=True)
                    report = work / "qualification-report/qualification.json"
                    if mode in ("matrix-drift", "tampered"):
                        self.assertNotEqual(result.returncode, 0)
                        self.assertFalse(report.exists())
                        self.assertFalse(summary.exists())
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        receipt = json.loads(report.read_text())
                        self.assertTrue(receipt["matrix_cross_checked"])
                        self.assertEqual(receipt["declared_engine_revision"], revision)
                        self.assertEqual(receipt["declared_caller_repository"], "fixture/example")
                        self.assertEqual(receipt["declared_run_id"], "1234")
                        self.assertFalse(receipt["runtime_verified"])
                        self.assertFalse(receipt["test_execution_verified"])
                        self.assertTrue(summary.exists())
                        if mode == "subset":
                            self.assertEqual(receipt["selection"], {"profile": "full", "targets": ["linux-x86_64"],
                                                                    "obs_versions": ["32.2.0"]})
                        if mode == "singleton":
                            self.assertIsNone(receipt["modules"][0]["artifact_attempt"])
                            self.assertIsNone(receipt["source"])
                        else:
                            self.assertTrue(receipt["source"]["receipt"]["payload_verified"])

    def test_local_fixture_round_trip_and_tamper_detection(self):
        target = TARGETS[(platform.system(), platform.machine().lower())]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            downloads = root / "downloads"
            downloads.mkdir()
            args = ["--engine", ENGINE]
            plan = json.loads(run("plan", *args, "--targets", target).stdout)
            rows = plan["include"]
            self.assertEqual(len(rows), 2)
            self.assertEqual(sum(row["emit_source"] for row in rows), int(target.startswith("linux")))
            for row in rows:
                build = ["build", *args, "--work", downloads, "--target", row["target"],
                         "--obs-version", row["obs"]]
                if row["emit_source"]:
                    build.append("--emit-source")
                run(*build)
            report = root / "qualification.json"
            collect = ["collect", *args, "--downloads", downloads, "--matrix-json",
                       json.dumps(plan), "--output", report]
            run(*collect)
            receipt = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(receipt["scope"], "synthetic-fixture-only")
            self.assertEqual(len(receipt["modules"]), 2)
            self.assertEqual(receipt["source"] is not None, target.startswith("linux"))
            if receipt["source"] is not None:
                self.assertTrue(receipt["source"]["payload_verified"])
            first = downloads / f"rust-fixture-{target}-obs32.2.0-test"
            module_receipt = first / "MODULE-RECEIPT.json"
            original = module_receipt.read_bytes()
            data = json.loads(original)
            data["architecture"] = "wrong"
            module_receipt.write_text(json.dumps(data), encoding="utf-8")
            self.assertNotEqual(run(*collect, check=False).returncode, 0)
            self.assertFalse(report.exists())
            module_receipt.write_bytes(original)
            (first / "unexpected.txt").write_text("unexpected")
            self.assertNotEqual(run(*collect, check=False).returncode, 0)
            (first / "unexpected.txt").unlink()
            run(*collect)
            binary = next(first.glob("rust-fixture-*"))
            binary.write_bytes(binary.read_bytes() + b"tampered")
            self.assertNotEqual(run(*collect, check=False).returncode, 0)
            self.assertFalse(report.exists())


if __name__ == "__main__":
    unittest.main()
