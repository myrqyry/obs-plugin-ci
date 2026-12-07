"""A successful load is not sufficient if a candidate loses registrations."""
import hashlib
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from runtime_canary import compare
from runtime_collect import IDENTITY, KINDS

class Canary(unittest.TestCase):
    def test_loss_flags_additions_and_evidence_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            identity = dict(module="probe", target="linux-x86_64", obs_version="32.2.0",
                            libobs_sha256="b"*64, local_audit_engine_sha256="c"*64,
                            mode="registry", plan_sha256=None, expected_new_ids={"filter":["keep"]},
                            dependency_directories=[])
            cases = [dict(name=name, archive_sha256=digest*64, **identity)
                     for name,digest in (("baseline","a"),("candidate","d"))]
            def evidence(case, ids, flags=1):
                p=root/case["name"]
                p.mkdir(exist_ok=True)
                log=b"initialized\n"
                (p/"runtime.log").write_bytes(log)
                diag=dict(schema=1,scope="isolated-worker-process-diagnostics",**{
                    k:v for k,v in case.items() if k!="name"},outcome="success",exit_code=0,
                    worker={"phase":"complete","failure":None},
                    log_sha256=hashlib.sha256(log).hexdigest(),log_bytes_retained=len(log),
                    log_bytes_observed=len(log),log_truncated=False)
                raw=json.dumps(diag).encode()
                (p/"runtime-diagnostics.json").write_bytes(raw)
                before={k:[] for k in KINDS}
                added={**before,"source":sorted(ids),"filter":sorted(ids)}
                registry=dict(schema=1,expected_new_ids=case["expected_new_ids"],before=before,
                              after=added,added=added,source_metadata=[
                                  dict(id=i,output_flags=flags if i=="keep" else 1,kinds=["filter"],display_name=i)
                                  for i in sorted(ids)])
                receipt=dict(schema=1,scope="isolated-libobs-module-initialization",
                    module=case["module"],target=case["target"],libobs_version=case["obs_version"],
                    archive_sha256=case["archive_sha256"],libobs_sha256=case["libobs_sha256"],
                    local_audit_engine_sha256=case["local_audit_engine_sha256"],
                    dependency_directories=[],diagnostics_sha256=hashlib.sha256(raw).hexdigest(),
                    module_opened=True,module_initialized=True,shutdown_completed=True,
                    frontend_verified=False,rendering_verified=False,abi_certified=False,
                    registered_source_ids=added["source"],registry=registry)
                (p/"runtime.json").write_text(json.dumps(receipt))
            manifest={"schema":1,"baseline":cases[0],"candidate":cases[1]}
            evidence(cases[0],["keep","old"])
            evidence(cases[1],["keep","old","new"])
            result=compare(manifest,root)
            self.assertTrue(result["passed"])
            self.assertEqual(result["added"]["filter"],["new"])
            evidence(cases[1],["keep"])
            result=compare(manifest,root)
            self.assertFalse(result["passed"])
            self.assertEqual(result["removed"]["filter"],["old"])
            evidence(cases[1],["keep","old"],flags=2)
            result=compare(manifest,root)
            self.assertFalse(result["passed"])
            self.assertEqual(result["changed_flags"],[{"id":"keep","baseline":1,"candidate":2}])
            (root/"candidate/runtime.log").write_bytes(b"changed")
            self.assertFalse(compare(manifest,root)["passed"])
            with self.assertRaises(ValueError):
                compare({**manifest,"candidate":{**cases[1],"libobs_sha256":"e"*64}},root)
    @unittest.skipUnless(os.getenv("OBS_CI_REGISTRY_SDK") and sys.platform=="linux",
                         "explicit real Linux OBS SDK required")
    def test_two_successful_loads_with_a_lost_output(self):
        repo=Path(__file__).resolve().parents[1]
        sdk=Path(os.environ["OBS_CI_REGISTRY_SDK"]).resolve()
        engine=repo/"target/debug/obs-ci"
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            manifest={"schema":1}
            for role in ("baseline","candidate"):
                stage=root/(role+"-stage")
                binary=stage/"registry/bin/64bit/registry.so"
                binary.parent.mkdir(parents=True)
                source=root/(role+".c")
                original=(repo/"fixtures/runtime-registry.c").read_text()
                if role=="candidate":
                    self.assertEqual(original.count("obs_register_output(&output);"),1)
                    original=original.replace("obs_register_output(&output);","(void)output;")
                source.write_text(original)
                subprocess.run(["cc","-shared","-fPIC","-I",str(sdk/"include/obs"),
                    "-I",str(sdk/"include"),str(source),"-L",str(sdk/"lib"),"-lobs",
                    "-o",str(binary)],check=True)
                archive=root/(role+"-package")/"registry.tar.gz"
                subprocess.run([str(engine),"pack","--stage",str(stage),"--output",
                    str(archive.parent),"--archive-name",archive.name],check=True,capture_output=True)
                receipt=json.loads(subprocess.check_output([str(engine),"inspect-module",str(archive),
                    "--module","registry","--target","linux-x86_64","--obs-version","32.2.0"]))
                qualification=root/(role+"-qualification.json")
                qualification.write_text(json.dumps({"schema":1,"scope":"downloaded-package-static-audit",
                    "module":"registry","modules":[{"target":"linux-x86_64","obs_layout":"32.2.0","receipt":receipt}]}))
                run=subprocess.run([sys.executable,str(repo/"scripts/runtime_smoke.py"),
                    "--archive",str(archive),"--qualification",str(qualification),"--engine",str(engine),
                    "--libobs",str(sdk/"lib/libobs.so"),"--module","registry","--obs-version","32.2.0",
                    "--registry-id","input=registry_input","--output",str(root/role)],
                    capture_output=True,text=True)
                self.assertEqual(run.returncode,0,run.stderr)
                diag=json.loads((root/role/"runtime-diagnostics.json").read_text())
                manifest[role]={"name":role,**{k:diag[k] for k in IDENTITY}}
            report=compare(manifest,root)
            self.assertEqual([x["status"] for x in report["cases"].values()],["passed","passed"])
            self.assertFalse(report["passed"])
            self.assertEqual(report["removed"]["output"],["registry_output"])
            self.assertFalse(report["runtime_qualified"])

if __name__=="__main__":
    unittest.main()
