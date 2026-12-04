"""Check or regenerate compatibility projections of the shared OBS catalog."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]


def replace(text, pattern, replacement):
    result, count = re.subn(pattern, lambda _: replacement, text, flags=re.M | re.S)
    if count != 1:
        raise ValueError(f"Expected one catalog projection: {pattern}")
    return result


def projections():
    catalog = json.loads((ROOT / "scripts/obs-catalog.json").read_text(encoding="utf-8"))
    if catalog["schema"] != 1:
        raise ValueError("Unsupported catalog schema")
    versions = catalog["versions"]
    rows = catalog["matrix"]
    by_version = {v["version"]: v for v in versions}
    if len(by_version) != len(versions) or len({(r["target"], r["obs"]) for r in rows}) != len(rows):
        raise ValueError("Duplicate catalog identity")
    for v in versions:
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v["version"]) or not re.fullmatch(r"[a-f0-9]{64}", v["source_sha256"]):
            raise ValueError("Invalid version or source digest")
        if not v["linux_recipes"] or set(v["linux_recipes"]) - {"legacy-core", "streaming-minimal"}:
            raise ValueError("Unsupported recipe")
        if v["layout"] is None:
            if v["caller_recipe"] is not None or v["dependencies"] is not None:
                raise ValueError("SDK-only version has production settings")
        elif v["layout"] not in ("legacy", "modern") or v["caller_recipe"] not in v["linux_recipes"] or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v["dependencies"] or ""):
            raise ValueError("Invalid production catalog entry")
    production = [v for v in versions if v["layout"] is not None]
    targets = {"linux-x86_64": "tar.gz", "windows-x64": "zip", "macos-arm64": "zip", "macos-x86_64": "zip"}
    if {(r["obs"], r["target"]) for r in rows} != {(v["version"], t) for v in production for t in targets}:
        raise ValueError("Incomplete production matrix")
    if any(r["extension"] != targets[r["target"]] for r in rows):
        raise ValueError("Unexpected archive extension")
    pins = {v["version"]: {"source_sha256": v["source_sha256"], "dependencies": v["dependencies"]} for v in production}
    yield ROOT / "scripts/obs-sdk-pins.json", json.dumps(pins, indent=2) + "\n"

    workflow = ROOT / ".github/workflows/build.yml"
    source = workflow.read_text(encoding="utf-8")
    rows_text = "          rows = [\n" + "".join("              " + repr(r) + ",\n" for r in rows) + "          ]"
    source = replace(source, r"^          rows = \[\n.*?^          \]$", rows_text)
    # Derive selector sets from the embedded rows, so additions cannot drift.
    yield workflow, source

    shell = ROOT / "scripts/prepare-linux-sdk.sh"
    source = shell.read_text(encoding="utf-8")
    cases = "".join(f"  {v['version']}) sha={v['source_sha256']}; extra=({ '-DENABLE_SCRIPTING=OFF -DENABLE_BROWSER=OFF' if v['caller_recipe'] == 'streaming-minimal' else ''}) ;;\n" for v in production)
    yield shell, replace(source, r'^case "\$version" in\n.*?^  \*\)', 'case "$version" in\n' + cases + "  *)")

    shell = ROOT / "scripts/run-linux-caller.sh"
    source = shell.read_text(encoding="utf-8")
    layouts = "".join(f"  {v['version']}) CI_LAYOUT={v['layout']}; CI_OBS_MAJOR={v['version'].split('.')[0]}; CI_OBS_MINOR={v['version'].split('.')[1]} ;;\n" for v in production)
    source = replace(source, r'^case "\$OBS_VERSION" in\n.*?^  \*\)', 'case "$OBS_VERSION" in\n' + layouts + "  *)")
    recipes = "".join(f"        {v['version']}) recipe={v['caller_recipe']} ;;\n" for v in production)
    yield shell, replace(source, r'^    case "\$OBS_VERSION" in\n.*?^    esac', '    case "$OBS_VERSION" in\n' + recipes + "    esac")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate projections")
    args = parser.parse_args()
    changed = []
    try:
        for path, expected in list(projections()):
            if path.read_text(encoding="utf-8") != expected:
                changed.append(str(path.relative_to(ROOT)))
                if args.write:
                    path.write_text(expected, encoding="utf-8", newline="\n")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Catalog: {exc}", file=sys.stderr)
        return 1
    if changed:
        print(("Updated: " if args.write else "Catalog drift: ") + ", ".join(changed))
    return int(bool(changed) and not args.write)


if __name__ == "__main__":
    raise SystemExit(main())
