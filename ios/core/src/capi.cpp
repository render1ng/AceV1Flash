// capi.cpp: the C interface of acemusic.h over Generator.
#include "acemusic.h"
#include "generator.h"

#include <cstdio>
#include <cstring>
#include <exception>

using namespace acemusic;

struct am_engine {
    Generator      generator;
    am_language_fn detect      = nullptr;
    void *         detect_user = nullptr;
    explicit am_engine(EngineConfig config) : generator(std::move(config)) {}
};

static void write_error(char * error, size_t size, const char * message) {
    if (error && size) {
        snprintf(error, size, "%s", message);
    }
}

static std::string text_or(const char * value) {
    return value ? value : "";
}

extern "C" {

void am_config_defaults(am_config * c) {
    std::memset(c, 0, sizeof(*c));
    c->context     = 24576;
    c->loop_depth  = 2;
    c->draft_text  = 7;
    c->draft_music = 0;
    c->staged      = 0;
    c->gpu_layers  = 999;
}

void am_request_defaults(am_request * r) {
    std::memset(r, 0, sizeof(*r));
    Request defaults;
    r->seed      = -1;
    r->abc       = 1;
    r->music     = 1;
    r->streaming = 1;
    r->redo      = 16;
    r->steps     = 0;
    r->sampler   = "ab3";
    for (int i = 0; i < 3; i++) {
        r->sampling[i] = { defaults.sampling[i].temperature, defaults.sampling[i].top_k, defaults.sampling[i].top_p,
                           defaults.sampling[i].penalty, defaults.sampling[i].window };
    }
}

am_engine * am_engine_create(const am_config * c, char * error, size_t error_size) {
    try {
        if (!c || !c->lm || !c->dit || !c->decoder) {
            throw std::invalid_argument("the language model, DiT and decoder paths are required");
        }
        for (const char * path : { c->lm, c->dit, c->decoder }) {
            FILE * file = fopen(path, "rb");
            if (!file) {
                throw std::invalid_argument(std::string("model file not found: ") + path);
            }
            fclose(file);
        }
        EngineConfig config;
        config.lm          = c->lm;
        config.drafter     = text_or(c->drafter);
        config.dit         = c->dit;
        config.decoder     = c->decoder;
        config.context     = c->context > 0 ? c->context : 24576;
        config.loop_depth  = c->loop_depth ? c->loop_depth : 2;
        config.draft_text  = c->draft_text;
        config.draft_music = c->draft_music;
        config.staged      = c->staged != 0;
        config.gpu_layers  = c->gpu_layers;
        return new am_engine(config);
    } catch (const std::exception & e) {
        write_error(error, error_size, e.what());
        return nullptr;
    }
}

int am_engine_load(am_engine * engine, char * error, size_t error_size) {
    try {
        engine->generator.load();
        return 0;
    } catch (const std::exception & e) {
        write_error(error, error_size, e.what());
        return -1;
    }
}

void am_engine_unload(am_engine * engine) {
    engine->generator.unload();
}

void am_engine_destroy(am_engine * engine) {
    delete engine;
}

void am_set_language_detector(am_engine * engine, am_language_fn detect, void * user) {
    engine->detect      = detect;
    engine->detect_user = user;
    if (!detect) {
        engine->generator.set_language_detector(nullptr);
        return;
    }
    engine->generator.set_language_detector([engine](const std::string & words) {
        char code[16] = { 0 };
        return engine->detect(engine->detect_user, words.c_str(), code, sizeof(code)) ? std::string(code) : std::string();
    });
}

static am_log_fn g_log = nullptr;
static void *    g_log_user = nullptr;

void am_set_log(am_log_fn log, void * user) {
    g_log      = log;
    g_log_user = user;
    if (log) {
        set_log_function([](int level, const char * text, void *) { g_log(g_log_user, level, text); }, nullptr);
    } else {
        set_log_function(nullptr, nullptr);
    }
}

int am_generate(am_engine * engine, const am_request * r, am_event_fn on_event, void * user) {
    Request request;
    request.caption = text_or(r->caption);
    request.lyrics  = text_or(r->lyrics);
    if (r->duration > 0) {
        request.duration = r->duration;
    }
    if (r->max_duration > 0) {
        request.max_duration = r->max_duration;
    }
    if (r->bpm > 0) {
        request.bpm = r->bpm;
    }
    if (r->keyscale && *r->keyscale) {
        request.keyscale = std::string(r->keyscale);
    }
    if (r->timesignature && *r->timesignature) {
        request.timesignature = std::string(r->timesignature);
    }
    if (r->score && *r->score) {
        request.score = std::string(r->score);
    }
    request.seed      = r->seed;
    request.abc       = r->abc != 0;
    request.music     = r->music != 0;
    request.streaming = r->streaming != 0;
    request.redo      = r->redo ? r->redo : 16;
    request.steps     = r->steps;
    request.sampler   = r->sampler ? r->sampler : "ab3";
    for (int i = 0; i < 3; i++) {
        request.sampling[i] = { r->sampling[i].temperature, r->sampling[i].top_k, r->sampling[i].top_p,
                                r->sampling[i].penalty, r->sampling[i].window };
    }
    const std::string status = engine->generator.generate(request, [&](const Event & e) {
        am_event out = { e.type.c_str(), e.json.c_str(), nullptr, 0, 0 };
        if (e.pcm) {
            out.pcm        = e.pcm->samples.data();
            out.pcm_begin  = e.pcm->begin;
            out.pcm_frames = e.pcm->frames();
        }
        if (on_event) {
            on_event(user, &out);
        }
    });
    return status == "complete" ? 0 : status == "cancelled" ? 1 : -1;
}

void am_cancel(am_engine * engine) {
    engine->generator.cancel();
}

const char * am_version(void) {
    return "acemusic-ios 0.1.0 (ACE Music V1 Flash C++ backend, upstream 54cc0996)";
}

}  // extern "C"
