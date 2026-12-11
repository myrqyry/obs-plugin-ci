"""Contract tests for the reusable native build workflow."""
import hashlib
import io
import tarfile
import zipfile
import stat
import sys
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/build.yml"

def shell_command(step):
    # These contract steps are pure Python heredocs. Use the already-selected
    # interpreter, avoiding Windows Git Bash alias and PATH translation.
    script = step["run"]
    header, sep, body = script.partition("<<'PYTHON'\n")
    if not sep or header.strip() not in ("python -", "python3 -"):
        raise ValueError("Expected a pure Python workflow step")
    code, sep, tail = body.rpartition("\nPYTHON")
    if not sep or tail.strip():
        raise ValueError("Unexpected trailing shell commands")
    return [sys.executable, "-c", code]


def make_archive(path, entries=(("example/bin/plugin.so", b"module"),)):
    if path.suffix == ".zip":
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in entries:
                # ZipInfo normalizes backslashes on Windows. Set the raw
                # name after construction so the malformed fixture is identical
                # on every host, not a valid archive on just one host.
                member = zipfile.ZipInfo(name)
                member.filename = name
                archive.writestr(member, data)
    else:
        with tarfile.open(path, "w:gz") as archive:
            for name, data in entries:
                member = tarfile.TarInfo(name)
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))


