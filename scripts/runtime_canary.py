"""Compare two explicitly identified, trusted isolated OBS registry receipts.

Read-only evidence gate; no plugin execution, installation or full ABI claim.
"""
import argparse
import json
from pathlib import Path
import sys
from runtime_collect import IDENTITY, KINDS, examine, read_json, validate_case


def registry(path, evidence):
    receipt, digest = read_json(path / "runtime.json")
    if digest != evidence["runtime_sha256"]:
        raise ValueError("Runtime receipt changed during comparison")
    r = receipt["registry"]
    snapshots = {}
    for field in ("before", "after", "added"):
        value = r[field]
        if not isinstance(value, dict) or set(value) != set(KINDS):
            raise ValueError("Incomplete registry categories")
        for ids in value.values():
            if (not isinstance(ids, list) or len(ids) > 10000
                    or any(not isinstance(i, str) or not i or len(i) > 512 for i in ids)
                    or ids != sorted(set(ids))):
                raise ValueError("Invalid registry IDs")
        snapshots[field] = {kind: set(ids) for kind, ids in value.items()}
    for kind in KINDS:
        before, after, added = (snapshots[f][kind] for f in ("before", "after", "added"))
        if not before <= after or added != after - before:
            raise ValueError("Inconsistent registry snapshots")
    if receipt.get("registered_source_ids") != r["added"]["source"]:
        raise ValueError("Inconsistent source registration list")
    flags = {}
    metadata = r["source_metadata"]
    if not isinstance(metadata, list) or len(metadata) > 10000:
        raise ValueError("Invalid source metadata")
    for row in metadata:
        name, value = row["id"], row["output_flags"]
        if (not isinstance(name, str) or name in flags
                or name not in snapshots["added"]["source"]
                or type(value) is not int or not 0 <= value <= 0xffffffff):
            raise ValueError("Invalid source capability flags")
        kinds = [k for k in ("input", "filter", "transition") if name in snapshots["added"][k]]
        if row["kinds"] != kinds:
            raise ValueError("Inconsistent source categories")
        flags[name] = value
    if set(flags) != snapshots["added"]["source"]:
        raise ValueError("Incomplete source capability metadata")
    return snapshots, flags


def compare(manifest, root):
    if not isinstance(manifest, dict) or set(manifest) != {"schema", "baseline", "candidate"} or manifest["schema"] != 1:
        raise ValueError("Expected schema-1 baseline/candidate manifest")
    baseline, candidate = manifest["baseline"], manifest["candidate"]
    for case in (baseline, candidate):
        validate_case(case)
        if case["mode"] != "registry":
            raise ValueError("Canary requires registry-only evidence")
    if baseline["name"].casefold() == candidate["name"].casefold():
        raise ValueError("Distinct evidence directories required")
    if baseline["archive_sha256"] == candidate["archive_sha256"]:
        raise ValueError("Distinct baseline and candidate archives required")
    for key in IDENTITY:
        if key != "archive_sha256" and baseline[key] != candidate[key]:
            raise ValueError(f"Incomparable evidence: {key}")
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected real evidence root")
    report = dict(schema=1, scope="isolated-registry-regression-gate",
                  passed=False, runtime_qualified=False, cases={},
                  removed={}, added={}, changed_flags=[])
    observed = {}
    for role, case in (("baseline", baseline), ("candidate", candidate)):
        path = root / case["name"]
        try:
            result = examine(path, case)
            if result["status"] == "passed":
                observed[role] = registry(path, result)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            result = {"status": "invalid", "reason": str(exc)[:4096]}
        report["cases"][role] = {"expected": case, **result}
    if len(observed) != 2:
        return report
    (old, old_flags), (new, new_flags) = observed["baseline"], observed["candidate"]
    if old["before"] != new["before"]:
        report["reason"] = "Pre-module registry environments differ"
        return report
    report["removed"] = {k: sorted(old["added"][k] - new["added"][k]) for k in KINDS}
    report["added"] = {k: sorted(new["added"][k] - old["added"][k]) for k in KINDS}
    report["changed_flags"] = [
        {"id": name, "baseline": old_flags[name], "candidate": new_flags[name]}
        for name in sorted(old_flags.keys() & new_flags.keys())
        if old_flags[name] != new_flags[name]]
    report["passed"] = not any(report["removed"].values()) and not report["changed_flags"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest, digest = read_json(args.manifest)
        report = compare(manifest, args.evidence)
        report["manifest_sha256"] = digest
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
        print(json.dumps({"passed": report["passed"], "removed": report["removed"],
                          "added": report["added"], "changed_flags": report["changed_flags"]}))
        return 0 if report["passed"] else 2
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"Runtime canary: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
