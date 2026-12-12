// generator.cpp: see generator.h. Comments name the Python lines each part follows.
#include "generator.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <random>
#include <stdexcept>
#include <thread>

namespace acemusic {

namespace {

using clock_type = std::chrono::steady_clock;

double since(clock_type::time_point start) {
    return std::chrono::duration<double>(clock_type::now() - start).count();
}

// ---- JSON output ----------------------------------------------------------------------------

// A JSON string; invalid UTF-8 (a token can end inside a character) becomes U+FFFD, as the
// Python worker's decode(errors="replace") did.
std::string quote(const std::string & text) {
    std::string out = "\"";
    for (size_t i = 0; i < text.size();) {
        const unsigned char c = (unsigned char) text[i];
        int                 n = c < 0x80 ? 1 : (c >> 5) == 6 ? 2 : (c >> 4) == 14 ? 3 : (c >> 3) == 30 ? 4 : 0;
        bool                valid = n > 0 && i + n <= text.size();
        for (int k = 1; valid && k < n; k++) {
            valid = ((unsigned char) text[i + k] & 0xc0) == 0x80;
        }
        if (!valid) {
            out += "\xef\xbf\xbd";
            i++;
            continue;
        }
        if (n > 1) {
            out.append(text, i, n);
            i += n;
            continue;
        }
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buffer[8];
                    snprintf(buffer, sizeof(buffer), "\\u%04x", c);
                    out += buffer;
                } else {
                    out += (char) c;
                }
        }
        i++;
    }
    return out + "\"";
}

std::string number(double value) {
    if (!std::isfinite(value)) {
        return "null";
    }
    if (value == std::floor(value) && std::fabs(value) < 1e15) {
        return std::to_string((long long) value);
    }
    char buffer[32];
    snprintf(buffer, sizeof(buffer), "%.17g", value);
    return buffer;
}

class Json {
  public:
    Json & raw(const std::string & key, const std::string & value) {
        body_ += (body_.empty() ? "" : ",") + quote(key) + ":" + value;
        return *this;
    }
    Json & str(const std::string & key, const std::string & value) { return raw(key, quote(value)); }
    Json & num(const std::string & key, double value) { return raw(key, number(value)); }
    Json & flag(const std::string & key, bool value) { return raw(key, value ? "true" : "false"); }
    std::string done() const { return "{" + body_ + "}"; }

  private:
    std::string body_;
};

std::string yaml_json(const YamlValue & v) {
    switch (v.kind) {
        case YamlValue::Null: return "null";
        case YamlValue::Bool: return v.number ? "true" : "false";
        case YamlValue::Int:
        case YamlValue::Float: return number(v.number);
        default: return quote(v.text);
    }
}

std::string meta_json(const PlanMeta & meta) {
    Json json;
    for (auto & [key, value] : meta) {
        json.raw(key, yaml_json(value));
    }
    return json.done();
}

std::string condition_json(const Condition & c) {
    return Json()
        .str("caption", c.caption)
        .str("lyrics", c.lyrics)
        .num("duration_seconds", c.duration_seconds)
        .raw("bpm", yaml_json(c.bpm))
        .raw("timesignature", yaml_json(c.timesignature))
        .raw("keyscale", yaml_json(c.keyscale))
        .raw("vocal_language", yaml_json(c.vocal_language))
        .str("caption_source", c.caption_source)
        .done();
}

// Serializes events from the language-model thread and the audio thread.
class Emitter {
  public:
    explicit Emitter(const EventSink & sink) : sink_(sink) {}
    void operator()(const std::string & type, const std::string & json = "{}") {
        std::lock_guard<std::mutex> lock(mutex_);
        sink_(Event{ type, json, nullptr });
    }
    void pcm(const PcmPiece & piece) {
        if (piece.samples.empty()) {
            return;
        }
        std::lock_guard<std::mutex> lock(mutex_);
        sink_(Event{ "pcm", Json().num("begin", (double) piece.begin).num("frames", (double) piece.frames()).done(), &piece });
    }

  private:
    const EventSink & sink_;
    std::mutex        mutex_;
};

struct Paused : std::exception {};

size_t codepoints(const std::string & text) {
    size_t n = 0;
    for (unsigned char c : text) {
        n += (c & 0xc0) != 0x80;
    }
    return n;
}

// ---- the stage protocol ---------------------------------------------------------------------

constexpr int LM_CONTEXT = 24576;  // backend/cpp/lm.py CONTEXT

