"""Real Ninja/CMake dependency observation, not cache trust."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/sdk_dependencies.py"


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux SDK evidence")
class DependencyEvidence(unittest.TestCase):
    def test_real_build_and_missing_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            build = root / "build"
            external = root / "external"
            source.mkdir()
            external.mkdir()
            header = external / "external.h"
            header.write_text("#define EXTERNAL 42\n")
            (source / "core.c").write_text('#include "external.h"\nint value(void){return EXTERNAL;}\n')
            (source / "CMakeLists.txt").write_text(
                'cmake_minimum_required(VERSION 3.20)\nproject(SDKProbe C)\n'
                'add_library(core SHARED core.c)\n'
                'target_include_directories(core PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/../external")\n'
                'set(OBSERVED_HEADER "${CMAKE_CURRENT_SOURCE_DIR}/../external/external.h" CACHE FILEPATH "fixture")\n'
            )
            for cmd in [["/usr/bin/cmake", "-G", "Ninja", "-S", str(source), "-B", str(build)],
                        ["/usr/bin/cmake", "--build", str(build)]]:
                subprocess.run(cmd, check=True, capture_output=True)

            def observe():
                run = subprocess.run([sys.executable, str(SCRIPT), str(build)], capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                return json.loads(run.stdout)

            first = observe()
            self.assertEqual(first, observe())
            self.assertFalse(first["cache_authoritative"])
            self.assertGreater(first["dependency_records"]["valid"], 0)
            entry = next(e for e in first["external_files"] if e["path"] == str(header))
            self.assertEqual(entry["sha256"], hashlib.sha256(header.read_bytes()).hexdigest())
            self.assertEqual(entry["observed_by"], ["cmake-cache", "ninja-deps"])
            self.assertTrue(any(e["path"].endswith("/cc") or e["path"].endswith("/gcc")
                                for e in first["external_files"]))
            header.write_text("#define EXTERNAL 43\n")
            self.assertNotEqual(observe()["inventory_sha256"], first["inventory_sha256"])
            header.unlink()
            missing = observe()
            entry = next(e for e in missing["external_files"] if e["path"] == str(header))
            self.assertEqual(entry["status"], "missing")
            self.assertIsNone(entry["sha256"])
            self.assertFalse(missing["cache_authoritative"])

    def test_unbuilt_or_non_ninja_directory_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = subprocess.run([sys.executable, str(SCRIPT), tmp], capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual(run.stdout, "")


if __name__ == "__main__":
    unittest.main()
