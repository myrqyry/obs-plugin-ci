"""Audit a deliberately selected set of downloaded production-contract artifacts.

This verifies package bytes and static native metadata, not hosted provenance,
test execution, installed OBS ABI or runtime behavior.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from qualify import engine_call, exact_files, archive_name


def collect(args):
    engine = args.engine.resolve(strict=True)
    for label, value in (("caller revision", args.caller_revision),
                         ("workflow pin", args.workflow_pin)):
        if not re.fullmatch(r"[a-f0-9]{40}", value):
            raise ValueError(f"Expected full lowercase SHA for {label}")
    command = ["plan", "--module", args.module, "--package-name", args.package_name,
               "--minimum-tests", args.minimum_tests, "--profile", args.profile,
               "--driver", "caller"]
    if args.target:
        command += ["--targets", ",".join(args.target)]
    if args.obs_version:
        command += ["--obs-versions", ",".join(args.obs_version)]
    if args.source_package:
        command.append("--source-package")
    rows = engine_call(engine, *command)["include"]
    if args.source_package and not any(row["emit_source"] and row["obs"] == "32.2.0" for row in rows):
        raise ValueError("Production source artifact requires the Linux OBS32.2.0 host")
    public = args.package_name or args.module
    expected = {f"{public}-{row['target']}-obs{row['obs']}-test": row for row in rows}
    source_name = f"{public}-source"
    if args.source_package:
        expected[source_name] = None
    if args.downloads.is_symlink() or not args.downloads.is_dir():
        raise ValueError("Expected real downloads directory")
    selected = {}
    for entry in args.downloads.iterdir():
        if entry.is_symlink() or not entry.is_dir():
            raise ValueError(f"Unexpected artifact entry: {entry.name}")
        base, attempt = entry.name, 1
        if base not in expected:
            match = re.fullmatch(r"(.+)-attempt-([1-9][0-9]*)", base)
            if not match or int(match[2]) < 2:
                raise ValueError(f"Unexpected artifact name: {entry.name}")
            base, attempt = match[1], int(match[2])
        if base not in expected or base in selected:
            raise ValueError(f"Unexpected or ambiguous artifact: {entry.name}")
        selected[base] = entry, attempt
    if set(selected) != set(expected):
        raise ValueError(f"Missing artifacts: {sorted(set(expected) - set(selected))}")
    modules = []
    binaries = {}
    for row in rows:
        target, obs = row["target"], row["obs"]
        directory, attempt = selected[f"{public}-{target}-obs{obs}-test"]
        archive = directory / archive_name(public, target, obs)
        exact_files(directory, [archive.name, "SHA256SUMS"])
        receipt = engine_call(engine, "inspect-module", archive, "--module", args.module,
                              "--target", target, "--obs-version", obs)
        binaries[target, obs] = archive
        modules.append({"target": target, "obs_layout": obs, "planned_runner": row["runner"],
                        "artifact": directory.name, "artifact_attempt": attempt,
                        "receipt": receipt})
    source = None
    if args.source_package:
        directory, attempt = selected[source_name]
        archive = directory / f"{source_name}.tar.gz"
        exact_files(directory, [archive.name, "SHA256SUMS", "PAYLOAD-SHA256SUMS"])
        host = next(row for row in rows if row["emit_source"])
        binary = binaries[host["target"], host["obs"]]
        receipt = engine_call(engine, "audit-source", archive, "--binary", binary)
        if not receipt["payload_verified"]:
            raise ValueError("Source payload not cross-verified")
        source = {"artifact": directory.name, "artifact_attempt": attempt,
                  "binary": binary.name, "receipt": receipt}
    return {"schema": 1, "scope": "downloaded-package-static-audit",
            "module": args.module, "package_name": public,
            "declared_caller_revision": args.caller_revision,
            "declared_workflow_pin": args.workflow_pin,
            "declared_run_id": args.run_id,
            "declared_feature_variant": args.feature_variant,
            "requested_minimum_tests": int(args.minimum_tests),
            "selection": {"profile": args.profile, "targets": args.target,
                          "obs_versions": args.obs_version},
            "artifact_attempts_are_name_inferences": True,
            "hosted_provenance_verified": False, "test_execution_verified": False,
            "abi_verified": False, "runtime_verified": False,
            "modules": modules, "source": source}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--downloads", type=Path, required=True)
    parser.add_argument("--module", required=True)
    parser.add_argument("--package-name", default="")
    parser.add_argument("--minimum-tests", required=True)
    parser.add_argument("--profile", default="full")
    parser.add_argument("--target", action="append", default=[],
                        help="Restrict to a deliberately selected target; repeat if needed")
    parser.add_argument("--obs-version", action="append", default=[],
                        help="Restrict static audit to selected OBS versions; repeat if needed")
    parser.add_argument("--source-package", action="store_true")
    parser.add_argument("--caller-revision", required=True)
    parser.add_argument("--workflow-pin", required=True)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--feature-variant", default="unknown")
    args = parser.parse_args()
    try:
        print(json.dumps(collect(args), indent=2, sort_keys=True))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Artifact qualification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
