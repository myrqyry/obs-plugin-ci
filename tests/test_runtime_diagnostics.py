"""Real process boundary and bounded diagnostics tests."""
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from runtime_diagnostics import run_worker, Journal

class Diagnostics(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'linux', 'Linux process-group runtime')
    def test_process_results(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name, code, expected in [
                ("ok", "print('info: hello'); print('warning: warning'); print('error: error')", "success"),
                ("exit", "raise SystemExit(7)", "worker-exit"),
                ("signal", "import os,signal; os.kill(os.getpid(),signal.SIGTERM)", "signal-exit"),
                ("timeout", "import time; time.sleep(30)", "timeout"),
                ("volume", "import sys; sys.stdout.write('x'*100000)", "success"),
            ]:
                with self.subTest(name=name):
                    path = root / name
                    path.mkdir()
                    report = run_worker([sys.executable, "-c", code], os.environ.copy(), path,
                                        path / "runtime.log", path / "worker-status.json",
                                        timeout=0.3 if name=="timeout" else 5, log_limit=4096)
                    self.assertEqual(report["outcome"], expected)
                    self.assertLessEqual((path / "runtime.log").stat().st_size, 4096)
                    if name == "volume":
                        self.assertTrue(report["log_truncated"])
                    if name == "ok":
                        self.assertEqual(report["log_levels"], {"info":1,"warning":1,"error":1})
                    if name == "signal":
                        self.assertEqual(report["signal"], signal.SIGTERM)

    def test_explicit_worker_failure_survives_shutdown(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "status.json"
            journal = Journal(path)
            journal.enter("registry")
            journal.fail(ValueError("missing expected ID"))
            journal.enter("shutdown")
            data = json.loads(path.read_text())
            self.assertEqual(data["phase"], "shutdown")
            self.assertEqual(data["failure"]["phase"], "registry")
            self.assertEqual(data["failure"]["message"], "missing expected ID")

if __name__ == "__main__":
    unittest.main()
