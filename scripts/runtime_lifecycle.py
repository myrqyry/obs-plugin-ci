"""Explicit private audio/non-video source lifecycle checks for trusted libobs."""
import ctypes
import json
import math
import re
import threading
from contextlib import ExitStack


def load_plan(path):
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Lifecycle plan exceeds size limit")
    plan = json.loads(raw)
    if not isinstance(plan, dict) or set(plan) not in ({"schema", "cases"}, {"schema", "cases", "repeat"}) or type(plan["schema"]) != int or plan["schema"] != 1:
        raise ValueError("Expected schema-1 lifecycle plan")
    cases = plan["cases"]
    if not isinstance(cases, list) or not 1 <= len(cases) <= 16:
        raise ValueError("Expected 1 to 16 lifecycle cases")
    def identifier(value):
        return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value))
    def scalar(value):
        return (type(value) in (bool, int, str, float) and
                (not isinstance(value, str) or len(value) <= 4096) and
                (type(value) != float or math.isfinite(value)) and
                (type(value) != int or -(2**63) <= value < 2**63))
    for case in cases:
        if not isinstance(case, dict) or set(case) not in ({"input"}, {"input", "filter"}):
            raise ValueError("Each lifecycle case requires input and optional filter")
        for spec in case.values():
            if not isinstance(spec, dict) or set(spec) != {"id", "defaults", "properties", "update"} or not identifier(spec["id"]):
                raise ValueError("Invalid lifecycle object specification")
            for field in ("defaults", "update"):
                values = spec[field]
                if (not isinstance(values, dict) or not 1 <= len(values) <= 64 or
                        not all(identifier(k) and scalar(v) for k, v in values.items())):
                    raise ValueError(f"Invalid lifecycle {field}")
            names = spec["properties"]
            if (not isinstance(names, list) or not 1 <= len(names) <= 64 or
                    not all(identifier(n) for n in names) or len(set(names)) != len(names)):
                raise ValueError("Invalid lifecycle properties")
    if "repeat" in plan:
        repeat = plan["repeat"]
        if not isinstance(repeat, dict) or set(repeat) != {"warmup", "iterations", "max_allocation_growth"}:
            raise ValueError("Invalid lifecycle repetition policy")
        for key, low, high in (("warmup", 1, 16), ("iterations", 2, 128), ("max_allocation_growth", 0, 10000)):
            if type(repeat[key]) != int or not low <= repeat[key] <= high:
                raise ValueError(f"Invalid lifecycle repeat {key}")
        if (repeat["warmup"] + repeat["iterations"]) * sum(map(len, cases)) > 512:
            raise ValueError("Lifecycle repetition object limit exceeded")
    return plan


