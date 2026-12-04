"""Explicit module data lookup and translation checks in a trusted worker."""
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import re


def relative(value):
    return (isinstance(value,str) and 1 <= len(value) <= 512
            and all(re.fullmatch(r"[A-Za-z0-9_. -]+", part) and part not in (".","..")
                    for part in value.split("/")))


def key(value):
    return isinstance(value,str) and 1 <= len(value) <= 256 and not any(ord(c)<32 for c in value)


def load_resource_plan(path):
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw)>65536:
        raise ValueError("Resource plan exceeds size limit")
    plan=json.loads(raw)
    if not isinstance(plan,dict) or set(plan)!={"schema","locale","files","strings","missing_files","missing_keys"} or type(plan["schema"])!=int or plan["schema"]!=1:
        raise ValueError("Expected schema-1 resource plan")
    if not isinstance(plan["locale"],str) or not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?",plan["locale"]):
        raise ValueError("Invalid locale")
    files,strings=plan["files"],plan["strings"]
    if not isinstance(files,dict) or not all(relative(p) and isinstance(h,str) and re.fullmatch(r"[a-f0-9]{64}",h) for p,h in files.items()):
        raise ValueError("Invalid resource file expectations")
    if not isinstance(strings,dict) or not all(key(k) and isinstance(v,str) and len(v)<=4096 and "\0" not in v for k,v in strings.items()):
        raise ValueError("Invalid translation expectations")
    for field,validator,positive in (("missing_files",relative,files),("missing_keys",key,strings)):
        values=plan[field]
        if not isinstance(values,list) or not all(validator(v) for v in values) or len(set(values))!=len(values) or set(values)&positive.keys():
            raise ValueError(f"Invalid {field} expectations")
    if not 1<=sum(len(plan[f]) for f in ("files","strings","missing_files","missing_keys"))<=128:
        raise ValueError("Expected 1 to 128 resource checks")
    return plan


def inspect_resources(lib,bind,module,data,plan):
    ptr,string=C.c_void_p,C.c_char_p
    find=bind(lib,"obs_find_module_file",ptr,ptr,string)
    free=bind(lib,"bfree",None,ptr)
    lookup=bind(lib,"obs_module_get_locale_string",C.c_bool,ptr,string,C.POINTER(string))
    root=data.resolve(strict=True)
    files={}
    strings={}
    def resolve(name):
        address=find(module,name.encode("utf-8"))
        if not address:
            return None
        try:
            path=Path(os.fsdecode(C.string_at(address)))
        finally:
            free(address)
        expected=root/name
        if path != expected or path.resolve(strict=True)!=expected or not path.is_file() or path.is_symlink():
            raise ValueError(f"Unexpected resolved module resource: {name}")
        return path
    for name,expected in plan["files"].items():
        path=resolve(name)
        if path is None:
            raise ValueError(f"Missing module resource: {name}")
        with path.open("rb") as stream:
            raw=stream.read(16*1024*1024+1)
        if len(raw)>16*1024*1024:
            raise ValueError(f"Resource size limit: {name}")
        digest=hashlib.sha256(raw).hexdigest()
        if digest!=expected:
            raise ValueError(f"Resource digest mismatch: {name}")
        files[name]={"sha256":digest,"bytes":len(raw)}
    for name in plan["missing_files"]:
        if resolve(name) is not None:
            raise ValueError(f"Unexpected module resource: {name}")
    for name,expected in plan["strings"].items():
        result=string()
        if not lookup(module,name.encode("utf-8"),C.byref(result)) or result.value is None:
            raise ValueError(f"Missing locale key: {name}")
        observed=result.value.decode("utf-8")
        if observed!=expected:
            raise ValueError(f"Locale value mismatch: {name}")
        strings[name]=observed
    for name in plan["missing_keys"]:
        result=string()
        if lookup(module,name.encode("utf-8"),C.byref(result)):
            raise ValueError(f"Unexpected locale key: {name}")
    return {"schema":1,"scope":"explicit-module-resource-and-locale-lookup",
            "locale":plan["locale"],"files":files,"strings":strings,
            "missing_files":plan["missing_files"],"missing_keys":plan["missing_keys"],
            "plan_sha256":hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()}


def verify_resource_result(report,plan):
    if (report.get("schema")!=1 or report.get("scope")!="explicit-module-resource-and-locale-lookup"
            or report.get("plan_sha256")!=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()
            or any(report.get(k)!=plan[k] for k in ("locale","strings","missing_files","missing_keys"))
            or {k:v["sha256"] for k,v in report.get("files",{}).items()}!=plan["files"]):
        raise ValueError("Missing or incomplete resource evidence")

def snapshot_resources(data,plan):
    """Observe exact extracted paths before native code can modify them."""
    root=data.resolve(strict=True)
    result={}
    for name in [*plan["files"],*plan["missing_files"]]:
        path=root/name
        if not path.exists() and not path.is_symlink():
            result[name]=None
            continue
        if path.resolve(strict=True)!=path or path.is_symlink() or not path.is_file():
            raise ValueError(f"Unexpected packaged resource type: {name}")
        with path.open("rb") as stream:
            raw=stream.read(16*1024*1024+1)
        if len(raw)>16*1024*1024:
            raise ValueError(f"Resource size limit: {name}")
        result[name]=hashlib.sha256(raw).hexdigest()
    return result


def verify_packaged_resources(before,data,plan):
    expected={**plan["files"], **{name:None for name in plan["missing_files"]}}
    if before!=expected or snapshot_resources(data,plan)!=before:
        raise ValueError("Resource expectations differ from extracted package or changed during execution")