class Contract(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.enterContext(patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}))
        self.workflow = yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        self.job = self.workflow["jobs"]["build"]
        self.steps = self.job["steps"]

    def plan(self, profile, driver="native", source="false", **inputs):
        step = next(s for s in self.workflow["jobs"]["plan"]["steps"]
                    if s.get("name") == "Select qualified matrix")
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)/"output"
            env={**os.environ,"PROFILE":profile,"DRIVER":driver,
                 "SOURCE_PACKAGE":source,"GITHUB_OUTPUT":str(output),
                 "MODULE":"example","PUBLIC_NAME":"example","MINIMUM_TESTS":"1", **inputs}
            result=subprocess.run(shell_command(step),env=env,capture_output=True)
            if result.returncode:
                return None
            return json.loads(output.read_text().splitlines()[0].split("=",1)[1])["include"]

    def test_malformed_zip_fixture_keeps_raw_backslashes(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "unsafe.zip"
            raw = "folder\\outside"
            make_archive(path, ((raw, b"fixture"),))
            # Check the raw local and central directory names, before any
            # reader normalizes platform-specific separators.
            self.assertEqual(path.read_bytes().count(raw.encode()), 2)
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(archive.infolist()[0].orig_filename, raw)

    def test_embedded_python_uses_active_interpreter(self):
        step = {"run": "python - <<'PYTHON'\nimport sys; print(sys.executable)\nPYTHON\n"}
        command = shell_command(step)
        self.assertEqual(command[:2], [sys.executable, "-c"])
        result = subprocess.run(command, check=True, capture_output=True, text=True)
        self.assertEqual(Path(result.stdout.strip()).resolve(), Path(sys.executable).resolve())

    def test_workflow_permissions_and_action_pins(self):
        for path in WORKFLOW.parent.glob("*.yml"):
            workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
            with self.subTest(workflow=path.name):
                if path.name == "release-draft.yml":
                    self.assertEqual(workflow["permissions"], {"actions": "read", "contents": "write"})
                    self.assertEqual(set(workflow["on"]), {"workflow_call"})
                    self.assertEqual(set(workflow["jobs"]), {"draft"})
                    draft = workflow["jobs"]["draft"]
                    self.assertIn("github.ref == 'refs/heads/main'", draft["if"])
                    self.assertIn("github.event.repository.default_branch", draft["if"])
                    self.assertIn("inputs.redistribution-reviewed", draft["if"])
                    self.assertEqual(workflow["on"]["workflow_call"]["inputs"]["redistribution-reviewed"]["required"], "true")
                    publish = next(s for s in draft["steps"] if s.get("name") == "Verify and create draft only")
                    self.assertIn("--license-reviewed --create-draft", publish["run"])
                    self.assertEqual(publish["env"]["GH_TOKEN"], "${{ github.token }}")
                    for step in draft["steps"]:
                        if step is not publish:
                            self.assertNotIn("GH_TOKEN", step.get("env", {}))
                elif path.name == "release-audit.yml":
                    self.assertEqual(workflow["permissions"], {"actions": "read", "contents": "read"})
                else:
                    self.assertEqual(workflow["permissions"], {"contents": "read"})
                for job in workflow["jobs"].values():
                    self.assertNotIn("permissions", job)
                    for step in job.get("steps", []):
                        if "uses" in step:
                            self.assertRegex(step["uses"], r"@[a-f0-9]{40}$")
                        if step.get("uses", "").startswith("actions/checkout@"):
                            self.assertEqual(step["with"]["persist-credentials"], "false")

    def test_release_audit_is_read_only_and_uses_the_same_promotion_engine(self):
        workflow = yaml.load((WORKFLOW.parent / "release-audit.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        self.assertEqual(workflow["permissions"], {"actions": "read", "contents": "read"})
        self.assertEqual(set(workflow["on"]), {"workflow_call"})
        self.assertEqual(set(workflow["jobs"]), {"audit"})
        job = workflow["jobs"]["audit"]
        self.assertNotIn("permissions", job)
        self.assertIn("github.ref == 'refs/heads/main'", job["if"])
        self.assertIn("github.event.repository.default_branch", job["if"])
        run = next(s for s in job["steps"] if s.get("name") == "Audit qualified packages without publication")
        self.assertIn("python scripts/release_draft.py", run["run"])
        self.assertNotIn("--create-draft", run["run"])
        self.assertNotIn("--license-reviewed", run["run"])
        self.assertEqual(run["env"]["GH_TOKEN"], "${{ github.token }}")
        self.assertTrue(any(s.get("uses", "").startswith("actions/upload-artifact@") for s in job["steps"]))

    def test_preflight_checks_caller_files_before_matrix_builds(self):
        steps = self.workflow["jobs"]["plan"]["steps"]
        preflight = next(s for s in steps if s.get("name") == "Validate caller checkout")
        for job in (self.workflow["jobs"]["plan"], self.job):
            checkout = next(s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@"))
            self.assertIn("inputs.checkout-submodules", checkout["with"]["submodules"])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env = {**os.environ, "DRIVER": "caller", "PROFILE": "full",
                   "REQUIRED_PATHS": "vendor/required/CMakeLists.txt",
                   "CHECKOUT_SUBMODULES": "false"}
            def run(**overrides):
                return subprocess.run(shell_command(preflight), cwd=root,
                                      env={**env, **overrides}, capture_output=True, text=True)
            self.assertNotEqual(run().returncode, 0)
            hook = root / ".github/scripts/ci-verify.sh"
            hook.parent.mkdir(parents=True)
            hook.write_text("#!/bin/bash\n")
            self.assertNotEqual(run().returncode, 0)
            vendor = root / "vendor/required/CMakeLists.txt"
            vendor.parent.mkdir(parents=True)
            vendor.write_text("cmake_minimum_required(VERSION 3.20)\n")
            self.assertEqual(run().returncode, 0, run().stderr)
            for bad in ("../outside", "/etc/passwd", "vendor/../vendor", "C:\\\\Windows"):
                self.assertNotEqual(run(REQUIRED_PATHS=bad).returncode, 0, bad)
            self.assertNotEqual(run(DRIVER="native", REQUIRED_PATHS="").returncode, 0)
            for name in ("prepare-obs32-sdk.sh", "verify-linux.sh", "test-verify-native.py",
                         "test-readme-links.py", "check_readme_links.py"):
                (hook.parent / name).write_text("fixture\n")
            (root / "README.md").write_text("fixture\n")
            self.assertEqual(run(DRIVER="native", PROFILE="linux", REQUIRED_PATHS="").returncode, 0)
            self.assertNotEqual(run(DRIVER="native", PROFILE="full", REQUIRED_PATHS="").returncode, 0)
            (hook.parent / "verify-native.py").write_text("fixture\n")
            self.assertEqual(run(DRIVER="native", PROFILE="full", REQUIRED_PATHS="").returncode, 0)

    def test_runtime_pin_gate_executes_before_native_builds(self):
        plan = self.workflow["jobs"]["plan"]["steps"]
        gate = next(s for s in plan if s.get("name") == "Verify shared runtime pins")
        self.assertLess(plan.index(next(s for s in plan if s.get("name") == "Validate caller checkout")),
                        plan.index(gate))
        self.assertIn("plan", self.workflow["jobs"]["build"]["needs"])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            runtime = root / "src/runtime"
            runtime.mkdir(parents=True)
            manifest = runtime / "origin.json"
            header = runtime / "asset-worker.hpp"
            header.write_bytes(b"fixture")
            pin = {"commit": "a"*40, "sha256": hashlib.sha256(b"fixture").hexdigest()}
            data = {"schema": 1, "repository": "https://github.com/myrqyry/obs-plugin",
                    "headers": {header.name: pin}}
            def run(required=False):
                return subprocess.run(shell_command(gate), cwd=root,
                                      env={**os.environ, "RUNTIME_PINS_REQUIRED": str(required).lower()},
                                      capture_output=True, text=True)
            self.assertEqual(run().returncode, 0)
            self.assertNotEqual(run(True).returncode, 0)
            manifest.write_text(json.dumps(data))
            self.assertEqual(run(True).returncode, 0)
            header.write_bytes(b"drift")
            self.assertNotEqual(run().returncode, 0)
            header.write_bytes(b"fixture")
            pin["commit"] = "main"
            manifest.write_text(json.dumps(data))
            self.assertNotEqual(run().returncode, 0)
            pin["commit"] = "a"*40
            data["headers"]["../outside.hpp"] = pin
            manifest.write_text(json.dumps(data))
            self.assertNotEqual(run().returncode, 0)
            del data["headers"]["../outside.hpp"]
            manifest.write_text(json.dumps(data))
            header.unlink()
            self.assertNotEqual(run().returncode, 0)
            header.write_bytes(b"fixture")
            manifest.write_text('{"schema":1,"schema":1,' + json.dumps(data)[1:])
            self.assertNotEqual(run().returncode, 0)
            data["headers"] = {}
            manifest.write_text(json.dumps(data))
            self.assertNotEqual(run().returncode, 0)

    def test_preflight_rejects_uninitialized_real_submodule(self):
        preflight = next(s for s in self.workflow["jobs"]["plan"]["steps"]
                         if s.get("name") == "Validate caller checkout")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            parent, vendor, clone = (root / name for name in ("parent", "vendor", "clone"))
            def git(cwd, *args):
                return subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                                       "-c", "protocol.file.allow=always", "-C", str(cwd), *args],
                                      check=True, capture_output=True, text=True)
            for repo in (parent, vendor):
                repo.mkdir()
                git(repo, "init", "-q")
            (vendor / "CMakeLists.txt").write_text("fixture\n")
            git(vendor, "add", ".")
            git(vendor, "commit", "-qm", "vendor")
            hook = parent / ".github/scripts/ci-verify.sh"
            hook.parent.mkdir(parents=True)
            hook.write_text("#!/bin/sh\n")
            git(parent, "submodule", "add", str(vendor), "vendor/dependency")
            git(parent, "add", ".")
            git(parent, "commit", "-qm", "caller")
            git(root, "clone", "--no-recurse-submodules", str(parent), str(clone))
            env = {**os.environ, "DRIVER": "caller", "PROFILE": "full",
                   "REQUIRED_PATHS": "", "CHECKOUT_SUBMODULES": "true"}
            def run(cwd):
                return subprocess.run(shell_command(preflight), cwd=cwd, env=env,
                                      capture_output=True, text=True)
            self.assertEqual(run(parent).returncode, 0, run(parent).stderr)
            failed = run(clone)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("Submodules not initialized", failed.stderr)
            git(clone, "submodule", "update", "--init", "--recursive")
            self.assertEqual(run(clone).returncode, 0, run(clone).stderr)

    def test_opt_in_engine_matrix_deduplicates_native_hosts(self):
        step = self.workflow["jobs"]["plan"]["steps"][0]
        revision = "a" * 40
        def run(profile, driver="caller", pin=revision):
            with tempfile.TemporaryDirectory() as temp:
                output = Path(temp) / "output"
                env = {**os.environ, "PROFILE": profile, "DRIVER": driver,
                       "SOURCE_PACKAGE": "false", "GITHUB_OUTPUT": str(output),
                       "MODULE": "example", "PUBLIC_NAME": "example", "MINIMUM_TESTS": "1",
                       "ENGINE_REVISION": pin}
                result = subprocess.run(shell_command(step), env=env, capture_output=True)
                if result.returncode:
                    return None
                values = dict(line.split("=", 1) for line in output.read_text().splitlines())
                return {k: json.loads(values[k]) for k in ("matrix", "engines")}
        self.assertEqual(len(run("full")["matrix"]["include"]), 8)
        engines = run("full")["engines"]["include"]
        self.assertEqual(len(engines), 4)
        self.assertEqual({e["target"] for e in engines},
                         {"linux-x86_64", "windows-x64", "macos-arm64", "macos-x86_64"})
        self.assertEqual(len(run("linux")["engines"]["include"]), 1)
        self.assertEqual(run("full", pin="")["engines"]["include"], [])
        self.assertIsNone(run("full", pin="main"))
        self.assertIsNone(run("full", driver="native"))
        jobs = self.workflow["jobs"]
        self.assertIn("engines", jobs["build"]["needs"])
        self.assertIn("needs.engines.result", jobs["build"]["if"])
        upload = next(s for s in jobs["engines"]["steps"] if s.get("uses", "").startswith("actions/upload-artifact@"))
        download = next(s for s in self.steps if s.get("uses", "").startswith("actions/download-artifact@"))
        self.assertEqual(upload["with"]["name"], download["with"]["name"])
        names = [s.get("name") for s in self.steps]
        self.assertLess(names.index("Restore verified shared engine"), names.index("Build and verify caller package"))

    def test_native_ctest_is_explicit_and_gated_before_package_upload(self):
        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["native-minimum-tests"]["default"], "0")
        pin = "a" * 40
        self.assertIsNone(self.plan("full", "caller", NATIVE_MINIMUM_TESTS="2"))
        self.assertIsNone(self.plan("linux", "caller", ENGINE_REVISION=pin, NATIVE_MINIMUM_TESTS="2"))
        self.assertIsNone(self.plan("full", "caller", ENGINE_REVISION=pin, NATIVE_MINIMUM_TESTS="-1"))
        self.assertIsNotNone(self.plan("full", "caller", ENGINE_REVISION=pin, NATIVE_MINIMUM_TESTS="2"))
        self.assertIsNotNone(self.plan("full", "caller", ENGINE_REVISION=pin, NATIVE_MINIMUM_TESTS="2", TARGETS="windows-x64"))
        self.assertIsNotNone(self.plan("full", "native"))
        self.assertEqual(self.job["env"]["OBS_CI_NATIVE_MINIMUM_TESTS"], "${{ inputs.native-minimum-tests }}")
        steps = {s.get("name"): s for s in self.steps}
        gate = steps["Verify native CTest evidence"]
        self.assertIn("runner.os != 'Linux'", gate["if"])
        self.assertIn("inputs.native-minimum-tests > 0", gate["if"])
        self.assertIn("native_ctest.py", gate["run"])
        self.assertIn("--minimum-tests", gate["run"])
        self.assertLess(list(steps).index("Build and verify caller package"), list(steps).index("Verify native CTest evidence"))
        self.assertLess(list(steps).index("Verify native CTest evidence"), list(steps).index("Upload verified test package"))
        upload = steps["Upload native CTest evidence"]
        self.assertIn("inputs.upload-artifacts", upload["if"])
        self.assertIn("ctest-evidence", upload["with"]["path"])
        self.assertTrue(upload["with"]["name"].startswith("obs-ci-ctest-"))
        self.assertEqual(upload["with"]["if-no-files-found"], "error")

    def test_catalog_projections_and_capability_requirements(self):
        subprocess.run([sys.executable, str(ROOT / "scripts/sync_catalog.py")], check=True)
        # Prove drift detection and regeneration without touching real pins.
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("scripts/sync_catalog.py", "scripts/obs-catalog.json",
                         "scripts/obs-sdk-pins.json", ".github/workflows/build.yml",
                         "scripts/prepare-linux-sdk.sh", "scripts/run-linux-caller.sh"):
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, dest)
            pins = root / "scripts/obs-sdk-pins.json"
            pins.write_text("{}")
            cmd = [sys.executable, str(root / "scripts/sync_catalog.py")]
            rejected = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("Catalog drift", rejected.stdout)
            self.assertEqual(pins.read_text(), "{}")
            subprocess.run([*cmd, "--write"], check=True, capture_output=True)
            subprocess.run(cmd, check=True, capture_output=True)
            self.assertEqual(json.loads(pins.read_text()),
                             json.loads((ROOT / "scripts/obs-sdk-pins.json").read_text()))

        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["required-engine-capabilities"]["default"], "")
        pin = "a" * 40
        self.assertIsNone(self.plan("linux", "caller", REQUIRED_ENGINE_CAPABILITIES="catalog-v1"))
        self.assertIsNone(self.plan("linux", "caller", ENGINE_REVISION=pin,
                                    REQUIRED_ENGINE_CAPABILITIES="catalog-v1,catalog-v1"))
        self.assertIsNone(self.plan("linux", "caller", ENGINE_REVISION=pin,
                                    REQUIRED_ENGINE_CAPABILITIES="catalog-v1,"))
        self.assertIsNotNone(self.plan("linux", "caller", ENGINE_REVISION=pin,
                                       REQUIRED_ENGINE_CAPABILITIES="catalog-v1,future-v2"))
        steps = self.workflow["jobs"]["engines"]["steps"]
        names = [s.get("name") for s in steps]
        check = steps[names.index("Require engine capabilities")]
        self.assertIn("inputs.required-engine-capabilities != ''", check["if"])
        self.assertLess(names.index("Compile and bundle pinned engine"), names.index("Require engine capabilities"))
        self.assertLess(names.index("Require engine capabilities"), names.index("Save verified Linux engine bundle"))
        self.assertIn("verify", check["run"])
        self.assertIn("capabilities", check["run"])

    def test_linux_first_partitions_exact_selected_matrix(self):
        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["linux-first"]["default"], "false")
        step = self.workflow["jobs"]["plan"]["steps"][0]
        pin = "a" * 40
        def run(profile="full", **overrides):
            with tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "output"
                env = {**os.environ, "PROFILE": profile, "DRIVER": "caller",
                       "SOURCE_PACKAGE": "false", "GITHUB_OUTPUT": str(output),
                       "MODULE": "example", "PUBLIC_NAME": "example", "MINIMUM_TESTS": "1",
                       "ENGINE_REVISION": pin, **overrides}
                result = subprocess.run(shell_command(step), env=env, capture_output=True)
                if result.returncode:
                    return None
                return dict(line.split("=", 1) for line in output.read_text().splitlines())
        for profile in ("full", "linux", "linux-obs32"):
            for first in ("true", "false"):
                values = run(profile, LINUX_FIRST=first)
                full = json.loads(values["matrix"])["include"]
                linux = json.loads(values["baseline-matrix"])["include"]
                rest = json.loads(values["remaining-matrix"])["include"]
                self.assertEqual(sorted(full, key=str), sorted(linux + rest, key=str))
                self.assertEqual(values["has-remaining"], "true" if rest else "false")
                engines = json.loads(values["engines"])["include"]
                first_engines = json.loads(values["baseline-engines"])["include"]
                rest_engines = json.loads(values["remaining-engines"])["include"]
                self.assertEqual(sorted(engines, key=str), sorted(first_engines + rest_engines, key=str))
                if first == "true":
                    self.assertTrue(linux)
                    self.assertTrue(all(r["target"] == "linux-x86_64" for r in linux))
                    self.assertTrue(all(r["target"] != "linux-x86_64" for r in rest))
                    self.assertEqual(len(first_engines), 1)
                else:
                    self.assertFalse(linux)
                    self.assertEqual(full, rest)
                    self.assertFalse(first_engines)
        filtered = run(LINUX_FIRST="true", OBS_VERSIONS="33.0.3",
                       TARGETS="linux-x86_64,windows-x64")
        self.assertEqual(len(json.loads(filtered["baseline-matrix"])["include"]), 1)
        self.assertEqual(len(json.loads(filtered["remaining-matrix"])["include"]), 1)
        self.assertIsNone(run(LINUX_FIRST="true", TARGETS="windows-x64"))
        self.assertIsNone(run(LINUX_FIRST="true", ENGINE_REVISION=""))
        self.assertIsNone(run(LINUX_FIRST="maybe"))
        jobs = self.workflow["jobs"]
        self.assertEqual(jobs["baseline-engines"]["steps"], jobs["engines"]["steps"])
        self.assertEqual(jobs["baseline"]["steps"], jobs["build"]["steps"])
        self.assertEqual(jobs["baseline"]["env"], jobs["build"]["env"])
        self.assertIn("baseline", jobs["engines"]["needs"])
        self.assertIn("needs.baseline.result == 'success'", jobs["engines"]["if"])
        self.assertIn("needs.baseline.result == 'success'", jobs["build"]["if"])
        self.assertIn("needs.baseline-engines.result == 'success'", jobs["baseline"]["if"])
        self.assertIn("needs.plan.outputs.has-remaining == 'true'", jobs["build"]["if"])
        self.assertIn("needs.baseline.result == 'success'", jobs["collect"]["if"])
        self.assertEqual(jobs["collect"]["env"]["PLANNED_MATRIX"], "${{ needs.plan.outputs.matrix }}")

    def test_linux_first_job_conditions_fail_closed(self):
        import ast
        import re
        jobs = self.workflow["jobs"]
        # Evaluate the actual restricted boolean/equality expressions, not
        # a parallel hand-written workflow. This does not emulate Actions.
        def enabled(job, *, first, pin=True, remaining=True, collect=True,
                    plan="success", baseline_engines="success", baseline="success",
                    engines="success", build="success", cancelled=False):
            expression = jobs[job]["if"].removeprefix("${{").removesuffix("}}").strip()
            values = {"inputs.linux-first": first, "inputs.engine-revision": "a"*40 if pin else "",
                      "inputs.collect-qualification": collect, "needs.plan.result": plan,
                      "needs.plan.outputs.has-remaining": "true" if remaining else "false",
                      "needs.baseline-engines.result": baseline_engines,
                      "needs.baseline.result": baseline, "needs.engines.result": engines,
                      "needs.build.result": build, "cancelled()": cancelled}
            for key in sorted(values, key=len, reverse=True):
                expression = expression.replace(key, repr(values[key]))
            expression = expression.replace("&&", " and ").replace("||", " or ")
            expression = re.sub(r"!(?!=)", " not ", expression).strip()
            parsed = ast.parse(expression, mode="eval")
            self.assertTrue(all(isinstance(node, (ast.Expression, ast.BoolOp, ast.UnaryOp,
                ast.Compare, ast.Constant, ast.And, ast.Or, ast.Not, ast.Eq, ast.NotEq))
                for node in ast.walk(parsed)), expression)
            return eval(compile(parsed, "<workflow condition>", "eval"), {"__builtins__": {}}, {})
        self.assertTrue(enabled("baseline-engines", first=True))
        self.assertTrue(enabled("baseline", first=True))
        for status in ("failure", "cancelled", "skipped"):
            self.assertFalse(enabled("baseline", first=True, baseline_engines=status))
            for job in ("engines", "build", "collect"):
                self.assertFalse(enabled(job, first=True, baseline=status), (job, status))
            self.assertFalse(enabled("collect", first=True, build=status))
            self.assertFalse(enabled("collect", first=True, engines=status))
        for job in ("engines", "build", "collect"):
            self.assertTrue(enabled(job, first=True))
            self.assertFalse(enabled(job, first=True, cancelled=True))
            self.assertFalse(enabled(job, first=True, plan="failure"))
        self.assertFalse(enabled("engines", first=True, remaining=False))
        self.assertFalse(enabled("build", first=True, remaining=False, engines="skipped"))
        self.assertTrue(enabled("collect", first=True, remaining=False, engines="skipped", build="skipped"))
        self.assertFalse(enabled("collect", first=True, remaining=False, engines="skipped", build="failure"))
        default = {"first": False, "baseline_engines": "skipped", "baseline": "skipped"}
        self.assertFalse(enabled("baseline-engines", **default))
        self.assertFalse(enabled("baseline", **default))
        for job in ("engines", "build", "collect"):
            self.assertTrue(enabled(job, **default))
        self.assertFalse(enabled("engines", **default, pin=False))
        self.assertTrue(enabled("build", **default, pin=False, engines="skipped"))
        self.assertFalse(enabled("build", **default, engines="skipped"))
        self.assertFalse(enabled("collect", **default, collect=False))

    def test_compiled_engine_cache_is_opt_in_and_exact(self):
        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["linux-engine-cache"]["default"], "false")
        pin = "a" * 40
        self.assertIsNone(self.plan("linux", "caller", LINUX_ENGINE_CACHE="true"))
        self.assertIsNotNone(self.plan("linux", "caller", LINUX_ENGINE_CACHE="true", ENGINE_REVISION=pin))
        self.assertIsNone(self.plan("linux", "caller", LINUX_ENGINE_CACHE="maybe", ENGINE_REVISION=pin))
        steps = {s.get("name"): s for s in self.workflow["jobs"]["engines"]["steps"]}
        key = steps["Prepare Linux engine cache key"]
        for condition in ("inputs.linux-engine-cache", "runner.os == 'Linux'", "github.event_name == 'push'",
                          "github.event_name == 'workflow_dispatch'", "github.event.repository.default_branch"):
            self.assertIn(condition, key["if"])
        restore = steps["Restore exact Linux engine bundle"]
        self.assertNotIn("restore-keys", restore["with"])
        self.assertEqual(restore["with"]["path"], "${{ runner.temp }}/engine-bundle")
        self.assertEqual(restore["with"]["key"], "${{ steps.engine-cache-key.outputs.key }}")
        compile = steps["Compile and bundle pinned engine"]["run"]
        self.assertIn("engine_bundle.py verify", compile)
        self.assertIn("cargo +1.93.1 build --release --locked", compile)
        self.assertIn("CACHE_MATCHED_KEY", compile)
        save = steps["Save verified Linux engine bundle"]
        self.assertIn("cache-matched-key == ''", save["if"])
        self.assertEqual(save["with"], restore["with"])
        names = list(steps)
        self.assertLess(names.index("Restore exact Linux engine bundle"), names.index("Compile and bundle pinned engine"))
        self.assertLess(names.index("Compile and bundle pinned engine"), names.index("Save verified Linux engine bundle"))

    def test_retry_engine_and_cache_recovery_are_opt_in(self):
        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        for name in ("retry-safe-engine-artifacts", "linux-sdk-cache-recovery"):
            self.assertEqual(inputs[name]["default"], "false")
        self.assertEqual(inputs["linux-sdk-cache-generation"]["default"], "")
        pin = "a" * 40
        self.assertIsNone(self.plan("linux", "caller", RETRY_ENGINE="true"))
        self.assertIsNotNone(self.plan("linux", "caller", RETRY_ENGINE="true", ENGINE_REVISION=pin))
        self.assertIsNone(self.plan("linux", "caller", SDK_CACHE_RECOVERY="true", ENGINE_REVISION=pin))
        self.assertIsNone(self.plan("linux", "caller", SDK_CACHE_GENERATION="bad key", ENGINE_REVISION=pin, LINUX_SDK_CACHE="true"))
        self.assertIsNotNone(self.plan("linux", "caller", SDK_CACHE_GENERATION="repair-2", ENGINE_REVISION=pin, LINUX_SDK_CACHE="true"))
        steps = {s.get("name"): s for s in self.steps}
        retry = steps["Download engine attempt candidates"]
        self.assertIn("pattern", retry["with"])
        self.assertEqual(retry["with"]["merge-multiple"], "false")
        self.assertIn("select", steps["Restore verified shared engine"]["run"])
        repair = steps["Restore repaired Linux SDK"]
        self.assertIn("repair-key", repair["with"]["key"])
        self.assertIn("recovered", steps["Save repaired Linux SDK"]["if"])
        self.assertIn("cache-hit", steps["Save repaired Linux SDK"]["if"])

    def test_automatic_qualification_requires_upload_and_pinned_engine(self):
        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["collect-qualification"]["default"], "false")
        pin = "a" * 40
        self.assertIsNone(self.plan("linux", "caller", COLLECT_QUALIFICATION="true"))
        self.assertIsNone(self.plan("linux", "caller", COLLECT_QUALIFICATION="true",
                                    ENGINE_REVISION=pin, UPLOAD_ARTIFACTS="false"))
        self.assertIsNotNone(self.plan("linux", "caller", COLLECT_QUALIFICATION="true",
                                       ENGINE_REVISION=pin, UPLOAD_ARTIFACTS="true"))
        job = self.workflow["jobs"]["collect"]
        self.assertEqual(set(job["needs"]), {"plan", "engines", "build", "baseline-engines", "baseline"})
        self.assertIn("needs.build.result == 'success'", job["if"])
        self.assertIn("inputs.collect-qualification", job["if"])
        self.assertEqual(job["runs-on"], "ubuntu-24.04")
        steps = {s.get("name"): s for s in job["steps"]}
        self.assertEqual(steps["Download caller package candidates"]["with"]["merge-multiple"], "false")
        self.assertIn("needs.plan.outputs.package-pattern", steps["Download caller package candidates"]["with"]["pattern"])
        self.assertIn("--planned-matrix-json", steps["Independently audit caller packages"]["run"])
        self.assertIn("--engine-pin", steps["Independently audit caller packages"]["run"])
        self.assertIn("github.run_attempt", steps["Upload caller qualification report"]["with"]["name"])
        self.assertNotIn("overwrite", steps["Upload caller qualification report"]["with"])

    def test_package_pattern_comes_from_actual_planned_legs(self):
        step = self.workflow["jobs"]["plan"]["steps"][0]
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "output"
            env = {**os.environ, "PROFILE": "linux-obs32", "DRIVER": "caller",
                   "SOURCE_PACKAGE": "true", "MODULE": "example", "PUBLIC_NAME": "public-example",
                   "MINIMUM_TESTS": "1", "GITHUB_OUTPUT": str(output)}
            subprocess.run(shell_command(step), env=env, check=True, capture_output=True)
            values = dict(line.split("=", 1) for line in output.read_text().splitlines())
            self.assertEqual(values["package-pattern"],
                             "{public-example-linux-x86_64-obs32.2.0-test,public-example-source}{,-attempt-[1-9]*}")
            output.unlink()
            subprocess.run(shell_command(step), env={**env, "SOURCE_PACKAGE": "false"},
                           check=True, capture_output=True)
            values = dict(line.split("=", 1) for line in output.read_text().splitlines())
            self.assertEqual(values["package-pattern"],
                             "public-example-linux-x86_64-obs32.2.0-test{,-attempt-[1-9]*}")

    def test_sdk_namespace_guard_rejects_ignored_generation_and_old_engine(self):
        step = next(s for s in self.steps if s.get("name") == "Validate SDK cache namespace")
        pin, fingerprint = "a" * 40, "b" * 64
        def run(generation, key, repair):
            env = {**os.environ, "ENGINE_REVISION": pin, "SDK_CACHE_GENERATION": generation,
                   "CACHE_KEY": key, "REPAIR_KEY": repair}
            return subprocess.run(shell_command(step), env=env, capture_output=True, text=True)
        identity = f"{pin}-{fingerprint}"
        primary = "obs-ci-sdk-v1-" + identity
        repair = "obs-ci-sdk-repair-v1-" + identity
        self.assertEqual(run("", primary, repair).returncode, 0)
        self.assertNotEqual(run("", primary, "").returncode, 0)
        self.assertNotEqual(run("repair-2", primary, repair).returncode, 0)
        self.assertEqual(run("repair-2", "obs-ci-sdk-v1-gen-repair-2-" + identity,
                             "obs-ci-sdk-repair-v1-gen-repair-2-" + identity).returncode, 0)
        restore = next(s for s in self.steps if s.get("id") == "linux-sdk-restore")
        self.assertIn("cache-matched-key == ''", restore["if"])
        self.assertNotIn("restore-keys", restore["with"])

    def test_isolated_hosted_sdk_recovery_probe_matches_production_cache_contract(self):
        path = WORKFLOW.parent / "sdk-recovery-probe.yml"
        probe = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        self.assertEqual(probe["on"]["push"]["branches"], ["ci/sdk-recovery-probe"])
        job = probe["jobs"]["probe"]
        self.assertEqual(job["if"], "github.ref == 'refs/heads/ci/sdk-recovery-probe'")
        self.assertEqual(job["runs-on"], "ubuntu-24.04")
        steps = {s.get("name"): s for s in job["steps"]}
        production = {s.get("name"): s for s in self.steps}
        self.assertEqual(steps["Install native Linux dependencies"]["run"],
                         production["Install native Linux dependencies"]["run"])
        self.assertIn("probe-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}", steps["Prepare isolated cache identity"]["run"])
        restore = next(s for s in self.steps if s.get("id") == "linux-sdk-restore")
        for name in ("Save invalid probe primary", "Restore invalid probe primary",
                     "Save verified probe repair", "Restore verified probe repair"):
            step = steps[name]
            self.assertEqual(step["with"]["path"], restore["with"]["path"])
            self.assertNotIn("restore-keys", step["with"])
            self.assertIn("steps.probe-key.outputs.", step["with"]["key"])
        for name in ("Recover rejected primary", "Verify restored repair"):
            self.assertIn("--sdk-cache-restore", steps[name]["run"])
        self.assertIn("steps.recover.outputs.recovered == 'true'", steps["Save verified probe repair"]["if"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux dependency contract")
    def test_svg_loader_package_is_selected_only_when_available(self):
        step = next(s for s in self.steps if s.get("name") == "Install native Linux dependencies")
        script = step["run"].split("# Verify SVG decoding", 1)[0]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name, body in {
                "sudo": '#!/bin/sh\nprintf "%s\\n" "$@" >> "$APT_LOG"\n',
                "apt-cache": '#!/bin/sh\nprintf "  Candidate: %s\\n" "$SVG_CANDIDATE"\n',
            }.items():
                path = root / name
                path.write_text(body)
                path.chmod(0o755)
            for candidate in ("(none)", "6.10.2-2"):
                log = root / "apt.log"
                log.write_text("")
                env = {**os.environ, "PATH": str(root) + os.pathsep + os.environ["PATH"],
                       "APT_LOG": str(log), "SVG_CANDIDATE": candidate}
                result = subprocess.run(["bash", "-eu", "-o", "pipefail", "-c", script],
                                        env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                args = log.read_text().splitlines()
                self.assertIn("qt6-svg-dev", args)
                self.assertEqual("qt6-svg-plugins" in args, candidate != "(none)")

    def test_sdk_cache_requires_verified_engine_and_runs_after_dependencies(self):
        pin = "a" * 40
        self.assertIsNone(self.plan("linux", "caller", ENGINE_REVISION="", LINUX_SDK_CACHE="true"))
        self.assertIsNotNone(self.plan("linux", "caller", ENGINE_REVISION=pin, LINUX_SDK_CACHE="true"))
        self.assertIsNone(self.plan("full", "native", ENGINE_REVISION="", LINUX_SDK_CACHE="true"))
        steps = self.steps
        names = [s.get("name") for s in steps]
        preflight = names.index("Prepare Linux SDK cache key")
        restore = next(i for i, s in enumerate(steps) if s.get("id") == "linux-sdk-restore")
        self.assertLess(names.index("Install native Linux dependencies"), preflight)
        self.assertLess(names.index("Restore verified shared engine"), preflight)
        self.assertLess(preflight, restore)
        prepared = names.index("Verify or rebuild restored Linux SDK")
        save = next(i for i, s in enumerate(steps) if s.get("uses", "").startswith("actions/cache/save@"))
        self.assertLess(restore, prepared)
        self.assertLess(prepared, save)
        self.assertLess(save, names.index("Build and verify caller package"))
        self.assertEqual(steps[save]["with"], steps[restore]["with"])
        self.assertIn("cache-hit", steps[save]["if"])
        cache = steps[restore]["with"]
        self.assertNotIn("restore-keys", cache)
        self.assertEqual(cache["path"].splitlines(),
                         ["${{ runner.temp }}/caller-work/obs/sdk",
                          "${{ runner.temp }}/caller-work/obs/SDK-RECEIPT.json"])

    def test_explicit_matrix_filters_preserve_scope_and_fail_closed(self):
        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["targets"]["default"], "")
        self.assertEqual(inputs["obs-versions"]["default"], "")
        pin = "a" * 40
        opts = {"ENGINE_REVISION": pin, "COLLECT_QUALIFICATION": "true"}
        selected = self.plan("full", "caller", TARGETS="linux-x86_64,windows-x64,macos-x86_64", **opts)
        self.assertEqual(len(selected), 6)
        self.assertEqual({r["target"] for r in selected}, {"linux-x86_64", "windows-x64", "macos-x86_64"})
        selected = self.plan("full", "caller", TARGETS="linux-x86_64", OBS_VERSIONS="33.0.3", **opts)
        self.assertEqual([(r["target"], r["obs"]) for r in selected], [("linux-x86_64", "33.0.3")])
        for extra in ({"TARGETS": "windows-x64"}, {"TARGETS": "linux-x86_64,linux-x86_64"},
                      {"TARGETS": "unknown"}, {"TARGETS": "linux-x86_64,"},
                      {"OBS_VERSIONS": "33.0.3,33.0.3"}, {"OBS_VERSIONS": "bad"}):
            self.assertIsNone(self.plan("full", "caller", **opts, **extra))
        self.assertIsNone(self.plan("linux", "caller", ENGINE_REVISION=pin, TARGETS="windows-x64"))
        self.assertIsNone(self.plan("full", "caller", "true", OBS_VERSIONS="33.0.3", **opts))
        self.assertIsNone(self.plan("full", "native", TARGETS="linux-x86_64"))
        self.assertIsNone(self.plan("full", "caller", TARGETS="linux-x86_64"))
        self.assertEqual(len(self.plan("full", "caller", ENGINE_REVISION=pin, TARGETS="windows-x64")), 2)

    def test_all_eight_distinct_platform_version_pairs(self):
        rows = self.plan("full")
        self.assertEqual({(r["target"], r["obs"]) for r in rows},
            {(p,v) for p in ("linux-x86_64","windows-x64","macos-arm64","macos-x86_64")
             for v in ("32.2.0","33.0.3")})
        self.assertEqual(len(rows),8)

    def test_linux_both_sdk_versions(self):
        rows = self.plan("linux", "caller", "true")
        self.assertEqual([(r["target"], r["obs"]) for r in rows],
                         [("linux-x86_64", "32.2.0"), ("linux-x86_64", "33.0.3")])

    def test_qualified_linux_subset_and_invalid_profiles(self):
        rows=self.plan("linux-obs32","caller","true")
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]["target"],rows[0]["obs"],rows[0]["runner"]),
                         ("linux-x86_64","32.2.0","ubuntu-24.04"))
        self.assertIsNone(self.plan("typo"))
        self.assertIsNone(self.plan("linux-obs32","unknown"))
        self.assertIsNone(self.plan("full","native","true"))

    def test_invalid_build_inputs_fail_before_matrix_expansion(self):
        for key, values in {
            "MODULE": ["", "../module", "has space"],
            "PUBLIC_NAME": ["", "bad/name", "bad\nname"],
            "MINIMUM_TESTS": ["0", "-1", "1.5", "not-a-number"],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    self.assertIsNone(self.plan("full", **{key: value}))

    def test_upload_has_exact_paths_and_no_release_permission(self):
        upload = next(s for s in self.steps if s.get("name") == "Upload verified test package")
        self.assertEqual(self.workflow["permissions"], {"contents":"read"})
        self.assertEqual(upload["with"]["if-no-files-found"], "error")
        self.assertEqual(upload["with"]["path"].splitlines(),
                         ["${{ runner.temp }}/plugin-ci/${{ env.PUBLIC_ARCHIVE }}",
                          "${{ runner.temp }}/plugin-ci/SHA256SUMS"])
        self.assertIn("inputs.package-name", upload["with"]["name"])
        self.assertIn("matrix.target", upload["with"]["name"])
        self.assertIn("matrix.obs", upload["with"]["name"])

    def test_opt_in_static_and_source_gates_require_verified_engine(self):
        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["workflow-audit"]["default"], "false")
        self.assertEqual(inputs["verify-source-payload"]["default"], "false")
        pin = "a" * 40
        self.assertIsNone(self.plan("linux", "caller", WORKFLOW_AUDIT="true"))
        self.assertIsNotNone(self.plan("linux", "caller", ENGINE_REVISION=pin, WORKFLOW_AUDIT="true"))
        self.assertIsNone(self.plan("linux", "caller", "true", VERIFY_SOURCE_PAYLOAD="true"))
        self.assertIsNone(self.plan("linux", "caller", ENGINE_REVISION=pin, VERIFY_SOURCE_PAYLOAD="true"))
        self.assertIsNotNone(self.plan("linux", "caller", "true", ENGINE_REVISION=pin, VERIFY_SOURCE_PAYLOAD="true"))
        preflight = self.workflow["jobs"]["plan"]["steps"]
        audit = next(s for s in preflight if s.get("name") == "Audit caller workflows")
        self.assertEqual(audit["if"], "inputs.workflow-audit")
        self.assertIn("audit_workflows.py", audit["run"])
        self.assertIn("rev-parse HEAD", audit["run"])
        self.assertIn("--require-hashes", audit["run"])
        self.assertIn("--only-binary=:all:", audit["run"])
        lock = audit["run"].split("<<'LOCK'\n", 1)[1].rsplit("\nLOCK", 1)[0]
        self.assertEqual(lock.strip(), (ROOT / "requirements/yaml.txt").read_text().strip())

        names = [s.get("name") for s in self.steps]
        self.assertLess(names.index("Verify source package"), names.index("Cross-verify source payload"))
        self.assertLess(names.index("Cross-verify source payload"), names.index("Upload verified test package"))
        gate = self.steps[names.index("Cross-verify source payload")]
        self.assertIn("inputs.verify-source-payload", gate["if"])
        self.assertIn("--binary", gate["run"])

    def test_retry_opt_in_preserves_original_package_names_and_archive_paths(self):
        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["retry-safe-artifacts"]["default"], "false")
        steps = {s.get("name"): s for s in self.steps}
        for name in ("Upload verified test package", "Upload verified source package"):
            upload = steps[name]["with"]
            self.assertIn("inputs.retry-safe-artifacts", upload["name"])
            self.assertIn("github.run_attempt", upload["name"])
            self.assertNotIn("github.run_attempt", upload["path"])
            self.assertNotIn("overwrite", upload)
        self.assertIn("github.run_attempt > 1", steps["Upload verified test package"]["with"]["name"])

    def test_executable_jobs_have_bounded_timeouts(self):
        for path in WORKFLOW.parent.glob("*.yml"):
            workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
            for name, job in workflow["jobs"].items():
                with self.subTest(workflow=path.name, job=name):
                    if "uses" in job:
                        self.assertNotIn("timeout-minutes", job)
                    else:
                        self.assertGreater(int(job["timeout-minutes"]), 0)
                        self.assertLessEqual(int(job["timeout-minutes"]), 60)

    def test_no_upload_keeps_verification(self):
        inputs = self.workflow["on"]["workflow_call"]["inputs"]
        self.assertEqual(inputs["upload-artifacts"]["default"], "true")
        steps = {s.get("name"): s for s in self.steps}
        self.assertEqual(steps["Upload verified test package"]["if"], "inputs.upload-artifacts")
        self.assertIn("inputs.upload-artifacts &&", steps["Upload verified source package"]["if"])
        self.assertNotIn("if", steps["Verify artifact handoff"])
        self.assertNotIn("upload-artifacts", steps["Verify source package"]["if"])

    def test_checksum_gate_accepts_only_matching_named_package(self):
        step = next(s for s in self.steps if s.get("name")=="Verify artifact handoff")
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"plugin-ci"; p.mkdir()
            archive=p/"example-linux-x86_64-obs32.2.0-test.tar.gz"
            make_archive(archive)
            check=p/"SHA256SUMS"
            original=archive.read_bytes()
            expected=hashlib.sha256(original).hexdigest()+"  "+archive.name+"\n"
            env={**os.environ,"RUNNER_TEMP":temp,"ARCHIVE":archive.name,"PUBLIC_ARCHIVE":archive.name}
            def gate():
                return subprocess.run(shell_command(step),env=env,
                    capture_output=True).returncode
            check.write_text(expected)
            self.assertEqual(gate(),0)
            archive.write_bytes(b"corrupted")
            self.assertNotEqual(gate(),0)
            archive.write_bytes(original)
            check.write_text(expected+"extra entry\n")
            self.assertNotEqual(gate(),0)
            check.unlink()
            self.assertNotEqual(gate(),0)
            check.write_text(expected)
            archive.unlink()
            self.assertNotEqual(gate(),0)

    def test_public_name_preserves_verified_bytes_and_updates_manifest(self):
        step = next(s for s in self.steps if s.get("name")=="Verify artifact handoff")
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"plugin-ci"; p.mkdir()
            old=p/"obs-streaming-media-linux-x86_64-obs32.2.0-test.tar.gz"
            new=p/"streaming-media-source-linux-x86_64-obs32.2.0-test.tar.gz"
            make_archive(old)
            digest=hashlib.sha256(old.read_bytes()).hexdigest()
            manifest=p/"SHA256SUMS"
            manifest.write_text(digest+"  "+old.name+"\n")
            env={**os.environ,"RUNNER_TEMP":temp,"ARCHIVE":old.name,"PUBLIC_ARCHIVE":new.name}
            def gate():
                return subprocess.run(shell_command(step),env=env,capture_output=True)
            new.write_bytes(b"existing package")
            self.assertNotEqual(gate().returncode,0)
            self.assertEqual(new.read_bytes(),b"existing package")
            new.unlink()
            result=gate()
            self.assertEqual(result.returncode,0,result.stderr.decode())
            self.assertFalse(old.exists())
            self.assertEqual(hashlib.sha256(new.read_bytes()).hexdigest(),digest)
            self.assertEqual(manifest.read_text(),digest+"  "+new.name+"\n")

    def test_binary_archive_structure_is_verified_even_with_matching_digest(self):
        step = next(s for s in self.steps if s.get("name") == "Verify artifact handoff")
        for extension in ("tar.gz", "zip"):
            with tempfile.TemporaryDirectory() as temp:
                work = Path(temp) / "plugin-ci"
                work.mkdir()
                archive = work / ("example-test." + extension)
                env = {**os.environ, "RUNNER_TEMP": temp, "ARCHIVE": archive.name,
                       "PUBLIC_ARCHIVE": archive.name}
                def gate():
                    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
                    (work / "SHA256SUMS").write_text(digest + "  " + archive.name + "\n")
                    return subprocess.run(shell_command(step), env=env,
                                          capture_output=True)
                make_archive(archive)
                result = gate()
                self.assertEqual(result.returncode, 0, result.stderr.decode())
                archive.write_bytes(b"not an archive")
                self.assertNotEqual(gate().returncode, 0)
                for entries in ((), (("../outside", b"x"),), (("/absolute", b"x"),),
                                (("C:/absolute", b"x"),), (("folder/../outside", b"x"),),
                                (("folder\\outside", b"x"),), (("folder/.git/config", b"x"),),
                                (("folder/.env", b"x"),), (("folder/debug.pdb", b"x"),),
                                (("folder/file", b"x"), ("folder/File", b"y")),
                                (("folder", b"x"), ("folder/file", b"y")),
                                (("Folder/a", b"x"), ("folder/b", b"y"))):
                    with self.subTest(extension=extension, entries=entries):
                        make_archive(archive, entries)
                        self.assertNotEqual(gate().returncode, 0)
                if extension == "zip":
                    with zipfile.ZipFile(archive, "w") as z:
                        link = zipfile.ZipInfo("folder/link")
                        link.create_system = 3
                        link.external_attr = (stat.S_IFLNK | 0o777) << 16
                        z.writestr(link, "../outside")
                else:
                    with tarfile.open(archive, "w:gz") as t:
                        link = tarfile.TarInfo("folder/link")
                        link.type = tarfile.SYMTYPE
                        link.linkname = "../outside"
                        t.addfile(link)
                self.assertNotEqual(gate().returncode, 0)
                if extension == "zip":
                    make_archive(archive, (("folder/file", b"unique-payload-marker"),))
                    data = archive.read_bytes()
                    self.assertIn(b"unique-payload-marker", data)
                    archive.write_bytes(data.replace(b"unique-payload-marker", b"broken-payload-marker"))
                    self.assertNotEqual(gate().returncode, 0)
                make_archive(archive)
                data = archive.read_bytes()
                archive.write_bytes(data[:-8])
                self.assertNotEqual(gate().returncode, 0)

    def test_case_only_public_name_preserves_bytes_and_exact_spelling(self):
        step = next(s for s in self.steps if s.get("name") == "Verify artifact handoff")
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp) / "plugin-ci"
            work.mkdir()
            old = work / "FrameRot-test.tar.gz"
            new = work / "framerot-test.tar.gz"
            make_archive(old)
            original = old.read_bytes()
            digest = hashlib.sha256(original).hexdigest()
            manifest = work / "SHA256SUMS"
            manifest.write_text(digest + "  " + old.name + "\n")
            env = {**os.environ, "RUNNER_TEMP": temp, "ARCHIVE": old.name,
                   "PUBLIC_ARCHIVE": new.name}
            result = subprocess.run(shell_command(step), env=env, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            self.assertEqual({p.name for p in work.iterdir()}, {new.name, manifest.name})
            self.assertEqual(new.read_bytes(), original)
            self.assertEqual(manifest.read_text(), digest + "  " + new.name + "\n")

    def test_case_insensitive_alias_does_not_count_as_collision(self):
        step = next(s for s in self.steps if s.get("name") == "Verify artifact handoff")
        script = step["run"].split("<<'PYTHON'\n", 1)[1].rsplit("\nPYTHON", 1)[0]
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp) / "plugin-ci"
            work.mkdir()
            old = work / "FrameRot-test.tar.gz"
            new = work / "framerot-test.tar.gz"
            make_archive(old)
            digest = hashlib.sha256(old.read_bytes()).hexdigest()
            (work / "SHA256SUMS").write_text(digest + "  " + old.name + "\n")
            env = {**os.environ, "RUNNER_TEMP": temp, "ARCHIVE": old.name,
                   "PUBLIC_ARCHIVE": new.name}
            if new.exists():
                self.skipTest('Native alias behavior covered by the real rename test')
            # Model a case-insensitive filesystem's alias lookup on Linux.
            prefix = """
from pathlib import Path
from unittest.mock import patch
import os
old = Path(os.environ["RUNNER_TEMP"]) / "plugin-ci" / os.environ["ARCHIVE"]
new = old.with_name(os.environ["PUBLIC_ARCHIVE"])
exists = Path.exists
samefile = Path.samefile
def alias_exists(path):
    return exists(old) if path.name == new.name and not exists(path) else exists(path)
def alias_samefile(path, other):
    if {path.name, other.name} == {old.name, new.name} and exists(old) and not exists(new):
        return True
    return samefile(path, other)
with patch.object(Path, "exists", alias_exists), patch.object(Path, "samefile", alias_samefile):
    exec(SCRIPT)
"""
            result = subprocess.run([sys.executable, "-c", prefix.replace("SCRIPT", repr(script))],
                                    env=env, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            self.assertEqual({p.name for p in work.iterdir()}, {new.name, "SHA256SUMS"})

    def test_summary_writes_valid_utf8_and_lf(self):
        step = next(s for s in self.steps if s.get("name") == "Verify artifact handoff")
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp) / "plugin-ci"
            work.mkdir()
            archive = work / "example-test.tar.gz"
            make_archive(archive)
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            (work / "SHA256SUMS").write_text(digest + "  " + archive.name + "\n")
            summary = Path(temp) / "summary"
            summary.write_bytes("Résumé\n".encode("utf-8"))
            env = {**os.environ, "RUNNER_TEMP": temp, "ARCHIVE": archive.name,
                   "PUBLIC_ARCHIVE": archive.name, "GITHUB_STEP_SUMMARY": str(summary)}
            result = subprocess.run(shell_command(step), env=env, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            data = summary.read_bytes()
            self.assertTrue(data.startswith("Résumé\n### Verified".encode("utf-8")))
            self.assertNotIn(b"\r", data)
            self.assertIn((digest + "  " + archive.name + "\n").encode(), data)

    def test_source_archive_handoff_and_exact_upload(self):
        step=next(s for s in self.steps if s.get("name")=="Verify source package")
        upload=next(s for s in self.steps if s.get("name")=="Upload verified source package")
        self.assertEqual(upload["with"]["if-no-files-found"],"error")
        self.assertEqual(upload["with"]["path"].splitlines(),[
            "${{ runner.temp }}/plugin-ci-source/${{ env.PUBLIC_NAME }}-source.tar.gz",
            "${{ runner.temp }}/plugin-ci-source/SHA256SUMS",
            "${{ runner.temp }}/plugin-ci-source/PAYLOAD-SHA256SUMS"])
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/"plugin-ci-source";p.mkdir()
            archive=p/"framerot-source.tar.gz"
            make_archive(archive, (("framerot/COPYING", b"license"), ("framerot/src/main.c", b"source")))
            manifest=p/"SHA256SUMS"
            manifest.write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+"  "+archive.name+"\n")
            payload=p/"PAYLOAD-SHA256SUMS"
            payload.write_text("a"*64+"  framerot/bin/64bit/framerot.so\n")
            env={**os.environ,"RUNNER_TEMP":temp,"PUBLIC_NAME":"framerot"}
            def gate():
                return subprocess.run(shell_command(step),env=env,capture_output=True).returncode
            self.assertEqual(gate(),0)
            digest = "a" * 64
            for invalid in [
                "\n", digest + "  ../outside\n", digest + "  /absolute\n",
                digest + "  C:/absolute\n", digest + "  folder/../outside\n",
                digest + "  folder//file\n",
                digest + "  folder/file\n" + digest + "  folder/file\n",
            ]:
                with self.subTest(invalid=invalid):
                    payload.write_text(invalid)
                    self.assertNotEqual(gate(),0)
            payload.write_text(digest+"  framerot/bin/64bit/framerot.so\n")
            original = archive.read_bytes()
            for entries in ((), (("framerot/../escape", b"x"),), (("framerot/.git/config", b"x"),),
                            (("framerot/.env", b"x"),), (("framerot/COPYING", b"license"), ("framerot/bin/module.so", b"x")),
                            (("framerot/COPYING", b"license"), ("framerot/bin/module.so.1", b"x")),
                            (("framerot/COPYING", b"license"), ("other/source.c", b"x")),
                            (("framerot/src/main.c", b"x"),)):
                with self.subTest(entries=entries):
                    make_archive(archive, entries)
                    manifest.write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+"  "+archive.name+"\n")
                    self.assertNotEqual(gate(),0)
            archive.write_bytes(original)
            manifest.write_text(hashlib.sha256(original).hexdigest()+"  "+archive.name+"\n")
            archive.write_bytes(b"corrupted")
            self.assertNotEqual(gate(),0)
            archive.write_bytes(original)
            payload.unlink()
            self.assertNotEqual(gate(),0)

if __name__ == "__main__":
    unittest.main()
