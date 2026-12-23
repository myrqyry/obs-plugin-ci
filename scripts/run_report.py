"""Classify observed GitHub Actions job boundaries from saved gh run view JSON."""
import argparse
import json
from pathlib import Path
import re
import sys

BOUNDARIES = {
    "Select qualified matrix": "preflight",
    "Validate caller checkout": "preflight",
    "Verify shared runtime pins": "preflight",
    "Audit caller workflows": "preflight",
    "Install pinned engine toolchain": "engine-build",
    "Prepare Linux engine cache key": "engine-transport",
    "Compile and bundle pinned engine": "engine-build",
    "Require engine capabilities": "engine-build",
    "Restore verified shared engine": "engine-transport",
    "Install native Linux dependencies": "runner-dependencies",
    "Prepare Linux SDK cache key": "sdk-cache",
    "Validate SDK cache namespace": "sdk-cache",
    "Restore repaired Linux SDK": "sdk-cache",
    "Save repaired Linux SDK": "sdk-cache",
    "Download engine attempt candidates": "engine-transport",
    "Upload retry-safe engine bundle": "engine-transport",
    "Verify or rebuild restored Linux SDK": "sdk-cache",
    "Restore or prepare Linux SDK": "sdk-cache",
    "Prepare pinned OBS SDK": "sdk-provision",
    "Build, test and verify Linux package": "caller-build-test",
    "Build, test and verify Windows or macOS package": "caller-build-test",
    "Build and verify caller package": "caller-build-test",
    "Verify native CTest evidence": "artifact-verification",
    "Verify artifact handoff": "artifact-verification",
    "Verify source package": "source-verification",
    "Cross-verify source payload": "source-verification",
    "Upload native CTest evidence": "artifact-upload",
    "Upload verified test package": "artifact-upload",
    "Upload verified source package": "artifact-upload",
    "Download exact Linux engine bundle": "engine-transport",
    "Download Linux engine attempt candidates": "engine-transport",
    "Download caller package candidates": "artifact-download",
    "Independently audit caller packages": "artifact-qualification",
    "Upload caller qualification report": "artifact-upload",
}
RECOVERY = {
    "infrastructure-budget-blocked": "Stop hosted retries; preserve visibility and budget; run eligible local checks.",
    "unstarted-unknown": "Inspect job annotations and runner eligibility before changing code.",
    "sdk-cache": "Inspect fingerprint and exact receipt; quarantine rejected bytes, never waive checks.",
    "sdk-provision": "Inspect pinned SDK source, dependencies and child build diagnostics.",
    "caller-build-test": "Inspect the failed caller command and test log; preserve required assertions.",
    "artifact-upload": "Inspect artifact names and collisions; preserve prior immutable artifacts.",
    "artifact-verification": "Inspect exact archive, manifest and caller output without publishing.",
    "source-verification": "Inspect source archive and compare payload manifest against binary.",
    "artifact-qualification": "Inspect selected attempts, matrix, checksums and native metadata; do not substitute older rejected packages.",
}


def report(run, annotations):
    if not isinstance(run, dict) or not isinstance(run.get("jobs"), list):
        raise ValueError("Expected gh run view JSON including jobs")
    jobs = []
    for job in run["jobs"]:
        steps = job.get("steps") or []
        conclusion = job.get("conclusion")
        failed = next((step for step in steps if step.get("conclusion") in
                       ("failure", "timed_out", "startup_failure")), None)
        started = any(step.get("conclusion") not in (None, "", "skipped")
                      or step.get("status") == "in_progress" for step in steps)
        messages = annotations.get(str(job.get("databaseId")), [])
        budget = any(re.search(r"spending limit|budget (?:limit|exceeded)|payment (?:failed|failure)|billing (?:issue|problem)",
                               a.get("message", ""), re.I) for a in messages)
        if job.get("status") != "completed":
            category = "not-completed"
        elif conclusion == "success":
            category = "job-success"
        elif conclusion in ("cancelled", "skipped", "neutral", "timed_out"):
            category = conclusion
        elif not started:
            category = "infrastructure-budget-blocked" if budget else "unstarted-unknown"
        elif failed:
            name = failed.get("name", "")
            category = BOUNDARIES.get(name, "failed-step-unknown")
            if name.startswith("Run actions/download-artifact@"):
                category = "artifact-download"
            elif name.startswith("Run actions/upload-artifact@"):
                category = "artifact-upload"
            elif name.startswith("Run actions/cache/"):
                category = "sdk-cache"
        else:
            category = "failure-unknown"
        jobs.append({"job_id": job.get("databaseId"), "name": job.get("name"),
                     "conclusion": conclusion, "category": category,
                     "failed_step": failed.get("name") if failed else None,
                     "annotations_supplied": str(job.get("databaseId")) in annotations,
                     "recovery": RECOVERY.get(category)})
    return {"schema": 1, "scope": "hosted-run-status-observations",
            "run_id": run.get("databaseId"), "caller_revision": run.get("headSha"),
            "conclusion": run.get("conclusion"), "qualification_verified": False,
            "jobs": jobs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--annotations", type=Path,
                        help="Optional job-ID to check-run annotations mapping")
    args = parser.parse_args()
    try:
        run = json.loads(args.run.read_text(encoding="utf-8"))
        annotations = json.loads(args.annotations.read_text(encoding="utf-8")) if args.annotations else {}
        print(json.dumps(report(run, annotations), indent=2, sort_keys=True))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        print(f"Run report failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
