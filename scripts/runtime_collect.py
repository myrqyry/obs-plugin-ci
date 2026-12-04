"""Consolidate explicitly selected, trusted runtime evidence without executing modules."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

IDENTITY = ("module", "obs_version", "target", "archive_sha256", "libobs_sha256",
            "local_audit_engine_sha256", "mode", "plan_sha256", "expected_new_ids",
            "dependency_directories")
MODES = ("registry", "lifecycle", "repetition", "audio", "video", "resources")
KINDS = ("source", "input", "filter", "transition", "output", "encoder", "service")
OUTCOMES = ("success", "worker-rejected", "worker-exit", "signal-exit",
            "possible-signal-exit", "timeout", "incomplete-worker", "parent-rejected")


def read(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing regular file: {path.name}")
    with path.open("rb") as stream:
        raw = stream.read(limit+1)
    if len(raw) > limit:
        raise ValueError(f"Evidence size exceeded: {path.name}")
    return raw


def read_json(path):
    raw = read(path, 16*1024*1024)
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path.name}")
    return value, hashlib.sha256(raw).hexdigest()


def sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value)


def validate_case(case):
    if not isinstance(case, dict) or set(case) != {"name", *IDENTITY}:
        raise ValueError("Invalid case fields")
    for key in ("name", "module"):
        if not isinstance(case[key], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", case[key]):
            raise ValueError(f"Invalid case {key}")
    if case["target"] != "linux-x86_64" or case["obs_version"] not in ("32.2.0","33.0.3") or case["mode"] not in MODES:
        raise ValueError("Unsupported case target/version/mode")
    if not all(sha(case[k]) for k in ("archive_sha256","libobs_sha256","local_audit_engine_sha256")):
        raise ValueError("Invalid evidence digest")
    if not (case["plan_sha256"] is None if case["mode"] == "registry" else sha(case["plan_sha256"])):
        raise ValueError("Invalid mode plan digest")
    ids = case["expected_new_ids"]
    if not isinstance(ids, dict) or not ids or any(k not in KINDS or not isinstance(v,list) or not v
            or any(not isinstance(x,str) or not x.strip() or len(x)>512 for x in v)
            or v != sorted(set(v)) for k,v in ids.items()):
        raise ValueError("Invalid explicit registry expectations")
    deps = case["dependency_directories"]
    if not isinstance(deps,list) or any(not isinstance(v,str) or not v.startswith("/") for v in deps):
        raise ValueError("Invalid dependency directory identity")


def examine(path, case):
    if not path.exists() and not path.is_symlink():
        return {"status":"missing", "reason":"Expected case directory absent"}
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Expected real case directory")
    if not (path/"runtime-diagnostics.json").exists():
        if any(path.iterdir()):
            raise ValueError("Missing diagnostics for existing evidence")
        return {"status":"missing","reason":"No diagnostic evidence"}
    diag, digest = read_json(path/"runtime-diagnostics.json")
    if diag.get("schema") != 1 or diag.get("scope") != "isolated-worker-process-diagnostics":
        raise ValueError("Unsupported diagnostics schema")
    if any(key not in diag or diag[key] != case[key] for key in IDENTITY):
        raise ValueError("Diagnostic identity mismatch")
    log = read(path/"runtime.log",8*1024*1024)
    if hashlib.sha256(log).hexdigest() != diag.get("log_sha256") or len(log) != diag.get("log_bytes_retained"):
        raise ValueError("Log identity mismatch")
    observed = diag.get("log_bytes_observed")
    if type(observed) != int or observed < len(log) or diag.get("log_truncated") is not (observed > len(log)):
        raise ValueError("Invalid log observation")
    outcome = diag.get("outcome")
    if outcome not in OUTCOMES:
        raise ValueError("Unknown worker outcome")
    details = {"diagnostics_sha256":digest, "log_sha256":diag["log_sha256"],
               "outcome":outcome, "worker":diag.get("worker")}
    receipt_path = path/"runtime.json"
    if outcome != "success":
        if receipt_path.exists() or receipt_path.is_symlink():
            raise ValueError("Rejected run contains success receipt")
        return {"status":"rejected", **details}
    if diag.get("exit_code") != 0 or not isinstance(diag.get("worker"),dict) or diag["worker"].get("phase") != "complete" or diag["worker"].get("failure") is not None:
        raise ValueError("Incomplete successful worker")
    receipt, receipt_hash = read_json(receipt_path)
    if receipt.get("schema") != 1 or receipt.get("scope") != "isolated-libobs-module-initialization" or receipt.get("diagnostics_sha256") != digest:
        raise ValueError("Runtime receipt identity mismatch")
    for key in ("module","target","archive_sha256","libobs_sha256","local_audit_engine_sha256","dependency_directories"):
        if receipt.get(key) != case[key]:
            raise ValueError(f"Receipt identity mismatch: {key}")
    if receipt.get("libobs_version") != case["obs_version"]:
        raise ValueError("Runtime version mismatch")
    if any(receipt.get(k) is not True for k in ("module_opened","module_initialized","shutdown_completed")) or any(receipt.get(k) is not False for k in ("frontend_verified","rendering_verified","abi_certified")):
        raise ValueError("Invalid runtime scope or completion")
    registry = receipt["registry"]
    if registry.get("schema") != 1 or registry.get("expected_new_ids") != case["expected_new_ids"] or any(
            not set(ids) <= set(registry["added"].get(kind,[])) for kind,ids in case["expected_new_ids"].items()):
        raise ValueError("Missing required registry evidence")
    mode = case["mode"]
    sections = set(receipt) & {"lifecycle","audio","video","resources"}
    section = "lifecycle" if mode == "repetition" else mode
    if sections != (set() if mode == "registry" else {section}):
        raise ValueError("Unexpected probe sections")
    if mode != "registry":
        probe = receipt[section]
        expected_scope = {"lifecycle":"private-source-non-video-lifecycle",
                          "audio":"post-filter-source-audio-capture","video":"offscreen-source-video-rgba",
                          "resources":"explicit-module-resource-and-locale-lookup"}[section]
        if probe.get("schema") != 1 or probe.get("scope") != expected_scope or probe.get("plan_sha256") != case["plan_sha256"]:
            raise ValueError("Probe identity mismatch")
        if section == "lifecycle":
            if not probe.get("cases") or ("repetition" in probe) != (mode == "repetition"):
                raise ValueError("Incomplete lifecycle evidence")
            if mode == "repetition":
                rep = probe["repetition"]
                if rep.get("scope") != "process-wide-libobs-allocation-count-after-destroy-queue" or not rep.get("samples") or len(rep["samples"]) != rep.get("iterations") or rep.get("peak_growth",1) > rep["max_allocation_growth"]:
                    raise ValueError("Incomplete repetition evidence")
        elif section == "resources":
            if not isinstance(probe.get("locale"),str) or any(not isinstance(probe.get(k),dict) for k in ("files","strings")) or any(not isinstance(probe.get(k),list) for k in ("missing_files","missing_keys")) or not sum(len(probe[k]) for k in ("files","strings","missing_files","missing_keys")):
                raise ValueError("Incomplete resource observations")
        elif set(probe.get("stages",{})) != {"baseline","filtered","detached"}:
            raise ValueError("Incomplete media stages")
    return {"status":"passed", **details, "runtime_sha256":receipt_hash}


def collect(manifest, root):
    if not isinstance(manifest,dict) or set(manifest) != {"schema","cases"} or manifest["schema"] != 1 or not isinstance(manifest["cases"],list) or not 1 <= len(manifest["cases"]) <= 128:
        raise ValueError("Expected schema-1 manifest with 1–128 cases")
    names = set()
    for case in manifest["cases"]:
        validate_case(case)
        name = case["name"].casefold()
        if name in names:
            raise ValueError("Duplicate case name")
        names.add(name)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected real evidence root")
    results = []
    for case in manifest["cases"]:
        try:
            result = examine(root/case["name"],case)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            result = {"status":"invalid","reason":str(exc)[:4096]}
        results.append({"expected":case, **result})
    counts = {k:sum(x["status"] == k for x in results) for k in ("passed","rejected","missing","invalid")}
    return {"schema":1,"scope":"explicit-runtime-evidence-collection",
            "runtime_qualified":False,"all_required_passed":counts["passed"] == len(results),
            "counts":counts,"cases":results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,required=True)
    parser.add_argument("--evidence",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    try:
        manifest, manifest_hash = read_json(args.manifest)
        report = collect(manifest,args.evidence)
        report["manifest_sha256"] = manifest_hash
        with args.output.open("x",encoding="utf-8") as stream:
            json.dump(report,stream,indent=2)
            stream.write("\n")
        print(json.dumps(report["counts"]))
        return 0 if report["all_required_passed"] else 2
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(f"Runtime collection: {exc}",file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