def inspect_lifecycle(lib, bind, added, plan, callback_refs):
    ptr, string, boolean = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_bool
    def fn(name, result, *args):
        return bind(lib, name, result, *args)
    flags = fn("obs_get_source_output_flags", ctypes.c_uint32, string)
    create = fn("obs_source_create_private", ptr, string, string, ptr)
    release = fn("obs_source_release", None, ptr)
    defaults = fn("obs_get_source_defaults", ptr, string)
    settings = fn("obs_source_get_settings", ptr, ptr)
    data_json = fn("obs_data_get_json_with_defaults", string, ptr)
    data_from_json = fn("obs_data_create_from_json", ptr, string)
    data_release = fn("obs_data_release", None, ptr)
    update = fn("obs_source_update", None, ptr, ptr)
    get_props = fn("obs_source_properties", ptr, ptr)
    props_free = fn("obs_properties_destroy", None, ptr)
    first = fn("obs_properties_first", ptr, ptr)
    next_prop = fn("obs_property_next", boolean, ctypes.POINTER(ptr))
    prop_name = fn("obs_property_name", string, ptr)
    prop_type = fn("obs_property_get_type", ctypes.c_int, ptr)
    weak_ref = fn("obs_source_get_weak_source", ptr, ptr)
    weak_release = fn("obs_weak_source_release", None, ptr)
    expired = fn("obs_weak_source_expired", boolean, ptr)
    add = fn("obs_source_filter_add", None, ptr, ptr)
    remove = fn("obs_source_filter_remove", None, ptr, ptr)
    lookup = fn("obs_source_get_filter_by_name", ptr, ptr, string)
    count = fn("obs_source_filter_count", ctypes.c_size_t, ptr)
    parent = fn("obs_filter_get_parent", ptr, ptr)
    handler = fn("obs_source_get_signal_handler", ptr, ptr)
    callback_type = ctypes.CFUNCTYPE(None, ptr, ptr)
    connect = fn("signal_handler_connect", None, ptr, string, callback_type, ptr)

    def read_settings(data):
        if not data:
            raise ValueError("Missing source settings")
        try:
            raw = data_json(data)
            if not raw or len(raw) > 1024 * 1024:
                raise ValueError("Missing or excessive settings JSON")
            return json.loads(raw)
        finally:
            data_release(data)

    def require_values(actual, expected, label):
        for key, value in expected.items():
            if key not in actual or type(actual[key]) != type(value) or actual[key] != value:
                raise ValueError(f"{label} mismatch for {key}")

    def properties(source):
        props = get_props(source)
        if not props:
            raise ValueError("Missing source properties")
        try:
            current = ptr(first(props))
            result = {}
            for _ in range(4096):
                if not current:
                    return result
                name = prop_name(current)
                if not name:
                    raise ValueError("Unnamed property")
                name = name.decode("utf-8")
                if name in result:
                    raise ValueError("Duplicate property name")
                result[name] = prop_type(current)
                if not next_prop(ctypes.byref(current)):
                    return result
            raise ValueError("Property enumeration exceeded bound")
        finally:
            props_free(props)

    # Refuse video-deferred updates instead of pretending an OBS settings
    # merge proves the plugin update callback ran without a video thread.
    for case in plan["cases"]:
        for role, spec in case.items():
            if spec["id"] not in added[role]:
                raise ValueError(f"Lifecycle {role} must be newly registered: {spec['id']}")
            if flags(spec["id"].encode()) & 1:  # OBS_SOURCE_VIDEO
                raise ValueError("Lifecycle video sources require a separate graphics-enabled probe")
    reports = []
    for index, case in enumerate(plan["cases"]):
        report = {}
        handles = {}
        events = {}
        with ExitStack() as weak_cleanup, ExitStack() as strong_cleanup:
            for role, spec in case.items():
                ident = spec["id"].encode()
                name = f"obs-ci-{index}-{role}".encode()
                initial = read_settings(defaults(ident))
                require_values(initial, spec["defaults"], "Default settings")
                source = create(ident, name, None)
                if not source:
                    raise ValueError(f"Failed to allocate {role}")
                strong_cleanup.callback(release, source)
                weak = weak_ref(source)
                if not weak:
                    raise ValueError("Missing source weak reference")
                weak_cleanup.callback(weak_release, weak)
                handles[role] = (source, weak, name)
                signals = handler(source)
                if not signals:
                    raise ValueError("Missing source signal handler")
                events[role] = {}
                for event in ("update", "destroy"):
                    observed = threading.Event()
                    callback = callback_type(lambda _p, _cd, observed=observed: observed.set())
                    callback_refs.append(callback)
                    connect(signals, event.encode(), callback, None)
                    events[role][event] = observed
                props = properties(source)
                if not set(spec["properties"]) <= props.keys():
                    raise ValueError(f"Missing required properties for {role}")
                change = data_from_json(json.dumps(spec["update"], allow_nan=False).encode())
                if not change:
                    raise ValueError("Invalid update data")
                try:
                    update(source, change)
                finally:
                    data_release(change)
                if not events[role]["update"].is_set():
                    raise ValueError(f"No synchronous update signal for {role}; callback may be absent or creation failed")
                current = read_settings(settings(source))
                require_values(current, spec["update"], "Updated settings")
                report[role] = {"id": spec["id"], "defaults": {k: initial[k] for k in spec["defaults"]},
                                "properties": props, "updated_settings": {k: current[k] for k in spec["update"]},
                                "update_signal": True}
            if "filter" in handles:
                source, _, _ = handles["input"]
                filt, _, name = handles["filter"]
                add(source, filt)
                try:
                    found = lookup(source, name)
                    try:
                        if found != filt or parent(filt) != source or count(source) != 1:
                            raise ValueError("Filter attachment not observed")
                    finally:
                        if found:
                            release(found)
                    report["attached"] = True
                finally:
                    remove(source, filt)
                found = lookup(source, name)
                if found:
                    release(found)
                if found or parent(filt) or count(source):
                    raise ValueError("Filter detachment not observed")
                report["detached"] = True
            strong_cleanup.close()
            for role, (_, weak, _) in handles.items():
                if not expired(weak) or not events[role]["destroy"].wait(5):
                    raise ValueError(f"Source release/destruction signal not observed: {role}")
                report[role].update(weak_expired=True, destroy_signal=True)
        reports.append(report)
    return {"schema": 1, "scope": "private-source-non-video-lifecycle", "cases": reports}

def inspect_repeated_lifecycle(lib, bind, added, plan, callback_refs):
    """Sample OBS allocator balance only after the destruction queue drains."""
    repeat = plan["repeat"]
    drain = bind(lib, "obs_wait_for_destroy_queue", ctypes.c_bool)
    allocations = bind(lib, "bnum_allocs", ctypes.c_long)
    def cycle():
        report = inspect_lifecycle(lib, bind, added, plan, callback_refs)
        # Both media threads were explicitly initialized by the caller.
        # OBS 32's queue wait returns whether additional tasks were processed,
        # not success. Wait until a pass observes no further work.
        for _ in range(16):
            if not drain():
                break
        else:
            raise ValueError("OBS destruction queue did not settle")
        count = allocations()
        if count < 0:
            raise ValueError("Invalid OBS allocation count")
        return report, count

    warmup_counts = []
    for _ in range(repeat["warmup"]):
        _, count = cycle()
        warmup_counts.append(count)
    baseline = warmup_counts[-1]
    samples = []
    for index in range(repeat["iterations"]):
        report, count = cycle()
        samples.append(count)
        if count - baseline > repeat["max_allocation_growth"]:
            raise ValueError(f"OBS allocation growth exceeded: cycle {index+1}, baseline={baseline}, "
                             f"observed={count}, allowed={repeat['max_allocation_growth']}")
    report["repetition"] = {
        "schema": 1, "scope": "process-wide-libobs-allocation-count-after-destroy-queue",
        **repeat, "warmup_counts": warmup_counts, "baseline": baseline,
        "samples": samples, "peak_growth": max(0, max(samples)-baseline),
        "final_growth": samples[-1]-baseline,
        "completed_objects": (repeat["warmup"]+repeat["iterations"]) * sum(map(len, plan["cases"])),
    }
    return report
