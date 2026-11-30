"""Capture exact hosted CI evidence, optionally re-auditing downloaded packages.

Read-only GitHub CLI operations. Never execute downloaded module/engine binaries.
A fresh output directory preserves partial evidence on failure; capture.json is
written only after all requested checks pass. The supplied engine is local/trusted,
not assumed to be the engine revision declared by the hosted report.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

from collect_caller import collect
from dashboard_export import export, validate_qualification, positive
from qualify import exact_files, write_json


class GitHub:
    def json(self, *args):
        return json.loads(subprocess.check_output(["gh", *args], text=True, encoding="utf-8"))

    def get_run(self, repo, run_id, attempt):
        return self.json("run", "view", str(run_id), "-R", repo, "--attempt", str(attempt),
                         "--json", "attempt,databaseId,headSha,headBranch,status,conclusion,jobs,url,createdAt,updatedAt")

    def list_artifacts(self, repo, run_id):
        pages = self.json("api", "--paginate", "--slurp",
                          f"repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100")
        return [artifact for page in pages for artifact in page["artifacts"]]

    def download(self, repo, run_id, name, dest):
        subprocess.run(["gh", "run", "download", str(run_id), "-R", repo,
                        "--name", name, "--dir", str(dest)], check=True)


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", value)


def artifact_attempt(base, name):
    if name == base:
        return 1
    match = re.fullmatch(re.escape(base) + r"-attempt-([1-9][0-9]*)", name)
    if match and int(match[1]) >= 2:
        return int(match[1])
    return None


def select_artifact(available, base, entry, attempt):
    eligible = {name: number for name in available
                if (number := artifact_attempt(base, name)) is not None and number <= attempt}
    name = entry.get("artifact")
    declared = entry.get("artifact_attempt")
    if name is None:
        if declared is not None or len(eligible) != 1:
            raise ValueError(f"Cannot resolve singleton artifact identity: {base}")
        return next(iter(eligible))
    if not isinstance(name, str) or name not in eligible or eligible[name] != declared:
        raise ValueError(f"Named artifact unavailable or mismatched: {base}")
    if eligible[name] != max(eligible.values()):
        raise ValueError(f"Newer eligible artifact contradicts selected receipt: {base}")
    return name


def capture(args, gh):
    if (not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo)
            or not positive(args.run_id) or not positive(args.attempt)):
        raise ValueError("Expected owner/repository, positive run ID and attempt")
    root = args.output.absolute()
    root.mkdir(parents=True, exist_ok=False)
    run = gh.get_run(args.repo, args.run_id, args.attempt)
    write_json(root / "run.json", run)
    workspace = export(run)
    if (run["databaseId"] != args.run_id or run["attempt"] != args.attempt
            or not run["url"].startswith(f"https://github.com/{args.repo}/actions/runs/")):
        raise ValueError("Run response does not match requested identity")
    summary = {"schema": 1, "scope": "run-status-only", "repository": args.repo,
               "run_id": args.run_id, "run_attempt": args.attempt, "caller_revision": run["headSha"],
               "package_legs": 0, "runtime_verified": False, "abi_verified": False,
               "local_engine_revision_verified": False, "status": run["status"],
               "conclusion": run["conclusion"]}
    collector = any(job.get("conclusion") == "success"
                    and any(step.get("name") == "Upload caller qualification report"
                            and step.get("conclusion") == "success" for step in job.get("steps", []))
                    for job in run["jobs"])
    if run["status"] == "completed" and run["conclusion"] == "success" and collector:
        inventory = gh.list_artifacts(args.repo, args.run_id)
        write_json(root / "artifact-inventory.json", inventory)
        available = {}
        for artifact in inventory:
            if artifact.get("expired") is not False:
                continue
            name = artifact["name"]
            if name in available:
                raise ValueError(f"Duplicate live artifact name: {name}")
            available[name] = artifact
        candidates = [name for name in available if re.fullmatch(
            rf"obs-ci-qualification-[A-Za-z0-9_-]+-attempt-{args.attempt}", name)]
        if len(candidates) != 1:
            raise ValueError("Expected exactly one current qualification artifact")
        gh.download(args.repo, args.run_id, candidates[0], root / "report")
        exact_files(root / "report", ["qualification.json"])
        receipt = json.loads((root / "report/qualification.json").read_text(encoding="utf-8"))
        modules = validate_qualification(receipt, args.repo, run)
        module, public = receipt["module"], receipt["package_name"]
        if not identifier(module) or not identifier(public):
            raise ValueError("Invalid package identity in receipt")
        if candidates[0] != f"obs-ci-qualification-{module}-{public}-attempt-{args.attempt}":
            raise ValueError("Qualification artifact name does not match receipt")
        workspace = export(run, receipt)
        summary.update(scope="matching-hosted-static-report", package_legs=len(modules),
                       qualification_artifact=candidates[0])
        if args.engine is not None:
            engine = args.engine.resolve(strict=True)
            with engine.open("rb") as f:
                engine_sha256 = hashlib.file_digest(f, "sha256").hexdigest()
            downloads = root / "packages"
            downloads.mkdir()
            chosen = []
            for entry in modules:
                base = f"{public}-{entry['target']}-obs{entry['obs_layout']}-test"
                name = select_artifact(available, base, entry, args.attempt)
                gh.download(args.repo, args.run_id, name, downloads / name)
                chosen.append(name)
            source = receipt["source"]
            if source is not None:
                name = select_artifact(available, f"{public}-source", source, args.attempt)
                gh.download(args.repo, args.run_id, name, downloads / name)
                chosen.append(name)
            selection = receipt["selection"]
            actual = collect(SimpleNamespace(
                engine=engine, downloads=downloads, module=module, package_name=public,
                minimum_tests=str(receipt["requested_minimum_tests"]), profile=selection["profile"],
                target=selection["targets"], obs_version=selection["obs_versions"],
                source_package=source is not None, caller_repository=args.repo,
                caller_revision=run["headSha"], workflow_pin=receipt["declared_workflow_pin"],
                engine_pin=receipt["declared_engine_revision"], run_id=str(args.run_id),
                run_attempt=args.attempt, select_latest=False, planned_matrix_json=None,
                feature_variant=receipt["declared_feature_variant"]))
            def native_receipts(items):
                return {(item["target"], item["obs_layout"]): item["receipt"] for item in items}
            if native_receipts(actual["modules"]) != native_receipts(modules):
                raise ValueError("Local native package re-audit differs from hosted receipt")
            if source is not None and actual["source"]["receipt"] != source["receipt"]:
                raise ValueError("Local source re-audit differs from hosted receipt")
            with engine.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != engine_sha256:
                    raise ValueError("Local audit engine changed during capture")
            actual.update(local_engine_sha256=engine_sha256, local_engine_revision_verified=False)
            write_json(root / "local-reaudit.json", actual)
            summary.update(scope="downloaded-package-reaudit", selected_artifacts=chosen,
                           local_engine_path=str(engine), local_engine_sha256=engine_sha256)
    write_json(root / "loam-ci-import.json", workspace)
    write_json(root / "capture.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--attempt", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--engine", type=Path, help="Trusted local obs-ci executable for independent package re-audit")
    args = parser.parse_args()
    try:
        print(json.dumps(capture(args, GitHub()), indent=2))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"Evidence capture failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
