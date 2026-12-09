#include <obs.h>
#include <cstdio>
int main() {
    if(!obs_startup("en-US",nullptr,nullptr)) return 2;
    obs_video_info v{};
    v.graphics_module="libobs-opengl"; v.fps_num=30; v.fps_den=1;
    v.base_width=v.output_width=64; v.base_height=v.output_height=64;
    v.output_format=VIDEO_FORMAT_BGRA; v.colorspace=VIDEO_CS_709;
    v.range=VIDEO_RANGE_FULL; v.scale_type=OBS_SCALE_BILINEAR;
    if(obs_reset_video(&v)!=OBS_VIDEO_SUCCESS) return 3;
    obs_enter_graphics(); obs_leave_graphics();
    obs_shutdown();
    return 0;
}
