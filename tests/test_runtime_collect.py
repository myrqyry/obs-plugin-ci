"""Runtime report consolidation must never silently substitute evidence."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from runtime_collect import collect

def write(path, data):
    path.write_text(json.dumps(data))
    return hashlib.sha256(path.read_bytes()).hexdigest()

class Collector(unittest.TestCase):
    def test_complete_missing_rejected_and_wrong_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            identity = dict(module="probe", obs_version="32.2.0", target="linux-x86_64",
                            archive_sha256="a"*64, libobs_sha256="b"*64,
                            local_audit_engine_sha256="c"*64, mode="registry",
                            plan_sha256=None, expected_new_ids={"input":["probe"]},
                            dependency_directories=[])
            case = {"name":"registry", **identity}
            manifest = {"schema":1,"cases":[case, {**case,"name":"absent"}]}
            p = root / "registry"
            p.mkdir()
            log = p / "runtime.log"
            log.write_bytes(b"info: test\n")
            diag = dict(schema=1, scope="isolated-worker-process-diagnostics", **identity,
                        outcome="success", exit_code=0, worker={"phase":"complete","failure":None},
                        log_sha256=hashlib.sha256(log.read_bytes()).hexdigest(),
                        log_bytes_retained=log.stat().st_size, log_bytes_observed=log.stat().st_size,
                        log_truncated=False)
            d = p / "runtime-diagnostics.json"
            receipt = dict(schema=1, scope="isolated-libobs-module-initialization", module="probe",
                           libobs_version="32.2.0", target="linux-x86_64", archive_sha256="a"*64,
                           libobs_sha256="b"*64, local_audit_engine_sha256="c"*64,
                           dependency_directories=[], module_opened=True, module_initialized=True,
                           shutdown_completed=True, frontend_verified=False, rendering_verified=False,
                           abi_certified=False,
                           registry={"schema":1,"expected_new_ids":{"input":["probe"]},
                                     "added":{"input":["probe"]}})
            def save():
                receipt["diagnostics_sha256"] = write(d, diag)
                write(p / "runtime.json", receipt)
            save()
            report = collect(manifest, root)
            self.assertFalse(report["all_required_passed"])
            self.assertEqual([x["status"] for x in report["cases"]], ["passed","missing"])
            manifest["cases"].pop()
            self.assertTrue(collect(manifest,root)["all_required_passed"])
            self.assertFalse(collect(manifest,root)["runtime_qualified"])
            log.write_bytes(b"changed")
            self.assertEqual(collect(manifest,root)["cases"][0]["status"],"invalid")
            log.write_bytes(b"info: test\n")
            diag["archive_sha256"]="d"*64
            save()
            self.assertEqual(collect(manifest,root)["cases"][0]["status"],"invalid")
            diag["archive_sha256"]="a"*64
            diag.update(outcome="worker-rejected",exit_code=1,worker={"phase":"shutdown","failure":{"phase":"registry","message":"missing"}})
            (p/"runtime.json").unlink()
            write(d,diag)
            result=collect(manifest,root)
            self.assertEqual(result["cases"][0]["status"],"rejected")
            self.assertFalse(result["all_required_passed"])
            write(p/"runtime.json",receipt)
            self.assertEqual(collect(manifest,root)["cases"][0]["status"],"invalid")
            with self.assertRaises(ValueError):
                collect({"schema":1,"cases":[case,case]},root)

if __name__=="__main__":
    unittest.main()
