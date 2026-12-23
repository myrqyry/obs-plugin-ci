#include <obs.h>
#include <callback/calldata.h>
#include <callback/proc.h>
#include <stdio.h>
#include <string.h>

static int failures;
static void require(bool ok, const char *message)
{
    if (!ok) { fprintf(stderr,"probe rejected: %s\n",message); ++failures; }
}
static bool load(const char *binary, const char *data)
{
    obs_module_t *module = NULL;
    return obs_open_module(&module,binary,data)==MODULE_SUCCESS && module && obs_init_module(module);
}
static bool registered(const char *id)
{
    const char *found;
    for(size_t i=0;obs_enum_input_types(i,&found);++i)
        if(strcmp(found,id)==0) return true;
    return false;
}
struct child_state { obs_source_t *parent; obs_weak_source_t *weak; unsigned count; };
static void child_cb(obs_source_t *parent,obs_source_t *child,void *arg)
{
    struct child_state *state=arg;
    ++state->count;
    require(parent==state->parent && child!=NULL,"invalid child");
    if(!child) return;
    require(strcmp(obs_source_get_id(child),"ffmpeg_source")==0,"wrong decoder ID");
    require(obs_source_get_audio_mixers(child)==0,"child mixer not disabled");
    calldata_t cd; calldata_init(&cd);
    fprintf(stderr,"PHASE decoder-proc\n");
    require(proc_handler_call(obs_source_get_proc_handler(child),"get_duration",&cd),"decoder context/procedure absent");
    require(calldata_int(&cd,"duration")==0,"unexpected decoder duration");
    calldata_free(&cd);
    if(!state->weak) state->weak=obs_source_get_weak_source(child);
}
static void inspect(const char *id)
{
    if(!registered(id)){require(false,"caller input absent");return;}
    obs_data_t *settings=obs_data_create();
    obs_data_set_string(settings,"url","");
    obs_data_set_bool(settings,"remote_requests",false);
    obs_data_set_bool(settings,"auto_recover",false);
    obs_data_set_bool(settings,"hw",false);
    obs_source_t *source=obs_source_create_private(id,id,settings);
    obs_data_release(settings);
    if(!source){require(false,"source allocation failed");return;}
    obs_weak_source_t *weak=obs_source_get_weak_source(source);
    calldata_t cd; calldata_init(&cd);
    fprintf(stderr,"PHASE status\n");
    bool called=proc_handler_call(obs_source_get_proc_handler(source),"streaming_media_status",&cd);
    require(called,"caller creation did not register status procedure");
    if(called){
        const char *title=calldata_string(&cd,"title");
        const char *error=calldata_string(&cd,"error");
        require(title && strcmp(title,"")==0,"nonempty title");
        require(error && strcmp(error,"")==0,"nonempty error");
    fprintf(stderr,"PHASE state\n");
        require(obs_source_media_get_state(source)==OBS_MEDIA_STATE_STOPPED,"not stopped");
        struct child_state state={.parent=source};
    fprintf(stderr,"PHASE children\n");
        obs_source_enum_active_sources(source,child_cb,&state);
        require(state.count==1 && state.weak,"expected exactly one decoder");
    fprintf(stderr,"PHASE release\n");
        obs_source_release(source);
    fprintf(stderr,"PHASE drain\n");
        for(int i=0;i<16 && obs_wait_for_destroy_queue();++i){}
    fprintf(stderr,"PHASE expiry\n");
        require(obs_weak_source_expired(weak),"parent ref retained");
        if(state.weak){
            require(obs_weak_source_expired(state.weak),"decoder ref retained");
            obs_weak_source_release(state.weak);
        }
    } else obs_source_release(source);
    calldata_free(&cd);
    obs_weak_source_release(weak);
    if(!failures) printf("PROBE_PASS %s stopped, real status and decoder procedures, parent/child released\n",id);
}
int main(int argc,char **argv)
{
    if(argc!=8 || strcmp(obs_get_version_string(),"32.2.0")!=0) return 2;
    if(!obs_startup("en-US",argv[1],NULL)) return 3;
    obs_add_data_path(argv[2]);
    struct obs_audio_info ai={.samples_per_sec=48000,.speakers=SPEAKERS_STEREO};
    struct obs_video_info vi={.graphics_module=argv[3],.fps_num=30,.fps_den=1,
        .base_width=64,.base_height=64,.output_width=64,.output_height=64,
        .output_format=VIDEO_FORMAT_RGBA,.colorspace=VIDEO_CS_709,.range=VIDEO_RANGE_FULL};
    if(!obs_reset_audio(&ai) || obs_reset_video(&vi)!=OBS_VIDEO_SUCCESS){obs_shutdown();return 4;}
    if(strcmp(argv[4],"-")!=0) require(load(argv[4],argv[5]),"FFmpeg module load failed");
    require(registered("ffmpeg_source"),"required ffmpeg_source not registered");
    if(!failures) require(load(argv[6],argv[7]),"caller module load failed");
    if(!failures){inspect("streaming_media_audio");inspect("streaming_media_youtube");}
    fprintf(stderr,"PHASE shutdown\n");
    obs_shutdown();
    if(!failures) puts("PROBE_SHUTDOWN_COMPLETE");
    return failures?1:0;
}
