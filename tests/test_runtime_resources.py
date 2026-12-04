"""Real packaged asset and locale resolution."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from runtime_resources import load_resource_plan, snapshot_resources, verify_packaged_resources
from runtime_collect import collect


class Resources(unittest.TestCase):
    def test_plan(self):
        good = {"schema":1,"locale":"es-ES","files":{"locale/en-US.ini":"a"*64},
                "strings":{"Title":"Hola"},"missing_files":["absent.txt"],"missing_keys":["Absent"]}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"plan.json"
            for bad in ({**good,"files":{"../outside":"a"*64}},
                        {**good,"files":{"a//b":"a"*64}},
                        {**good,"files":{"C:/x":"a"*64}},
                        {**good,"files":{"asset":"x"}},
                        {**good,"missing_files":["locale/en-US.ini"]},
                        {**good,"missing_keys":["Title"]},
                        {**good,"locale":"../../en-US"}):
                p.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    load_resource_plan(p)
            p.write_text(json.dumps(good))
            self.assertEqual(load_resource_plan(p),good)

    def test_package_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp)
            (r/"asset.txt").write_bytes(b"original")
            expected=hashlib.sha256(b"original").hexdigest()
            plan={"files":{"asset.txt":expected},"missing_files":["absent.txt"]}
            before=snapshot_resources(r,plan)
            verify_packaged_resources(before, r, plan)
            (r/"asset.txt").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                verify_packaged_resources(before,r,plan)
            with self.assertRaises(ValueError):
                verify_packaged_resources(snapshot_resources(r,plan),r,plan)
            (r/"asset.txt").write_bytes(b"original")
            (r/"absent.txt").write_bytes(b"unexpected")
            with self.assertRaises(ValueError):
                verify_packaged_resources(before,r,plan)

    @unittest.skipUnless(os.getenv("OBS_CI_REGISTRY_SDK") and sys.platform=="linux",
                         "explicit real Linux OBS SDK required")
    def test_real_module(self):
        sdk = Path(os.environ["OBS_CI_REGISTRY_SDK"]).resolve()
        engine = ROOT/"target/debug/obs-ci"
        def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp)
            stage = r/"stage/resources"
            binary = stage/"bin/64bit/resources.so"
            binary.parent.mkdir(parents=True)
            data = stage/"data"
            (data/"locale").mkdir(parents=True)
            (data/"locale/en-US.ini").write_text('Title="Hello"\nFallback="Default only"\n')
            (data/"locale/es-ES.ini").write_text('Title="Hola"\n')
            (data/"payload.txt").write_bytes(b"packaged resource\n")
            src = r/"fixture.c"
            src.write_text('#include <obs-module.h>\nOBS_DECLARE_MODULE()\nOBS_MODULE_USE_DEFAULT_LOCALE("resources","en-US")\nstatic const char *name(void *p){(void)p;return obs_module_text("Title");}\nstatic void *create(obs_data_t *d,obs_source_t *s){(void)d;return s;}\nstatic void destroy(void *p){(void)p;}\nbool obs_module_load(void){struct obs_source_info i={.id="resource_probe",.type=OBS_SOURCE_TYPE_INPUT,.output_flags=OBS_SOURCE_AUDIO,.get_name=name,.create=create,.destroy=destroy};obs_register_source(&i);return true;}\n')
            subprocess.run(["cc","-shared","-fPIC","-I",str(sdk/"include/obs"),str(src),"-L",str(sdk/"lib"),"-lobs","-o",str(binary)],check=True)
            a=r/"package/resources-test.tar.gz"
            subprocess.run([str(engine),"pack","--stage",str(stage.parent),"--output",str(a.parent),"--archive-name",a.name],check=True,capture_output=True)
            receipt=json.loads(subprocess.check_output([str(engine),"inspect-module",str(a),"--module","resources","--target","linux-x86_64","--obs-version","32.2.0"]))
            q=r/"qualification.json"
            q.write_text(json.dumps({"schema":1,"scope":"downloaded-package-static-audit","module":"resources","modules":[{"target":"linux-x86_64","obs_layout":"32.2.0","receipt":receipt}]}))
            plan={"schema":1,"locale":"es-ES","files":{n:digest(data/n) for n in ("locale/en-US.ini","locale/es-ES.ini","payload.txt")},
                  "strings":{"Title":"Hola","Fallback":"Default only"},"missing_files":["absent.txt"],"missing_keys":["Absent"]}
            p=r/"plan.json"
            cmd=[sys.executable,str(ROOT/"scripts/runtime_smoke.py"),"--archive",str(a),"--qualification",str(q),"--engine",str(engine),"--libobs",str(sdk/"lib/libobs.so"),"--module","resources","--obs-version","32.2.0","--registry-id","input=resource_probe","--resource-plan",str(p)]
            p.write_text(json.dumps(plan))
            result=subprocess.run([*cmd,"--output",str(r/"good")],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            report=json.loads((r/"good/runtime.json").read_text())["resources"]
            self.assertEqual(report["strings"],plan["strings"])
            self.assertEqual(report["locale"],"es-ES")
            self.assertEqual({k:v["sha256"] for k,v in report["files"].items()},plan["files"])
            case=dict(name="good",module="resources",obs_version="32.2.0",target="linux-x86_64",archive_sha256=digest(a),libobs_sha256=digest(sdk/"lib/libobs.so"),local_audit_engine_sha256=digest(engine),mode="resources",plan_sha256=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest(),expected_new_ids={"input":["resource_probe"]},dependency_directories=[])
            self.assertTrue(collect({"schema":1,"cases":[case]},r)["all_required_passed"])
            for i,bad in enumerate(({**plan,"strings":{"Title":"Wrong"}},{**plan,"files":{"payload.txt":"a"*64}},{**plan,"missing_files":["payload.txt"],"files":{}},{**plan,"missing_keys":["Title"],"strings":{}})):
                p.write_text(json.dumps(bad))
                out=r/f"bad-{i}"
                result=subprocess.run([*cmd,"--output",str(out)],capture_output=True,text=True)
                self.assertNotEqual(result.returncode,0)
                self.assertFalse((out/"runtime.json").exists())
                self.assertEqual(json.loads((out/"runtime-diagnostics.json").read_text())["outcome"],"worker-rejected")


if __name__=="__main__":
    unittest.main()
