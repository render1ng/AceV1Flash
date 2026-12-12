// audio_engine.h: the DiT and the audio decoder on ggml, in the calling process.
// Wraps src/cpp/src/dit-generate.h and audio-decoder.h as src/cpp/tools/acemusic-audio.cpp
// does, with its cache of the last eight encoded texts per encoder.
#pragma once

#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace acemusic {

struct AudioWindowRequest {
    std::vector<int32_t> music_tokens;          // one per frame
    std::vector<int32_t> prompt_ids, lyric_ids;  // the DiT's two texts, tokenized
    std::vector<float>   reference;             // [rows, 128] latents of the previous overlap
    uint64_t             seed  = 0;
    int                  redo  = 16;
    int                  steps = 15;
    std::string          sampler      = "ab3";
    bool                 full_context = false;
};

class AudioEngine {
  public:
    // Throws std::runtime_error when a file is missing or is not the converted model.
    AudioEngine(const std::string & dit_path, const std::string & decoder_path);
    ~AudioEngine();
    AudioEngine(const AudioEngine &)             = delete;
    AudioEngine & operator=(const AudioEngine &) = delete;

    // Encode both texts ahead of the first window; returns seconds.
    double             prepare_condition(const std::vector<int32_t> & prompt_ids, const std::vector<int32_t> & lyric_ids);
    // [frames, 128]
    std::vector<float> generate(const AudioWindowRequest & request);
    // Interleaved stereo PCM from `start_sample` on; only the first stable piece with first_piece.
    std::vector<float> decode(const std::vector<float> & latent, int64_t start_sample, bool first_piece);
    std::string        device() const;

    struct State;

  private:
    std::unique_ptr<State> s_;
};

}  // namespace acemusic
