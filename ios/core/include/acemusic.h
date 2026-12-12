/* acemusic.h: ACE Music V1 Flash on the device, as a C library for Swift (and any C caller).
 *
 * One engine holds the three models: the looped language model (llama.cpp), the DiT and the
 * audio decoder (ggml). am_generate() runs one song on the calling thread and reports it
 * through a callback: JSON events, and 48 kHz interleaved stereo PCM as it becomes playable.
 *
 *   am_config config;
 *   am_config_defaults(&config);
 *   config.lm = ".../lm-Q4_K_M.gguf"; config.dit = ".../dit.gguf"; config.decoder = ".../decoder.gguf";
 *   char error[512];
 *   am_engine * engine = am_engine_create(&config, error, sizeof error);
 *
 *   am_request request;
 *   am_request_defaults(&request);
 *   request.caption = "dreamy synth-pop, female vocals";
 *   am_generate(engine, &request, on_event, user);   // blocks until the song ends
 *
 * Events (am_event.type, am_event.json):
 *   status            {"status":"running","seed":N}
 *   loading / loaded  {"model":"lm"|"audio", "seconds":..}
 *   metadata_preview  {"metadata":{...}}          plan fields as the model writes them
 *   metadata          {"metadata":{...},"condition":{...}}
 *   abc               {"text":"X:1..."}           the score so far
 *   lm_progress       {"stage":"plan"|"abc"|"music","tokens":N,"seconds":S}
 *   stage_end, retry, warning, dit_condition, dit, decoder, stage_handoff
 *   pcm               {"begin":B,"frames":F}       with pcm/pcm_begin/pcm_frames set
 *   error             {"message":"..."}
 *   result            {"status":"complete"|"cancelled"|"failed","seed":N,"plan":..,"abc":..,
 *                      "metadata":{..},"condition":{..},"samples":N,"music_frames":N}
 * Every song ends with exactly one "result" event. Callbacks arrive on the generating thread
 * and on the language model's thread, never two at once.
 */
#ifndef ACEMUSIC_H
#define ACEMUSIC_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define AM_SAMPLE_RATE 48000

typedef struct am_engine am_engine;

typedef struct {
    const char * lm;        /* looped language-model GGUF */
    const char * drafter;   /* optional DSpark draft GGUF, or NULL */
    const char * dit;       /* dit.gguf */
    const char * decoder;   /* decoder.gguf */
    int context;            /* language-model context in tokens (default 24576) */
    int loop_depth;         /* 1, 2 (default) or 3 passes through the recurrent block */
    int draft_text;         /* draft proposals per round in text stages (default 7; 0: no drafter) */
    int draft_music;        /* draft proposals per round for music tokens (default 0) */
    int staged;             /* 1: one model set in memory at a time (smaller devices) */
    int gpu_layers;         /* language-model layers on the GPU (default 999: all) */
} am_config;

typedef struct {
    double temperature;
    int top_k;
    double top_p;
    double penalty;
    int window;
} am_stage_sampling;

typedef struct {
    const char * caption;        /* required */
    const char * lyrics;         /* may be NULL or "" for an instrumental */
    double duration;             /* seconds; <= 0: the plan decides */
    double max_duration;         /* <= 0: 600 */
    double bpm;                  /* <= 0: the plan decides */
    const char * keyscale;       /* e.g. "C major"; NULL: the plan decides */
    const char * timesignature;  /* e.g. "4"; NULL: the plan decides */
    const char * score;          /* a given ABC score, or NULL */
    long long seed;              /* < 0: random */
    int abc;                     /* write a score before the music tokens (default 1) */
    int music;                   /* render audio (default 1) */
    int streaming;               /* render windows while the language model writes (default 1) */
    int redo;                    /* 12, 16 (default) or 32 */
    int steps;                   /* DiT solver steps; 0: the sampler's default */
    const char * sampler;        /* "ab3" (default), "euler", "euler16" or "euler50" */
    am_stage_sampling sampling[3]; /* plan, abc, music */
} am_request;

typedef struct {
    const char * type;
    const char * json;
    const float * pcm;     /* interleaved stereo, for "pcm" events */
    int64_t pcm_begin;     /* absolute sample index of pcm[0] */
    int64_t pcm_frames;
} am_event;

typedef void (*am_event_fn)(void * user, const am_event * event);
/* Write the language code of `text` (one of the DiT's training languages, e.g. "ko") into
 * `out`; return 0 when unknown. On iOS the app passes NaturalLanguage's recognizer. */
typedef int (*am_language_fn)(void * user, const char * text, char * out, size_t size);
typedef void (*am_log_fn)(void * user, int level, const char * text);

void        am_config_defaults(am_config * config);
void        am_request_defaults(am_request * request);
/* Checks the files; loads nothing until the first song (or am_engine_load). NULL on error. */
am_engine * am_engine_create(const am_config * config, char * error, size_t error_size);
/* Load the models now (both sets, or the language model when staged). 0 on success. */
int         am_engine_load(am_engine * engine, char * error, size_t error_size);
/* Release every model, for example on a memory warning; the next song loads them again. */
void        am_engine_unload(am_engine * engine);
void        am_engine_destroy(am_engine * engine);
void        am_set_language_detector(am_engine * engine, am_language_fn detect, void * user);
void        am_set_log(am_log_fn log, void * user);

/* Run one song; returns 0 complete, 1 cancelled, -1 failed (an "error" event says why). */
int         am_generate(am_engine * engine, const am_request * request, am_event_fn on_event, void * user);
/* Stop the running song from any thread; it ends with a "result" of status "cancelled". */
void        am_cancel(am_engine * engine);

const char * am_version(void);

#ifdef __cplusplus
}
#endif

#endif
