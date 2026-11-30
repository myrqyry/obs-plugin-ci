"""Convert observed CI run metadata and optional static receipt to a Loam v1 import.

The result is a mergeable work record, not a live sync or an attestation.
The input files remain untouched; the command makes no network requests.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

from run_report import report


def positive(value):
    return type(value) is int and value > 0


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def validate_qualification(receipt, repository, run):
    if not isinstance(receipt, dict) or receipt.get("schema") != 1 or receipt.get("scope") != "downloaded-package-static-audit":
        raise ValueError("Unsupported qualification report")
    if (receipt.get("declared_caller_repository") != repository
            or receipt.get("declared_run_id") != str(run["databaseId"])
            or receipt.get("declared_run_attempt") != run["attempt"]
            or receipt.get("declared_caller_revision") != run["headSha"]):
        raise ValueError("Qualification identity does not match this run and attempt")
    if not matches(r"[a-f0-9]{40}", receipt.get("declared_engine_revision")):
        raise ValueError("Missing declared engine pin")
    if receipt.get("matrix_cross_checked") is not True or any(
        receipt.get(k) is not False for k in
        ("runtime_verified", "abi_verified", "test_execution_verified", "hosted_provenance_verified")
    ):
        raise ValueError("Unexpected qualification verification scope")
    modules = receipt.get("modules")
    if not isinstance(modules, list) or not modules:
        raise ValueError("Qualification has no module receipts")
    identities = set()
    for module in modules:
        key = (module.get("target"), module.get("obs_layout"))
        if (key[0] not in ("linux-x86_64", "windows-x64", "macos-x86_64", "macos-arm64")
                or key[1] not in ("32.2.0", "33.0.3") or key in identities
                or not matches(r"[a-f0-9]{64}", module.get("receipt", {}).get("sha256"))):
            raise ValueError("Invalid or duplicate module receipt")
        attempt = module.get("artifact_attempt")
        if attempt is not None and (not positive(attempt) or attempt > run["attempt"]):
            raise ValueError("Invalid module artifact attempt")
        identities.add(key)
    source = receipt.get("source")
    if source is not None and (("linux-x86_64", "32.2.0") not in identities
                               or source.get("receipt", {}).get("payload_verified") is not True):
        raise ValueError("Invalid source payload verification")
    required = {"Independently audit caller packages", "Upload caller qualification report"}
    if run.get("status") != "completed" or run.get("conclusion") != "success" or not any(
        job.get("status") == "completed" and job.get("conclusion") == "success"
        and required <= {step.get("name") for step in job.get("steps", [])
                         if step.get("status") == "completed" and step.get("conclusion") == "success"}
        for job in run["jobs"]
    ):
        raise ValueError("Current successful collector and upload not observed")
    return modules


def export(run, qualification=None, annotations=None, project=None):
    if not isinstance(run, dict) or not isinstance(run.get("jobs"), list):
        raise ValueError("Expected gh run view JSON including jobs")
    url = run.get("url")
    match = re.fullmatch(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/actions/runs/([1-9][0-9]*)(?:/attempts/([1-9][0-9]*))?",
                         url) if isinstance(url, str) else None
    if (not match or not positive(run.get("databaseId")) or int(match[2]) != run["databaseId"]
            or not positive(run.get("attempt")) or (match[3] is not None and int(match[3]) != run["attempt"])
            or not matches(r"[a-f0-9]{40}", run.get("headSha"))):
        raise ValueError("Invalid GitHub run identity")
    repository = match[1]
    project = project or repository.split("/")[1]
    if not matches(r"[A-Za-z0-9_.-]+", project):
        raise ValueError("Invalid Loam project name")
    observed = report(run, annotations or {})
    modules = validate_qualification(qualification, repository, run) if qualification is not None else None
    status, conclusion = run.get("status"), run.get("conclusion")
    categories = [f"{j['name']}: {j['category']}" +
                  (f" ({j['failed_step']})" if j["failed_step"] else "")
                  for j in observed["jobs"]]
    job_notes = "\n".join(categories) or "No job records supplied."
    if status != "completed":
        state, verification = "Active", "Not run"
        scope = f"Hosted run status: {status or 'unknown'}. No completed static qualification supplied."
        next_step = "Refresh the run observation when this attempt completes."
    elif conclusion == "success" and modules is not None:
        state, verification = "Verified", "Partial"
        scope = (f"Successful collector/upload observed; matching static qualification report supplied for {len(modules)} package leg(s). "
                 "Receipt identity cross-checked; package bytes were not re-audited by this exporter.")
        next_step = "Qualify runtime loading, ABI and enabled features on the intended targets; do not infer them from this report."
    elif conclusion == "success":
        state, verification = "Active", "Partial"
        scope = "Hosted workflow succeeded; independent qualification report not supplied."
        next_step = "Retrieve the qualification report for this exact attempt if enabled."
    elif conclusion in ("failure", "timed_out", "startup_failure", "action_required"):
        state, verification = "Blocked", "Failed"
        scope = "Hosted run did not succeed. Failed-step categories are observations, not root-cause proof."
        next_step = "Inspect the recorded failure boundary before retrying."
    else:
        state, verification = "Unknown", "Unknown"
        scope = f"Hosted run ended with {conclusion or 'unknown'}; no successful static qualification established."
        next_step = "Review the run conclusion and decide whether a fresh pilot is justified."
    now = datetime.now(timezone.utc).isoformat()
    evidence = [{"label": f"GitHub Actions run {run['databaseId']} · attempt {run['attempt']}",
                 "target": url, "kind": "source"}]
    original = {"run": run, "run_report": observed, "qualification": qualification}
    if qualification is not None:
        evidence.append({"label": "Matching static package qualification report (embedded in original source)",
                         "target": url, "kind": "source"})
        scope += "\n" + "\n".join(f"{m['target']} / OBS {m['obs_layout']}: SHA-256 {m['receipt']['sha256']}" for m in modules)
    item = {
        "id": f"ci:{repository.lower()}:{run['databaseId']}:{run['attempt']}",
        "project": project, "title": f"Hosted CI · run {run['databaseId']} / attempt {run['attempt']}",
        "status": state, "verification": verification,
        "objective": "Track shared CI build and independent package verification evidence.",
        "outcome": "Record the exact hosted attempt without changing project deployment state.",
        "acceptance": "Current-run package receipt plus successful collector/upload; runtime evidence separate.",
        "whyItMatters": "Avoid treating an older report or a green build alone as current package qualification.",
        "currentState": f"{repository} at {run['headSha']} — {status or 'unknown'} / {conclusion or 'pending'}.\n{job_notes}",
        "remainingScope": "Target runtime, ABI, feature and installer qualification remain independent.",
        "lockedDecisions": "Use exact repository, run ID, attempt and caller revision; keep static and runtime scope separate.",
        "constraints": "Read-only import; no workflow dispatch, publication, or workspace overwrite.",
        "verificationNotes": scope + "\n" + job_notes,
        "uncertainty": "No independent hosted provenance, test execution, ABI or runtime proof from this exporter.",
        "nextStep": next_step, "notes": "",
        "branch": run.get("headBranch") or "Unknown", "tree": "Unknown", "agent": "GitHub Actions",
        "device": "Hosted runner", "branchBasis": "Saved GitHub run metadata; not local checkout state.",
        "classificationBasis": "Observed run status and optional matching static receipt; Verified means this static slice only.",
        "sourcePath": url, "sourceDate": str(run.get("updatedAt") or "")[:10],
        "capturedAt": now, "sourceRank": 0, "rawSource": json.dumps(original, indent=2, sort_keys=True),
        "originalFields": {key: json.dumps(value, indent=2, sort_keys=True)
                           for key, value in original.items()}, "evidence": evidence,
        "history": [], "updatedAt": now, "archived": False,
    }
    return {"schemaVersion": 1, "capturedAt": now, "scope": "CI observation import",
            "projects": [], "inventory": [project], "items": [item]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--qualification", type=Path)
    parser.add_argument("--annotations", type=Path)
    parser.add_argument("--project", help="Existing Loam project name if different from repo basename")
    args = parser.parse_args()
    def read(path):
        return json.loads(path.read_text(encoding="utf-8")) if path else None
    try:
        print(json.dumps(export(read(args.run), read(args.qualification), read(args.annotations), args.project),
                         indent=2, sort_keys=True))
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        print(f"Dashboard export failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
