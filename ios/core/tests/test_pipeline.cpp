// The generator (stage protocol + streaming pipeline) with scripted stand-in models: a byte
// tokenizer with the special and music tokens, a language model that writes a fixed plan,
// score and music tokens, and audio models whose PCM is a known function of the absolute
// sample index. Checks the stage seeds and limits, given-field forcing, plan retries,
// streaming vs staged vs whole-song rendering, gapless PCM, and cancellation.
#include "generator.h"

#include <cmath>
#include <cstdio>
#include <cstring>
#include <map>
#include <thread>

using namespace acemusic;

static int g_failures = 0, g_checks = 0;
#define CHECK(condition, message)                                   \
    do {                                                            \
        g_checks++;                                                 \
        if (!(condition)) {                                         \
            g_failures++;                                           \
            fprintf(stderr, "FAIL %s (line %d)\n", message, __LINE__); \
        }                                                           \
    } while (0)

// ---- the stand-in language model -----------------------------------------------------------

constexpr int EOS = 300, IM_START = 301, IM_END = 302, THINK_END = 303, MUSIC0 = 1000;

struct Script {
    std::vector<std::string> plans = {
        "<think>\nbpm: 120\ncaption: a test song\nduration: 20\nkeyscale: C major\nlanguage: en\ntimesignature: 4\n",
    };
    std::string abc         = "X:1\nM:4/4\nK:C\nC D E F | G A B c |\n</abc>\nextra";
    int         music       = 500;  // tokens before the end token
    int         cancel_after = -1;  // music tokens, then wait for the cancel
};

struct Recorded {
    std::vector<std::pair<std::string, SampleRecipe>> recipes;
    std::vector<std::string>                          histories;
};

class FakeLm : public LanguageModel {
  public:
    FakeLm(Script script, Recorded * recorded) : script_(std::move(script)), recorded_(recorded) {}

    std::vector<int> tokenize(const std::string & text) const override {
        static const std::map<std::string, int> specials = {
            { "<|endoftext|>", EOS }, { "<|im_start|>", IM_START }, { "<|im_end|>", IM_END }, { "</think>", THINK_END }
        };
        std::vector<int> ids;
        for (size_t i = 0; i < text.size();) {
            bool matched = false;
            for (auto & [name, id] : specials) {
                if (text.compare(i, name.size(), name) == 0) {
                    ids.push_back(id);
                    i += name.size();
                    matched = true;
                    break;
                }
            }
            if (!matched && text.compare(i, 2, "<|") == 0 && i + 9 <= text.size() && text.compare(i + 7, 2, "|>") == 0) {
                ids.push_back(MUSIC0 + atoi(text.substr(i + 2, 5).c_str()));
                i += 9;
                matched = true;
            }
            if (!matched) {
                ids.push_back((unsigned char) text[i] + 1);
                i++;
            }
        }
        return ids;
    }
    std::string piece(int id) const override {
        if (id == EOS) return "<|endoftext|>";
        if (id == IM_START) return "<|im_start|>";
        if (id == IM_END) return "<|im_end|>";
        if (id == THINK_END) return "</think>";
        if (id >= MUSIC0) {
            char buffer[16];
            snprintf(buffer, sizeof buffer, "<|%05d|>", id - MUSIC0);
            return buffer;
        }
        return std::string(1, (char) (id - 1));
    }
    std::string detokenize(const std::vector<int> & ids) const override {
        std::string text;
        for (int id : ids) {
            text += piece(id);
        }
        return text;
    }
    int  token_id(const std::string & token) const override {
        auto ids = tokenize(token);
        return ids.size() == 1 ? ids[0] : -1;
    }
    bool        has_drafter() const override { return false; }
    std::string weight_type() const override { return "FAKE"; }

