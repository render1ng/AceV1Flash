// audio_engine.cpp: see audio_engine.h. The model code is the desktop C++ backend's, included
// unchanged from src/cpp/src; this file only replaces the process around it.
#include "audio_engine.h"

#include "audio-decoder.h"
#include "dit-generate.h"
#include "gguf.h"

#include <chrono>
#include <deque>
#include <stdexcept>

namespace acemusic {

namespace {

struct TextCache {
    std::deque<std::pair<std::vector<int32_t>, std::vector<float>>> entries;
};

const std::vector<float> & encode(Dit * dit, const DitTower & tower, const ggml_fp16_t * table, TextCache & cache,
                                  const std::vector<int32_t> & ids) {
    for (auto it = cache.entries.begin(); it != cache.entries.end(); ++it) {
        if (it->first == ids) {
            auto entry = *it;
            cache.entries.erase(it);
            cache.entries.push_back(std::move(entry));
            return cache.entries.back().second;
        }
    }
    cache.entries.emplace_back(ids, dit_encode_text(dit, tower, table, ids.data(), (int) ids.size()));
    if (cache.entries.size() > 8) {
        cache.entries.pop_front();
    }
    return cache.entries.back().second;
}

// The loaders end the process on a bad file; check what they read before calling them, so
// that a wrong or incomplete file is an error the app can show.
void require_gguf(const std::string & path, const std::vector<const char *> & keys,
                  const std::vector<const char *> & tensors, const char * what) {
    FILE * probe = fopen(path.c_str(), "rb");
    if (!probe) {
        throw std::runtime_error(std::string(what) + " not found: " + path);
    }
    fclose(probe);
    gguf_context * gguf = gguf_init_from_file(path.c_str(), { true, nullptr });
    if (!gguf) {
        throw std::runtime_error(std::string(what) + " is not a GGUF file (incomplete copy?): " + path);
    }
    std::string missing;
    for (const char * key : keys) {
        if (gguf_find_key(gguf, key) < 0) {
            missing += std::string(" ") + key;
        }
    }
    for (const char * tensor : tensors) {
        if (gguf_find_tensor(gguf, tensor) < 0) {
            missing += std::string(" ") + tensor;
        }
    }
    gguf_free(gguf);
    if (!missing.empty()) {
        throw std::runtime_error(std::string(what) + " lacks" + missing +
                                 "; convert it again with src/cpp/convert (see ios/README.md)");
    }
}

}  // namespace

struct AudioEngine::State {
    Dit          dit = {};
    AudioDecoder decoder = {};
    TextCache    prompts, lyrics;
    bool         dit_loaded = false, decoder_loaded = false;
};

AudioEngine::AudioEngine(const std::string & dit_path, const std::string & decoder_path) : s_(std::make_unique<State>()) {
    require_gguf(dit_path, { "dit.refiner.sha256", "dit.shift", "dit.backbone.hidden_size" },
                 { "prompt.embed", "lyric.embed", "silence", "ace_music_token_embed" }, "DiT");
    require_gguf(decoder_path,
                 { "audio_decoder.latent_channels", "audio_decoder.chunk_frames", "audio_decoder.fft_size" },
                 { "output.weight" }, "Audio decoder");
    dit_load(&s_->dit, dit_path.c_str());
    s_->dit_loaded = true;
    audio_decoder_load(&s_->decoder, decoder_path.c_str());
    s_->decoder_loaded = true;
}

AudioEngine::~AudioEngine() {
    // Release model buffers before the shared Metal device goes.
    if (s_->decoder_loaded) {
        audio_decoder_free(&s_->decoder);
    }
    if (s_->dit_loaded) {
        dit_free(&s_->dit);
    }
}

double AudioEngine::prepare_condition(const std::vector<int32_t> & prompt_ids, const std::vector<int32_t> & lyric_ids) {
    const auto started = std::chrono::steady_clock::now();
    encode(&s_->dit, s_->dit.prompt, s_->dit.prompt_embed, s_->prompts, prompt_ids);
    encode(&s_->dit, s_->dit.lyric, s_->dit.lyric_embed, s_->lyrics, lyric_ids);
    return std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count();
}

std::vector<float> AudioEngine::generate(const AudioWindowRequest & r) {
    if (r.music_tokens.empty()) {
        throw std::invalid_argument("a DiT window needs music tokens");
    }
    DitRequest request;
    request.prompt       = encode(&s_->dit, s_->dit.prompt, s_->dit.prompt_embed, s_->prompts, r.prompt_ids);
    request.lyric        = encode(&s_->dit, s_->dit.lyric, s_->dit.lyric_embed, s_->lyrics, r.lyric_ids);
    request.music_tokens = r.music_tokens;
    request.reference    = r.reference;
    request.seed         = r.seed;
    request.redo         = r.redo;
    request.steps        = r.steps;
    request.sampler      = r.sampler;
    request.full_context = r.full_context;
    return dit_generate(&s_->dit, request);
}

std::vector<float> AudioEngine::decode(const std::vector<float> & latent, int64_t start_sample, bool first_piece) {
    return audio_decoder_decode(&s_->decoder, latent.data(), (int) (latent.size() / 128), start_sample, first_piece);
}

std::string AudioEngine::device() const {
    return ggml_backend_name(s_->dit.backends.backend);
}

}  // namespace acemusic
