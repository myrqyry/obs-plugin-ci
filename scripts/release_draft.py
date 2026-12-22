"""Promote full, source-backed CI packages to a review-only GitHub draft.

Never execute downloaded artifacts. Use a trusted local obs-ci engine to audit
package bytes independently. Only explicit --create-draft writes to GitHub.
"""
import argparse
import ast
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import yaml
from audit_workflows import UniqueKeysLoader
from capture_run import artifact_attempt, GitHub
from collect_caller import collect
from qualify import archive_name, engine_call, write_json

SHA = r"[a-f0-9]{40}"
REPO = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
IDENT = r"[A-Za-z0-9][A-Za-z0-9_-]*"
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
MAX_ARTIFACT = 512 * 1024 * 1024
BUILD_WORKFLOWS = ("ci.yml", "obs33-compatibility.yml", "shared-ci.yml")
RELEASE_BRANCHES = ("main", "master")
TEMPLATE_PROJECT = r"(?im)^\s*project\s*\(\s*\$\{_name\}\s+VERSION\s+\$\{_version\}\s*\)"

def validate_run(run, repo, run_id, attempt, revision, pin, build_workflow="ci.yml", branch="main"):
    if branch not in RELEASE_BRANCHES:
        raise ValueError("Unsupported release branch")
    if build_workflow not in BUILD_WORKFLOWS:
        raise ValueError("Unsupported build workflow")
    if not re.fullmatch(REPO, repo) or not re.fullmatch(SHA, revision) or not re.fullmatch(SHA, pin):
        raise ValueError("Invalid release identity")
    expected = {"id":run_id, "run_attempt":attempt, "head_sha":revision,
                "head_branch":branch, "event":"push", "status":"completed",
                "conclusion":"success", "path":".github/workflows/"+build_workflow}
    if run_id < 1 or attempt < 1 or any(run.get(k)!=v for k,v in expected.items()):
        raise ValueError("Require successful exact default-branch push run and latest attempt")
    if any(run.get(k,{}).get("full_name") != repo for k in ("repository","head_repository")):
        raise ValueError("Run repository mismatch")
    expected_workflow = f"myrqyry/obs-plugin-ci/.github/workflows/build.yml@{pin}"
    if not any(x.get("path")==expected_workflow and x.get("sha")==pin
               for x in run.get("referenced_workflows",[])):
        raise ValueError("Run did not reference required shared workflow pin")

def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate buildspec key")
        result[key] = value
    return result

def validate_version(version, cmake, metadata=None, bootstrap=None, module=None):
    if not re.fullmatch(VERSION,version):
        raise ValueError("Expected numeric MAJOR.MINOR.PATCH")
    matches = re.findall(r"(?im)^\s*project\s*\(\s*[\w.-]+\s+VERSION\s+([0-9.]+)(?=\s|\))", cmake)
    projects = re.findall(r"(?im)^\s*project\s*\(", cmake)
    if len(projects) == 1 and matches == [version]:
        return
    # Explicit support for OBS's template metadata, never execute caller CMake.
    if (len(projects) == 1 and re.search(TEMPLATE_PROJECT, cmake)
            and re.search(r'include\s*\(\s*"\$\{CMAKE_CURRENT_SOURCE_DIR\}/cmake/common/bootstrap\.cmake"\s+NO_POLICY_SCOPE\s*\)', cmake)
            and isinstance(bootstrap,str) and all(re.search(pattern,bootstrap) for pattern in (
                r'file\s*\(READ\s+"\$\{CMAKE_CURRENT_SOURCE_DIR\}/buildspec\.json"\s+buildspec\s*\)',
                r'string\s*\(JSON\s+_name\s+GET\s+\$\{buildspec\}\s+name\s*\)',
                r'string\s*\(JSON\s+_version\s+GET\s+\$\{buildspec\}\s+version\s*\)'))
            and isinstance(metadata,str)):
        spec=json.loads(metadata,object_pairs_hook=unique_object)
        if isinstance(spec,dict) and spec.get("name")==module and spec.get("version")==version:
            return
    raise ValueError("Release version does not match exact source CMake project version")

