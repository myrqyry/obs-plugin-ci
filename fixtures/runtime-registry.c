// Real registration fixture, deliberately no graphics/frontend or device I/O.
#include <obs-module.h>
OBS_DECLARE_MODULE()
static const char *name(void *unused) { (void)unused; return "Registry probe"; }
static void *source_create(obs_data_t *settings, obs_source_t *source)
{ (void)settings; return source; }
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
        .create = source_create, .destroy = destroy,
    };
    struct obs_source_info filter = input;
    filter.id = "registry_filter";
    filter.type = OBS_SOURCE_TYPE_FILTER;
    struct obs_output_info output = {
        .id = "registry_output", .get_name = name,
        .create = output_create, .destroy = destroy, .start = start, .stop = stop,
    };
    obs_register_source(&input);
    obs_register_source(&filter);
    obs_register_output(&output);
    return true;
}
