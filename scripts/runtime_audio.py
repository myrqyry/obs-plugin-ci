"""Deterministic post-filter source capture, not a device or mixer test."""
import ctypes as C
import hashlib
import json
import math
import re
import struct
from contextlib import ExitStack

# Public libobs x86-64 ABI from OBS 32/33 headers.
PLANES = C.c_void_p * 8


class AudioInfo(C.Structure):
    _fields_ = [("samples_per_sec", C.c_uint32), ("speakers", C.c_int)]


class SourceAudio(C.Structure):
    _fields_ = [("data", PLANES), ("frames", C.c_uint32),
                ("speakers", C.c_int), ("format", C.c_int),
                ("samples_per_sec", C.c_uint32), ("timestamp", C.c_uint64)]


class AudioData(C.Structure):
    _fields_ = [("data", PLANES), ("frames", C.c_uint32), ("timestamp", C.c_uint64)]


def load_audio_plan(path):
    with path.open("rb") as stream:
        raw = stream.read(262145)
    if len(raw) > 262144:
        raise ValueError("Audio plan exceeds size limit")
    plan = json.loads(raw)
    if not isinstance(plan, dict) or set(plan) != {
        "schema", "input", "filter", "input_samples", "expected_samples", "tolerance"
    } or type(plan["schema"]) != int or plan["schema"] != 1:
        raise ValueError("Expected schema-1 audio plan")
    for key in ("input", "filter"):
        if not isinstance(plan[key], str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", plan[key]):
            raise ValueError("Invalid audio object ID")
    def sample(value):
        return type(value) in (float, int) and -1 <= value <= 1 and math.isfinite(value)
    frames = None
    for key in ("input_samples", "expected_samples"):
        data = plan[key]
        if not isinstance(data, list) or len(data) != 2:
            raise ValueError("Expected two planar audio channels")
        for channel in data:
            if not isinstance(channel, list) or not 1 <= len(channel) <= 4096 or not all(map(sample, channel)):
                raise ValueError("Invalid audio samples")
            if frames is None:
                frames = len(channel)
            if len(channel) != frames:
                raise ValueError("Audio frame counts differ")
    tolerance = plan["tolerance"]
    if not sample(tolerance) or not 0 < tolerance <= 0.01:
        raise ValueError("Invalid audio tolerance")
    if not any(abs(a-b) > 2*tolerance for x,y in zip(plan["input_samples"], plan["expected_samples"]) for a,b in zip(x,y)):
        raise ValueError("Expected filter response must differ from bypass")
    return plan


def start_audio(lib, bind):
    reset = bind(lib, "obs_reset_audio", C.c_bool, C.POINTER(AudioInfo))
    if not reset(C.byref(AudioInfo(48000, 2))):
        raise ValueError("libobs audio initialization failed")


def inspect_audio(lib, bind, added, plan):
    ptr, string = C.c_void_p, C.c_char_p
    def fn(name, result, *args):
        return bind(lib, name, result, *args)
    flags = fn("obs_get_source_output_flags", C.c_uint32, string)
    create = fn("obs_source_create_private", ptr, string, string, ptr)
    release = fn("obs_source_release", None, ptr)
    attach = fn("obs_source_filter_add", None, ptr, ptr)
    detach = fn("obs_source_filter_remove", None, ptr, ptr)
    count = fn("obs_source_filter_count", C.c_size_t, ptr)
    parent = fn("obs_filter_get_parent", ptr, ptr)
    emit = fn("obs_source_output_audio", None, ptr, C.POINTER(SourceAudio))
    clock = fn("os_gettime_ns", C.c_uint64)
    callback_type = C.CFUNCTYPE(None, ptr, ptr, C.POINTER(AudioData), C.c_bool)
    connect = fn("obs_source_add_audio_capture_callback", None, ptr, callback_type, ptr)
    disconnect = fn("obs_source_remove_audio_capture_callback", None, ptr, callback_type, ptr)

    for role in ("input", "filter"):
        if plan[role] not in added[role] or flags(plan[role].encode()) & 3 != 2:
            raise ValueError(f"Audio {role} must be newly registered, audio-only")
    frames = len(plan["input_samples"][0])
    buffers = [(C.c_float * frames)(*channel) for channel in plan["input_samples"]]
    captured = []
    errors = []

    @callback_type
    def capture(_param, observed_source, data, muted):
        try:
            if len(captured) >= 1 or observed_source != source or not data or muted:
                raise ValueError("Unexpected, duplicate or muted audio capture")
            value = data.contents
            if value.frames != frames or not value.data[0] or not value.data[1]:
                raise ValueError("Unexpected captured frame count or planes")
            samples = [list(C.cast(value.data[i], C.POINTER(C.c_float * frames)).contents) for i in range(2)]
            if any(not math.isfinite(x) for channel in samples for x in channel):
                raise ValueError("Nonfinite captured sample")
            captured.append(samples)
        except Exception as exc:
            if not errors:
                errors.append(str(exc))

    stages = {}
    with ExitStack() as cleanup:
        source = create(plan["input"].encode(), b"obs-ci-audio-input", None)
        if not source:
            raise ValueError("Audio input allocation failed")
        cleanup.callback(release, source)
        filt = create(plan["filter"].encode(), b"obs-ci-audio-filter", None)
        if not filt:
            raise ValueError("Audio filter allocation failed")
        cleanup.callback(release, filt)
        connect(source, capture, None)
        cleanup.callback(disconnect, source, capture, None)
        timestamp = clock()
        def measure(stage, expected, index):
            captured.clear()
            errors.clear()
            # Refill each submitted block; do not assume the plugin leaves it unchanged.
            for i, channel in enumerate(plan["input_samples"]):
                buffers[i][:] = channel
            audio = SourceAudio(PLANES(*(C.addressof(b) for b in buffers)), frames,
                                2, 8, 48000, timestamp + index * frames * 1000000000 // 48000)
            emit(source, C.byref(audio))
            if errors or len(captured) != 1:
                raise ValueError(f"{stage} capture failed: {errors}")
            actual = captured[0]
            error = max(abs(a-b) for x,y in zip(actual, expected) for a,b in zip(x,y))
            if error > plan["tolerance"]:
                raise ValueError(f"{stage} sample mismatch: max_abs_error={error}")
            packed = b"".join(struct.pack("<f", n) for channel in actual for n in channel)
            stages[stage] = {"samples": actual, "max_abs_error": error,
                             "sha256_f32le_planar": hashlib.sha256(packed).hexdigest()}
        measure("baseline", plan["input_samples"], 0)
        attach(source, filt)
        try:
            if parent(filt) != source or count(source) != 1:
                raise ValueError("Audio filter attachment failed")
            measure("filtered", plan["expected_samples"], 1)
        finally:
            detach(source, filt)
        if parent(filt) or count(source):
            raise ValueError("Audio filter detachment failed")
        measure("detached", plan["input_samples"], 2)
    return {"schema": 1, "scope": "post-filter-source-audio-capture",
            "sample_rate": 48000, "channels": 2, "frames": frames,
            "input": plan["input"], "filter": plan["filter"], "tolerance": plan["tolerance"],
            "plan_sha256": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
            "stages": stages}
