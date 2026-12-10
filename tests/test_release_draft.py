"""Release promotion policy and exact byte handling (no network mutation)."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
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

if __name__=="__main__":
    unittest.main()