// What the stages hand to the audio side while they run.
struct Shared {
    std::mutex              mutex;
    std::condition_variable changed;
    std::vector<int32_t>    music_tokens;
    bool                    condition_ready = false;
    Condition               condition;
    std::vector<int32_t>    prompt_ids, lyric_ids;
    bool                    lm_done = false;
    std::string             lm_status;  // "complete", "paused" or "failed"
    std::string             lm_error;
    std::string             plan, abc;
    PlanMeta                meta;
};

class Stages {
  public:
    Stages(LanguageModel & lm, const Request & o, const EngineConfig & config, Emitter & emit, const std::atomic<bool> & cancel,
           Shared & shared, const LanguageDetector & detect)
        : lm_(lm), o_(o), config_(config), emit_(emit), cancel_(cancel), shared_(shared), detect_(detect) {
        // backend/cpp/lm.py AceMusicFlashLoopLM.__init__
        first_ = lm.token_id("<|00000|>");
        last_  = lm.token_id("<|32767|>");
        if (first_ < 0 || last_ - first_ + 1 != MUSIC_TOKEN_VOCAB) {
            throw std::runtime_error("the language model's tokenizer has no contiguous music-token range");
        }
        think_id_   = lm.token_id("</think>");
        eos_id_     = lm.token_id("<|endoftext|>");
        const int im_end = lm.token_id("<|im_end|>");
        for (int id : { eos_id_, im_end }) {
            if (id >= 0 && std::find(stops_.begin(), stops_.end(), id) == stops_.end()) {
                stops_.push_back(id);
            }
        }
        std::sort(stops_.begin(), stops_.end());
        text_limit_ = eos_id_;
    }

    // LMStages.run_stages; returns "complete" or "paused".
    std::string run();

  private:
    enum Stage { PLAN, ABC, MUSIC };
    struct Outcome {
        bool stop;
        int  token;   // the stop token, or think_id for the plan's marker
        bool marker;  // the stage's text end marker was written
    };

    Outcome sample(long long seed, int limit);
    void    stage_event_plan(const std::string & text);
    void    progress(bool force);

    LanguageModel &           lm_;
    const Request &           o_;
    const EngineConfig &      config_;
    Emitter &                 emit_;
    const std::atomic<bool> & cancel_;
    Shared &                  shared_;
    const LanguageDetector &  detect_;

    int              first_ = -1, last_ = -1, think_id_ = -1, eos_id_ = -1, text_limit_ = -1;
    std::vector<int> stops_;

    Stage            stage_ = PLAN;
    std::vector<int> prefix_, ids_;
    int              attempt_ = 0;
    // progress of the running stage
    clock_type::time_point started_;
    int                    tokens_       = 0;
    double                 last_reported_ = 0;
    int                    preview_lines_ = 0;
    PlanMeta               preview_;
    std::string            last_abc_;
};

const char * stage_name(int stage) {
    return stage == 0 ? "plan" : stage == 1 ? "abc" : "music";
}

void Stages::progress(bool force) {
    const double seconds = since(started_);
    if (force || seconds - last_reported_ >= 0.5) {
        emit_("lm_progress", Json().str("stage", stage_name(stage_)).num("tokens", tokens_).num("seconds", seconds).done());
        last_reported_ = seconds;
    }
}

void Stages::stage_event_plan(const std::string & text) {
    // stages.py stage_event: a preview of the complete plan fields when a line ends
    const int lines = (int) std::count(text.begin(), text.end(), '\n');
    if (lines != preview_lines_) {
        preview_lines_ = lines;
        PlanMeta metadata = completed_metadata(text);
        if (meta_json(metadata) != meta_json(preview_)) {
            preview_ = metadata;
            emit_("metadata_preview", Json().raw("metadata", meta_json(metadata)).done());
        }
    }
}

