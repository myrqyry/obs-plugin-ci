"""Installer upgrade contract: compare actual isolated destination snapshots."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/verify_install_upgrade.py'


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)


class Upgrade(unittest.TestCase):
    def test_owned_migration_preserves_presets_and_rejects_stale_or_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def make(name, files):
                folder = root / name
                folder.mkdir()
                for path, content in files.items():
                    p = folder / path
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(content)
                manifest = root / (name + '.json')
                result = run('snapshot', folder)
                self.assertEqual(result.returncode, 0, result.stderr)
                manifest.write_text(result.stdout)
                return manifest
            old = {'bin/64bit/plugin.so': b'old', 'data/old.effect': b'old shader'}
            new = {'plugin.so': b'new', 'data/new.effect': b'new shader'}
            user = {'data/presets/user.json': b'user data'}
            owned = make('old', old)
            before = make('before', {**old, **user})
            expected = make('new', new)
            def check(name, files):
                after = make(name, files)
                return run('verify', '--before', before, '--old-owned', owned,
                           '--expected-new', expected, '--after', after)
            passed = check('good', {**new, **user})
            self.assertEqual(passed.returncode, 0, passed.stderr)
            self.assertEqual(json.loads(passed.stdout)['preserved_user_files'], 1)
            for name, files in [('wiped', new), ('stale', {**new, **old, **user}),
                                ('modified', {**new, 'data/presets/user.json': b'changed'}),
                                ('unexpected', {**new, **user, 'unexpected': b'x'})]:
                self.assertNotEqual(check(name, files).returncode, 0, name)
            result = run('verify-rejected', '--before', before, '--after', before)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotEqual(run('verify-rejected', '--before', before, '--after', expected).returncode, 0)

    def test_snapshot_refuses_symlink(self):
        import os
        if os.name == 'nt':
            self.skipTest('Windows symlinks may require special permissions')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'link').symlink_to(root / 'outside')
            self.assertNotEqual(run('snapshot', root).returncode, 0)


if __name__ == '__main__':
    unittest.main()
