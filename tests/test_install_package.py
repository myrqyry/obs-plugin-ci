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


def package(root, tag, version, files, module_name="fixture-plugin"):
    stage = root / (tag + "-stage")
    module = stage / module_name
    module.mkdir(parents=True)
    binary = module / (f"bin/64bit/{module_name}.so" if version == "32.2.0" else f"{module_name}.so")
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
    archive = output / f"{module_name}-linux-x86_64-obs{version}-test.tar.gz"
    run(ENGINE, "pack", "--stage", stage, "--output", output, "--archive-name", archive.name)
    return archive


def install(root, archive, version, *extra, check=True):
    return run(sys.executable, SCRIPT, "install", "--engine", ENGINE, "--archive", archive,
               "--plugins-root", root, "--module", "fixture-plugin", "--obs-version", version, *extra, check=check)


def rollback(root, backup, version, *extra, check=True):
    return run(sys.executable, SCRIPT, "rollback", "--backup", backup,
               "--plugins-root", root, "--module", "fixture-plugin", "--obs-version", version, *extra, check=check)


class InstallPackage(unittest.TestCase):
    def test_shared_runtime_install_reuse_upgrade_and_refuse_incompatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            def bundle(tag, release, abi=1):
                return package(root, tag, "32.2.0", {
                    "data/shared-runtime.json": json.dumps({
                        "schema": 1, "module": "synapse",
                        "version": release, "abi": abi}).encode(),
                    "data/payload": tag.encode()
                }, "synapse")
            def ensure(archive, *extra, check=True):
                return run(sys.executable, SCRIPT, "ensure-shared", "--engine", ENGINE,
                           "--archive", archive, "--plugins-root", plugins,
                           "--module", "synapse", "--obs-version", "32.2.0",
                           *extra, check=check)
            old = bundle("old", "1.0.0")
            new = bundle("new", "1.1.0")
            incompatible = bundle("other-abi", "2.0.0", 2)
            conflict = bundle("conflict", "1.1.0")
            apply = ("--apply", "--obs-stopped")
            dest = plugins / "synapse"
            self.assertEqual(json.loads(ensure(old).stdout)["decision"], "install")
            self.assertFalse(dest.exists())
            self.assertEqual(json.loads(ensure(old, *apply).stdout)["decision"], "install")
            binary = dest / "bin/64bit/synapse.so"
            inode = binary.stat().st_ino
            result = json.loads(ensure(old, *apply).stdout)
            self.assertEqual(result["decision"], "reuse")
            self.assertFalse(result["applied"])
            self.assertEqual(binary.stat().st_ino, inode)
            (dest / "data/settings.json").write_text("keep")
            result = json.loads(ensure(new, *apply).stdout)
            self.assertEqual(result["decision"], "upgrade")
            self.assertTrue(Path(result["backup"]).is_dir())
            inode = binary.stat().st_ino
            self.assertEqual(json.loads(ensure(old, *apply).stdout)["decision"], "reuse")
            self.assertEqual(binary.stat().st_ino, inode)
            self.assertEqual((dest / "data/payload").read_bytes(), b"new")
            self.assertEqual((dest / "data/settings.json").read_text(), "keep")
            for rejected in (incompatible, conflict):
                self.assertNotEqual(ensure(rejected, *apply, check=False).returncode, 0)
                self.assertEqual(binary.stat().st_ino, inode)
            self.assertEqual([p.name for p in plugins.iterdir()], ["synapse"])
            (dest / "data/payload").write_bytes(b"modified")
            self.assertNotEqual(ensure(old, *apply, check=False).returncode, 0)
            self.assertEqual((dest / "data/payload").read_bytes(), b"modified")

    def test_bundle_install_automatically_reuses_one_shared_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            version = "32.2.0"
            shared = package(root, "shared", version, {
                "data/shared-runtime.json": b'{"schema":1,"module":"synapse","version":"1.0.0","abi":1}'
            }, "synapse")
            first = package(root, "first", version, {}, "first-plugin")
            second = package(root, "second", version, {}, "second-plugin")
            def bundle(module, archive, *extra, check=True):
                return run(sys.executable, SCRIPT, "install-bundle", "--engine", ENGINE,
                           "--archive", archive, "--plugins-root", plugins, "--module", module,
                           "--obs-version", version, "--shared-module", "synapse",
                           "--shared-archive", shared, *extra, check=check)
            plan = json.loads(bundle("first-plugin", first).stdout)
            self.assertEqual(plan["shared"]["decision"], "install")
            self.assertEqual(list(plugins.iterdir()), [])
            apply = ("--apply", "--obs-stopped")
            external = root / "other-plugins"
            external.mkdir()
            duplicate = external / "synapse.so"
            duplicate.write_bytes(b"unmanaged shared runtime")
            refused = bundle("first-plugin", first, "--check-plugin-root", external,
                             *apply, check=False)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn(str(duplicate), refused.stderr)
            self.assertEqual(list(plugins.iterdir()), [])
            self.assertEqual(duplicate.read_bytes(), b"unmanaged shared runtime")
            duplicate.unlink()
            result = json.loads(bundle("first-plugin", first, *apply).stdout)
            self.assertTrue(result["plugin"]["applied"])
            self.assertEqual(result["shared"]["decision"], "install")
            binary = plugins / "synapse/bin/64bit/synapse.so"
            inode = binary.stat().st_ino
            result = json.loads(bundle("second-plugin", second, *apply).stdout)
            self.assertTrue(result["plugin"]["applied"])
            self.assertEqual(result["shared"]["decision"], "reuse")
            self.assertEqual(binary.stat().st_ino, inode)
            self.assertEqual(sorted(p.name for p in plugins.iterdir()),
                             ["first-plugin", "second-plugin", "synapse"])
            # A bad primary package must not modify the shared runtime.
            with second.open("ab") as f:
                f.write(b"tampered")
            self.assertNotEqual(bundle("second-plugin", second, *apply, check=False).returncode, 0)
            self.assertEqual(binary.stat().st_ino, inode)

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

    def test_external_search_root_conflict_blocks_plan_and_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            other = root / "system-plugins"
            other.mkdir()
            archive = package(root, "new", "33.0.3", {})
            for relative in ("fixture-plugin.so", "fixture-plugin/fixture-plugin.so",
                             "fixture-plugin/bin/64bit/fixture-plugin.so"):
                conflict = other / relative
                conflict.parent.mkdir(parents=True, exist_ok=True)
                conflict.write_bytes(b"existing unrelated copy")
                for extra in ((), ("--apply", "--obs-stopped")):
                    result = install(plugins, archive, "33.0.3", "--check-plugin-root",
                                     other, *extra, check=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(str(conflict), result.stderr)
                    self.assertFalse((plugins / "fixture-plugin").exists())
                    self.assertEqual(conflict.read_bytes(), b"existing unrelated copy")
                conflict.unlink()
            install(plugins, archive, "33.0.3", "--check-plugin-root", other,
                    "--check-plugin-root", plugins, "--apply", "--obs-stopped")
            self.assertTrue((plugins / "fixture-plugin/fixture-plugin.so").is_file())

    def test_flat_binary_in_destination_root_is_not_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            conflict = plugins / "fixture-plugin.so"
            conflict.write_bytes(b"old flat binary")
            archive = package(root, "new", "33.0.3", {})
            result = install(plugins, archive, "33.0.3", "--apply", "--obs-stopped", check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(str(conflict), result.stderr)
            self.assertFalse((plugins / "fixture-plugin").exists())
            self.assertEqual(conflict.read_bytes(), b"old flat binary")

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

    def test_bundle_rejects_shared_multi_entry_manifest(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            version = "32.2.0"
            shared_orig = package(root, "shared", version, {
                "data/shared-runtime.json": b'{"schema":1,"module":"synapse","version":"1.0.0","abi":1}'
            }, "synapse")
            primary_orig = package(root, "primary", version, {}, "first-plugin")
            combined = root / "combined"
            combined.mkdir()
            primary = combined / primary_orig.name
            shared = combined / shared_orig.name
            shutil.copyfile(primary_orig, primary)
            shutil.copyfile(shared_orig, shared)
            manifest_lines = (
                primary_orig.with_name("SHA256SUMS").read_text(encoding="utf-8").strip() + "\n"
                + shared_orig.with_name("SHA256SUMS").read_text(encoding="utf-8").strip() + "\n"
            )
            (combined / "SHA256SUMS").write_text(manifest_lines, encoding="utf-8")
            result = run(sys.executable, SCRIPT, "install-bundle", "--engine", ENGINE,
                         "--archive", primary, "--plugins-root", plugins, "--module", "first-plugin",
                         "--obs-version", version, "--shared-module", "synapse",
                         "--shared-archive", shared, "--apply", "--obs-stopped", check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Archive name or SHA-256 mismatch", result.stderr)
            self.assertEqual(list(plugins.iterdir()), [])

    def test_upgrade_replaces_owned_directory_with_regular_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugins = root / "plugins"
            plugins.mkdir()
            old = package(root, "old", "32.2.0", {
                "data/resource/old.txt": b"old nested",
                "data/keep-dir/owned.txt": b"owned alongside user",
            })
            new = package(root, "new", "33.0.3", {
                "data/resource": b"new regular file",
            })
            dest = plugins / "fixture-plugin"
            install(plugins, old, "32.2.0", "--apply", "--obs-stopped")
            self.assertEqual((dest / "data/resource/old.txt").read_bytes(), b"old nested")
            user_file = dest / "data/keep-dir/user.txt"
            user_file.write_bytes(b"user file")
            receipt = json.loads(install(plugins, new, "33.0.3", "--apply", "--obs-stopped").stdout)
            self.assertTrue(receipt["applied"])
            backup = Path(receipt["backup"])
            self.assertTrue((dest / "data/resource").is_file())
            self.assertEqual((dest / "data/resource").read_bytes(), b"new regular file")
            self.assertTrue((dest / "data/keep-dir").is_dir())
            self.assertEqual(user_file.read_bytes(), b"user file")
            self.assertFalse((dest / "data/keep-dir/owned.txt").exists())
            rb = json.loads(rollback(plugins, backup, "32.2.0", "--apply", "--obs-stopped").stdout)
            self.assertTrue(rb["applied"])
            self.assertTrue((dest / "data/resource").is_dir())
            self.assertEqual((dest / "data/resource/old.txt").read_bytes(), b"old nested")
            self.assertEqual((dest / "data/keep-dir/owned.txt").read_bytes(), b"owned alongside user")
            self.assertEqual(user_file.read_bytes(), b"user file")


if __name__ == "__main__":
    unittest.main()