// backend/cpp/lm.py AceMusicFlashLoopLM.sample
Stages::Outcome Stages::sample(long long seed, int limit) {
    const bool        music  = stage_ == MUSIC;
    const std::string marker = stage_ == PLAN ? "</think>" : stage_ == ABC ? "</abc>" : "";
    std::string       written;
    if (!ids_.empty()) {
        if (music && std::find(stops_.begin(), stops_.end(), ids_.back()) != stops_.end()) {
            return { true, ids_.back(), false };
        }
        if (!music) {
            const std::string prefix = lm_.detokenize(ids_);
            if (prefix.find(marker) != std::string::npos) {
                return { true, stage_ == PLAN ? think_id_ : -1, true };
            }
            written = prefix;
        }
    }
    std::vector<int> ids = prefix_;
    ids.insert(ids.end(), ids_.begin(), ids_.end());
    const int remaining = std::min(limit - (int) ids_.size(), std::min(config_.context, LM_CONTEXT) - (int) ids.size());
    if (remaining <= 0) {
        return { false, -1, false };
    }
    const StageSampling & recipe = o_.sampling[stage_];
    SampleRecipe          r;
    r.seed        = (uint64_t) seed;
    r.limit       = remaining;
    r.temperature = recipe.temperature;
    r.top_k       = recipe.top_k;
    r.top_p       = recipe.top_p;
    r.penalty     = recipe.penalty;
    r.window      = recipe.window;
    r.history     = (int) ids_.size();
    if (music) {
        r.allow_first = first_;
        r.allow_last  = last_;
    } else {
        r.block_first = stage_ == PLAN ? first_ : text_limit_;
        r.block_last  = last_;
    }
    r.stops = stops_;
    if (stage_ == PLAN) {
        r.stops.push_back(think_id_);
    }
    r.draft = music ? config_.draft_music : config_.draft_text;

    bool finished = false;
    int  since_abc = 0;
    auto on_token  = [&](int token) -> bool {
        ids_.push_back(token);
        tokens_++;
        if (music) {
            std::lock_guard<std::mutex> lock(shared_.mutex);
            shared_.music_tokens.push_back(token - first_);
            shared_.changed.notify_all();
        } else {
            written += lm_.piece(token);
            std::string text = written;
            const size_t at  = text.find(marker);
            if (at != std::string::npos) {
                text     = text.substr(0, at + marker.size());
                finished = true;
            }
            if (stage_ == PLAN) {
                stage_event_plan(text);
            } else {
                // The page follows the score as it is written; send it at line ends or every 8 tokens.
                if (text.size() >= 6 && text.compare(text.size() - 6, 6, "</abc>") == 0) {
                    text.resize(text.size() - 6);
                }
                if (finished || ++since_abc >= 8 || (!text.empty() && text.back() == '\n')) {
                    since_abc = 0;
                    if (text != last_abc_) {
                        last_abc_ = text;
                        emit_("abc", Json().str("text", text).done());
                    }
                }
            }
        }
        progress(false);
        return !finished;
    };
    const SampleResult result = lm_.sample(r, ids, on_token, cancel_);
    if (result.end == SampleEnd::Paused) {
        throw Paused();
    }
    if (finished || (stage_ == PLAN && result.end == SampleEnd::Stop && result.stop_token == think_id_)) {
        return { true, stage_ == PLAN ? think_id_ : -1, true };
    }
    if (result.end == SampleEnd::Stop) {
        return { true, result.stop_token, false };
    }
    return { false, -1, false };
}


