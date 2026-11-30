"""Check the package-to-runtime boundary without installing a plugin."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from runtime_smoke import extract_verified, check_version, parse_expected


class RuntimeBoundary(unittest.TestCase):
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