def select_packages(inventory, bases, attempt):
    selected=[]
    for base in bases:
        candidates={}
        for item in inventory:
            n=artifact_attempt(base,item["name"])
            if n is None: continue
            if n>attempt or n in candidates:
                raise ValueError(f"Ambiguous or future artifact: {base}")
            candidates[n]=item
        if not candidates:
            raise ValueError(f"Missing artifact: {base}")
        item=candidates[max(candidates)]
        if item.get("expired") is not False or not re.fullmatch(r"sha256:[a-f0-9]{64}",item.get("digest") or ""):
            raise ValueError(f"Latest artifact unavailable or lacks digest: {base}")
        selected.append(item)
    if len({i["id"] for i in selected})!=len(selected):
        raise ValueError("Duplicate artifact IDs")
    return selected

def unpack_artifact(data, digest, dest, expected):
    if len(data)>MAX_ARTIFACT or "sha256:"+hashlib.sha256(data).hexdigest()!=digest:
        raise ValueError("GitHub artifact wrapper digest mismatch or oversized artifact")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries=z.infolist()
        if (len(entries)!=len(expected) or {i.filename for i in entries}!=set(expected)
                or any(i.is_dir() or (i.external_attr>>16)&0o170000==0o120000 for i in entries)
                or sum(i.file_size for i in entries)>MAX_ARTIFACT):
            raise ValueError("Unexpected artifact wrapper contents")
        dest.mkdir(parents=True,exist_ok=False)
        for item in entries:
            with z.open(item) as src,(dest/item.filename).open("xb") as dst:
                shutil.copyfileobj(src,dst)

def gh_json(*args):
    return GitHub().json(*args)

def api(path):
    return gh_json("api",path)

def content(repo, revision, name):
    obj=api(f"repos/{repo}/contents/{name}?ref={revision}")
    if obj.get("type")!="file" or obj.get("encoding")!="base64":
        raise ValueError(f"Expected source file: {name}")
    return base64.b64decode(obj["content"]).decode("utf-8")

def check_jobs(repo, run_id, rows):
    pages=gh_json("api","--paginate","--slurp",f"repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=100")
    jobs=[j for p in pages for j in p["jobs"]]
    for row in rows:
        name=f"build / {row['label']} · OBS {row['obs']}"
        found=[j for j in jobs if j["name"]==name]
        required={"Build and verify caller package","Upload verified test package"}
        if row["emit_source"]:required.add("Upload verified source package")
        if len(found)!=1 or found[0]["conclusion"]!="success" or not required<={s["name"] for s in found[0]["steps"] if s["conclusion"]=="success"}:
            raise ValueError(f"Missing successful package job: {name}")

