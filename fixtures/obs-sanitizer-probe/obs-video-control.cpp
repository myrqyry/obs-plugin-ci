#include <obs.h>
#include <cstdio>
#include <graphics/vec4.h>
#include <thread>
#include <chrono>
int main() {
    if(!obs_startup("en-US",nullptr,nullptr)) return 2;
    obs_video_info v{};
    v.graphics_module="libobs-opengl"; v.fps_num=30; v.fps_den=1;
    v.base_width=v.output_width=64; v.base_height=v.output_height=64;
    v.output_format=VIDEO_FORMAT_BGRA; v.colorspace=VIDEO_CS_709;
    v.range=VIDEO_RANGE_FULL; v.scale_type=OBS_SCALE_BILINEAR;
    if(obs_reset_video(&v)!=OBS_VIDEO_SUCCESS) return 3;
    obs_source_info i{};
    i.id="diagnostic_input"; i.type=OBS_SOURCE_TYPE_INPUT;
    i.output_flags=OBS_SOURCE_VIDEO|OBS_SOURCE_CUSTOM_DRAW;
    i.get_name=+[](void*){return "Dependency diagnostic";};
    i.create=+[](obs_data_t*,obs_source_t *self)->void*{return self;};
    i.destroy=+[](void*){};
    i.get_width=i.get_height=+[](void*)->uint32_t{return 64;};
    i.video_render=+[](void*,gs_effect_t*) {
        auto *effect=obs_get_base_effect(OBS_EFFECT_SOLID);
        vec4 color; vec4_set(&color,0.25f,0.5f,0.75f,1.f);
        gs_effect_set_vec4(gs_effect_get_param_by_name(effect,"color"),&color);
        while(gs_effect_loop(effect,"Solid")) gs_draw_sprite(nullptr,0,64,64);
    };
    obs_register_source(&i);
    auto *source=obs_source_create(i.id,"Diagnostic",nullptr,nullptr);
    if(!source) return 4;
    obs_set_output_source(0,source);
    auto output=+[](void*,video_data*){};
    obs_add_raw_video_callback(nullptr,output,nullptr);
    std::this_thread::sleep_for(std::chrono::milliseconds(500));
    obs_remove_raw_video_callback(output,nullptr);
    obs_set_output_source(0,nullptr);
    obs_source_release(source); obs_wait_for_destroy_queue();
    obs_shutdown();
    return 0;
}
