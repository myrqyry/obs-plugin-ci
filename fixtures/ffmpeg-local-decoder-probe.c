#include <obs.h>
#include <util/platform.h>
#include <stdatomic.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct capture {
    atomic_uint samples, bad, blocks;
};
static void audio(void *param, obs_source_t *source, const struct audio_data *data, bool muted)
{
    (void)source;
    struct capture *c = param;
    if (!data || !data->data[0] || !data->data[1] || muted) {
        atomic_fetch_add(&c->bad, 1);
        return;
    }
    const float *left = (const float *)data->data[0];
    const float *right = (const float *)data->data[1];
    unsigned bad = 0;
    for (uint32_t i = 0; i < data->frames; ++i)
        if (!isfinite(left[i]) || !isfinite(right[i]) ||
            fabsf(left[i] - 0.25f) > 0.00001f || fabsf(right[i] + 0.125f) > 0.00001f)
            ++bad;
    atomic_fetch_add(&c->bad, bad);
    atomic_fetch_add(&c->samples, data->frames);
    atomic_fetch_add(&c->blocks, 1);
}
int main(int argc, char **argv)
{
    if (argc != 8 || strcmp(obs_get_version_string(), "32.2.0") != 0)
        return 2;
    char *end;
    long left = strtol(argv[7], &end, 10);
    if (end == argv[7] || *end || left < 0 || left > 255)
        return 2;
    if (!obs_startup("en-US", argv[1], NULL))
        return 3;
    obs_add_data_path(argv[2]);
    struct obs_audio_info ai = {.samples_per_sec=48000, .speakers=SPEAKERS_STEREO};
    struct obs_video_info vi = {.graphics_module=argv[3], .fps_num=30, .fps_den=1,
        .base_width=64, .base_height=64, .output_width=64, .output_height=64,
        .output_format=VIDEO_FORMAT_RGBA, .colorspace=VIDEO_CS_709, .range=VIDEO_RANGE_FULL};
    int result = 1;
    obs_module_t *module = NULL;
    if (!obs_reset_audio(&ai) || obs_reset_video(&vi) != OBS_VIDEO_SUCCESS ||
        obs_open_module(&module, argv[4], argv[5]) != MODULE_SUCCESS ||
        !module || !obs_init_module(module))
        goto shutdown;
    obs_data_t *settings = obs_data_create();
    obs_data_set_bool(settings,"is_local_file",true);
    obs_data_set_string(settings,"local_file",argv[6]);
    obs_data_set_bool(settings,"restart_on_activate",true);
    obs_data_set_bool(settings,"close_when_inactive",false);
    obs_data_set_bool(settings,"looping",false);
    obs_data_set_bool(settings,"hw_decode",false);
    obs_source_t *source = obs_source_create_private("ffmpeg_source","decoder-probe",settings);
    obs_data_release(settings);
    if (!source) goto shutdown;
    struct capture cap = {0};
    obs_source_set_audio_mixers(source,0);
    obs_source_add_audio_capture_callback(source,audio,&cap);
    obs_source_inc_active(source);
    obs_source_inc_showing(source);
    unsigned frames=0,bad_plane_samples=0;
    uint64_t previous=0;
    bool ended=false, playing=false;
    uint64_t deadline=os_gettime_ns()+6000000000ULL;
    while (os_gettime_ns()<deadline) {
        struct obs_source_frame *frame=obs_source_get_frame(source);
        if (frame) {
            if (frame->width!=64 || frame->height!=64 ||
                frame->format!=VIDEO_FORMAT_I420 || !frame->data[0] || !frame->data[1] || !frame->data[2] ||
                frame->linesize[0]<64 || frame->linesize[1]<32 || frame->linesize[2]<32) {
                fprintf(stderr,"unexpected video format %d %ux%u\n",frame->format,frame->width,frame->height);
                ++bad_plane_samples;
            } else {
                for (unsigned y=0;y<64;++y)
                    for (unsigned x=0;x<64;++x)
                        if (frame->data[0][y*frame->linesize[0]+x]!=(x<32?left:192)) ++bad_plane_samples;
                for (unsigned plane=1;plane<3;++plane)
                    for (unsigned y=0;y<32;++y)
                        for (unsigned x=0;x<32;++x)
                            if (frame->data[plane][y*frame->linesize[plane]+x]!=128) ++bad_plane_samples;
            }
            if (frame->timestamp>previous) {++frames;previous=frame->timestamp;}
            obs_source_release_frame(source,frame);
        }
        enum obs_media_state state=obs_source_media_get_state(source);
        if (state==OBS_MEDIA_STATE_PLAYING) playing=true;
        if (state==OBS_MEDIA_STATE_ENDED) {ended=true;break;}
        if (state==OBS_MEDIA_STATE_ERROR) break;
        os_sleep_ms(5);
    }
    obs_source_remove_audio_capture_callback(source,audio,&cap);
    int64_t duration=obs_source_media_get_duration(source);
    printf("MEASURE frames=%u bad_plane_samples=%u audio_frames=%u bad_audio=%u blocks=%u playing=%d ended=%d duration_ms=%lld\n",
           frames,bad_plane_samples,atomic_load(&cap.samples),atomic_load(&cap.bad),atomic_load(&cap.blocks),
           playing,ended,(long long)duration);
    result = !(playing && ended && frames>=45 && !bad_plane_samples &&
               atomic_load(&cap.samples)==96000 && !atomic_load(&cap.bad) && duration==2000);
    obs_source_dec_showing(source);
    obs_source_dec_active(source);
    obs_weak_source_t *weak=obs_source_get_weak_source(source);
    obs_source_release(source);
    unsigned waits=0;
    while (waits<16 && obs_wait_for_destroy_queue()) ++waits;
    if (waits==16 || !obs_weak_source_expired(weak)) result=1;
    obs_weak_source_release(weak);
shutdown:
    obs_shutdown();
    if (!result) puts("DECODER_PROBE_PASS");
    return result;
}
