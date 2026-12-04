"""Execute the actual reusable formatting workflow's Python check."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/format.yml"


class FormatContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.workflow = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
        self.steps = self.workflow["jobs"]["format"]["steps"]

    def write(self, name, content, track=True):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        if track:
            subprocess.run(["git", "add", "--", name], cwd=self.root, check=True)
        return p

    def run_check(self, **env):
        step = next(s for s in self.steps if s.get("name") == "Check tracked source formatting")
        code = step["run"].split("<<'PYTHON'\n", 1)[1].rsplit("\nPYTHON", 1)[0]
        return subprocess.run([sys.executable, "-c", code], cwd=self.root,
                              env={**os.environ, "CHECK_CUDA": "false", **env},
                              capture_output=True, text=True)

    def test_pinned_tools_and_checkout(self):
        install = next(s["run"] for s in self.steps if s.get("name") == "Install pinned formatters")
        self.assertIn("clang-format==19.1.1", install)
        self.assertIn("gersemi==0.21.0", install)
        self.assertIn("--require-hashes", install)
        self.assertIn("--only-binary=:all:", install)
        self.assertIn("appdirs==1.4.4", install)
        self.assertIn("lark==1.3.1", install)
        self.assertIn("PyYAML==6.0.1", install)
        lock = install.split("<<'LOCK'\n", 1)[1].rsplit("\nLOCK", 1)[0]
        self.assertEqual(lock.strip(), (ROOT / "requirements/format.txt").read_text().strip())
        self.assertIn((ROOT / "requirements/yaml.txt").read_text().strip(), lock)
        ci = yaml.load((ROOT / ".github/workflows/ci.yml").read_text(), Loader=yaml.BaseLoader)
        for name, filename in [("Install test dependency", "yaml.txt"), ("Exercise pinned format workflow", "format.txt")]:
            run = next(s["run"] for s in ci["jobs"]["contract"]["steps"] if s.get("name") == name)
            self.assertIn("--require-hashes", run)
            self.assertIn("--only-binary=:all:", run)
            self.assertIn(f"-r requirements/{filename}", run)


        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(self.steps[0]["with"]["persist-credentials"], "false")

    def test_real_formatters_reject_then_accept_and_leave_untracked_alone(self):
        self.assertTrue(shutil.which("clang-format"), "install clang-format==19.1.1")
        self.assertTrue(shutil.which("gersemi"), "install gersemi==0.21.0")
        self.write(".clang-format", "BasedOnStyle: LLVM\n")
        self.write(".gersemirc", "line_length: 100\n")
        cpp = self.write("src/with space.cpp", "int main(){return 0;}\n")
        cmake = self.write("CMakeLists.txt", "cmake_minimum_required( VERSION 3.28 )\nproject( test )\n")
        untracked = self.write("scratch.cpp", "int bad(){return 0;}\n", False)
        original = cpp.read_bytes(), cmake.read_bytes()
        bad = self.run_check()
        self.assertNotEqual(bad.returncode, 0, bad.stdout + bad.stderr)
        self.assertIn("with space.cpp", bad.stdout + bad.stderr)
        self.assertIn("CMakeLists.txt", bad.stdout + bad.stderr)
        self.assertEqual((cpp.read_bytes(), cmake.read_bytes()), original)
        subprocess.run(["clang-format", "-i", str(cpp)], check=True)
        subprocess.run(["gersemi", "-i", str(cmake)], check=True)
        good = self.run_check()
        self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
        self.assertEqual(untracked.read_text(), "int bad(){return 0;}\n")
        self.write("src/kernel.cu", "int bad(){return 0;}\n")
        self.assertEqual(self.run_check().returncode, 0)
        self.assertNotEqual(self.run_check(CHECK_CUDA="true").returncode, 0)

    def test_missing_style_and_symlink_rejected(self):
        self.assertTrue(shutil.which("clang-format"), "install clang-format==19.1.1")
        self.assertTrue(shutil.which("gersemi"), "install gersemi==0.21.0")
        self.write("src/real.cpp", "int x;\n")
        missing = self.run_check()
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn(".clang-format", missing.stdout + missing.stderr)
        self.write(".clang-format", "BasedOnStyle: LLVM\n")
        link = self.root / "linked.cpp"
        link.symlink_to(self.root / "src/real.cpp")
        subprocess.run(["git", "add", "--", "linked.cpp"], cwd=self.root, check=True)
        self.assertNotEqual(self.run_check().returncode, 0)


if __name__ == "__main__":
    unittest.main()
