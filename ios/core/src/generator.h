// generator.h: one song from a description, in one process.
//
// Port of the Python executor's song path for the C++ engines:
//   acemusic/options.py     validate_options     -> Request + validate()
//   acemusic/lm/stages.py   LMStages.run_stages  -> run_stages (plan, ABC score, music tokens)
//   acemusic/backend/cpp/lm.py  sample           -> the per-stage sampling and its end markers
//   acemusic/pipeline.py    Pipeline.run         -> streaming windows while the LM writes
//
// Not ported: resuming a saved session, retakes, covers from an audio file (SheetSage2), and
// several songs decoded together. A given ABC score (`score`) is supported.
#pragma once

#include "audio_engine.h"
#include "lm_engine.h"
#include "models.h"
#include "text.h"
#include "timeline.h"

#include <atomic>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <vector>

namespace acemusic {

struct StageSampling {
    double temperature;
    int    top_k;
    double top_p, penalty;
    int    window;
};

struct Request {
    std::string           caption, lyrics;
    std::optional<double> duration, max_duration, bpm;
    std::optional<std::string> keyscale, timesignature, score;
    long long             seed      = -1;  // < 0 draws one
    bool                  abc       = true;
    bool                  music     = true;
    bool                  streaming = true;
    int                   redo      = 16;
    int                   steps     = 0;  // 0: the sampler's default (15 for ab3)
    std::string           sampler   = "ab3";
    bool                  fixed_window = false;
    // plan, abc, music (options.SAMPLING_DEFAULTS)
    StageSampling sampling[3] = {
        { 1.0, 30, 0.9, 1.0, 0 },
        { 0.7, 30, 0.9, 1.005, 100 },
        { 1.0, 100, 0.95, 1.2, 50 },
    };
};

// Throws std::invalid_argument with the message the Python service gives.
Request validate(Request request);

struct EngineConfig {
    std::string lm, drafter, dit, decoder;
    int         context    = 24576;
    int         loop_depth = 2;
    int         draft_text = 7, draft_music = 0;  // proposals per round (backend/__init__.py)
    // Keep one model set in memory at a time: the language model writes the whole song, is
    // released, then the DiT and decoder render it. For devices that cannot hold both.
    bool        staged     = false;
    int         gpu_layers = 999;
    // How the models are made; empty uses LmEngine and AudioEngine (the tests pass stand-ins).
    std::function<std::unique_ptr<LanguageModel>(const EngineConfig &)> make_lm;
    std::function<std::unique_ptr<AudioModel>(const EngineConfig &)>    make_audio;
};

// One event of a song. `json` is a JSON object; `pcm` is set for "pcm" events only.
struct Event {
    std::string        type;
    std::string        json;
    const PcmPiece *   pcm = nullptr;
};
using EventSink = std::function<void(const Event &)>;

class Generator {
  public:
    explicit Generator(EngineConfig config);
    ~Generator();

    // Load what a song needs now (both model sets, or the LM alone when staged).
    void load();
    // Release every model; the next song loads them again.
    void unload();
    // Generate one song; blocks. Returns "complete", "cancelled" or "failed" (after an "error" event).
    std::string generate(const Request & request, const EventSink & sink);
    void        cancel() { cancelled_ = true; }
    void        set_language_detector(LanguageDetector detector) { detect_ = std::move(detector); }

  private:
    void ensure_lm(const EventSink & sink);
    void ensure_audio(const EventSink & sink);

    EngineConfig                 config_;
    std::unique_ptr<LanguageModel> lm_;
    std::unique_ptr<AudioModel>    audio_;
    std::atomic<bool>            cancelled_{ false };
    LanguageDetector             detect_;
    std::mutex                   busy_;
};

// Python's default_steps(sampler).
int default_steps(const std::string & sampler);

}  // namespace acemusic
