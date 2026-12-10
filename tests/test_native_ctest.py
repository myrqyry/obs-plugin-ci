"""Exercise the shared native CTest evidence path with genuine CMake builds."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/native_ctest.py"


class NativeCTest(unittest.TestCase):
    def fixture(self, root, body, multi=False):
        source = root / "source"
        source.mkdir()
        (source / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.21)\nproject(ctest_fixture LANGUAGES NONE)\nenable_testing()\n" + body,
            encoding="utf-8")
        build = root / "build"
        command = ["cmake", "-S", str(source), "-B", str(build), "-DCMAKE_BUILD_TYPE=RelWithDebInfo"]
        if multi:
            command += ["-G", "Ninja Multi-Config"]
        subprocess.run(command, check=True, capture_output=True)
        return build

    def invoke(self, operation, build, report, minimum=2, config="RelWithDebInfo"):
        return subprocess.run([sys.executable, str(RUNNER), operation,
                               "--build", str(build), "--output", str(report),
                               "--config", config, "--minimum-tests", str(minimum)],
                              capture_output=True, text=True)

    def test_actual_ctest_and_reverification(self):
        for multi in (False, True):
            if multi and not shutil.which("ninja"):
                continue
            with self.subTest(multi=multi), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                build = self.fixture(root, """
