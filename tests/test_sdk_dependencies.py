"""Real Ninja/CMake dependency observation, not cache trust."""
import hashlib
import json
from pathlib import Path
import subprocess
import shutil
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

    def test_package_attribution_real_installed_and_unowned_files(self):
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            owned = Path("/usr/bin/dpkg-query")
            local = root / "local.h"
            local.write_text("local")
            paths = [owned, local]
            external = [{"path": str(path), "resolved": str(path.resolve()),
                         "observed_by": ["cmake-cache"], "status": "observed",
                         "sha256": sha256(path.read_bytes()).hexdigest()} for path in paths]
            evidence = {"schema": 1, "scope": "observed-cmake-ninja-dependencies",
                        "cache_authoritative": False, "external_files": external,
                        "inventory_sha256": sha256(json.dumps(external, sort_keys=True, ensure_ascii=True,
                        separators=(",", ":")).encode("ascii")).hexdigest()}
            report = root / "dependencies.json"
            report.write_text(json.dumps(evidence))
            command = [sys.executable, str(ROOT / "scripts/sdk_dependency_packages.py"), str(report)]
            run = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            result = json.loads(run.stdout)
            self.assertFalse(result["cache_authoritative"])
            self.assertEqual(result["inventory_sha256"], evidence["inventory_sha256"])
            records = {entry["path"]: entry for entry in result["files"]}
            owners = set(records[str(owned)]["path_owners"]) | set(records[str(owned)]["resolved_owners"])
            self.assertTrue(any(name.split(":")[0] == "dpkg" for name in owners))
            self.assertEqual(records[str(local)]["path_owners"], [])
            self.assertEqual(records[str(local)]["resolved_owners"], [])
            self.assertEqual(result["counts"]["unattributed"], 1)
            self.assertEqual(result["counts"]["attributed"], 1)
            self.assertEqual(result, json.loads(subprocess.check_output(command)))
            evidence["external_files"][0]["path"] = "/not/the/original/path"
            report.write_text(json.dumps(evidence))
            bad = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout, "")
            self.assertIn("inventory digest mismatch", bad.stderr)

    def test_exact_ownership_and_merged_usr_aliases(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        try:
            from sdk_dependency_packages import package_owners
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as tmp:
            info = Path(tmp)
            (info / "core:amd64.list").write_text("/bin/tool\n/usr/include/literal[1].h\n")
            (info / "core:i386.list").write_text("/usr/bin/tool\n")
            packages = {name: {"architecture": name.split(":")[1]} for name in
                        ("core:amd64", "core:i386", "missing:amd64")}
            owners, missing = package_owners(
                {"/usr/bin/tool", "/bin/tool", "/usr/include/literal[1].h", "/usr/include/literal1.h"},
                packages, info, {"/bin": "/usr/bin"})
            self.assertEqual(owners["/usr/bin/tool"], ["core:amd64", "core:i386"])
            self.assertEqual(owners["/bin/tool"], owners["/usr/bin/tool"])
            self.assertEqual(owners["/usr/include/literal[1].h"], ["core:amd64"])
            self.assertEqual(owners["/usr/include/literal1.h"], [])
            self.assertEqual(missing, ["missing:amd64"])

    def test_trace_observation_and_package_attribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root / "logs"
            logs.mkdir()
            scratch = root / "scratch"
            scratch.mkdir()
            ignored = scratch / "generated.h"
            ignored.write_text("generated")
            local = root / "external.h"
            local.write_text("external")
            (logs / "trace.123").write_text(
                f'openat(AT_FDCWD, "{local}", O_RDONLY) = 3<{local}>\n'
                f'openat(AT_FDCWD, "{ignored}", O_RDONLY) = 3<{ignored}>\n'
                'openat(AT_FDCWD, "/not-found", O_RDONLY) = -1 ENOENT (No such file or directory)\n'
                'execve("/usr/bin/dpkg-query", ["dpkg-query"], 0x1234) = 0\n'
                'execve("relative", ["relative"], 0x1234) = 0\n')
            result = subprocess.run([sys.executable, str(ROOT / "scripts/sdk_dependency_trace.py"),
                                     str(logs), "--exclude-root", str(scratch)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            evidence = json.loads(result.stdout)
            self.assertFalse(evidence["cache_authoritative"])
            self.assertEqual(evidence["skipped_paths"]["scratch"], 1)
            self.assertEqual({f["path"] for f in evidence["external_files"]}, {str(local), "/usr/bin/dpkg-query"})
            inventory = root / "trace.json"
            inventory.write_text(result.stdout)
            attributed = json.loads(subprocess.check_output([sys.executable,
                str(ROOT / "scripts/sdk_dependency_packages.py"), str(inventory)]))
            self.assertEqual(attributed["counts"]["attributed"], 1)
            self.assertEqual(attributed["counts"]["unattributed"], 1)

    def test_role_evidence_preserves_unknowns_and_negative_lookups(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root / "logs"
            logs.mkdir()
            scratch = root / "scratch"
            scratch.mkdir()
            path = root / "input.h"
            path.write_text("fixture")
            absent = root / "absent.h"
            (logs / "trace.123").write_text(
                f'openat(AT_FDCWD, "{path}", O_RDONLY) = 3<{path}>\n'
                'execve("/usr/bin/gcc", ["gcc"], 0x1) = 0\n'
                f'openat(AT_FDCWD, "{path}", O_RDONLY|O_CLOEXEC) = 3<{path}>\n'
                f'openat(AT_FDCWD, "{absent}", O_RDONLY) = -1 ENOENT (No such file or directory)\n'
                'execve("/usr/bin/pkg-config", ["pkg-config"], 0x1) = 0\n'
                f'openat(AT_FDCWD, "{path}", O_RDWR) = 3<{path}>\n'
                f'openat(AT_FDCWD, "{absent}", O_RDONLY) = -1 ENOTDIR (Not a directory)\n'
                'execve("relative", ["relative"], 0x1) = 0\n'
                f'openat(AT_FDCWD, "{path}", O_WRONLY) = 3<{path}>\n'
                'openat(AT_FDCWD, "relative.h", O_RDONLY) = -1 ENOENT (No such file or directory)\n')
            command = [sys.executable, str(ROOT / "scripts/sdk_dependency_trace.py"),
                       str(logs), "--exclude-root", str(scratch), "--roles"]
            run = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            result = json.loads(run.stdout)
            self.assertFalse(result["cache_authoritative"])
            observed = next(e for e in result["external_files"] if e["path"] == str(path))
            self.assertEqual(observed["open_roles"], {
                "compiler": ["read-only"], "discovery": ["read-write"],
                "unknown": ["read-only", "write-only"]})
            missing = result["negative_open_candidates"]
            self.assertEqual(len(missing), 1)
            self.assertEqual(missing[0]["path"], str(absent))
            self.assertEqual(missing[0]["roles"], {"compiler": ["ENOENT"], "discovery": ["ENOTDIR"]})
            self.assertEqual(result["role_counters"]["unresolved_negative_open"], 1)
            self.assertEqual(result, json.loads(subprocess.check_output(command)))

    @unittest.skipUnless(shutil.which("strace"), "strace unavailable")
    def test_new_search_candidate_changes_real_compiler_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            early, late, scratch, logs = (root / n for n in ("early", "late", "scratch", "logs"))
            for path in (early, late, scratch, logs):
                path.mkdir()
            source = scratch / "probe.c"
            source.write_text('#include <choice.h>\nint main(void){return CHOICE;}\n')
            original = late / "choice.h"
            original.write_text("#define CHOICE 7\n")
            executable = scratch / "probe"
            command = ["/usr/bin/gcc", "-I", str(early), "-I", str(late),
                       str(source), "-o", str(executable)]
            traced = subprocess.run(["strace", "-ff", "-qq", "-yy", "-s", "4096",
                                     "-e", "trace=open,openat,openat2,execve,execveat",
                                     "-o", str(logs / "trace"), *command], capture_output=True, text=True)
            self.assertEqual(traced.returncode, 0, traced.stderr)
            self.assertEqual(subprocess.run([str(executable)]).returncode, 7)
            result = subprocess.check_output([sys.executable, str(ROOT / "scripts/sdk_dependency_trace.py"),
                        str(logs), "--exclude-root", str(scratch), "--roles"])
            report = json.loads(result)
            self.assertIn(str(original), {e["path"] for e in report["external_files"]})
            candidate = early / "choice.h"
            self.assertIn(str(candidate), {e["path"] for e in report["negative_open_candidates"]})
            before = hashlib.sha256(original.read_bytes()).hexdigest()
            candidate.write_text("#define CHOICE 9\n")
            subprocess.run(command, check=True, capture_output=True)
            self.assertEqual(subprocess.run([str(executable)]).returncode, 9)
            self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), before)

    def test_unbuilt_or_non_ninja_directory_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = subprocess.run([sys.executable, str(SCRIPT), tmp], capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual(run.stdout, "")


if __name__ == "__main__":
    unittest.main()