// stages.py LMStages.run_stages
std::string Stages::run() {
    const Request &   o    = o_;
    const std::string user = prepare_user_prompt(o.caption, o.lyrics);
    const std::string chat = build_chat_prompt(user + "\n\n# Reference\nnone\nuse_abc: " + (o.abc ? "true" : "false"));
    prefix_                = lm_.tokenize(chat);
    const double maximum     = o.max_duration ? *o.max_duration : MAX_DURATION_SECONDS;
    const int    music_limit = code_generation_budget(o.duration ? *o.duration : maximum);
    // Values the request gives are written into the plan as the model writes it.
    std::map<std::string, std::string> given;
    if (o.bpm) {
        given["bpm"] = *o.bpm == std::floor(*o.bpm) ? std::to_string((long long) *o.bpm) : python_float(*o.bpm);
    }
    if (o.keyscale) {
        given["keyscale"] = *o.keyscale;
    }
    if (o.timesignature) {
        given["timesignature"] = *o.timesignature;
    }
    if (o.duration) {
        given["duration"] = format_g15(std::min(*o.duration, maximum));
    }
    std::string plan;
    PlanMeta    meta;
    try {
        while (true) {
            if (cancel_.load()) {
                throw Paused();
            }
            if (stage_ == PLAN && ids_.empty() && given.count("bpm")) {
                // The tempo is the plan's first field: it is written before the model starts.
                ids_ = lm_.tokenize("<think>\nbpm: " + given["bpm"] + "\n");
            }
            started_       = clock_type::now();
            tokens_        = 0;
            last_reported_ = 0;
            progress(true);
            const int       limit = stage_ == PLAN ? 1024 : stage_ == ABC ? 8192 : music_limit;
            const long long seed  = stage_ == PLAN ? cot_retry_seed(o.seed, attempt_) : o.seed + (stage_ == MUSIC ? 1 : 0);
            const Outcome   outcome = sample(seed, limit);
            emit_("stage_end", Json()
                                   .str("stage", stage_name(stage_))
                                   .str("reason", outcome.stop ? "stop" : "length")
                                   .num("seconds", since(started_))
                                   .num("tokens", tokens_)
                                   .done());
            if (stage_ == PLAN) {
                if (outcome.stop && outcome.token == think_id_ && (ids_.empty() || ids_.back() != think_id_)) {
                    ids_.push_back(think_id_);
                }
                double duration = 0;
                try {
                    auto [text, complete] = extract_cot(lm_.detokenize(ids_));
                    plan                  = text;
                    if (!complete) {
                        throw PlanError("The language model did not close the plan");
                    }
                    if (auto forced = given_plan_prefix(plan, given)) {
                        // The model goes on from the given field, written as given.
                        ids_ = lm_.tokenize(*forced);
                        continue;
                    }
                    meta     = parse_cot_metadata(plan);
                    duration = given.count("duration") ? inferred_duration_seconds(meta) : automatic_duration(meta);
                } catch (const std::exception & error) {
                    if (dynamic_cast<const PlanError *>(&error) == nullptr &&
                        dynamic_cast<const std::invalid_argument *>(&error) == nullptr) {
                        throw;
                    }
                    if (++attempt_ >= 5) {
                        throw;
                    }
                    ids_.clear();
                    preview_lines_ = 0;
                    if (!preview_.empty()) {
                        preview_.clear();
                        emit_("metadata_preview", "{\"metadata\":{}}");
                    }
                    emit_("retry", Json().str("stage", "plan").num("attempt", attempt_).str("reason", error.what()).done());
                    continue;
                }
                duration = std::min(duration, maximum);
                if (duration != inferred_duration_seconds(meta)) {
                    // A plan longer than the song may be is shortened to the maximum.
                    plan = replace_cot_duration(plan, duration);
                    meta = parse_cot_metadata(plan);
                }
                Condition c;
                auto      field = [&](const char * key) {
                    auto it = meta.find(key);
                    return it == meta.end() ? YamlValue{} : it->second;
                };
                const YamlValue caption = field("caption");
                c.caption               = caption.kind == YamlValue::String ? caption.text : o.caption;
                c.caption_source        = caption.kind == YamlValue::String ? "cot" : "user_input";
                c.lyrics                = o.lyrics;
                c.duration_seconds      = duration;
                c.bpm                   = field("bpm");
                c.timesignature         = field("timesignature");
                c.keyscale              = field("keyscale");
                c.vocal_language        = field("language");
                emit_("metadata", Json().raw("metadata", meta_json(meta)).raw("condition", condition_json(c)).done());
                {
                    // pipeline.py prepare(): the DiT's two texts, tokenized while the LM is here
                    auto [prompt, lyric] = format_condition(c, detect_);
                    auto prompt_ids      = lm_.tokenize(prompt);
                    auto lyric_ids       = lm_.tokenize(lyric);
                    prompt_ids.resize(std::min<size_t>(prompt_ids.size(), 512));
                    lyric_ids.resize(std::min<size_t>(lyric_ids.size(), 2048));
                    std::lock_guard<std::mutex> lock(shared_.mutex);
                    shared_.condition       = c;
                    shared_.prompt_ids      = std::vector<int32_t>(prompt_ids.begin(), prompt_ids.end());
                    shared_.lyric_ids       = std::vector<int32_t>(lyric_ids.begin(), lyric_ids.end());
                    shared_.condition_ready = true;
                    shared_.plan            = plan;
                    shared_.meta            = meta;
                    shared_.changed.notify_all();
                }
                if (!(o.abc || o.music)) {
                    break;
                }
                if (o.score) {
                    // A given score stands where the model would write its own.
                    const std::string score = *o.score + "\n</abc>";
                    {
                        std::lock_guard<std::mutex> lock(shared_.mutex);
                        shared_.abc = *o.score + "\n";
                    }
                    emit_("abc", Json().str("text", *o.score).done());
                    emit_("stage_end", Json().str("stage", "abc").str("reason", "given").num("seconds", 0).done());
                    if (!o.music) {
                        break;
                    }
                    stage_  = MUSIC;
                    prefix_ = lm_.tokenize(chat + plan + "\n<abc>\n" + score + "\n\n");
                    ids_.clear();
                    continue;
                }
                stage_  = o.abc ? ABC : MUSIC;
                prefix_ = lm_.tokenize(chat + plan + (o.abc ? "\n<abc>\n" : "\n\n"));
                ids_.clear();
            } else if (stage_ == ABC) {
                std::string score = lm_.detokenize(ids_);
                const bool  ends  = score.size() >= 6 && score.compare(score.size() - 6, 6, "</abc>") == 0;
                const size_t at   = score.find("</abc>");
                if (outcome.marker && at != std::string::npos && !ends) {
                    score = score.substr(0, at + 6);
                    ids_  = lm_.tokenize(score);
                }
                const bool closed = outcome.marker && score.size() >= 6 && score.compare(score.size() - 6, 6, "</abc>") == 0;
                if (!closed) {
                    const std::string complete = completed_abc_prefix(score);
                    emit_("warning", Json()
                                         .str("message", complete.empty() ? "The score has no complete bar"
                                                                          : "The score was not closed; complete bars were kept")
                                         .done());
                    if (complete.empty()) {
                        if (!o.music) {
                            throw std::runtime_error("The score has no playable bar");
                        }
                        const std::string without_abc =
                            build_chat_prompt(user + "\n\n# Reference\nnone\nuse_abc: false");
                        stage_  = MUSIC;
                        prefix_ = lm_.tokenize(without_abc + plan + "\n\n");
                        ids_.clear();
                        continue;
                    }
                    score = complete + "\n</abc>";
                    ids_  = lm_.tokenize(score);
                    emit_("abc", Json().str("text", complete).flag("final", true).done());
                }
                {
                    std::lock_guard<std::mutex> lock(shared_.mutex);
                    shared_.abc = score.substr(0, score.size() - 6);
                }
                if (!o.music) {
                    break;
                }
                stage_  = MUSIC;
                prefix_ = lm_.tokenize(chat + plan + "\n<abc>\n" + score + "\n\n");
                ids_.clear();
            } else {
                std::lock_guard<std::mutex> lock(shared_.mutex);
                if (shared_.music_tokens.empty()) {
                    throw std::runtime_error("The language model emitted no music tokens");
                }
                break;
            }
        }
    } catch (const Paused &) {
        progress(true);
        return "paused";
    }
    return "complete";
}

}  // namespace

