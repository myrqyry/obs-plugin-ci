"""Real CMake/CTest fixtures for a non-distributable sanitizer build."""
from pathlib import Path
import shutil
import subprocess
import sys
import os
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/sanitized_ctest.py"


@unittest.skipUnless(sys.platform == "linux" and all(shutil.which(x) for x in
    ("cmake", "ninja", "clang", "clang++", "xvfb-run")), "Linux sanitizer tooling")
class SanitizedCtestTests(unittest.TestCase):
    def run_fixture(self, source, tests, minimum=1, extra=(), sanitizer="address"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "project"
            project.mkdir()
            (project / "main.c").write_text(source)
            (project / "CMakeLists.txt").write_text(
                "cmake_minimum_required(VERSION 3.28)\n"
                "project(sanitizer_fixture C)\n"
                "enable_testing()\n"
                "add_executable(fixture main.c)\n" + tests)
            build = root / "build"
            run = subprocess.run(
                [sys.executable, str(RUNNER), str(project), str(build),
                 "--sanitizer", sanitizer, "--minimum-tests", str(minimum),
                 "--cc", "clang", "--cxx", "clang++", *extra],
                capture_output=True, text=True, timeout=45)
            report = (build / "ctest.xml").is_file()
            return run, report

    def test_real_clean_program_passes(self):
        run, report = self.run_fixture("int main(void) { return 0; }\n",
            "add_test(NAME clean COMMAND fixture)\n")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertTrue(report)
        self.assertIn("Verified 1 sanitizer test", run.stdout)

    def test_real_heap_use_after_free_is_fatal(self):
        source = ("#include <stdlib.h>\n"
                  "int main(void) { volatile int *p = malloc(sizeof(int)); "
                  "*p = 9; free((void*)p); return *p == 9 ? 0 : 1; }\n")
        run, report = self.run_fixture(source, "add_test(NAME uaf COMMAND fixture)\n")
        self.assertNotEqual(run.returncode, 0)
        self.assertTrue(report)
        self.assertIn("heap-use-after-free", run.stdout + run.stderr)

    def test_real_undefined_behavior_is_fatal(self):
        source = ("#include <limits.h>\n"
                  "int main(void) { volatile int x = INT_MAX; return x + 1; }\n")
        run, report = self.run_fixture(source, "add_test(NAME overflow COMMAND fixture)\n")
        self.assertNotEqual(run.returncode, 0)
        self.assertTrue(report)
        self.assertIn("signed integer overflow", run.stdout + run.stderr)

    def test_skipped_or_missing_tests_fail_closed(self):
        source = "int main(void) { return 77; }\n"
        for tests, floor, reason in (("", 1, "No tests were found"),
            ("add_test(NAME skip COMMAND fixture)\n"
             "set_tests_properties(skip PROPERTIES SKIP_RETURN_CODE 77)\n", 1, "skipped"),
            ("add_test(NAME pass COMMAND ${CMAKE_COMMAND} -E true)\n", 2, "minimum is 2")):
            with self.subTest(tests=tests, floor=floor):
                run, _ = self.run_fixture(source, tests, floor)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn(reason.lower(), (run.stdout + run.stderr).lower())

    def test_accepts_hyphenated_sdk_config_variable(self):
        run, _ = self.run_fixture("int main(void) { return 0; }\n",
            "add_test(NAME clean COMMAND fixture)\n",
            extra=("--cmake-arg=-Dobs-frontend-api_DIR=/unused/sdk",))
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    @unittest.skipUnless(os.environ.get("OBS_CI_TEST_TSAN") == "1",
                         "explicit TSan runtime qualification")
    def test_real_thread_race_is_fatal(self):
        source = ("#include <pthread.h>\n"
                  "static volatile int shared;\n"
                  "static void *write_value(void *p) { (void)p; shared = 1; return 0; }\n"
                  "int main(void) { pthread_t a,b; pthread_create(&a,0,write_value,0); "
                  "pthread_create(&b,0,write_value,0); pthread_join(a,0); "
                  "pthread_join(b,0); return 0; }\n")
        run, report = self.run_fixture(source,
            "target_link_libraries(fixture PRIVATE pthread)\n"
            "add_test(NAME race COMMAND fixture)\n", sanitizer="thread")
        self.assertNotEqual(run.returncode, 0)
        self.assertTrue(report)
        self.assertIn("data race", run.stdout + run.stderr)

    def test_instrumentation_override_refused(self):
        run, report = self.run_fixture("int main(void) { return 0; }\n",
            "add_test(NAME clean COMMAND fixture)\n",
            extra=("--cmake-arg=-DCMAKE_C_FLAGS= ",))
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(report)
        self.assertIn("reserved", run.stderr.lower())


if __name__ == "__main__":
    unittest.main()