add_test(NAME one COMMAND ${CMAKE_COMMAND} -E true)
add_test(NAME selected-config COMMAND ${CMAKE_COMMAND} -E compare_files "${CMAKE_CURRENT_BINARY_DIR}/$<CONFIG>.txt" "${CMAKE_CURRENT_BINARY_DIR}/expected.txt")
file(GENERATE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/$<CONFIG>.txt" CONTENT "$<CONFIG>")
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/expected.txt" "RelWithDebInfo")
""", multi)
                report = root / "evidence"
                result = self.invoke("run", build, report)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                record = json.loads((report / "CTEST.json").read_text())
                self.assertEqual(record["passed"], ["one", "selected-config"])
                self.assertEqual(record["config"], "RelWithDebInfo")
                self.assertFalse(record["runtime_qualified"])
                self.assertEqual(self.invoke("verify", build, report).returncode, 0)
                self.assertNotEqual(self.invoke("verify", build, report, minimum=3).returncode, 0)
                self.assertNotEqual(self.invoke("run", build, report).returncode, 0)
                junit = report / "ctest.xml"
                junit.write_bytes(junit.read_bytes() + b"\n")
                self.assertNotEqual(self.invoke("verify", build, report).returncode, 0)

    def test_selected_named_cases_are_exact_and_fail_closed(self):
        sys.path.insert(0, str(RUNNER.parent))
        import native_ctest as runner
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            build = self.fixture(root, """
add_test(NAME stage-load COMMAND ${CMAKE_COMMAND} -E true)
add_test(NAME stage-load-other COMMAND ${CMAKE_COMMAND} -E false)
add_test(NAME runtime COMMAND ${CMAKE_COMMAND} -E true)
""")
            evidence = root / "selected"
            record = runner.run(build, evidence, "RelWithDebInfo", 2,
                                required=("stage-load", "runtime"), select_required=True)
            self.assertEqual(record["passed"], ["runtime", "stage-load"])
            self.assertEqual(runner.verify(build, evidence, "RelWithDebInfo", 2), record)
            with self.assertRaises(ValueError):
                runner.run(build, root / "missing", "RelWithDebInfo", 2,
                           required=("stage-load", "not-registered"), select_required=True)
            self.assertFalse((root / "missing/CTEST.json").exists())
            with self.assertRaises(ValueError):
                runner.run(build, root / "all", "RelWithDebInfo", 2,
                           required=("stage-load", "not-registered"))
            self.assertFalse((root / "all/CTEST.json").exists())

    def test_exact_inventory_preflight_does_not_execute_tests(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            build = self.fixture(root, """
add_test(NAME base COMMAND ${CMAKE_COMMAND} -E touch "${CMAKE_CURRENT_BINARY_DIR}/executed-base")
add_test(NAME linux-extra COMMAND ${CMAKE_COMMAND} -E touch "${CMAKE_CURRENT_BINARY_DIR}/executed-extra")
""")
            required = root / "required.txt"
            required.write_text("base\n", encoding="utf-8")
            cmd = [sys.executable, str(RUNNER), "preflight", "--build", str(build),
                   "--config", "RelWithDebInfo", "--minimum-tests", "1",
                   "--required-file", str(required)]
            stale = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(stale.returncode, 0)
            self.assertIn("extra=['linux-extra']", stale.stderr)
            good = subprocess.run(cmd + ["--extra-test", "linux-extra"], capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertIn("2 named CTests", good.stdout)
            self.assertFalse((build / "executed-base").exists())
            self.assertFalse((build / "executed-extra").exists())
            required.write_text("base\nmissing\n", encoding="utf-8")
            missing = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("missing=['missing']", missing.stderr)
            required.write_text("base\nbase\n", encoding="utf-8")
            duplicate = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertIn("Invalid required CTest names", duplicate.stderr)

    def test_exact_cli_run_and_verify_preserve_required_inventory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            build = self.fixture(root, """
add_test(NAME base COMMAND ${CMAKE_COMMAND} -E true)
add_test(NAME extra COMMAND ${CMAKE_COMMAND} -E true)
""")
            required = root / "required.txt"
            required.write_text("base\nextra\n", encoding="utf-8")
            evidence = root / "evidence"
            options = ["--build", str(build), "--config", "RelWithDebInfo",
                       "--minimum-tests", "1", "--required-file", str(required),
                       "--output", str(evidence)]
            for operation in ("run", "verify"):
                result = subprocess.run([sys.executable, str(RUNNER), operation, *options],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
            required.write_text("base\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(RUNNER), "verify", *options],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("extra=['extra']", result.stderr)

    def test_exact_run_rejects_extra_before_executing(self):
        sys.path.insert(0, str(RUNNER.parent))
        import native_ctest as runner
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            build = self.fixture(root, """
add_test(NAME base COMMAND ${CMAKE_COMMAND} -E false)
add_test(NAME extra COMMAND ${CMAKE_COMMAND} -E false)
""")
            evidence = root / "evidence"
            with self.assertRaisesRegex(ValueError, "extra=.*extra"):
                runner.run(build, evidence, "RelWithDebInfo", 1,
                           required=("base",), exact_required=True)
            self.assertFalse((evidence / "ctest.xml").exists())
            self.assertFalse((evidence / "CTEST.json").exists())

    def test_qt_report_rejects_missing_duplicate_skipped_and_failed_functions(self):
        sys.path.insert(0, str(RUNNER.parent))
        from qt_report import verify
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "qt.xml"
            good = '<TestFunction name="first"><Incident type="pass"/></TestFunction>'
            second = '<TestFunction name="second"><Incident type="pass"/><Incident type="pass"/></TestFunction>'
            def write(body):
                report.write_text('<TestCase name="fixture">' + body + '</TestCase>')
            write(good + second)
            self.assertEqual(verify(report, 2), ["first", "second"])
            for body in (good, good + good, good + '<TestFunction name="second"/>',
                         good + second.replace('type="pass"', 'type="fail"'),
                         good + second.replace('</TestFunction>', '<Message type="skip"/></TestFunction>')):
                write(body)
                with self.assertRaises(ValueError):
                    verify(report, 2)

    def test_wrong_single_config_refused_before_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            # Explicit single-config generator available on every CI host.
            if not shutil.which("ninja"):
                self.skipTest("Ninja unavailable")
            source = root / "source"
            source.mkdir()
            (source / "CMakeLists.txt").write_text(
                "cmake_minimum_required(VERSION 3.21)\nproject(fixture LANGUAGES NONE)\nenable_testing()\nadd_test(NAME pass COMMAND ${CMAKE_COMMAND} -E true)\n",
                encoding="utf-8")
            build = root / "build"
            subprocess.run(["cmake", "-G", "Ninja", "-S", str(source), "-B", str(build),
                            "-DCMAKE_BUILD_TYPE=Release"], check=True, capture_output=True)
            result = self.invoke("run", build, root / "evidence", minimum=1)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("configuration", result.stderr)
            self.assertFalse((root / "evidence").exists())

    def test_refuses_failed_disabled_empty_and_too_few(self):
        for body in ("", "add_test(NAME only COMMAND ${CMAKE_COMMAND} -E true)",
                     "add_test(NAME bad COMMAND ${CMAKE_COMMAND} -E false)\nadd_test(NAME good COMMAND ${CMAKE_COMMAND} -E true)",
                     "add_test(NAME disabled COMMAND ${CMAKE_COMMAND} -E true)\nset_tests_properties(disabled PROPERTIES DISABLED TRUE)\nadd_test(NAME good COMMAND ${CMAKE_COMMAND} -E true)"):
            with self.subTest(body=body), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                build = self.fixture(root, body)
                report = root / "evidence"
                result = self.invoke("run", build, report)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse((report / "CTEST.json").exists())
                self.assertNotEqual(self.invoke("verify", build, report).returncode, 0)


if __name__ == "__main__":
    unittest.main()
