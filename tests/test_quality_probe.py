"""Real FFmpeg boundary tests for the optional offline quality probe."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/quality_probe.py"


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and FFprobe required")
class QualityProbe(unittest.TestCase):
    def make_video(self, path, *, duration=2, brightness=None):
        command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi",
                   "-i", f"testsrc2=size=32x32:rate=2:duration={duration}"]
        if brightness is not None:
            command += ["-vf", f"eq=brightness={brightness}"]
        subprocess.run([*command, "-c:v", "ffv1", str(path)], check=True)

    def run_probe(self, source, fed, encoded, out, *options):
        return subprocess.run([sys.executable, str(SCRIPT), "--source", str(source),
                               "--encoder-input", str(fed), "--encoded", str(encoded),
                               "--output", str(out), *options], capture_output=True, text=True)

    def test_dual_reference_and_new_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, fed, encoded, out = [root / name for name in
                                         ("source.mkv", "fed.mkv", "encoded.mkv", "report.json")]
            self.make_video(source)
            self.make_video(fed, brightness="0.2")
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(fed),
                            "-c:v", "libx264", "-qp", "32", str(encoded)], check=True)
            result = self.run_probe(source, fed, encoded, out)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(out.read_text())
            self.assertEqual(report["frames"], 4)
            self.assertEqual(report["fps"], "2")
            self.assertEqual(len(report["per_frame"]), 4)
            self.assertEqual(report["inputs"]["source"]["sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
            self.assertNotEqual(report["mean_mse"]["true"], report["mean_mse"]["distorted"])
            self.assertGreaterEqual(report["rank_weighted_mse"]["true"], report["mean_mse"]["true"])
            self.assertGreaterEqual(report["rank_weighted_mse"]["distorted"], report["mean_mse"]["distorted"])
            self.assertEqual(report["worst_frames"]["true"][0]["frame"],
                             max(report["per_frame"], key=lambda x: x["true_mse"])["frame"])
            self.assertEqual(report["unique_decodes"], 3)
            self.assertEqual(self.run_probe(source, fed, encoded, out).returncode, 2)
            self.assertEqual(json.loads(out.read_text()), report)
            alias_out = root / "alias.json"
            self.assertEqual(self.run_probe(source, source, source, alias_out).returncode, 0)
            alias = json.loads(alias_out.read_text())
            self.assertEqual(alias["unique_decodes"], 1)
            self.assertTrue(all(row["true_psnr_db"] is None and row["distorted_psnr_db"] is None
                                for row in alias["per_frame"]))

    def test_metric_backends_agree(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        try:
            import quality_probe
            from unittest.mock import patch
            a = bytearray([0, 255, 128, 17, 240, 65])
            b = bytearray([255, 0, 127, 24, 220, 0])
            accelerated = quality_probe.mse(a, b)
            with patch.object(quality_probe, "np", None):
                self.assertEqual(quality_probe.mse(a, b), accelerated)
        finally:
            sys.path.remove(str(ROOT / "scripts"))

    def test_rank_weighting_prefers_consistency_over_one_bad_frame(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        try:
            import quality_probe
            spiky = [0, 0, 0, 100]
            consistent = [30, 30, 30, 30]
            self.assertLess(sum(spiky) / len(spiky), sum(consistent) / len(consistent))
            self.assertEqual(quality_probe.rank_weighted_mse(spiky), 50)
            self.assertEqual(quality_probe.rank_weighted_mse(consistent), 30)
            self.assertGreater(quality_probe.rank_weighted_mse(spiky),
                               quality_probe.rank_weighted_mse(consistent))
            self.assertEqual(quality_probe.rank_weighted_mse([7]), 7)
            self.assertEqual(quality_probe.rank_weighted_mse([0, 0, 0]), 0)
        finally:
            sys.path.remove(str(ROOT / "scripts"))

    def test_mismatch_and_limit_leave_no_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, short, out = [root / name for name in ("source.mkv", "short.mkv", "report.json")]
            self.make_video(source)
            self.make_video(short, duration=1)
            result = self.run_probe(source, source, short, out)
            self.assertEqual(result.returncode, 2)
            self.assertIn("Frame count mismatch", result.stderr)
            self.assertFalse(out.exists())
            result = self.run_probe(source, source, source, out, "--max-frames", "2")
            self.assertEqual(result.returncode, 2)
            self.assertIn("Frame limit exceeded", result.stderr)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