def prepare(args):
    repo=args.repo
    if not re.fullmatch(REPO,repo) or not re.fullmatch(IDENT,args.module):
        raise ValueError("Invalid repository or module")
    run=api(f"repos/{repo}/actions/runs/{args.run_id}")
    validate_run(run,repo,args.run_id,args.attempt,args.revision,args.build_pin,args.build_workflow,args.branch)
    if api(f"repos/{repo}")["default_branch"] != args.branch:
        raise ValueError("Release branch must match repository default")
    if api(f"repos/{repo}/compare/{args.revision}...{args.branch}")["status"] not in ("identical","ahead"):
        raise ValueError("Qualified revision is not on current default branch")
    cmake=content(repo,args.revision,"CMakeLists.txt")
    if re.search(TEMPLATE_PROJECT,cmake):
        validate_version(args.version,cmake,content(repo,args.revision,"buildspec.json"),
                         content(repo,args.revision,"cmake/common/bootstrap.cmake"),args.module)
    else:
        validate_version(args.version,cmake)
    # Read the exact historical workflow, not the working checkout.
    workflow=yaml.load(content(repo,args.revision,".github/workflows/"+args.build_workflow),Loader=UniqueKeysLoader)
    job=workflow["jobs"]["build"]
    cfg=job["with"]
    if (job["uses"]!=f"myrqyry/obs-plugin-ci/.github/workflows/build.yml@{args.build_pin}"
        or cfg.get("engine-revision")!=args.build_pin or cfg.get("module")!=args.module
        or cfg.get("driver")!="caller" or cfg.get("profile")!="full"
        or cfg.get("source-package")!="true" or cfg.get("verify-source-payload")!="true"
        or cfg.get("targets") or cfg.get("obs-versions") or cfg.get("linux-first")=="true"
        or cfg.get("upload-artifacts")=="false"):
        raise ValueError("Require full source-backed native caller contract")
    # Literal caller declaration only; never import or execute caller code.
    hook=ast.parse(content(repo,args.revision,".github/scripts/ci-native.py"))
    flat=False
    for node in hook.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="FLAT_LINUX_LEGACY" for t in node.targets):
            if not isinstance(node.value,ast.Constant) or type(node.value.value) is not bool:
                raise ValueError("Flat layout declaration must be literal")
            flat=node.value.value
    public=cfg.get("package-name") or args.module
    if not re.fullmatch(IDENT,public):raise ValueError("Invalid public package name")
    minimum=int(cfg["minimum-tests"])
    if minimum<1:raise ValueError("Invalid minimum test count")
    engine=args.engine.resolve(strict=True)
    with engine.open("rb") as f: engine_hash=hashlib.file_digest(f,"sha256").hexdigest()
    rows=engine_call(engine,"plan","--module",args.module,"--package-name",public,
                     "--minimum-tests",minimum,"--profile","full","--driver","caller","--source-package")["include"]
    if len(rows)!=8 or {(r["target"],r["obs"]) for r in rows} != {(t,v) for t in ("linux-x86_64","windows-x64","macos-arm64","macos-x86_64") for v in ("32.2.0","33.0.3")}:
        raise ValueError("Unexpected full release matrix")
    check_jobs(repo,args.run_id,rows)
    bases=[f"{public}-{r['target']}-obs{r['obs']}-test" for r in rows]+[public+"-source"]
    selected=select_packages(GitHub().list_artifacts(repo,args.run_id),bases,args.attempt)
    root=args.output.absolute()
    root.mkdir(parents=True,exist_ok=False)
    downloads=root/"downloads";downloads.mkdir()
    for index,(base,item) in enumerate(zip(bases,selected)):
        archive=base+("." + rows[index]["extension"] if index<len(rows) else ".tar.gz")
        files=[archive,"SHA256SUMS"]+(["PAYLOAD-SHA256SUMS"] if base.endswith("-source") else [])
        if item.get("size_in_bytes",0)>MAX_ARTIFACT:raise ValueError("Oversized artifact")
        data=subprocess.check_output(["gh","api",f"repos/{repo}/actions/artifacts/{int(item['id'])}/zip"])
        unpack_artifact(data,item["digest"],downloads/item["name"],files)
    receipt=collect(SimpleNamespace(engine=engine,downloads=downloads,module=args.module,package_name=public,
        minimum_tests=str(minimum),profile="full",target=[],obs_version=[],source_package=True,
        caller_repository=repo,caller_revision=args.revision,workflow_pin=args.build_pin,engine_pin=args.build_pin,
        run_id=str(args.run_id),run_attempt=args.attempt,select_latest=True,planned_matrix_json=None,feature_variant="unknown",flat_linux_legacy=flat))
    with engine.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=engine_hash:raise ValueError("Audit engine changed")
    # Recheck live run after downloading; never promote across a retry race.
    validate_run(api(f"repos/{repo}/actions/runs/{args.run_id}"),repo,args.run_id,args.attempt,args.revision,args.build_pin,args.build_workflow,args.branch)
    assets=root/"assets";assets.mkdir()
    for row,item in zip(rows,selected):
        old=archive_name(public,row["target"],row["obs"])
        new=old.replace("-test.",f"-v{args.version}.")
        shutil.copyfile(downloads/item["name"]/old,assets/new)
    shutil.copyfile(downloads/selected[-1]["name"]/(public+"-source.tar.gz"),assets/f"{public}-v{args.version}-source.tar.gz")
    shutil.copyfile(downloads/selected[-1]["name"]/"PAYLOAD-SHA256SUMS",assets/"PAYLOAD-SHA256SUMS.txt")
    receipt.update(local_audit_engine_sha256=engine_hash,local_engine_revision_verified=False,
                   github_run_success_observed=True,artifact_inventory=selected,
                   draft_only=True,redistribution_review_declared=args.license_reviewed)
    write_json(assets/"qualification.json",receipt)
    sums=[]
    for p in sorted(assets.iterdir()):
        with p.open("rb") as f:sums.append(f"{hashlib.file_digest(f,'sha256').hexdigest()}  {p.name}")
    (assets/"SHA256SUMS.txt").write_text("\n".join(sums)+"\n",encoding="utf-8")
    notes=root/"release-notes.md"
    notes.write_text(f"""Experimental source-backed pre-release of {public} v{args.version}.

Source revision: {args.revision}
Build evidence: https://github.com/{repo}/actions/runs/{args.run_id}/attempts/{args.attempt}

All eight native CI configurations passed. The exact downloaded packages were independently checked for archive integrity, native metadata and corresponding source payload. Match OS, architecture and OBS version. These checks do not certify live OBS runtime, ABI compatibility or notarization across targets. Review installation instructions, limitations and third-party notices in the repository. SHA256SUMS.txt identifies the unchanged promoted archive bytes.
""",encoding="utf-8")
    return assets,notes

