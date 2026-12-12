/* The C interface without models: missing files, a file that is not a model, request
 * validation, and that every song ends with one "result" event. */
#include "acemusic.h"

#include <stdio.h>
#include <string.h>

static int failures = 0;
#define CHECK(condition, message)                         \
    do {                                                  \
        if (!(condition)) {                               \
            fprintf(stderr, "FAIL %s\n", message);        \
            failures++;                                   \
        }                                                 \
    } while (0)

typedef struct {
    int  results, errors;
    char last_error[512];
} Seen;

static void on_event(void * user, const am_event * e) {
    Seen * seen = (Seen *) user;
    if (!strcmp(e->type, "result")) {
        seen->results++;
    } else if (!strcmp(e->type, "error")) {
        seen->errors++;
        snprintf(seen->last_error, sizeof seen->last_error, "%s", e->json);
    }
}

int main(int argc, char ** argv) {
    char       error[512] = "";
    char       garbage[1024];
    am_config  config;
    am_request request;
    snprintf(garbage, sizeof garbage, "%s/test_capi.c", argc > 1 ? argv[1] : ".");

    am_config_defaults(&config);
    CHECK(config.context == 24576 && config.loop_depth == 2 && config.draft_text == 7, "config defaults");
    CHECK(am_engine_create(&config, error, sizeof error) == NULL && strstr(error, "required"), "paths required");
    config.lm = config.dit = config.decoder = "/nonexistent/lm.gguf";
    CHECK(am_engine_create(&config, error, sizeof error) == NULL && strstr(error, "not found"), "missing file");

    /* A file that exists but is no model: creation succeeds, loading reports an error. */
    config.lm = config.dit = config.decoder = garbage;
    am_engine * engine = am_engine_create(&config, error, sizeof error);
    CHECK(engine != NULL, "create with existing files");
    if (engine) {
        CHECK(am_engine_load(engine, error, sizeof error) != 0 && error[0], "load of a non-model file fails");
        fprintf(stderr, "  (load error: %s)\n", error);

        Seen seen = { 0, 0, "" };
        am_request_defaults(&request);
        CHECK(request.abc == 1 && request.redo == 16 && request.seed == -1, "request defaults");
        request.caption = "   ";
        CHECK(am_generate(engine, &request, on_event, &seen) == -1, "empty caption fails");
        CHECK(seen.results == 1 && seen.errors == 1 && strstr(seen.last_error, "caption"), "validation reported");

        memset(&seen, 0, sizeof seen);
        request.caption = "a song";
        request.redo    = 13;
        CHECK(am_generate(engine, &request, on_event, &seen) == -1 && strstr(seen.last_error, "redo"), "redo checked");

        memset(&seen, 0, sizeof seen);
        request.redo  = 16;
        request.score = "no header";
        CHECK(am_generate(engine, &request, on_event, &seen) == -1 && strstr(seen.last_error, "K:"), "score checked");

        memset(&seen, 0, sizeof seen);
        request.score = NULL;
        CHECK(am_generate(engine, &request, on_event, &seen) == -1 && seen.results == 1, "model load error reported");
        fprintf(stderr, "  (song error: %s)\n", seen.last_error);
        am_engine_destroy(engine);
    }
    printf("%s, %d failures\n", am_version(), failures);
    return failures ? 1 : 0;
}
