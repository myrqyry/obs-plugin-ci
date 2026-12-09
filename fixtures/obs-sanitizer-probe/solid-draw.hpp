#pragma once
#include <obs.h>
#include <graphics/vec4.h>
#include <cstdio>
#include <cstring>

enum class SolidFault { None, MissingEffect, MissingParameter };
inline bool parse_solid_fault(int argc, char **argv, SolidFault &fault) {
    if(argc==1) return true;
    if(argc!=2) return false;
    if(std::strcmp(argv[1],"--missing-effect")==0) fault=SolidFault::MissingEffect;
    else if(std::strcmp(argv[1],"--missing-parameter")==0) fault=SolidFault::MissingParameter;
    else return false;
    return true;
}

// The diagnostic must actually render; missing dependencies are failures,
// not successful no-op controls. Test-only flags exercise both guards.
inline bool draw_solid(SolidFault fault) {
    auto *effect=fault==SolidFault::MissingEffect ? nullptr : obs_get_base_effect(OBS_EFFECT_SOLID);
    if(!effect) {
        std::fputs("Missing OBS solid effect\n",stderr);
        return false;
    }
    auto *param=gs_effect_get_param_by_name(effect,
        fault==SolidFault::MissingParameter ? "diagnostic_missing_parameter" : "color");
    if(!param) {
        std::fputs("Missing OBS solid color parameter\n",stderr);
        return false;
    }
    vec4 color; vec4_set(&color,0.25f,0.5f,0.75f,1.f);
    gs_effect_set_vec4(param,&color);
    bool drew=false;
    while(gs_effect_loop(effect,"Solid")) {
        gs_draw_sprite(nullptr,0,64,64);
        drew=true;
    }
    return drew;
}