// ---- options.py validate_options --------------------------------------------------------------

int default_steps(const std::string & sampler) {
    return sampler == "ab3" ? 15 : sampler == "euler50" ? 50 : 16;
}

Request validate(Request o) {
    o.caption = strip(o.caption);
    o.lyrics  = strip(o.lyrics);
    if (o.caption.empty() || codepoints(o.caption) + codepoints(o.lyrics) > 4096) {
        throw std::invalid_argument("caption is required and combined text must fit 4096 characters");
    }
    for (auto * value : { &o.duration, &o.max_duration }) {
        if (*value) {
            if (!std::isfinite(**value) || **value < 0.08) {
                throw std::invalid_argument("duration must be finite and at least 0.08");
            }
            **value = std::min(**value, MAX_DURATION_SECONDS);
        }
    }
    if (o.duration && o.max_duration) {
        o.duration = std::min(*o.duration, *o.max_duration);
    }
    if (o.bpm && !(*o.bpm >= 0.08 && *o.bpm <= 300)) {
        throw std::invalid_argument("bpm must be finite and between 0.08 and 300");
    }
    for (auto * value : { &o.keyscale, &o.timesignature }) {
        if (*value) {
            **value = strip(**value);
            if ((*value)->empty()) {
                value->reset();
            }
        }
    }
    if (o.seed < 0) {
        std::random_device device;
        o.seed = (long long) device();
    }
    if (o.redo != 12 && o.redo != 16 && o.redo != 32) {
        throw std::invalid_argument("redo must be 12, 16 or 32");
    }
    if (o.sampler != "euler" && o.sampler != "euler50" && o.sampler != "euler16" && o.sampler != "ab3") {
        throw std::invalid_argument("unknown sampler");
    }
    if (o.steps == 0) {
        o.steps = default_steps(o.sampler);
    }
    if (o.steps < 1 || o.steps > 100) {
        throw std::invalid_argument("DiT steps must be an integer from 1 to 100");
    }
    for (auto & s : o.sampling) {
        if (!(s.temperature >= 0.05 && s.temperature <= 2.0) || s.top_k < 1 || s.top_k > 1000 ||
            !(s.top_p >= 0.01 && s.top_p <= 1.0) || !(s.penalty >= 1.0 && s.penalty <= 2.0) || s.window < 0 ||
            s.window > 100) {
            throw std::invalid_argument("sampling value out of range");
        }
    }
    if (o.score) {
        const std::string score = strip(*o.score);
        if (score.empty()) {
            o.score.reset();
        } else {
            const std::string complete = completed_abc_prefix(score + "\n");
            if (complete.empty()) {
                throw std::invalid_argument("The musical score needs a K: header and at least one complete bar");
            }
            o.score = complete;
            o.abc   = true;
            auto metas = score_metas(complete);
            if (!o.keyscale && metas.count("keyscale")) {
                o.keyscale = metas["keyscale"];
            }
            if (!o.timesignature && metas.count("timesignature")) {
                o.timesignature = metas["timesignature"];
            }
            if (!o.bpm && metas.count("bpm")) {
                o.bpm = std::strtod(metas["bpm"].c_str(), nullptr);
            }
        }
    }
    return o;
}

