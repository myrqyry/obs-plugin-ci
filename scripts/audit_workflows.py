"""Read-only, bounded GitHub Actions policy audit; not a full schema validator."""
import argparse
import json
from pathlib import Path
import re
import sys

import yaml


class UniqueKeysLoader(yaml.BaseLoader):
    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in result:
                raise yaml.constructor.ConstructorError(
                    None, None, "duplicate or non-scalar mapping key", key_node.start_mark)
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def audit(directory):
    findings, parsed, inventory = [], [], []

    def add(file, job, code, severity="error", step=None):
        findings.append({"file": file, "job": job, "step": step,
                         "code": code, "severity": severity})

    def reference(file, job, value, step=None):
        if not isinstance(value, str):
            add(file, job, "invalid-reference", step=step)
        elif value.startswith("./"):
            if any(part in ("", ".", "..") for part in value[2:].split("/")):
                add(file, job, "invalid-reference", step=step)
        elif value.startswith("docker://"):
            if not re.search(r"@sha256:[a-f0-9]{64}\Z", value):
                add(file, job, "unpinned-reference", step=step)
        elif not re.search(r"@[a-f0-9]{40}\Z", value):
            add(file, job, "unpinned-reference", step=step)

    if directory.is_symlink() or not directory.is_dir():
        add(None, None, "invalid-directory")
    else:
        paths = sorted(p for p in directory.iterdir() if p.suffix in (".yml", ".yaml"))
        inventory = [p.name for p in paths]
        if not paths:
            add(None, None, "empty-inventory")
        for path in paths:
            if path.is_symlink() or not path.is_file():
                add(path.name, None, "invalid-file")
                continue
            try:
                document = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueKeysLoader)
            except (OSError, UnicodeError, yaml.YAMLError):
                add(path.name, None, "parse-error")
                continue
            parsed.append(path.name)
            if not isinstance(document, dict) or not isinstance(document.get("jobs"), dict) or not document["jobs"]:
                add(path.name, None, "invalid-workflow-shape")
                continue
            for name, job in document["jobs"].items():
                if not isinstance(job, dict):
                    add(path.name, name, "invalid-job-shape")
                    continue
                permissions = job.get("permissions", document.get("permissions"))
                if permissions is None:
                    add(path.name, name, "implicit-permissions", "review")
                elif permissions == "write-all" or isinstance(permissions, dict) and "write" in permissions.values():
                    add(path.name, name, "write-permissions", "review")
                if "uses" in job:
                    reference(path.name, name, job["uses"])
                    if "timeout-minutes" in job:
                        add(path.name, name, "invalid-reusable-timeout")
                    continue
                timeout = job.get("timeout-minutes")
                if timeout is None:
                    add(path.name, name, "missing-timeout")
                elif isinstance(timeout, str) and timeout.startswith("${{") and timeout.endswith("}}"):
                    add(path.name, name, "dynamic-timeout", "review")
                elif not isinstance(timeout, str) or not re.fullmatch(r"[1-9][0-9]*", timeout):
                    add(path.name, name, "invalid-timeout")
                steps = job.get("steps")
                if not isinstance(steps, list):
                    add(path.name, name, "invalid-steps")
                    continue
                for index, step in enumerate(steps):
                    if not isinstance(step, dict):
                        add(path.name, name, "invalid-step", step=index)
                    elif "uses" in step:
                        reference(path.name, name, step["uses"], index)
    return {"schema": 1, "scope": "static-workflow-policy", "inventory": inventory,
            "parsed": parsed, "parse_coverage_complete": bool(inventory) and inventory == parsed,
            "findings": findings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    result = audit(args.directory)
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(not result["parse_coverage_complete"] or any(
        f["severity"] == "error" for f in result["findings"]))


if __name__ == "__main__":
    sys.exit(main())