    SampleResult sample(const SampleRecipe & r, const std::vector<int> & ids, const std::function<bool(int)> & on_token,
                        const std::atomic<bool> & cancel) override {
        const bool  music = r.allow_first >= 0;
        const bool  plan  = !music && std::find(r.stops.begin(), r.stops.end(), THINK_END) != r.stops.end();
        const std::string stage = music ? "music" : plan ? "plan" : "abc";
        const std::string history = detokenize(std::vector<int>(ids.end() - r.history, ids.end()));
        recorded_->recipes.push_back({ stage, r });
        recorded_->histories.push_back(history);
        std::vector<int> out;
        if (music) {
            for (int i = 0; i < script_.music; i++) {
                out.push_back(MUSIC0 + (i * 7) % 32768);
            }
            out.push_back(IM_END);
        } else if (plan) {
            // the attempt's plan, continued after whatever the stage already holds
            const std::string & text = script_.plans[std::min(plan_calls_++, script_.plans.size() - 1)];
            std::string         rest = text;
            if (!history.empty()) {
                if (text.compare(0, history.size(), history) == 0) {
                    rest = text.substr(history.size());  // the history is a prefix of the plan
                } else {
                    // a forced field: go on with the plan's lines after that field
                    const size_t last_line = history.rfind('\n', history.size() - 2) + 1;
                    const std::string key  = history.substr(last_line, history.find(':', last_line) - last_line);
                    const size_t field     = text.find("\n" + key + ":");
                    rest = field == std::string::npos ? "" : text.substr(text.find('\n', field + 1) + 1);
                }
            }
            out = tokenize(rest);
            out.push_back(THINK_END);
        } else {
            out = tokenize(script_.abc);
            out.push_back(IM_END);
        }
        int produced = 0;
        bool halted  = false;
        for (int token : out) {
            if (produced == r.limit) {
                return { SampleEnd::Length, -1 };
            }
            if (music && script_.cancel_after >= 0 && produced == script_.cancel_after) {
                while (!cancel.load()) {
                    std::this_thread::sleep_for(std::chrono::milliseconds(1));
                }
            }
            if (cancel.load()) {
                return { SampleEnd::Paused, -1 };
            }
            if (halted) {
                return { SampleEnd::Halted, -1 };
            }
            if (std::find(r.stops.begin(), r.stops.end(), token) != r.stops.end()) {
                return { SampleEnd::Stop, token };
            }
            halted = !on_token(token);
            produced++;
        }
        return { SampleEnd::Length, -1 };
    }

  private:
    Script         script_;
    Recorded *     recorded_;
    mutable size_t plan_calls_ = 0;
};

// ---- the stand-in audio models ---------------------------------------------------------------

static float wave(int64_t sample, int channel) {
    return (float) std::sin((double) sample * (channel ? 0.0013 : 0.001));
}

struct AudioLog {
    int                  windows = 0, conditions = 0;
    std::vector<int32_t> prompt_ids;
    bool                 full_context = false;
};

class FakeAudio : public AudioModel {
  public:
    explicit FakeAudio(AudioLog * log) : log_(log) {}
    double prepare_condition(const std::vector<int32_t> & prompt, const std::vector<int32_t> &) override {
        log_->conditions++;
        log_->prompt_ids = prompt;
        return 0.0;
    }
    std::vector<float> generate(const AudioWindowRequest & r) override {
        log_->windows++;
        log_->full_context |= r.full_context;
        const size_t       frames = r.music_tokens.size();
        std::vector<float> latent(frames * 128);
        for (size_t i = 0; i < latent.size(); i++) {
            latent[i] = (float) r.music_tokens[i / 128] / 32768.0f;
        }
        const size_t locked = r.reference.size() / 128 - (size_t) r.redo;
        std::copy_n(r.reference.begin(), locked * 128, latent.begin());
        return latent;
    }
    // Absolute positions are not known here; the window's start is recovered from the first
    // latent row the test wrote (token i at frame i has value (7 i mod 32768) / 32768).
    std::vector<float> decode(const std::vector<float> & latent, int64_t start, bool first) override {
        const int64_t frames = (int64_t) latent.size() / 128;
        int64_t       origin = 0;
        // find the absolute frame of row 0: a token value v = 7 f mod 32768
        const int v = (int) std::lround(latent[0] * 32768.0f);
        for (int64_t f = 0; f < 600 * 25; f++) {
            if ((7 * f) % 32768 == v) {
                origin = f;
                break;
            }
        }
        const int64_t total = frames * SAMPLES_PER_FRAME;
        const int64_t end   = first ? total / 2 : total;
        std::vector<float> pcm;
        for (int64_t s = start; s < end; s++) {
            const int64_t absolute = origin * SAMPLES_PER_FRAME + s;
            pcm.push_back(wave(absolute, 0));
            pcm.push_back(wave(absolute, 1));
        }
        return pcm;
    }
    std::string device() const override { return "FAKE"; }

