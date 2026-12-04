// Real registration fixture, deliberately no graphics/frontend or device I/O.
#include <obs-module.h>
#include <stdlib.h>
#include <util/bmem.h>
OBS_DECLARE_MODULE()
static const char *name(void *unused) { (void)unused; return "Registry probe"; }
static void defaults(obs_data_t *settings) { obs_data_set_default_int(settings, "level", 4); }
static obs_properties_t *properties(void *data)
{
    (void)data;
    obs_properties_t *props = obs_properties_create();
    obs_properties_add_int(props, "level", "Level", 0, 100, 1);
    return props;
}
static void *source_create(obs_data_t *settings, obs_source_t *source)
{
    (void)source;
    int *level = malloc(sizeof(*level));
    if (level) *level = (int)obs_data_get_int(settings, "level");
    return level;
}
static void update(void *data, obs_data_t *settings)
{
    int *level = data;
    *level = (int)obs_data_get_int(settings, "level");
    blog(LOG_INFO, "fixture update: %d", *level);
}
static void source_destroy(void *data)
{
    blog(LOG_INFO, "fixture destroy: %d", *(int *)data);
#ifdef REGISTRY_LEAK_ALLOC
    // Intentional negative control, only compiled in a disposable test module.
    (void)bmalloc(32);
#endif
    free(data);
}
static struct obs_audio_data *filter_audio(void *data, struct obs_audio_data *audio)
{
    float gain = *(int *)data / 16.0f;
    for (size_t c = 0; c < MAX_AV_PLANES && audio->data[c]; ++c)
        for (uint32_t i = 0; i < audio->frames; ++i)
            ((float *)audio->data[c])[i] *= gain;
    return audio;
}
static void destroy(void *data) { (void)data; }
static void *output_create(obs_data_t *settings, obs_output_t *output)
{ (void)settings; return output; }
static bool start(void *data) { (void)data; return true; }
static void stop(void *data, uint64_t ts) { (void)data; (void)ts; }

bool obs_module_load(void)
{
    struct obs_source_info input = {
        .id = "registry_input", .type = OBS_SOURCE_TYPE_INPUT,
        .output_flags = OBS_SOURCE_AUDIO, .get_name = name,
        .create = source_create, .destroy = source_destroy,
        .get_defaults = defaults, .get_properties = properties, .update = update,
    };
    struct obs_source_info filter = input;
    filter.id = "registry_filter";
    filter.type = OBS_SOURCE_TYPE_FILTER;
    filter.filter_audio = filter_audio;
    struct obs_output_info output = {
        .id = "registry_output", .get_name = name,
        .create = output_create, .destroy = destroy, .start = start, .stop = stop,
    };
    obs_register_source(&input);
    obs_register_source(&filter);
    obs_register_output(&output);
    return true;
}