def create_draft(args,assets,notes):
    if not args.license_reviewed:raise ValueError("Explicit redistribution review required before draft creation")
    tag="v"+args.version
    releases=gh_json("api","--paginate","--slurp",f"repos/{args.repo}/releases?per_page=100")
    if any(r["tag_name"]==tag for page in releases for r in page):
        raise ValueError("Release already exists; refusing overwrite")
    refs=api(f"repos/{args.repo}/git/matching-refs/tags/{tag}")
    if any(r["ref"]=="refs/tags/"+tag for r in refs):
        raise ValueError("Tag already exists; refusing overwrite")
    subprocess.run(["gh","release","create",tag,"-R",args.repo,"--draft","--prerelease",
                    "--target",args.revision,"--title",f"{args.module} {tag}","--notes-file",str(notes),
                    *map(str,sorted(assets.iterdir()))],check=True)
    observed=gh_json("release","view",tag,"-R",args.repo,"--json","isDraft,isPrerelease,targetCommitish,assets,url")
    if not observed["isDraft"] or not observed["isPrerelease"] or observed["targetCommitish"]!=args.revision:
        raise ValueError("Unexpected draft state; inspect GitHub, do not publish")
    expected={p.name:p.stat().st_size for p in assets.iterdir()}
    if {a["name"]:a["size"] for a in observed["assets"]}!=expected:
        raise ValueError("Draft asset inventory mismatch; inspect before publishing")
    releases=gh_json("api","--paginate","--slurp",f"repos/{args.repo}/releases?per_page=100")
    matches=[r for page in releases for r in page if r["tag_name"]==tag]
    if len(matches)!=1 or not matches[0]["draft"] or not matches[0]["prerelease"]:
        raise ValueError("Draft identity not unique")
    uploaded={a["name"]:a for a in matches[0]["assets"]}
    for path in assets.iterdir():
        with path.open("rb") as f: expected_hash="sha256:"+hashlib.file_digest(f,"sha256").hexdigest()
        if uploaded[path.name].get("digest")!=expected_hash:
            raise ValueError(f"Uploaded asset digest not confirmed: {path.name}")
    print(json.dumps(observed,indent=2))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("repo","module","version","revision","build-pin"):p.add_argument("--"+name,required=True)
    for name in ("run-id","attempt"):p.add_argument("--"+name,required=True,type=int)
    for name in ("engine","output"):p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--branch",choices=RELEASE_BRANCHES,default="main")
    p.add_argument("--build-workflow",choices=BUILD_WORKFLOWS,default="ci.yml")
    p.add_argument("--license-reviewed",action="store_true")
    p.add_argument("--create-draft",action="store_true")
    args=p.parse_args()
    try:
        if args.create_draft and not args.license_reviewed:raise ValueError("Explicit redistribution review required")
        assets,notes=prepare(args)
        if args.create_draft:create_draft(args,assets,notes)
        else:print(f"Prepared {assets}; no GitHub mutation")
    except (OSError,ValueError,KeyError,TypeError,SyntaxError,zipfile.BadZipFile,yaml.YAMLError,subprocess.CalledProcessError) as exc:
        print(f"Release draft failed: {exc}",file=sys.stderr);return 1
    return 0

if __name__=="__main__":sys.exit(main())
