"""Release promotion policy and exact byte handling (no network mutation)."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release_draft
from release_draft import validate_run, select_packages, unpack_artifact, validate_version

SHA = "a" * 40
PIN = "b" * 40
REPO = "myrqyry/example"
RUN = {"id": 123, "run_attempt": 2, "head_sha": SHA, "head_branch": "main",
       "event": "push", "status": "completed", "conclusion": "success",
       "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO},
       "path": ".github/workflows/ci.yml",
       "referenced_workflows": [{"path": "myrqyry/obs-plugin-ci/.github/workflows/build.yml@" + PIN, "sha": PIN}]}

class ReleaseDraft(unittest.TestCase):
    def test_run_identity(self):
        validate_run(RUN, REPO, 123, 2, SHA, PIN)
        for key, bad in [("id", 124), ("run_attempt", 1), ("event", "pull_request"),
                         ("head_branch", "experiment"), ("conclusion", "failure"),
                         ("head_sha", "c"*40), ("referenced_workflows", [])]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_run(dict(RUN, **{key:bad}), REPO, 123, 2, SHA, PIN)

    def test_version_matches_source(self):
        validate_version("0.1.0", "project(example VERSION 0.1.0 LANGUAGES CXX)")
        for bad in ["v0.1.0", "0.2.0", "0.1.0/../foo", "00.1.0"]:
            with self.assertRaises(ValueError):
                validate_version(bad, "project(example VERSION 0.1.0)")

    def test_template_version_requires_exact_metadata_and_bootstrap(self):
        cmake = 'include("${CMAKE_CURRENT_SOURCE_DIR}/cmake/common/bootstrap.cmake" NO_POLICY_SCOPE)\nproject(${_name} VERSION ${_version})'
        bootstrap = 'file(READ "${CMAKE_CURRENT_SOURCE_DIR}/buildspec.json" buildspec)\nstring(JSON _name GET ${buildspec} name)\nstring(JSON _version GET ${buildspec} version)'
        validate_version("0.5.0", cmake, '{"name":"example","version":"0.5.0"}', bootstrap, "example")
        for metadata, code in [('{"name":"example","version":"0.6.0"}',bootstrap),
                               ('{"name":"other","version":"0.5.0"}',bootstrap),
                               ('{"name":"example","version":"0.5.0","version":"0.5.0"}',bootstrap),
                               ('{"name":"example","version":"0.5.0"}',"")]:
            with self.assertRaises(ValueError):
                validate_version("0.5.0",cmake,metadata,code,"example")

    def test_explicit_alternative_workflow(self):
        alt = dict(RUN, path=".github/workflows/obs33-compatibility.yml")
        validate_run(alt, REPO, 123, 2, SHA, PIN, "obs33-compatibility.yml")
        with self.assertRaises(ValueError):
            validate_run(alt, REPO, 123, 2, SHA, PIN)
        with self.assertRaises(ValueError):
            validate_run(dict(RUN,path=".github/workflows/../ci.yml"), REPO, 123, 2, SHA, PIN, "../ci.yml")

    def test_master_and_timeline_workflow_are_explicit(self):
        validate_run(dict(RUN, head_branch="master"), REPO, 123, 2, SHA, PIN, "ci.yml", "master")
        with self.assertRaises(ValueError):
            validate_run(RUN, REPO, 123, 2, SHA, PIN, "ci.yml", "master")
        with self.assertRaises(ValueError):
            validate_run(dict(RUN, head_branch="experiment"), REPO, 123, 2, SHA, PIN, "ci.yml", "experiment")
        validate_run(dict(RUN,path=".github/workflows/shared-ci.yml"), REPO, 123, 2, SHA, PIN, "shared-ci.yml")

    def test_retry_selection_no_fallback(self):
        def item(name, expired=False, ident=1):
            return {"name":name, "id":ident, "expired":expired, "digest":"sha256:"+"a"*64}
        a=item("example-linux-x86_64-obs32.2.0-test")
        b=item(a["name"]+"-attempt-2",ident=2)
        self.assertEqual(select_packages([a,b],[a["name"]],2)[0],b)
        for bad in [[a,dict(b,expired=True)], [a,b,b], [a,dict(b,name=a["name"]+"-attempt-3")], []]:
            with self.assertRaises(ValueError):
                select_packages(bad,[a["name"]],2)

    def test_artifact_wrapper_exact_digest_and_members(self):
        def packed(names):
            stream=io.BytesIO()
            with zipfile.ZipFile(stream,"w") as z:
                for name in names:z.writestr(name,b"abc")
            return stream.getvalue()
        data=packed(["package.zip","SHA256SUMS"])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            digest="sha256:"+hashlib.sha256(data).hexdigest()
            unpack_artifact(data,digest,root/"good",["package.zip","SHA256SUMS"])
            self.assertEqual((root/"good/package.zip").read_bytes(),b"abc")
            with self.assertRaises(ValueError):
                unpack_artifact(data,"sha256:"+"0"*64,root/"wrong",["package.zip","SHA256SUMS"])
            bad=packed(["package.zip","../escape"])
            with self.assertRaises(ValueError):
                unpack_artifact(bad,"sha256:"+hashlib.sha256(bad).hexdigest(),root/"bad",["package.zip","SHA256SUMS"])
            self.assertFalse((root/"escape").exists())

    def _mock_source(self, hook_code, package_name=""):
        workflow = (
            "jobs:\n"
            "  build:\n"
            f"    uses: myrqyry/obs-plugin-ci/.github/workflows/build.yml@{PIN}\n"
            "    with:\n"
            f"      engine-revision: {PIN}\n"
            "      module: example\n"
            "      driver: caller\n"
            "      profile: full\n"
            '      source-package: "true"\n'
            '      verify-source-payload: "true"\n'
            f'      package-name: "{package_name}"\n'
            "      minimum-tests: 1\n"
        )
        files = {
            "CMakeLists.txt": "project(example VERSION 0.1.0)",
            ".github/workflows/ci.yml": workflow,
            ".github/scripts/ci-native.py": hook_code,
        }
        def fake_api(path):
            if path.endswith("/actions/runs/123"):
                return RUN
            if path == f"repos/{REPO}":
                return {"default_branch": "main"}
            if "/compare/" in path:
                return {"status": "identical"}
            raise AssertionError(f"Unexpected api path: {path}")
        def fake_content(repo, revision, name):
            return files[name]
        return fake_api, fake_content

    def test_empty_package_name_falls_back_to_module(self):
        fake_api, fake_content = self._mock_source("", package_name="")
        with tempfile.TemporaryDirectory() as tmp:
            engine = Path(tmp) / "obs-ci"
            engine.write_bytes(b"engine")
            args = SimpleNamespace(
                repo=REPO, module="example", version="0.1.0", revision=SHA,
                build_pin=PIN, run_id=123, attempt=2, engine=engine,
                output=Path(tmp) / "out", branch="main",
                build_workflow="ci.yml", license_reviewed=False,
            )
            with mock.patch.object(release_draft, "api", side_effect=fake_api), \
                 mock.patch.object(release_draft, "content", side_effect=fake_content), \
                 mock.patch.object(release_draft, "engine_call", return_value={"include": []}) as mocked_plan:
                with self.assertRaisesRegex(ValueError, "Unexpected full release matrix"):
                    release_draft.prepare(args)
            call_args = mocked_plan.call_args.args
            idx = call_args.index("--package-name")
            self.assertEqual(call_args[idx + 1], "example")

    def test_invalid_hook_syntax_exits_with_error_message(self):
        fake_api, fake_content = self._mock_source("FLAT_LINUX_LEGACY = (\n")
        with tempfile.TemporaryDirectory() as tmp:
            engine = Path(tmp) / "obs-ci"
            engine.write_bytes(b"engine")
            argv = [
                "release_draft.py", "--repo", REPO, "--module", "example",
                "--version", "0.1.0", "--revision", SHA, "--build-pin", PIN,
                "--run-id", "123", "--attempt", "2",
                "--engine", str(engine), "--output", str(Path(tmp) / "out"),
            ]
            stderr = io.StringIO()
            with mock.patch.object(sys, "argv", argv), \
                 mock.patch.object(release_draft, "api", side_effect=fake_api), \
                 mock.patch.object(release_draft, "content", side_effect=fake_content), \
                 contextlib.redirect_stderr(stderr):
                code = release_draft.main()
            self.assertEqual(code, 1)
            self.assertIn("Release draft failed:", stderr.getvalue())
            self.assertNotIn("Traceback", stderr.getvalue())

if __name__=="__main__":
    unittest.main()
