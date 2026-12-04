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

    def test_audio_plan_validation(self):
        from runtime_audio import load_audio_plan
        good = {"schema": 1, "input": "input", "filter": "filter",
                "input_samples": [[0.5, -0.5], [0.25, -0.25]],
                "expected_samples": [[0.25, -0.25], [0.125, -0.125]], "tolerance": 1e-6}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audio.json"
            path.write_text(json.dumps(good))
            self.assertEqual(load_audio_plan(path), good)
            for invalid in (
                {**good, "expected_samples": good["input_samples"]},
                {**good, "input_samples": [[0.5], [0.25, -0.25]]},
                {**good, "input_samples": [[float("nan"), 0], [0, 0]]},
                {**good, "expected_samples": [[2, 0], [0, 0]]},
                {**good, "tolerance": 0.1},
                {**good, "tolerance": 0},
                {**good, "input": "../input"},
            ):
                path.write_text(json.dumps(invalid))
                with self.assertRaises(ValueError):
                    load_audio_plan(path)

    def test_video_plan_validation_and_clear_color(self):
        from runtime_video import load_video_plan, clear_color
        good = {"schema": 1, "input": "pattern", "filter": "mirror",
                "width": 64, "height": 64, "baseline": [[255,0,0,255],[0,255,0,255]],
                "filtered": [[0,0,255,255],[255,0,0,255]], "tolerance": 8}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "video.json"
            path.write_text(json.dumps(good))
            self.assertEqual(load_video_plan(path), good)
            sentinel = clear_color(good)
            for color in good["baseline"] + good["filtered"]:
                self.assertGreater(max(abs(a-b) for a,b in zip(sentinel,color)), good["tolerance"])
            for invalid in (
                {**good, "width": 63}, {**good, "height": 1024},
                {**good, "baseline": [[256,0,0,255],[0,0,0,255]]},
                {**good, "filtered": good["baseline"]},
                {**good, "tolerance": 9}, {**good, "filter": "../mirror"},
            ):
                path.write_text(json.dumps(invalid))
                with self.assertRaises(ValueError):
                    load_video_plan(path)

    def test_lifecycle_plan_validation(self):
        from runtime_lifecycle import load_plan
        spec = {"id": "probe", "defaults": {"level": 4}, "properties": ["level"],
                "update": {"level": 9}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            def plan(case):
                return {"schema": 1, "cases": [case]}
            good = plan({"input": spec})
            path.write_text(json.dumps(good))
            self.assertEqual(load_plan(path), good)
            repeat = {"warmup":2,"iterations":8,"max_allocation_growth":0}
            path.write_text(json.dumps({**good, "repeat":repeat}))
            self.assertEqual(load_plan(path)["repeat"], repeat)
            for bad in ({**repeat,"iterations":1}, {**repeat,"warmup":0},
                        {**repeat,"max_allocation_growth":-1}, {**repeat,"iterations":True},
                        {**repeat,"extra":1}):
                path.write_text(json.dumps({**good,"repeat":bad}))
                with self.assertRaises(ValueError):
                    load_plan(path)

            for invalid in (plan({"filter": spec}), plan({"input": {**spec, "update": {}}}),
                            plan({"input": {**spec, "update": {"level": float("nan")}}}),
                            plan({"input": {**spec, "properties": ["level", "level"]}}),
                            plan({"input": {**spec, "defaults": {"level": 2**63}}}),
                            plan({"input": {**spec, "id": "../probe"}})):
                path.write_text(json.dumps(invalid))
                with self.assertRaises(ValueError):
                    load_plan(path)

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
            plan = root / "lifecycle.json"
            plan.write_text(json.dumps({"schema": 1, "cases": [{
                "input": {"id": "registry_input", "defaults": {"level": 4},
                          "properties": ["level"], "update": {"level": 9}},
                "filter": {"id": "registry_filter", "defaults": {"level": 4},
                           "properties": ["level"], "update": {"level": 12}}
            }]}))
            lifecycle = root / "lifecycle"
            result = subprocess.run([*command, "--registry-id", "input=registry_input",
                                     "--registry-id", "filter=registry_filter",
                                     "--lifecycle-plan", str(plan), "--output", str(lifecycle)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            lifecycle_report = json.loads((lifecycle / "runtime.json").read_text())["lifecycle"]
            import hashlib
            expected_hash = hashlib.sha256(json.dumps(json.loads(plan.read_text()), sort_keys=True).encode()).hexdigest()
            self.assertEqual(lifecycle_report["plan_sha256"], expected_hash)
            observed = lifecycle_report["cases"][0]
            self.assertTrue(observed["attached"])
            self.assertTrue(observed["detached"])
            for role, level in (("input", 9), ("filter", 12)):
                self.assertTrue(observed[role]["weak_expired"])
                self.assertTrue(observed[role]["destroy_signal"])
                self.assertTrue(observed[role]["update_signal"])
                self.assertEqual(observed[role]["updated_settings"]["level"], level)
            log = (lifecycle / "runtime.log").read_text()
            for event in ("fixture update: 9", "fixture update: 12", "fixture destroy: 9", "fixture destroy: 12"):
                self.assertIn(event, log)
            repeated = json.loads(plan.read_text())
            repeated["repeat"] = {"warmup": 2, "iterations": 8, "max_allocation_growth": 0}
            repeat_plan = root / "repeat.json"
            repeat_plan.write_text(json.dumps(repeated))
            repeat_output = root / "repeat"
            result = subprocess.run([*command, "--registry-id", "input=registry_input",
                                     "--lifecycle-plan", str(repeat_plan), "--output", str(repeat_output)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr + ((repeat_output / "runtime.log").read_text() if (repeat_output / "runtime.log").exists() else ""))
            allocation = json.loads((repeat_output / "runtime.json").read_text())["lifecycle"]["repetition"]
            self.assertEqual(allocation["iterations"], 8)
            self.assertEqual(allocation["warmup"], 2)
            self.assertEqual(len(allocation["samples"]), 8)
            self.assertEqual(allocation["completed_objects"], 20)
            self.assertEqual(allocation["peak_growth"], 0)
            self.assertEqual(allocation["final_growth"], 0)
            from runtime_collect import collect
            identity = dict(module="registry", obs_version="32.2.0", target="linux-x86_64",
                archive_sha256=receipt["sha256"], libobs_sha256=hashlib.sha256((sdk/"lib/libobs.so").read_bytes()).hexdigest(),
                local_audit_engine_sha256=hashlib.sha256(engine.read_bytes()).hexdigest(),
                expected_new_ids={"input":["registry_input"]}, dependency_directories=[])
            cases = [
                {"name":"lifecycle",**identity,"mode":"lifecycle","plan_sha256":expected_hash, "expected_new_ids":{"input":["registry_input"],"filter":["registry_filter"]}},
                {"name":"repeat",**identity,"mode":"repetition",
                 "plan_sha256":hashlib.sha256(json.dumps(repeated,sort_keys=True).encode()).hexdigest()},
            ]
            consolidated = collect({"schema":1,"cases":cases},root)
            self.assertTrue(consolidated["all_required_passed"],consolidated)
            self.assertFalse(consolidated["runtime_qualified"])
            wrong = {**cases[1],"mode":"lifecycle"}
            self.assertEqual(collect({"schema":1,"cases":[wrong]},root)["cases"][0]["status"],"invalid")

            # Build the identical fixture with deliberate one-allocation leakage per object.
            leak_stage = root / "leak-stage/registry/bin/64bit/registry.so"
            leak_stage.parent.mkdir(parents=True)
            subprocess.run(["cc", "-shared", "-fPIC", "-DREGISTRY_LEAK_ALLOC",
                            "-I", str(sdk / "include/obs"), "-I", str(sdk / "include"),
                            str(ROOT / "fixtures/runtime-registry.c"), "-L", str(sdk / "lib"),
                            "-lobs", "-o", str(leak_stage)], check=True)
            leak_archive = root / "leak-package/registry-test.tar.gz"
            subprocess.run([str(engine), "pack", "--stage", str(root / "leak-stage"), "--output",
                            str(leak_archive.parent), "--archive-name", leak_archive.name], check=True, capture_output=True)
            leak_receipt = json.loads(subprocess.check_output([str(engine), "inspect-module", str(leak_archive),
                        "--module", "registry", "--target", "linux-x86_64", "--obs-version", "32.2.0"]))
            leak_qualification = root / "leak-qualification.json"
            leak_qualification.write_text(json.dumps({"schema":1, "scope":"downloaded-package-static-audit",
                "module":"registry", "modules":[{"target":"linux-x86_64","obs_layout":"32.2.0","receipt":leak_receipt}]}))
            leak_command = list(command)
            leak_command[leak_command.index("--archive")+1] = str(leak_archive)
            leak_command[leak_command.index("--qualification")+1] = str(leak_qualification)
            leak_output = root / "leak"
            result = subprocess.run([*leak_command, "--registry-id", "input=registry_input",
                                     "--lifecycle-plan", str(repeat_plan), "--output", str(leak_output)],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((leak_output / "runtime.json").exists())
            self.assertIn("allocation growth exceeded", (leak_output / "runtime.log").read_text())
            invalid_plan = json.loads(plan.read_text())
            invalid_plan["cases"][0]["filter"]["properties"] = ["missing"]
            plan.write_text(json.dumps(invalid_plan))
            failed = root / "failed-lifecycle"
            result = subprocess.run([*command, "--registry-id", "input=registry_input",
                                     "--lifecycle-plan", str(plan), "--output", str(failed)],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((failed / "runtime.json").exists())
            self.assertIn("Missing required properties", (failed / "runtime.log").read_text())
            audio_plan = root / "audio.json"
            audio = {"schema": 1, "input": "registry_input", "filter": "registry_filter",
                     "input_samples": [[0.0, 0.5, -0.5, 1.0], [-1.0, 0.25, 0.0, 0.5]],
                     "expected_samples": [[0.0, 0.125, -0.125, 0.25], [-0.25, 0.0625, 0.0, 0.125]],
                     "tolerance": 0.000001}
            audio_plan.write_text(json.dumps(audio))
            result_dir = root / "audio"
            result = subprocess.run([*command, "--registry-id", "filter=registry_filter",
                                     "--audio-plan", str(audio_plan), "--output", str(result_dir)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            measured = json.loads((result_dir / "runtime.json").read_text())["audio"]
            self.assertEqual(measured["plan_sha256"], hashlib.sha256(
                json.dumps(audio, sort_keys=True).encode()).hexdigest())
            self.assertEqual(measured["frames"], 4)
            self.assertEqual(measured["sample_rate"], 48000)
            self.assertEqual(measured["stages"]["baseline"]["samples"], audio["input_samples"])
            self.assertEqual(measured["stages"]["filtered"]["samples"], audio["expected_samples"])
            self.assertEqual(measured["stages"]["detached"]["samples"], audio["input_samples"])
            self.assertEqual(measured["stages"]["filtered"]["max_abs_error"], 0)
            audio["expected_samples"][0][1] = 0.25
            audio_plan.write_text(json.dumps(audio))
            failed_audio = root / "failed-audio"
            result = subprocess.run([*command, "--registry-id", "filter=registry_filter",
                                     "--audio-plan", str(audio_plan), "--output", str(failed_audio)],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((failed_audio / "runtime.json").exists())
            self.assertIn("filtered sample mismatch", (failed_audio / "runtime.log").read_text())
            bad = root / "bad"
            denied = subprocess.run([*command, "--registry-id", "output=registry_input", "--output", str(bad)],
                                    capture_output=True, text=True)
            self.assertNotEqual(denied.returncode, 0)
            self.assertFalse((bad / "runtime.json").exists())
            self.assertIn("Expected new output IDs not observed", (bad / "runtime.log").read_text())
            diagnostic = json.loads((bad / "runtime-diagnostics.json").read_text())
            self.assertEqual(diagnostic["outcome"], "worker-rejected")
            self.assertEqual(diagnostic["worker"]["failure"]["phase"], "registry")


    @unittest.skipUnless(os.getenv("OBS_CI_REGISTRY_SDK") and sys.platform == "linux",
                         "explicit real Linux OBS SDK required")
    def test_real_video_filter(self):
        sdk = Path(os.environ["OBS_CI_REGISTRY_SDK"]).resolve()
        engine = ROOT / "target/debug/obs-ci"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "stage/video/bin/64bit/video.so"
            module.parent.mkdir(parents=True)
            subprocess.run(["cc", "-shared", "-fPIC", "-I", str(sdk / "include/obs"),
                            "-I", str(sdk / "include"), str(ROOT / "fixtures/runtime-video.c"),
                            "-L", str(sdk / "lib"), "-lobs", "-o", str(module)], check=True)
            archive = root / "package/video-test.tar.gz"
            subprocess.run([str(engine), "pack", "--stage", str(root / "stage"),
                            "--output", str(archive.parent), "--archive-name", archive.name], check=True, capture_output=True)
            receipt = json.loads(subprocess.check_output([str(engine), "inspect-module", str(archive),
                "--module", "video", "--target", "linux-x86_64", "--obs-version", "32.2.0"]))
            qualification = root / "qualification.json"
            qualification.write_text(json.dumps({"schema": 1, "scope": "downloaded-package-static-audit",
                "module": "video", "modules": [{"target": "linux-x86_64", "obs_layout": "32.2.0", "receipt": receipt}]}))
            plan = root / "plan.json"
            expected = {"schema": 1, "input": "video_pattern", "filter": "video_mirror",
                        "width": 64, "height": 64, "baseline": [[255,0,0,255],[0,255,0,255]],
                        "filtered": [[0,255,0,255],[255,0,0,255]], "tolerance": 0}
            plan.write_text(json.dumps(expected))
            cmd = [sys.executable, str(ROOT / "scripts/runtime_smoke.py"), "--archive", str(archive),
                   "--qualification", str(qualification), "--engine", str(engine),
                   "--libobs", str(sdk / "lib/libobs.so"), "--module", "video", "--obs-version", "32.2.0",
                   "--registry-id", "input=video_pattern", "--registry-id", "filter=video_mirror",
                   "--video-plan", str(plan)]
            good = root / "good"
            result = subprocess.run([*cmd, "--output", str(good)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr + ((good / "runtime.log").read_text() if (good / "runtime.log").exists() else ""))
            report = json.loads((good / "runtime.json").read_text())["video"]
            self.assertEqual(report["stages"]["baseline"]["sha256_rgba"], report["stages"]["detached"]["sha256_rgba"])
            self.assertNotEqual(report["stages"]["baseline"]["sha256_rgba"], report["stages"]["filtered"]["sha256_rgba"])
            self.assertEqual(report["stages"]["filtered"]["max_abs_error"], 0)
            expected["filtered"][0] = [0,0,255,255]
            plan.write_text(json.dumps(expected))
            bad = root / "bad"
            result = subprocess.run([*cmd, "--output", str(bad)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((bad / "runtime.json").exists())
            self.assertIn("filtered pixel mismatch", (bad / "runtime.log").read_text())
            diagnostic = json.loads((bad / "runtime-diagnostics.json").read_text())
            self.assertEqual(diagnostic["outcome"], "worker-rejected")
            self.assertEqual(diagnostic["worker"]["failure"]["phase"], "video")
            self.assertIn("filtered pixel mismatch", diagnostic["worker"]["failure"]["message"])
            successful = json.loads((good / "runtime-diagnostics.json").read_text())
            self.assertEqual(successful["outcome"], "success")
            self.assertEqual(successful["worker"]["phase"], "complete")


    @unittest.skipUnless(os.getenv("OBS_CI_REGISTRY_SDK") and sys.platform == "linux",
                         "explicit real Linux OBS SDK required")
    def test_native_abort_and_hung_initialization(self):
        sdk = Path(os.environ["OBS_CI_REGISTRY_SDK"]).resolve()
        engine = ROOT / "target/debug/obs-ci"
        for mode, body in (("abort", "raise(SIGABRT); return false;"),
                           ("timeout", "sleep(30); return false;")):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                source = root / "probe.c"
                source.write_text("#include <obs-module.h>\n#include <signal.h>\n#include <unistd.h>\n"
                                  "OBS_DECLARE_MODULE()\nbool obs_module_load(void) {" + body + "}")
                binary = root / "stage/probe/bin/64bit/probe.so"
                binary.parent.mkdir(parents=True)
                subprocess.run(["cc", "-shared", "-fPIC", "-I", str(sdk / "include/obs"),
                                str(source), "-L", str(sdk / "lib"), "-lobs", "-o", str(binary)], check=True)
                archive = root / "package/probe-test.tar.gz"
                subprocess.run([str(engine), "pack", "--stage", str(root / "stage"), "--output", str(archive.parent),
                                "--archive-name", archive.name], check=True, capture_output=True)
                receipt = json.loads(subprocess.check_output([str(engine), "inspect-module", str(archive),
                    "--module", "probe", "--target", "linux-x86_64", "--obs-version", "32.2.0"]))
                qualification = root / "qualification.json"
                qualification.write_text(json.dumps({"schema": 1, "scope": "downloaded-package-static-audit",
                    "module": "probe", "modules": [{"target": "linux-x86_64", "obs_layout": "32.2.0", "receipt": receipt}]}))
                output = root / "result"
                result = subprocess.run([sys.executable, str(ROOT / "scripts/runtime_smoke.py"),
                    "--archive", str(archive), "--qualification", str(qualification), "--engine", str(engine),
                    "--libobs", str(sdk / "lib/libobs.so"), "--module", "probe", "--obs-version", "32.2.0",
                    "--source-id", "never", "--timeout-seconds", "3", "--output", str(output)],
                    capture_output=True, text=True, timeout=15)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((output / "runtime.json").exists())
                diagnostic = json.loads((output / "runtime-diagnostics.json").read_text())
                self.assertEqual(diagnostic["worker"]["phase"], "module-init")
                if mode == "abort":
                    self.assertEqual(diagnostic["outcome"], "possible-signal-exit")
                    self.assertEqual(diagnostic["possible_wrapper_signal"], 6)
                    self.assertIn("Fatal Python error: Aborted", (output / "runtime.log").read_text())
                else:
                    self.assertEqual(diagnostic["outcome"], "timeout")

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
