"""Exercise real package bytes and the managed Linux installation boundary."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get("OBS_CI_BIN", ROOT / "target/debug/obs-ci")).resolve()
SCRIPT = ROOT / "scripts/install_package.py"


def run(*args, check=True):
    result = subprocess.run(list(map(str, args)), capture_output=True, text=True, timeout=30)
    if check and result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return result


def package(root, tag, version, files):
    stage = root / (tag + "-stage")
    module = stage / "fixture-plugin"
    module.mkdir(parents=True)
    binary = module / ("bin/64bit/fixture-plugin.so" if version == "32.2.0" else "fixture-plugin.so")
    binary.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(["cc", "-shared", "-fPIC", "-x", "c", "-o", str(binary), "-"],
                            input="int obs_module_load(void){return 1;}\n"
                                  "void obs_module_set_pointer(void *p){}\n"
                                  f"unsigned obs_module_ver(void){{return {32 if version == '32.2.0' else 33};}}\n",
                            text=True, capture_output=True)
    if result.returncode:
        raise AssertionError(result.stderr)
    for name, contents in files.items():
        path = module / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    helper = module / "data/tool"
    helper.parent.mkdir(parents=True, exist_ok=True)
    helper.write_bytes(b"fixture helper")
    helper.chmod(0o755)
    output = root / tag
    archive = output / f"fixture-plugin-linux-x86_64-obs{version}-test.tar.gz"
    run(ENGINE, "pack", "--stage", stage, "--output", output, "--archive-name", archive.name)
    return archive


def install(root, archive, version, *extra, check=True):
    return run(sys.executable, SCRIPT, "install", "--engine", ENGINE, "--archive", archive,
               "--plugins-root", root, "--module", "fixture-plugin", "--obs-version", version, *extra, check=check)


def rollback(root, backup, version, *extra, check=True):
    return run(sys.executable, SCRIPT, "rollback", "--backup", backup,
               "--plugins-root", root, "--module", "fixture-plugin", "--obs-version", version, *extra, check=check)


class InstallPackage(unittest.TestCase):
    def test_upgrade_and_rollback_preserve_user_assets_and_remove_only_owned_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            old = package(root, "old", "32.2.0", {"data/stale.effect": b"old effect"})
            new = package(root, "new", "33.0.3", {"data/new.effect": b"new effect"})
            dest = plugins / "fixture-plugin"
            plan = json.loads(install(plugins, old, "32.2.0").stdout)
            self.assertFalse(plan["applied"])
            self.assertFalse(dest.exists())
            install(plugins, old, "32.2.0", "--apply", "--obs-stopped")
            self.assertTrue((dest / "bin/64bit/fixture-plugin.so").is_file())
            self.assertTrue((dest / "data/tool").stat().st_mode & 0o100)
            preset = dest / "data/presets/user.json"
            preset.parent.mkdir()
            preset.write_bytes(b"user original")
            sibling = plugins / "another-plugin"
            sibling.mkdir()
            (sibling / "sentinel").write_bytes(b"untouched")
            result = json.loads(install(plugins, new, "33.0.3", "--apply", "--obs-stopped").stdout)
            backup = Path(result["backup"])
            self.assertTrue(backup.is_dir())
            self.assertNotEqual(backup.parent, plugins)
            self.assertTrue((backup / "bin/64bit/fixture-plugin.so").is_file())
            self.assertFalse((dest / "bin/64bit/fixture-plugin.so").exists())
            self.assertFalse((dest / "data/stale.effect").exists())
            self.assertTrue((dest / "fixture-plugin.so").is_file())
            self.assertEqual(preset.read_bytes(), b"user original")
            self.assertEqual((sibling / "sentinel").read_bytes(), b"untouched")
            preset.write_bytes(b"user edited after upgrade")
            receipt = json.loads(rollback(plugins, backup, "32.2.0", "--apply", "--obs-stopped").stdout)
            self.assertTrue(Path(receipt["backup"]).is_dir())
            self.assertTrue((dest / "bin/64bit/fixture-plugin.so").is_file())
            self.assertFalse((dest / "fixture-plugin.so").exists())
            self.assertTrue((dest / "data/stale.effect").exists())
            self.assertFalse((dest / "data/new.effect").exists())
            self.assertEqual(preset.read_bytes(), b"user edited after upgrade")

    def test_unmanaged_and_conflicting_or_modified_files_are_not_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            old = package(root, "old", "32.2.0", {"data/old.effect": b"old"})
            new = package(root, "new", "33.0.3", {"data/new.effect": b"new"})
            dest = plugins / "fixture-plugin"
            dest.mkdir()
            self.assertNotEqual(install(plugins, old, "32.2.0", "--apply", "--obs-stopped", check=False).returncode, 0)
            self.assertEqual(list(dest.iterdir()), [])
            dest.rmdir()
            self.assertNotEqual(install(plugins, old, "32.2.0", "--apply", check=False).returncode, 0)
            self.assertFalse(dest.exists())
            install(plugins, old, "32.2.0", "--apply", "--obs-stopped")
            collision = dest / "data/new.effect"
            collision.write_bytes(b"my custom file")
            self.assertNotEqual(install(plugins, new, "33.0.3", "--apply", "--obs-stopped", check=False).returncode, 0)
            self.assertEqual(collision.read_bytes(), b"my custom file")
            collision.unlink()
            (dest / "data/old.effect").write_bytes(b"my changed old file")
            self.assertNotEqual(install(plugins, new, "33.0.3", "--apply", "--obs-stopped", check=False).returncode, 0)
            self.assertEqual((dest / "data/old.effect").read_bytes(), b"my changed old file")
            self.assertFalse((dest / "fixture-plugin.so").exists())

    def test_corrupted_package_and_unmanaged_stale_binary_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            old = package(root, "old", "32.2.0", {})
            new = package(root, "new", "33.0.3", {})
            install(plugins, old, "32.2.0", "--apply", "--obs-stopped")
            dest = plugins / "fixture-plugin"
            stale = dest / "fixture-plugin.so"
            stale.write_bytes(b"unowned binary")
            self.assertNotEqual(install(plugins, new, "33.0.3", "--apply", "--obs-stopped", check=False).returncode, 0)
            self.assertEqual(stale.read_bytes(), b"unowned binary")
            stale.unlink()
            with new.open("ab") as f:
                f.write(b"tampered")
            self.assertNotEqual(install(plugins, new, "33.0.3", "--apply", "--obs-stopped", check=False).returncode, 0)
            self.assertTrue((dest / "bin/64bit/fixture-plugin.so").is_file())

    def test_failed_atomic_exchange_leaves_original_tree_and_preserves_candidate(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from install_package import package_files, publish, safe_inventory
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            old = package(root, "old", "32.2.0", {"data/old.effect": b"old"})
            new = package(root, "new", "33.0.3", {"data/new.effect": b"new"})
            install(plugins, old, "32.2.0", "--apply", "--obs-stopped")
            dest = plugins / "fixture-plugin"
            (dest / "data/user.json").write_bytes(b"keep")
            before = safe_inventory(dest)
            scratch = root / "scratch"
            scratch.mkdir()
            source, state = package_files(ENGINE, new, scratch, "fixture-plugin", "33.0.3")
            with mock.patch("install_package.rename_directory", side_effect=OSError("simulated exchange error")):
                with self.assertRaises(OSError):
                    publish(plugins, "fixture-plugin", source, state, True)
            self.assertEqual(safe_inventory(dest), before)
            candidates = list(root.glob(".obs-ci-fixture-plugin-*/previous"))
            self.assertEqual(len(candidates), 1)
            self.assertTrue((candidates[0] / "fixture-plugin.so").is_file())

    def test_rollback_refuses_corrupt_backup_and_unsafe_user_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            old = package(root, "old", "32.2.0", {"data/old.effect": b"old"})
            new = package(root, "new", "33.0.3", {"data/new.effect": b"new"})
            install(plugins, old, "32.2.0", "--apply", "--obs-stopped")
            dest = plugins / "fixture-plugin"
            external = root / "sentinel"
            external.write_bytes(b"untouched")
            link = dest / "data/link"
            link.symlink_to(external)
            self.assertNotEqual(install(plugins, new, "33.0.3", "--apply", "--obs-stopped", check=False).returncode, 0)
            self.assertTrue(link.is_symlink())
            self.assertEqual(external.read_bytes(), b"untouched")
            link.unlink()
            receipt = json.loads(install(plugins, new, "33.0.3", "--apply", "--obs-stopped").stdout)
            backup = Path(receipt["backup"])
            (backup / "data/old.effect").write_bytes(b"corrupt")
            self.assertNotEqual(rollback(plugins, backup, "32.2.0", "--apply", "--obs-stopped", check=False).returncode, 0)
            self.assertTrue((dest / "fixture-plugin.so").is_file())
            self.assertEqual((dest / "data/new.effect").read_bytes(), b"new")

    def test_mapped_binary_is_detected(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from install_package import reject_mapped
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root / "mapped.so"
            subprocess.run(["cc", "-shared", "-fPIC", "-x", "c", "-o", str(binary), "-"],
                           input="int marker(void){return 1;}", text=True, check=True)
            handle = ctypes.CDLL(str(binary))
            self.assertEqual(handle.marker(), 1)
            with self.assertRaises(ValueError):
                reject_mapped([binary])


if __name__ == "__main__":
    unittest.main()
