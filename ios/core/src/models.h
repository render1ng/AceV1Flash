// models.h: what the generator needs from the language model and the audio models. The
// engines (lm_engine.h, audio_engine.h) implement these; the tests drive the generator with
// scripted stand-ins (tests/test_pipeline.cpp).
#pragma once

#include "lm_engine.h"

#include <atomic>
#include <cstdint>
#include <functional>
#include <string>
#include <vector>

namespace acemusic {

struct AudioWindowRequest;

class LanguageModel {
  public:
    virtual ~LanguageModel() = default;
    virtual std::vector<int> tokenize(const std::string & text) const               = 0;
    virtual std::string      detokenize(const std::vector<int> & ids) const         = 0;
    virtual std::string      piece(int token) const                                 = 0;
    virtual int              token_id(const std::string & token) const              = 0;
    virtual bool             has_drafter() const                                    = 0;
    virtual std::string      weight_type() const                                    = 0;
    virtual SampleResult     sample(const SampleRecipe & recipe, const std::vector<int> & ids,
                                    const std::function<bool(int)> & on_token, const std::atomic<bool> & cancel) = 0;
};

class AudioModel {
  public:
    virtual ~AudioModel() = default;
    virtual double             prepare_condition(const std::vector<int32_t> & prompt_ids,
                                                 const std::vector<int32_t> & lyric_ids)                 = 0;
    virtual std::vector<float> generate(const AudioWindowRequest & request)                                = 0;
    virtual std::vector<float> decode(const std::vector<float> & latent, int64_t start_sample, bool first) = 0;
    virtual std::string        device() const                                                              = 0;
};

}  // namespace acemusic
