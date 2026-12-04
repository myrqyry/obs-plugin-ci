"""Compare the Rust CLI with the currently authoritative workflow scripts."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
import warnings
import zipfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "target" / "debug" / ("obs-ci.exe" if os.name == "nt" else "obs-ci")
WORKFLOW = yaml.load((ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8"),
                     Loader=yaml.BaseLoader)


def python_step(step, env):
    # Execute the same embedded Python, using this interpreter on every OS.
    code = step["run"].split("<<'PYTHON'\n", 1)[1].rsplit("\nPYTHON", 1)[0]
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True)


class Parity(unittest.TestCase):
    def test_planner(self):
        step = WORKFLOW["jobs"]["plan"]["steps"][0]
        cases = [(p, d, s, "example", "public-name", "9")
                 for p in ("full", "linux-obs32", "linux")
                 for d, s in (("native", False), ("caller", False), ("caller", True))]
        cases += [
            ("unknown", "native", False, "example", "example", "1"),
            ("full", "unknown", False, "example", "example", "1"),
            ("full", "native", True, "example", "example", "1"),
            ("full", "native", False, "../bad", "example", "1"),
            ("full", "native", False, "example", "bad/name", "1"),
            ("full", "native", False, "example", "example", "0"),
            ("full", "native", False, "example", "example", "01"),
            ("full", "native", False, "example", "example", "1.5"),
        ]
        for profile, driver, source, module, public, minimum in cases:
            with self.subTest(case=(profile, driver, source, module, public, minimum)):
                with tempfile.TemporaryDirectory() as temp:
                    output = Path(temp) / "output"
                    env = {**os.environ, "PROFILE": profile, "DRIVER": driver,
                           "SOURCE_PACKAGE": str(source).lower(), "MODULE": module,
                           "PUBLIC_NAME": public, "MINIMUM_TESTS": minimum,
                           "GITHUB_OUTPUT": str(output)}
                    py = python_step(step, env)
                    args = [str(EXE), "plan", "--module", module, "--package-name", public,
                            "--minimum-tests", minimum, "--profile", profile, "--driver", driver]
                    if source:
                        args.append("--source-package")
                    rust = subprocess.run(args, capture_output=True)
                    self.assertEqual(py.returncode == 0, rust.returncode == 0, rust.stderr)
                    if py.returncode == 0:
                        expected = json.loads(output.read_text(encoding="utf-8").splitlines()[0].split("=", 1)[1])
                        selected = False
                        for row in expected["include"]:
                            row["emit_source"] = source and not selected and row["target"] == "linux-x86_64"
                            selected = selected or row["emit_source"]
                        self.assertEqual(expected, json.loads(rust.stdout))

    def test_filtered_planner_matches_rust(self):
        step = WORKFLOW["jobs"]["plan"]["steps"][0]
        cases = [
            ("full", "linux-x86_64,windows-x64,macos-x86_64", "", False),
            ("full", "windows-x64,macos-arm64", "33.0.3", False),
            ("full", "linux-x86_64,macos-x86_64", "32.2.0", True),
            ("linux", "", "33.0.3", False),
            ("linux-obs32", "linux-x86_64", "33.0.3", False),
            ("full", "linux-x86_64,linux-x86_64", "", False),
            ("full", "windows-x64,", "", False),
            ("full", "", "32.2.0,33.0.3", True),
        ]
        for profile, targets, versions, source in cases:
            with self.subTest(profile=profile, targets=targets, versions=versions, source=source):
                with tempfile.TemporaryDirectory() as temp:
                    output = Path(temp) / "output"
                    env = {**os.environ, "PROFILE": profile, "DRIVER": "caller",
                           "SOURCE_PACKAGE": str(source).lower(), "MODULE": "example",
                           "PUBLIC_NAME": "example", "MINIMUM_TESTS": "1",
                           "ENGINE_REVISION": "a" * 40, "TARGETS": targets,
                           "OBS_VERSIONS": versions, "GITHUB_OUTPUT": str(output)}
                    py = python_step(step, env)
                    args = [str(EXE), "plan", "--module", "example",
                            "--minimum-tests", "1", "--profile", profile, "--driver", "caller"]
                    if targets:
                        args += ["--targets", targets]
                    if versions:
                        args += ["--obs-versions", versions]
                    if source:
                        args.append("--source-package")
                    rust = subprocess.run(args, capture_output=True)
                    self.assertEqual(py.returncode == 0, rust.returncode == 0, rust.stderr)
                    if py.returncode == 0:
                        values = dict(line.split("=", 1) for line in output.read_text().splitlines())
                        rows = json.loads(rust.stdout)["include"]
                        expected = [{k: v for k, v in r.items() if k != "emit_source"} for r in rows]
                        self.assertEqual(json.loads(values["matrix"])["include"], expected)
                        self.assertEqual({r["target"] for r in json.loads(values["engines"])["include"]},
                                         {r["target"] for r in expected})

    def test_binary_archive_gates(self):
        step = next(s for s in WORKFLOW["jobs"]["build"]["steps"]
                    if s.get("name") == "Verify artifact handoff")
        cases = [
            ("valid", ["example/module"], True),
            ("empty", [], False),
            ("duplicate", ["example/a", "example/a"], False),
            ("case", ["example/File", "example/file"], False),
            ("unicode case", ["example/Straße", "example/STRASSE"], False),
            ("parent", ["example/../escape"], False),
            ("absolute", ["/outside"], False),
            ("drive", ["C:/outside"], False),
            ("separator", ["example//file"], False),
            ("git", ["example/.git/config"], False),
            ("file parent", ["example", "example/file"], False),
            ("truncated", ["example/module"], False),
        ]
        for extension in ("zip", "tar.gz"):
            for label, names, accepted in cases:
                with self.subTest(extension=extension, case=label):
                    with tempfile.TemporaryDirectory() as temp:
                        work = Path(temp) / "plugin-ci"
                        work.mkdir()
                        archive = work / ("example-test." + extension)
                        if extension == "zip":
                            with warnings.catch_warnings():
                                warnings.simplefilter("ignore", UserWarning)
                                with zipfile.ZipFile(archive, "w") as package:
                                    for name in names:
                                        package.writestr(name, b"module")
                        else:
                            with tarfile.open(archive, "w:gz") as package:
                                for name in names:
                                    entry = tarfile.TarInfo(name)
                                    entry.size = 6
                                    package.addfile(entry, io.BytesIO(b"module"))
                        if label == "truncated":
                            archive.write_bytes(archive.read_bytes()[:-8])
                        original = archive.read_bytes()
                        manifest = work / "SHA256SUMS"
                        manifest.write_text(hashlib.sha256(original).hexdigest()
                                            + "  " + archive.name + "\n", encoding="utf-8")
                        env = {**os.environ, "RUNNER_TEMP": temp, "ARCHIVE": archive.name,
                               "PUBLIC_ARCHIVE": archive.name, "GITHUB_STEP_SUMMARY": ""}
                        py = python_step(step, env)
                        rust = subprocess.run([str(EXE), "audit", str(archive)], capture_output=True)
                        self.assertEqual(py.returncode == 0, accepted, py.stderr)
                        self.assertEqual(rust.returncode == 0, accepted, rust.stderr)
                        self.assertEqual(archive.read_bytes(), original)

    def test_streamed_zip_data_descriptor_remains_supported(self):
        class NonSeekable(io.BytesIO):
            def seek(self, *args):
                raise io.UnsupportedOperation("not seekable")
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "streamed.zip"
            stream = NonSeekable()
            with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("example/module", b"valid payload")
            content = stream.getvalue()
            target.write_bytes(content)
            manifest = target.parent / "SHA256SUMS"
            manifest.write_text(hashlib.sha256(content).hexdigest() + "  " + target.name + "\n", encoding="utf-8")
            result = subprocess.run([str(EXE), "audit", str(target)], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest.write_bytes(b"x" * 5000)
            rejected = subprocess.run([str(EXE), "audit", str(target)], capture_output=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn(b"manifest size limit", rejected.stderr)

    def test_git_style_source_metadata(self):
        for headers, accepted in [
            ({"comment": "1dbe750f5551046837165fc920138e442842083a"}, True),
            ({"path": "../outside"}, False),
        ]:
            with self.subTest(headers=headers):
                with tempfile.TemporaryDirectory() as temp:
                    source = Path(temp) / "example-source.tar.gz"
                    with tarfile.open(source, "w:gz", format=tarfile.PAX_FORMAT,
                                      pax_headers=headers) as package:
                        for name, content in [("example/COPYING", b"license"),
                                              ("example/main.c", b"code")]:
                            entry = tarfile.TarInfo(name)
                            entry.size = len(content)
                            package.addfile(entry, io.BytesIO(content))
                    (source.parent / "SHA256SUMS").write_text(
                        hashlib.sha256(source.read_bytes()).hexdigest() + "  " + source.name + "\n",
                        encoding="utf-8")
                    (source.parent / "PAYLOAD-SHA256SUMS").write_text(
                        "a" * 64 + "  example/bin/plugin.so\n", encoding="utf-8")
                    result = subprocess.run([str(EXE), "audit-source", str(source)], capture_output=True)
                    self.assertEqual(result.returncode == 0, accepted, result.stderr)
                    if accepted:
                        self.assertFalse(json.loads(result.stdout)["payload_verified"])


if __name__ == "__main__":
    unittest.main()