  private:
    AudioLog * log_;
};

// ---- running songs -----------------------------------------------------------------------------

struct Song {
    std::string                         status;
    std::vector<std::string>            types;
    std::map<std::string, std::string>  last;
    std::vector<float>                  pcm;
    int64_t                             next = 0;
    bool                                contiguous = true;
    int                                 results = 0;
};

static Song run(const Request & request, Script script, bool staged, Recorded * recorded, AudioLog * audio,
                Generator ** expose = nullptr) {
    EngineConfig config;
    config.staged     = staged;
    config.make_lm    = [&](const EngineConfig &) { return std::make_unique<FakeLm>(script, recorded); };
    config.make_audio = [&](const EngineConfig &) { return std::make_unique<FakeAudio>(audio); };
    Generator generator(config);
    if (expose) {
        *expose = &generator;
    }
    Song song;
    song.status = generator.generate(request, [&](const Event & e) {
        song.types.push_back(e.type);
        song.last[e.type] = e.json;
        if (e.type == "result") {
            song.results++;
        }
        if (e.type == "metadata" && script.cancel_after == 0) {
            generator.cancel();
        }
        if (e.pcm) {
            song.contiguous &= e.pcm->begin == song.next;
            song.next = e.pcm->begin + e.pcm->frames();
            song.pcm.insert(song.pcm.end(), e.pcm->samples.begin(), e.pcm->samples.end());
        }
    });
    return song;
}

static double max_error(const Song & song) {
    double worst = 0;
    for (size_t i = 0; i < song.pcm.size(); i++) {
        worst = std::max(worst, (double) std::fabs(song.pcm[i] - wave((int64_t) (i / 2), (int) (i % 2))));
    }
    return worst;
}

static int count(const Song & song, const std::string & type) {
    return (int) std::count(song.types.begin(), song.types.end(), type);
}

