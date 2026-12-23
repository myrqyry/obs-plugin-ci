#include <obs.h>
#include <cstdio>
#include "solid-draw.hpp"
int main(int argc,char **argv) {
    SolidFault fault=SolidFault::None;
    if(!parse_solid_fault(argc,argv,fault)) return 1;
    if(!obs_startup("en-US",nullptr,nullptr)) return 2;
    obs_video_info v{};
    v.graphics_module="libobs-opengl"; v.fps_num=30; v.fps_den=1;
    v.base_width=v.output_width=64; v.base_height=v.output_height=64;
    v.output_format=VIDEO_FORMAT_BGRA; v.colorspace=VIDEO_CS_709;
    v.range=VIDEO_RANGE_FULL; v.scale_type=OBS_SCALE_BILINEAR;
    if(obs_reset_video(&v)!=OBS_VIDEO_SUCCESS) {
        obs_shutdown();
        return 3;
    }
    obs_enter_graphics();
    auto *target=gs_texrender_create(GS_RGBA,GS_ZS_NONE);
    if(!target || !gs_texrender_begin(target,64,64)) {
        if(target) gs_texrender_destroy(target);
        obs_leave_graphics();
        obs_shutdown();
        return 4;
    }
    gs_ortho(0,64,0,64,-100,100);
    const bool drew=draw_solid(fault);
    gs_texrender_end(target);
    if(!drew) {
        gs_texrender_destroy(target);
        obs_leave_graphics();
        obs_shutdown();
        return 6;
    }
    auto *stage=gs_stagesurface_create(64,64,GS_RGBA);
    gs_stage_texture(stage,gs_texrender_get_texture(target));
    uint8_t *pixels=nullptr; uint32_t stride=0;
    if(!gs_stagesurface_map(stage,&pixels,&stride)) {
        gs_stagesurface_destroy(stage);
        gs_texrender_destroy(target);
        obs_leave_graphics();
        obs_shutdown();
        return 5;
    }
    gs_stagesurface_unmap(stage); gs_stagesurface_destroy(stage);
    gs_texrender_destroy(target);
    obs_leave_graphics();
    obs_shutdown();
    return 0;
}
