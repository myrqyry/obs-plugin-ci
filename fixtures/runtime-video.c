// Deterministic offscreen video fixture; no capture devices or frontend.
#include <obs-module.h>
#include <stdlib.h>
OBS_DECLARE_MODULE()
static const char *name(void *unused) { (void)unused; return "Video probe"; }
static uint32_t size(void *unused) { (void)unused; return 64; }
static void *create_input(obs_data_t *settings, obs_source_t *source)
{
    (void)settings; (void)source;
    uint8_t pixels[64*64*4];
    for (unsigned y=0; y<64; ++y)
        for (unsigned x=0; x<64; ++x) {
            uint8_t *p = pixels + (y*64+x)*4;
            p[0] = x<32 ? 255 : 0;
            p[1] = x<32 ? 0 : 255;
            p[2] = 0; p[3] = 255;
        }
    const uint8_t *data[] = {pixels};
    obs_enter_graphics();
    gs_texture_t *texture = gs_texture_create(64,64,GS_RGBA,1,data,0);
    obs_leave_graphics();
    return texture;
}
static void destroy_input(void *data)
{
    obs_enter_graphics();
    gs_texture_destroy(data);
    obs_leave_graphics();
}
static void render(void *data, gs_effect_t *unused)
{
    (void)unused;
    gs_effect_t *effect = obs_get_base_effect(OBS_EFFECT_DEFAULT);
    gs_effect_set_texture(gs_effect_get_param_by_name(effect,"image"),data);
    while (gs_effect_loop(effect,"Draw"))
        gs_draw_sprite(data,0,64,64);
}
static void *create_filter(obs_data_t *settings, obs_source_t *source)
{ (void)settings; return source; }
static void destroy_filter(void *data) { (void)data; }
static void mirror(void *data, gs_effect_t *unused)
{
    (void)unused;
    gs_matrix_push();
    gs_matrix_translate3f(64.0f,0.0f,0.0f);
    gs_matrix_scale3f(-1.0f,1.0f,1.0f);
    obs_source_skip_video_filter(data);
    gs_matrix_pop();
}
bool obs_module_load(void)
{
    struct obs_source_info input = {
        .id="video_pattern", .type=OBS_SOURCE_TYPE_INPUT,
        .output_flags=OBS_SOURCE_VIDEO|OBS_SOURCE_CUSTOM_DRAW,
        .get_name=name,.create=create_input,.destroy=destroy_input,
        .get_width=size,.get_height=size,.video_render=render,
    };
    struct obs_source_info filter = {
        .id="video_mirror",.type=OBS_SOURCE_TYPE_FILTER,
        .output_flags=OBS_SOURCE_VIDEO|OBS_SOURCE_CUSTOM_DRAW,
        .get_name=name,.create=create_filter,.destroy=destroy_filter,
        .video_render=mirror,
    };
    obs_register_source(&input);
    obs_register_source(&filter);
    return true;
}
