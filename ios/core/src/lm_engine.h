// lm_engine.h: the looped language model on llama.cpp, in the calling process.
//
// The same engine as src/cpp/tools/acemusic-lm.cpp (sampling rule, window penalty, DSpark
// speculation with the Markov-head correction, memory reuse between stages) behind a C++
// interface instead of a stdin/stdout protocol: iOS cannot start child processes. A cancel
// flag replaces the cancel file, and the token callback's return value replaces the halt file.
#pragma once

#include <atomic>
#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <vector>

namespace acemusic {

struct LmConfig {
    std::string model;       // looped language-model GGUF (lm.gguf, lm-Q8_0.gguf or lm-Q4_K_M.gguf)
    std::string drafter;     // optional DSpark draft GGUF; empty samples without proposals
    int         context    = 24576;
    int         gpu_layers = 999;
    int         threads    = -1;  // -1: one thread with a GPU, llama.cpp's count without
    int         loop_depth = 2;   // passes through the recurrent block: 1, 2 or 3
    bool        vocab_only = false;
};

struct SampleRecipe {
    uint64_t         seed = 0;
    int              limit = 0, top_k = 0, window = 0, history = 0;
    double           temperature = 1, top_p = 1, penalty = 1;
    int              allow_first = -1, allow_last = -1, block_first = -1, block_last = -1;
    int              draft = 0;  // proposals per round with a draft model; 0 samples without it
    std::vector<int> stops;
};

enum class SampleEnd { Stop, Length, Paused, Halted };

struct SampleResult {
    SampleEnd end        = SampleEnd::Length;
    int       stop_token = -1;
};

class LmEngine {
  public:
    explicit LmEngine(const LmConfig & config);  // throws std::runtime_error
    ~LmEngine();
    LmEngine(const LmEngine &)             = delete;
    LmEngine & operator=(const LmEngine &) = delete;

    std::vector<int> tokenize(const std::string & text) const;  // special tokens parsed
    std::string      detokenize(const std::vector<int> & ids) const;
    std::string      piece(int token) const;                      // one token's bytes
    int              token_id(const std::string & token) const;   // -1 unless exactly one id
    int              n_vocab() const;
    bool             has_drafter() const;
    std::string      weight_type() const;

    // Continue `ids` (prompt + the stage's tokens so far, the last `history` of them) under
    // `recipe`. `on_token` sees every emitted token; returning false halts the stage at the
    // next check (the caller saw its text end marker). `cancel` pauses it.
    SampleResult sample(const SampleRecipe & recipe, const std::vector<int> & ids,
                        const std::function<bool(int)> & on_token, const std::atomic<bool> & cancel);

    struct State;

  private:
    std::unique_ptr<State> s_;
};

// Route llama.cpp's and ggml's log lines to one function (nullptr: standard error).
using LogFunction = void (*)(int level, const char * text, void * user);
void set_log_function(LogFunction function, void * user);
void log_line(int level, const char * format, ...);

}  // namespace acemusic