// ---- the generator ------------------------------------------------------------------------------


// The engines behind the generator's model interfaces.
class LmAdapter : public LanguageModel {
  public:
    explicit LmAdapter(const LmConfig & config) : engine_(config) {}
    std::vector<int> tokenize(const std::string & text) const override { return engine_.tokenize(text); }
    std::string      detokenize(const std::vector<int> & ids) const override { return engine_.detokenize(ids); }
    std::string      piece(int token) const override { return engine_.piece(token); }
    int              token_id(const std::string & token) const override { return engine_.token_id(token); }
    bool             has_drafter() const override { return engine_.has_drafter(); }
    std::string      weight_type() const override { return engine_.weight_type(); }
    SampleResult     sample(const SampleRecipe & recipe, const std::vector<int> & ids,
                            const std::function<bool(int)> & on_token, const std::atomic<bool> & cancel) override {
        return engine_.sample(recipe, ids, on_token, cancel);
    }

  private:
    LmEngine engine_;
};

class AudioAdapter : public AudioModel {
  public:
    AudioAdapter(const std::string & dit, const std::string & decoder) : engine_(dit, decoder) {}
    double prepare_condition(const std::vector<int32_t> & prompt_ids, const std::vector<int32_t> & lyric_ids) override {
        return engine_.prepare_condition(prompt_ids, lyric_ids);
    }
    std::vector<float> generate(const AudioWindowRequest & request) override { return engine_.generate(request); }
    std::vector<float> decode(const std::vector<float> & latent, int64_t start, bool first) override {
        return engine_.decode(latent, start, first);
    }
    std::string device() const override { return engine_.device(); }

  private:
    AudioEngine engine_;
};

Generator::Generator(EngineConfig config) : config_(std::move(config)) {}

Generator::~Generator() {
    unload();
}

void Generator::ensure_lm(const EventSink & sink) {
    if (lm_) {
        return;
    }
    if (config_.staged) {
        audio_.reset();
    }
    Emitter emit(sink);
    emit("loading", Json().str("model", "lm").done());
    const auto started = clock_type::now();
    LmConfig   c;
    c.model      = config_.lm;
    c.drafter    = (config_.draft_text > 0 || config_.draft_music > 0) ? config_.drafter : "";
    c.context    = config_.context;
    c.loop_depth = config_.loop_depth;
    c.gpu_layers = config_.gpu_layers;
    lm_          = config_.make_lm ? config_.make_lm(config_) : std::make_unique<LmAdapter>(c);
    emit("loaded", Json()
                       .str("model", "lm")
                       .num("seconds", since(started))
                       .str("weights", lm_->weight_type())
                       .flag("drafter", lm_->has_drafter())
                       .done());
}

void Generator::ensure_audio(const EventSink & sink) {
    if (audio_) {
        return;
    }
    if (config_.staged) {
        lm_.reset();
    }
    Emitter emit(sink);
    emit("loading", Json().str("model", "audio").done());
    const auto started = clock_type::now();
    audio_             = config_.make_audio ? config_.make_audio(config_)
                                            : std::make_unique<AudioAdapter>(config_.dit, config_.decoder);
    emit("loaded", Json().str("model", "audio").num("seconds", since(started)).str("device", audio_->device()).done());
}

