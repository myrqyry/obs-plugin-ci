"""Explicit synchronous offscreen RGBA readback for trusted video sources."""
import ctypes as C
import hashlib
import itertools
import json
import re
from contextlib import ExitStack

ptr = C.c_void_p
u32 = C.c_uint32
boolean = C.c_bool
string = C.c_char_p


class VideoInfo(C.Structure):
    _fields_ = [("graphics_module", string)] + [(name, u32) for name in
        ("fps_num", "fps_den", "base_width", "base_height", "output_width", "output_height")] + [
        ("output_format", C.c_int), ("adapter", u32), ("gpu_conversion", boolean),
        ("colorspace", C.c_int), ("range", C.c_int), ("scale_type", C.c_int)]


def load_video_plan(path):
    with path.open("rb") as stream:
        raw = stream.read(8193)
    if len(raw) > 8192:
        raise ValueError("Video plan exceeds size limit")
    plan = json.loads(raw)
    if not isinstance(plan, dict) or set(plan) != {"schema", "input", "filter", "width", "height",
            "baseline", "filtered", "tolerance"} or type(plan["schema"]) != int or plan["schema"] != 1:
        raise ValueError("Expected schema-1 video plan")
    for role in ("input", "filter"):
        if not isinstance(plan[role], str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", plan[role]):
            raise ValueError("Invalid video object ID")
    for key in ("width", "height"):
        if type(plan[key]) != int or not 16 <= plan[key] <= 512 or plan[key] % 4:
            raise ValueError("Video dimensions must be multiples of four between 16 and 512")
    for stage in ("baseline", "filtered"):
        colors = plan[stage]
        if not isinstance(colors, list) or len(colors) != 2 or any(
            not isinstance(color, list) or len(color) != 4 or any(type(v) != int or not 0 <= v <= 255 for v in color)
            for color in colors):
            raise ValueError("Expected two explicit RGBA colors")
    t = plan["tolerance"]
    if type(t) != int or not 0 <= t <= 8:
        raise ValueError("Invalid video tolerance")
    if not any(abs(a-b) > 2*t for x,y in zip(plan["baseline"], plan["filtered"]) for a,b in zip(x,y)):
        raise ValueError("Video response must differ from bypass")
    return plan


def clear_color(plan):
    # No expected region may accidentally pass when nothing was drawn.
    colors = plan["baseline"] + plan["filtered"]
    for rgb in itertools.product((0,255), repeat=3):
        candidate = (*rgb,255)
        if all(max(abs(a-b) for a,b in zip(candidate,color)) > plan["tolerance"] for color in colors):
            return candidate
    raise ValueError("Cannot choose a distinct clear color")


def graphics_paths(library):
    module = (library.parent / "libobs-opengl.so").resolve(strict=True)
    data = (library.parent.parent / "share/obs/libobs").resolve(strict=True)
    if not module.is_file() or not data.is_dir() or not (data / "default.effect").is_file():
        raise ValueError("Expected sibling SDK OpenGL module and libobs data")
    return module, data


def start_video(lib, bind, library, plan):
    module, data = graphics_paths(library)
    bind(lib, "obs_add_data_path", None, string)(str(data).encode())
    reset = bind(lib, "obs_reset_video", C.c_int, C.POINTER(VideoInfo))
    w,h = plan["width"],plan["height"]
    info = VideoInfo(str(module).encode(), 30, 1, w,h,w,h,6,0,False,3,2,0)
    result = reset(C.byref(info))
    if result != 0:
        raise ValueError(f"libobs offscreen video initialization failed: {result}")


def inspect_video(lib, bind, added, plan):
    def fn(name, result, *args):
        return bind(lib, name, result, *args)
    flags = fn("obs_get_source_output_flags", u32, string)
    create = fn("obs_source_create_private", ptr, string, string, ptr)
    release = fn("obs_source_release", None, ptr)
    attach = fn("obs_source_filter_add", None, ptr, ptr)
    detach = fn("obs_source_filter_remove", None, ptr, ptr)
    parent = fn("obs_filter_get_parent", ptr, ptr)
    count = fn("obs_source_filter_count", C.c_size_t, ptr)
    width = fn("obs_source_get_width", u32, ptr)
    height = fn("obs_source_get_height", u32, ptr)
    enter = fn("obs_enter_graphics", None)
    leave = fn("obs_leave_graphics", None)
    render = fn("obs_source_video_render", None, ptr)
    tex_create = fn("gs_texrender_create", ptr, C.c_int, C.c_int)
    tex_destroy = fn("gs_texrender_destroy", None, ptr)
    tex_reset = fn("gs_texrender_reset", None, ptr)
    tex_begin = fn("gs_texrender_begin", boolean, ptr, u32, u32)
    tex_end = fn("gs_texrender_end", None, ptr)
    texture = fn("gs_texrender_get_texture", ptr, ptr)
    surface_create = fn("gs_stagesurface_create", ptr, u32, u32, C.c_int)
    surface_destroy = fn("gs_stagesurface_destroy", None, ptr)
    stage_texture = fn("gs_stage_texture", None, ptr, ptr)
    map_surface = fn("gs_stagesurface_map", boolean, ptr, C.POINTER(ptr), C.POINTER(u32))
    unmap = fn("gs_stagesurface_unmap", None, ptr)
    clear = fn("gs_clear", None, u32, ptr, C.c_float, C.c_uint8)
    ortho = fn("gs_ortho", None, *([C.c_float]*6))
    blend_push = fn("gs_blend_state_push", None)
    blend_pop = fn("gs_blend_state_pop", None)
    blend = fn("gs_enable_blending", None, boolean)
    cull = fn("gs_set_cull_mode", None, C.c_int)
    cull_mode = fn("gs_get_cull_mode", C.c_int)
    for role in ("input", "filter"):
        if plan[role] not in added[role] or not flags(plan[role].encode()) & 1:
            raise ValueError(f"Video {role} must be newly registered with video flag")
    w,h = plan["width"],plan["height"]
    stages = {}
    with ExitStack() as cleanup:
        source = create(plan["input"].encode(), b"obs-ci-video-input", None)
        if not source:
            raise ValueError("Video input allocation failed")
        cleanup.callback(release, source)
        filt = create(plan["filter"].encode(), b"obs-ci-video-filter", None)
        if not filt:
            raise ValueError("Video filter allocation failed")
        cleanup.callback(release, filt)
        if (width(source),height(source)) != (w,h):
            raise ValueError("Source dimensions do not match plan")
        enter()
        with ExitStack() as graphics:
            graphics.callback(leave)
            target = tex_create(3,0)
            if not target:
                raise ValueError("Cannot create RGBA render target")
            graphics.callback(tex_destroy,target)
            surface = surface_create(w,h,3)
            if not surface:
                raise ValueError("Cannot create staging surface")
            graphics.callback(surface_destroy,surface)
            old_cull = cull_mode()
            graphics.callback(cull,old_cull)
            cull(2)  # GS_NEITHER
            blend_push()
            graphics.callback(blend_pop)
            blend(False)
            renderer = fn("gs_get_renderer", string)()
            def measure(stage, colors):
                tex_reset(target)
                if not tex_begin(target,w,h):
                    raise ValueError("Cannot begin offscreen target")
                try:
                    # Clear to an explicitly distinguishable sentinel.
                    color = (C.c_float*4)(*(v/255 for v in clear_color(plan)))
                    clear(1,C.byref(color),0,0)
                    ortho(0,w,0,h,-100,100)
                    render(source)
                finally:
                    tex_end(target)
                image = texture(target)
                if not image:
                    raise ValueError("Missing offscreen texture")
                stage_texture(surface,image)
                pixels,stride = ptr(),u32()
                if not map_surface(surface,C.byref(pixels),C.byref(stride)):
                    raise ValueError("Cannot map staged frame")
                try:
                    if not pixels or not w*4 <= stride.value <= 65536:
                        raise ValueError("Invalid staging stride")
                    raw = b"".join(C.string_at(pixels.value+y*stride.value,w*4) for y in range(h))
                finally:
                    unmap(surface)
                row = bytes(colors[0])*(w//2)+bytes(colors[1])*(w//2)
                expected = row*h
                error = max(abs(a-b) for a,b in zip(raw,expected))
                if error > plan["tolerance"]:
                    first = next(i for i,(a,b) in enumerate(zip(raw,expected)) if abs(a-b)>plan["tolerance"])
                    raise ValueError(f"{stage} pixel mismatch: max_abs_error={error}, first byte={first}, observed={raw[first]}, expected={expected[first]}")
                stages[stage] = {"sha256_rgba": hashlib.sha256(raw).hexdigest(), "max_abs_error": error,
                                 "left_rgba": list(raw[:4]), "right_rgba": list(raw[w//2*4:w//2*4+4]),
                                 "pixels":w*h}
            measure("baseline",plan["baseline"])
            attach(source,filt)
            try:
                if parent(filt)!=source or count(source)!=1:
                    raise ValueError("Video filter attachment failed")
                measure("filtered",plan["filtered"])
            finally:
                detach(source,filt)
            if parent(filt) or count(source):
                raise ValueError("Video filter detachment failed")
            measure("detached",plan["baseline"])
    return {"schema":1,"scope":"offscreen-source-video-rgba","width":w,"height":h,
            "renderer":renderer.decode("utf-8") if renderer else None,"stages":stages,
            "plan_sha256":hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()}