int main() {
    const int64_t song_samples = 500LL * SAMPLES_PER_FRAME;
    {
        // Streaming, score first, a given tempo written before the model starts.
        Recorded recorded;
        AudioLog audio;
        Request  r;
        r.caption = "a test song";
        r.lyrics  = "[Verse]\nhello world";
        r.seed    = 42;
        r.bpm     = 120;
        Song song = run(r, Script(), false, &recorded, &audio);
        CHECK(song.status == "complete", "streaming song completes");
        CHECK(song.results == 1, "one result event");
        CHECK(recorded.recipes.size() == 3, "three stages sampled");
        CHECK(recorded.recipes[0].first == "plan" && recorded.recipes[0].second.seed == 42, "plan seed");
        CHECK(recorded.histories[0] == "<think>\nbpm: 120\n", "given tempo written before the plan");
        CHECK(recorded.recipes[1].first == "abc" && recorded.recipes[1].second.seed == 42, "abc seed");
        CHECK(recorded.recipes[1].second.temperature == 0.7 && recorded.recipes[1].second.window == 100, "abc sampling");
        CHECK(recorded.recipes[2].first == "music" && recorded.recipes[2].second.seed == 43, "music seed is seed + 1");
        CHECK(recorded.recipes[2].second.limit == 15000, "music limit without a given duration");
        CHECK(recorded.recipes[2].second.allow_first == MUSIC0 && recorded.recipes[2].second.allow_last == MUSIC0 + 32767,
              "music vocabulary");
        CHECK(recorded.recipes[0].second.draft == 7 && recorded.recipes[2].second.draft == 0, "draft lengths");
        CHECK(song.last["abc"].find("G A B c |") != std::string::npos && song.last["abc"].find("</abc>") == std::string::npos,
              "score reported without its end marker");
        CHECK(song.last["metadata"].find("\"bpm\":120") != std::string::npos, "plan metadata");
        CHECK(song.last["metadata"].find("\"duration_seconds\":30") != std::string::npos, "automatic duration floor 30 s");
        CHECK(song.contiguous && song.next == song_samples, "gapless PCM to the last token");
        CHECK(max_error(song) < 1e-5, "PCM continues across windows");
        CHECK(audio.windows >= 2 && audio.conditions == 1, "windows rendered, condition prepared once");
        CHECK(!audio.prompt_ids.empty() && audio.prompt_ids.back() != EOS &&
              std::find(audio.prompt_ids.begin(), audio.prompt_ids.end(), EOS) != audio.prompt_ids.end(),
              "DiT prompt holds <|endoftext|>");
        CHECK(count(song, "metadata_preview") >= 1, "plan preview");
    }
    {
        // Staged, no score, a given duration that the model first writes differently.
        Recorded recorded;
        AudioLog audio;
        Script   script;
        script.plans = { "<think>\nbpm: 100\ncaption: x\nduration: 45\nkeyscale: D minor\nlanguage: en\ntimesignature: 3\n" };
        Request r;
        r.caption  = "x";
        r.abc      = false;
        r.duration = 20;
        r.seed     = 7;
        Song song  = run(r, script, true, &recorded, &audio);
        CHECK(song.status == "complete", "staged song completes");
        CHECK(recorded.recipes.size() == 3 && recorded.recipes[1].first == "plan", "plan continued after forcing");
        CHECK(recorded.histories[1].find("duration: 20\n") != std::string::npos, "forced duration as given");
        CHECK(recorded.recipes[2].second.limit == 500, "music limit from the given duration");
        CHECK(song.last["metadata"].find("\"duration_seconds\":20") != std::string::npos, "condition duration");
        CHECK(count(song, "stage_handoff") == 1, "staged handoff");
        CHECK(song.contiguous && song.next == song_samples && max_error(song) < 1e-5, "staged PCM");
    }
    {
        // Whole-song rendering.
        Recorded recorded;
        AudioLog audio;
        Request  r;
        r.caption   = "x";
        r.streaming = false;
        Song song   = run(r, Script(), false, &recorded, &audio);
        CHECK(song.status == "complete" && audio.windows == 1 && audio.full_context, "one full-context pass");
        CHECK(count(song, "pcm") == 1 && song.next == song_samples && max_error(song) < 1e-5, "whole-song PCM");
    }
    {
        // A plan that does not parse is retried with the next seed.
        Recorded recorded;
        AudioLog audio;
        Script   script;
        script.plans = { "<think>\nbpm: 100\ncaption: bad: colon\nduration: 20\n",
                         "<think>\nbpm: 100\ncaption: good\nduration: 20\n" };
        Request r;
        r.caption = "x";
        r.seed    = 5;
        r.abc     = false;
        Song song = run(r, script, false, &recorded, &audio);
        CHECK(song.status == "complete" && count(song, "retry") == 1, "plan retried once");
        CHECK(recorded.recipes[1].second.seed == 5 + COT_RETRY_SEED_STRIDE, "retry seed stride");
    }
    {
        // Cancel while the music tokens are written.
        Recorded recorded;
        AudioLog audio;
        Script   script;
        script.cancel_after = 0;
        Request r;
        r.caption = "x";
        Song song = run(r, script, false, &recorded, &audio);
        CHECK(song.status == "cancelled" && song.results == 1, "cancelled song ends with one result");
        CHECK(song.last["result"].find("\"status\":\"cancelled\"") != std::string::npos, "result says cancelled");
    }
    {
        // A given score stands in for the model's.
        Recorded recorded;
        AudioLog audio;
        Request  r;
        r.caption = "x";
        r.score   = "X:1\nM:3/4\nQ:1/4=90\nK:G\nG A B | c d e | f";
        Song song = run(r, Script(), false, &recorded, &audio);
        CHECK(song.status == "complete", "score song completes");
        // The score's key and metre differ from the scripted plan, so the plan is forced twice.
        bool abc_stage = false;
        for (auto & [stage, recipe] : recorded.recipes) {
            abc_stage |= stage == "abc";
        }
        CHECK(!abc_stage && recorded.recipes.back().first == "music", "no abc stage with a given score");
        CHECK(song.last["metadata"].find("G major") != std::string::npos &&
              song.last["metadata"].find("\"timesignature\":\"3\"") != std::string::npos, "score's key and metre in the plan");
        CHECK(recorded.histories[0] == "<think>\nbpm: 90\n", "tempo from the score");
        CHECK(song.last["result"].find("c d e |\\n") != std::string::npos, "score cut at its last bar");
    }
    printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