void Generator::load() {
    std::lock_guard<std::mutex> lock(busy_);
    EventSink none = [](const Event &) {};
    if (config_.staged) {
        ensure_lm(none);
    } else {
        ensure_lm(none);
        ensure_audio(none);
    }
}

void Generator::unload() {
    std::lock_guard<std::mutex> lock(busy_);
    audio_.reset();
    lm_.reset();
}

std::string Generator::generate(const Request & request, const EventSink & sink) {
    std::lock_guard<std::mutex> busy(busy_);
    cancelled_ = false;
    Emitter  emit(sink);
    Request  o;
    try {
        o = validate(request);
    } catch (const std::exception & error) {
        emit("error", Json().str("message", error.what()).done());
        emit("result", Json().str("status", "failed").done());
        return "failed";
    }
    emit("status", Json().str("status", "running").num("seed", (double) o.seed).done());

    Shared   shared;
    Timeline timeline(o.redo, o.fixed_window);
    bool     prepared = false;
    std::string status = "complete";

    // pipeline.py render_window
    auto render_window = [&](const Window & window) {
        std::vector<int32_t> tokens, prompt_ids, lyric_ids;
        {
            std::lock_guard<std::mutex> lock(shared.mutex);
            tokens.assign(shared.music_tokens.begin() + window.start, shared.music_tokens.begin() + window.end);
            prompt_ids = shared.prompt_ids;
            lyric_ids  = shared.lyric_ids;
        }
        AudioWindowRequest r;
        r.music_tokens = std::move(tokens);
        r.prompt_ids   = std::move(prompt_ids);
        r.lyric_ids    = std::move(lyric_ids);
        r.reference    = timeline.reference(window);
        r.seed         = (uint64_t) o.seed;  // every window uses the song's seed
        r.redo         = window.redo;
        r.steps        = o.steps;
        r.sampler      = o.sampler;
        auto started   = clock_type::now();
        std::vector<float> latent = audio_->generate(r);
        emit("dit", Json()
                        .num("start", window.start)
                        .num("end", window.end)
                        .num("locked", window.locked())
                        .num("redo", window.redo)
                        .num("seconds", since(started))
                        .done());
        if (cancelled_) {
            return;
        }
        started               = clock_type::now();
        double first_seconds  = 0;
        if (window.start == 0 && window.overlap == 0 && window.stable_pcm_end() > 0 && timeline.committed_ == 0 &&
            timeline.pending_.empty()) {
            // Publish the first stable piece while the rest of the window decodes.
            std::vector<float> first = audio_->decode(latent, 0, true);
            first_seconds            = since(started);
            PcmPiece prefix;
            prefix.begin = 0;
            const size_t keep = (size_t) std::min<int64_t>((int64_t) first.size() / 2, window.stable_pcm_end());
            prefix.samples.assign(first.begin(), first.begin() + keep * 2);
            const int frames = (int) (keep / SAMPLES_PER_FRAME);
            timeline.first_packet_latent_.assign(latent.begin(), latent.begin() + (size_t) frames * LATENT_CHANNELS);
            timeline.committed_ = (int64_t) keep;
            emit.pcm(prefix);
        }
        const int64_t      pcm_start = timeline.committed_ - (int64_t) window.start * SAMPLES_PER_FRAME;
        std::vector<float> pcm       = audio_->decode(latent, pcm_start, false);
        emit("decoder", Json()
                            .num("start", window.start)
                            .num("end", window.end)
                            .num("samples", (double) pcm.size() / 2)
                            .num("seconds", since(started))
                            .num("first_piece_seconds", first_seconds)
                            .done());
        if (cancelled_) {
            return;
        }
        emit.pcm(timeline.accept(window, latent, pcm, pcm_start, 0));
    };

    // pipeline.py render_whole: one DiT pass over every frame, then one decode
    auto render_whole = [&]() {
        AudioWindowRequest r;
        {
            std::lock_guard<std::mutex> lock(shared.mutex);
            r.music_tokens = shared.music_tokens;
            r.prompt_ids   = shared.prompt_ids;
            r.lyric_ids    = shared.lyric_ids;
        }
        r.seed         = (uint64_t) o.seed;
        r.redo         = 0;
        r.steps        = o.steps;
        r.sampler      = o.sampler;
        r.full_context = true;
        auto started   = clock_type::now();
        std::vector<float> latent = audio_->generate(r);
        const int frames = (int) r.music_tokens.size();
        emit("dit", Json().num("start", 0).num("end", frames).num("seconds", since(started)).done());
        if (cancelled_) {
            return;
        }
        started = clock_type::now();
        PcmPiece all;
        all.samples = audio_->decode(latent, 0, false);
        emit("decoder", Json().num("start", 0).num("end", frames).num("seconds", since(started)).done());
        if (cancelled_) {
            return;
        }
        timeline.latent_    = latent;
        timeline.committed_ = all.frames();
        emit.pcm(all);
    };

    // pipeline.py render_ready
    auto render_ready = [&](bool closed) {
        if (!o.music) {
            return;
        }
        {
            std::lock_guard<std::mutex> lock(shared.mutex);
            if (!shared.condition_ready) {
                return;
            }
        }
        if (!prepared) {
            std::vector<int32_t> prompt_ids, lyric_ids;
            {
                std::lock_guard<std::mutex> lock(shared.mutex);
                prompt_ids = shared.prompt_ids;
                lyric_ids  = shared.lyric_ids;
            }
            const double seconds = audio_->prepare_condition(prompt_ids, lyric_ids);
            prepared             = true;
            emit("dit_condition", Json().num("seconds", seconds).done());
        }
        if (!o.streaming && timeline.latent_frames() == 0) {
            bool any;
            {
                std::lock_guard<std::mutex> lock(shared.mutex);
                any = !shared.music_tokens.empty();
            }
            if (closed && any && !cancelled_) {
                render_whole();
            }
            return;
        }
        while (!cancelled_) {
            int available;
            {
                std::lock_guard<std::mutex> lock(shared.mutex);
                available = (int) shared.music_tokens.size();
            }
            auto window = timeline.next_window(available, closed);
            if (!window) {
                if (closed) {
                    emit.pcm(timeline.finish());
                }
                return;
            }
            render_window(*window);
        }
    };

    auto run_stages = [&]() {
        try {
            Stages stages(*lm_, o, config_, emit, cancelled_, shared, detect_);
            const std::string result = stages.run();
            std::lock_guard<std::mutex> lock(shared.mutex);
            shared.lm_status = result;
        } catch (const std::exception & error) {
            std::lock_guard<std::mutex> lock(shared.mutex);
            shared.lm_status = "failed";
            shared.lm_error  = error.what();
        }
        std::lock_guard<std::mutex> lock(shared.mutex);
        shared.lm_done = true;
        shared.changed.notify_all();
    };

    try {
        ensure_lm(sink);
        if (config_.staged || !o.music) {
            // The language model writes the whole song, then leaves memory to the audio models.
            run_stages();
            if (shared.lm_status == "complete" && o.music && !cancelled_) {
                emit("stage_handoff", Json().str("stage", "audio").done());
                ensure_audio(sink);
                render_ready(true);
            }
        } else {
            ensure_audio(sink);
            std::thread lm_thread(run_stages);
            try {
                size_t seen = 0;
                while (true) {
                    bool done;
                    {
                        std::unique_lock<std::mutex> lock(shared.mutex);
                        shared.changed.wait(lock, [&] {
                            // after a cancel, only the language model's end wakes this thread
                            return shared.lm_done ||
                                   (!cancelled_ && (shared.music_tokens.size() >= seen + 32 ||
                                                    (shared.condition_ready && !prepared)));
                        });
                        done = shared.lm_done;
                        seen = shared.music_tokens.size();
                    }
                    if (done && shared.lm_status != "complete") {
                        break;
                    }
                    render_ready(done);
                    if (done) {
                        break;
                    }
                }
            } catch (...) {
                cancelled_ = true;
                lm_thread.join();
                throw;
            }
            lm_thread.join();
        }
        if (shared.lm_status == "failed") {
            throw std::runtime_error(shared.lm_error);
        }
        if (shared.lm_status == "paused" || cancelled_) {
            status = "cancelled";
        }
    } catch (const std::exception & error) {
        status = "failed";
        emit("error", Json().str("message", error.what()).done());
    }

    std::lock_guard<std::mutex> lock(shared.mutex);
    Json result;
    result.str("status", status)
        .num("seed", (double) o.seed)
        .num("music_frames", (double) shared.music_tokens.size())
        .num("samples", (double) timeline.committed_)
        .str("plan", shared.plan)
        .str("abc", shared.abc)
        .raw("metadata", meta_json(shared.meta));
    if (shared.condition_ready) {
        result.raw("condition", condition_json(shared.condition));
    }
    emit("result", result.done());
    return status;
}

}  // namespace acemusic
