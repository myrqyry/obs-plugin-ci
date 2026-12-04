#include <QCoreApplication>
#include <obs.h>
#include <callback/calldata.h>
#include <callback/proc.h>
#include <util/platform.h>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstring>

struct Capture {
    std::atomic<unsigned> audioBlocks{0}, audioFrames{0}, videoFrames{0}, badAudio{0}, totalAudioBlocks{0};
    std::atomic<double> leftRms{0}, rightRms{0};
};
static void audio(void *p, obs_source_t *, const struct audio_data *a, bool muted)
{
    auto &c=*static_cast<Capture *>(p);
    if(muted || !a || !a->data[0] || !a->data[1] || !a->frames) return;
    ++c.totalAudioBlocks;
    double sum[2]={};
    for(unsigned channel=0;channel<2;++channel){
        auto *v=reinterpret_cast<const float *>(a->data[channel]);
        for(uint32_t i=0;i<a->frames;++i){
            if(!std::isfinite(v[i])){++c.badAudio;return;}
            sum[channel]+=double(v[i])*v[i];
        }
    }
    double l=std::sqrt(sum[0]/a->frames),r=std::sqrt(sum[1]/a->frames);
    if(l>0.12 && l<0.23 && r>0.05 && r<0.12 && l/r>1.7 && l/r<2.3){
        ++c.audioBlocks;c.audioFrames+=a->frames;c.leftRms=l;c.rightRms=r;
    }
}
static void video(void *p, struct video_data *v)
{
    auto &c=*static_cast<Capture *>(p);
    if(!v || !v->data[0] || v->linesize[0]<64) return;
    unsigned good=0;
    for(unsigned y=0;y<64;++y)
        for(unsigned x=0;x<64;++x)
            if(std::abs(int(v->data[0][y*v->linesize[0]+x])-(x<32?64:192))<=4) ++good;
    if(good==4096) ++c.videoFrames;
}
static bool load(const char *binary,const char *data){
    obs_module_t *m=nullptr;return obs_open_module(&m,binary,data)==MODULE_SUCCESS && m && obs_init_module(m);
}
int main(int argc,char **argv){
    QCoreApplication app(argc,argv);
    if(argc!=9 || strcmp(obs_get_version_string(),"32.2.0"))return 2;
    bool negative=strcmp(argv[8],"positive")!=0;
    if(negative && strcmp(argv[8],"bad-size") && strcmp(argv[8],"bad-host"))return 2;
    if(!obs_startup("en-US",argv[1],nullptr))return 3;
    obs_add_data_path(argv[2]);
    obs_audio_info ai{48000,SPEAKERS_STEREO};
    obs_video_info vi{};
    vi.graphics_module=argv[3];vi.fps_num=30;vi.fps_den=1;vi.base_width=vi.base_height=vi.output_width=vi.output_height=64;
    vi.gpu_conversion=true;vi.output_format=VIDEO_FORMAT_I420;vi.colorspace=VIDEO_CS_709;vi.range=VIDEO_RANGE_PARTIAL;
    if(!obs_reset_audio(&ai)||obs_reset_video(&vi)!=OBS_VIDEO_SUCCESS||!load(argv[4],argv[5])||!load(argv[6],argv[7])){
        obs_shutdown();return 4;
    }
    Capture cap;
    auto *d=obs_data_create();
    obs_data_set_string(d,"url","https://www.tiktok.com/@fixture/video/6742501081818877190");
    obs_data_set_bool(d,"hw",false);obs_data_set_bool(d,"auto_recover",false);obs_data_set_bool(d,"remote_requests",false);
    auto *s=obs_source_create_private("streaming_media_youtube","wrapper-probe",d);obs_data_release(d);
    if(!s){obs_shutdown();return 5;}
    auto *weak=obs_source_get_weak_source(s);
    auto *scene=obs_scene_create_private("wrapper-scene");
    if(!scene || !obs_scene_add(scene,s)){obs_source_release(s);if(scene)obs_scene_release(scene);obs_weak_source_release(weak);obs_shutdown();return 6;}
    obs_source_add_audio_capture_callback(s,audio,&cap);
    obs_add_raw_video_callback(nullptr,video,&cap);
    obs_set_output_source(0,obs_scene_get_source(scene));
    bool playing=false,ended=false,error=false;
    int64_t duration=0;
    uint64_t deadline=os_gettime_ns()+10000000000ULL;
    while(os_gettime_ns()<deadline){
        app.processEvents();
        auto state=obs_source_media_get_state(s);
        if(state==OBS_MEDIA_STATE_PLAYING){playing=true;duration=obs_source_media_get_duration(s);}
        if(state==OBS_MEDIA_STATE_ENDED){ended=true;break;}
        if(state==OBS_MEDIA_STATE_ERROR){error=true;break;}
        os_sleep_ms(10);
    }
    obs_set_output_source(0,nullptr);
    obs_remove_raw_video_callback(video,&cap);
    obs_source_remove_audio_capture_callback(s,audio,&cap);
    calldata_t cd;calldata_init(&cd);bool status=proc_handler_call(obs_source_get_proc_handler(s),"streaming_media_status",&cd);
    const char *errorText=calldata_string(&cd,"error");
    bool expectedError=status && errorText && strstr(errorText,"temporary download unavailable");
    fprintf(stderr,"MEASURE playing=%d ended=%d error=%d duration=%lld video=%u audio_blocks=%u total_audio_blocks=%u audio_frames=%u rms=%f/%f bad_audio=%u expected_error=%d\n",playing,ended,error,(long long)duration,cap.videoFrames.load(),cap.audioBlocks.load(),cap.totalAudioBlocks.load(),cap.audioFrames.load(),cap.leftRms.load(),cap.rightRms.load(),cap.badAudio.load(),expectedError);
    bool pass=negative ? (error && expectedError && !playing && !cap.audioBlocks && !cap.videoFrames) :
      (playing && ended && !error && duration>=3900 && duration<=4100 && cap.videoFrames>=100 && cap.audioFrames>=180000 && cap.audioBlocks+4>=cap.totalAudioBlocks && !cap.badAudio);
    calldata_free(&cd);
    obs_scene_release(scene);obs_source_release(s);
    unsigned waits=0;while(waits<16 && obs_wait_for_destroy_queue())++waits;
    pass=pass&&waits<16&&obs_weak_source_expired(weak);obs_weak_source_release(weak);
    obs_shutdown();
    if(pass)puts("WRAPPER_PROBE_PASS");
    return pass?0:1;
}
