/* acemusic-ios-cli: drive the iOS core library on a Mac or Linux machine, to check the port
 * against the desktop program before installing the app. Writes a 32-bit float WAV.
 *
 *   acemusic-ios-cli --lm lm-Q4_K_M.gguf --dit dit.gguf --decoder decoder.gguf \
 *       [--drafter drafter.gguf] [--staged] [--no-abc] [--no-stream] [--seed N] \
 *       [--duration S] [--lyrics-file F] [--events] -o song.wav "description of the song"
 */
#include "acemusic.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    float * pcm;
    int64_t frames;
    int     events;
} Song;

static void on_event(void * user, const am_event * e) {
    Song * song = (Song *) user;
    if (e->pcm) {
        const int64_t end = e->pcm_begin + e->pcm_frames;
        if (end > song->frames) {
            song->pcm = (float *) realloc(song->pcm, (size_t) end * 2 * sizeof(float));
            memset(song->pcm + song->frames * 2, 0, (size_t) (end - song->frames) * 2 * sizeof(float));
            song->frames = end;
        }
        memcpy(song->pcm + e->pcm_begin * 2, e->pcm, (size_t) e->pcm_frames * 2 * sizeof(float));
    }
    if (song->events || strcmp(e->type, "lm_progress") != 0) {
        if (strcmp(e->type, "pcm") == 0 && !song->events) {
            fprintf(stderr, "[audio] %.2f s ready\n", (double) (e->pcm_begin + e->pcm_frames) / AM_SAMPLE_RATE);
        } else if (song->events || strcmp(e->type, "metadata") == 0 || strcmp(e->type, "error") == 0 ||
                   strcmp(e->type, "result") == 0 || strcmp(e->type, "loaded") == 0 || strcmp(e->type, "stage_end") == 0) {
            fprintf(stderr, "[%s] %s\n", e->type, e->json);
        }
    }
}

static void write_u32(FILE * f, uint32_t v) {
    fwrite(&v, 4, 1, f);
}

static void write_u16(FILE * f, uint16_t v) {
    fwrite(&v, 2, 1, f);
}

static int write_wav(const char * path, const float * pcm, int64_t frames) {
    FILE * f = fopen(path, "wb");
    if (!f) {
        return -1;
    }
    const uint32_t bytes = (uint32_t) (frames * 2 * 4);
    fwrite("RIFF", 1, 4, f);
    write_u32(f, 36 + bytes);
    fwrite("WAVEfmt ", 1, 8, f);
    write_u32(f, 16);
    write_u16(f, 3); /* IEEE float */
    write_u16(f, 2);
    write_u32(f, AM_SAMPLE_RATE);
    write_u32(f, AM_SAMPLE_RATE * 2 * 4);
    write_u16(f, 8);
    write_u16(f, 32);
    fwrite("data", 1, 4, f);
    write_u32(f, bytes);
    fwrite(pcm, 4, (size_t) frames * 2, f);
    fclose(f);
    return 0;
}

static char * read_file(const char * path) {
    FILE * f = fopen(path, "rb");
    if (!f) {
        return NULL;
    }
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    fseek(f, 0, SEEK_SET);
    char * text = (char *) malloc((size_t) size + 1);
    size_t got  = fread(text, 1, (size_t) size, f);
    text[got]   = 0;
    fclose(f);
    return text;
}

int main(int argc, char ** argv) {
    am_config  config;
    am_request request;
    am_config_defaults(&config);
    am_request_defaults(&request);
    const char * out    = "song.wav";
    char *       lyrics = NULL;
    Song         song   = { NULL, 0, 0 };
    for (int i = 1; i < argc; i++) {
        const char * a    = argv[i];
        const char * next = i + 1 < argc ? argv[i + 1] : NULL;
        if (!strcmp(a, "--lm") && next) { config.lm = next; i++; }
        else if (!strcmp(a, "--drafter") && next) { config.drafter = next; i++; }
        else if (!strcmp(a, "--dit") && next) { config.dit = next; i++; }
        else if (!strcmp(a, "--decoder") && next) { config.decoder = next; i++; }
        else if (!strcmp(a, "--context") && next) { config.context = atoi(next); i++; }
        else if (!strcmp(a, "--loop-depth") && next) { config.loop_depth = atoi(next); i++; }
        else if (!strcmp(a, "--staged")) { config.staged = 1; }
        else if (!strcmp(a, "--no-abc")) { request.abc = 0; }
        else if (!strcmp(a, "--no-stream")) { request.streaming = 0; }
        else if (!strcmp(a, "--seed") && next) { request.seed = atoll(next); i++; }
        else if (!strcmp(a, "--duration") && next) { request.duration = atof(next); i++; }
        else if (!strcmp(a, "--bpm") && next) { request.bpm = atof(next); i++; }
        else if (!strcmp(a, "--lyrics-file") && next) { lyrics = read_file(next); request.lyrics = lyrics; i++; }
        else if (!strcmp(a, "--events")) { song.events = 1; }
        else if (!strcmp(a, "-o") && next) { out = next; i++; }
        else if (a[0] != '-') { request.caption = a; }
        else { fprintf(stderr, "unknown option %s\n", a); return 2; }
    }
    if (!config.lm || !config.dit || !config.decoder || !request.caption) {
        fprintf(stderr, "usage: %s --lm LM.gguf --dit DIT.gguf --decoder DECODER.gguf [-o out.wav] \"description\"\n", argv[0]);
        return 2;
    }
    char        error[1024];
    am_engine * engine = am_engine_create(&config, error, sizeof error);
    if (!engine) {
        fprintf(stderr, "error: %s\n", error);
        return 1;
    }
    const int status = am_generate(engine, &request, on_event, &song);
    am_engine_destroy(engine);
    if (song.frames) {
        write_wav(out, song.pcm, song.frames);
        fprintf(stderr, "wrote %s (%.1f s)\n", out, (double) song.frames / AM_SAMPLE_RATE);
    }
    free(song.pcm);
    free(lyrics);
    return status == 0 ? 0 : 1;
}
