// Checks the C++ port of the executor's text and timeline logic against golden.json, the
// answers of the Python implementation (tests/make_golden.py). No models are needed.
//
//   test_core path/to/golden.json
#include "text.h"
#include "timeline.h"

#include <cmath>
#include <cstdio>
#include <fstream>
#include <nlohmann/json.hpp>

using json = nlohmann::json;
using namespace acemusic;

static int g_failures = 0, g_checks = 0;

template <typename A, typename B> static void expect_eq(const A & actual, const B & expected, const std::string & what) {
    g_checks++;
    if (!(actual == expected)) {
        g_failures++;
        fprintf(stderr, "FAIL %s\n", what.c_str());
    }
}

static void expect_text(const std::string & actual, const std::string & expected, const std::string & what) {
    g_checks++;
    if (actual != expected) {
        g_failures++;
        fprintf(stderr, "FAIL %s\n  actual:   %s\n  expected: %s\n", what.c_str(), json(actual).dump().c_str(),
                json(expected).dump().c_str());
    }
}

static json typed(const YamlValue & v) {
    static const char * kinds[] = { "null", "bool", "int", "float", "string" };
    return json::array({ kinds[v.kind], v.text });
}

static json meta_json(const PlanMeta & meta) {
    json out = json::object();
    for (auto & [key, value] : meta) {
        out[key] = typed(value);
    }
    return out;
}

static void expect_json(const json & actual, const json & expected, const std::string & what) {
    g_checks++;
    if (actual != expected) {
        g_failures++;
        fprintf(stderr, "FAIL %s\n  actual:   %s\n  expected: %s\n", what.c_str(), actual.dump().c_str(),
                expected.dump().c_str());
    }
}

static YamlValue value_of(const json & v) {
    YamlValue out;
    if (v.is_null()) {
        out.kind = YamlValue::Null;
        out.text = "None";
    } else if (v.is_number_integer()) {
        out.kind   = YamlValue::Int;
        out.number = v.get<double>();
        out.text   = std::to_string(v.get<long long>());
    } else if (v.is_number()) {
        out.kind   = YamlValue::Float;
        out.number = v.get<double>();
        char buffer[32];
        snprintf(buffer, sizeof(buffer), "%g", out.number);
        out.text = buffer;
    } else {
        out.kind = YamlValue::String;
        out.text = v.get<std::string>();
    }
    return out;
}

static void timeline_case(const json & c) {
    Timeline           timeline(c["redo"].get<int>());
    std::vector<json>  pieces;
    const int          total = c["total"];
    std::vector<int>   steps = c["steps"].get<std::vector<int>>();
    steps.push_back(total);
    int window_index = 0;
    auto record = [&](const PcmPiece & piece) {
        double sum = 0, squares = 0;
        for (float v : piece.samples) {
            sum += v;
            squares += (double) v * v;
        }
        pieces.push_back({ piece.begin, piece.frames(), sum, squares });
    };
    for (int step : steps) {
        const int  available = std::min(step, total);
        const bool closed    = available == total;
        while (true) {
            auto window = timeline.next_window(available, closed);
            if (!window) {
                if (closed) {
                    record(timeline.finish());
                }
                break;
            }
            const int          length = window->end - window->start;
            std::vector<float> latent((size_t) length * 128);
            for (int r = 0; r < length; r++) {
                for (int col = 0; col < 128; col++) {
                    const float row = (float) (window->start + r);
                    latent[(size_t) r * 128 + col] =
                        (float) std::sin((double) (row * 0.01f + (float) col * 0.1f + (float) window_index));
                }
            }
            auto ref = timeline.reference(*window);
            std::copy_n(ref.begin(), (size_t) window->locked() * 128, latent.begin());
            std::vector<float> pcm((size_t) length * SAMPLES_PER_FRAME * 2);
            for (int64_t i = 0; i < (int64_t) length * SAMPLES_PER_FRAME; i++) {
                const double s = (double) ((int64_t) window->start * SAMPLES_PER_FRAME + i);
                pcm[i * 2]     = (float) std::sin(s * 0.001 + window_index);
                pcm[i * 2 + 1] = (float) std::cos(s * 0.0013 + window_index);
            }
            record(timeline.accept(*window, latent, pcm, 0, 0));
            window_index++;
        }
        if (closed) {
            break;
        }
    }
    const json & expected = c["pieces"];
    expect_eq(pieces.size(), expected.size(), "timeline piece count");
    for (size_t i = 0; i < std::min(pieces.size(), expected.size()); i++) {
        const std::string what = "timeline redo " + c["redo"].dump() + " piece " + std::to_string(i);
        expect_eq(pieces[i][0].get<long long>(), expected[i][0].get<long long>(), what + " begin");
        expect_eq(pieces[i][1].get<long long>(), expected[i][1].get<long long>(), what + " frames");
        const double tolerance = 1e-6 * std::max(1.0, std::fabs(expected[i][3].get<double>()));
        g_checks++;
        if (std::fabs(pieces[i][2].get<double>() - expected[i][2].get<double>()) > tolerance ||
            std::fabs(pieces[i][3].get<double>() - expected[i][3].get<double>()) > tolerance) {
            g_failures++;
            fprintf(stderr, "FAIL %s sums %s vs %s\n", what.c_str(), pieces[i].dump().c_str(), expected[i].dump().c_str());
        }
    }
}

int main(int argc, char ** argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s golden.json\n", argv[0]);
        return 2;
    }
    std::ifstream file(argv[1]);
    json          golden = json::parse(file);

    for (auto & c : golden["prompts"]) {
        const std::string user = prepare_user_prompt(strip(c["caption"]), strip(c["lyrics"]));
        expect_text(user, c["user"], "prepare_user_prompt " + c["caption"].get<std::string>().substr(0, 20));
        expect_text(build_chat_prompt(user + "\n\n# Reference\nnone\nuse_abc: true"), c["chat"], "build_chat_prompt");
    }
    for (auto & c : golden["plans"]) {
        const std::string text = c["text"];
        const std::string what = "plan " + json(text.substr(8, 30)).dump();
        try {
            PlanMeta meta = parse_cot_metadata(text);
            expect_json(meta_json(meta), c.value("meta", json()), what + " metadata");
            if (c.contains("duration")) {
                expect_eq(inferred_duration_seconds(meta), c["duration"].get<double>(), what + " duration");
                expect_eq(automatic_duration(meta), c["automatic"].get<double>(), what + " automatic duration");
            } else if (c.contains("duration_error")) {
                bool thrown = false;
                try {
                    inferred_duration_seconds(meta);
                } catch (const PlanError &) {
                    thrown = true;
                }
                expect_eq(thrown, true, what + " duration error");
            }
            if (c.contains("replaced_60")) {
                expect_text(replace_cot_duration(text, 60), c["replaced_60"], what + " replace duration");
                expect_text(replace_cot_field(text, "caption", "new caption"), c["replaced_caption"], what + " replace caption");
                expect_text(replace_cot_field(text, "language", "ko"), c["replaced_language"], what + " replace language");
            }
        } catch (const PlanError & error) {
            expect_eq(c.contains("error"), true, what + " unexpected error: " + error.what());
        }
    }
    for (auto & c : golden["abc"]) {
        expect_text(completed_abc_prefix(c["text"]), c["prefix"], "completed_abc_prefix " + c["text"].dump());
    }
    for (auto & c : golden["given"]) {
        auto prefix = given_plan_prefix(c["text"], c["given"].get<std::map<std::string, std::string>>());
        expect_json(prefix ? json(*prefix) : json(), c["prefix"], "given_plan_prefix " + c["given"].dump());
    }
    for (auto & c : golden["previews"]) {
        expect_json(meta_json(completed_metadata(c["text"])), c["meta"], "completed_metadata " + c["text"].dump());
    }
    for (auto & c : golden["scores"]) {
        expect_json(json(score_metas(c["text"])), c["metas"], "score_metas " + c["text"].dump());
    }
    for (auto & c : golden["budgets"]) {
        const double seconds = c["seconds"];
        try {
            expect_eq(code_generation_budget(seconds), c.value("ok", -1), "budget " + std::to_string(seconds));
        } catch (const std::invalid_argument &) {
            expect_eq(c.contains("error"), true, "budget error " + std::to_string(seconds));
        }
    }
    for (auto & c : golden["format_g15"]) {
        expect_text(format_g15(c["value"]), c["text"], "format_g15");
    }
    for (auto & c : golden["conditions"]) {
        const json & in = c["input"];
        Condition    condition;
        condition.caption          = in["caption"];
        condition.lyrics           = in["lyrics"];
        condition.duration_seconds = in["duration_seconds"];
        condition.bpm              = value_of(in["bpm"]);
        condition.timesignature    = value_of(in["timesignature"]);
        condition.keyscale         = value_of(in["keyscale"]);
        condition.vocal_language   = value_of(in["vocal_language"]);
        if (in["bpm"].is_number_float()) {
            condition.bpm.text = "92.5";
        }
        auto [prompt, lyric] = format_condition(condition, nullptr);
        expect_text(prompt, c["prompt"], "format_condition prompt");
        expect_text(lyric, c["lyric"], "format_condition lyric");
    }
    for (auto & c : golden["timelines"]) {
        timeline_case(c);
    }
    // Script detection (no Python counterpart: py3langid is replaced on the device).
    expect_text(detect_language_by_script("안녕 내 사랑"), "ko", "script ko");
    expect_text(detect_language_by_script("こんにちは世界"), "ja", "script ja");
    expect_text(detect_language_by_script("我爱你"), "zh", "script zh");
    expect_text(detect_language_by_script("я тебя люблю"), "ru", "script ru");
    expect_text(detect_language_by_script("I love you and the night"), "en", "script en");
    expect_text(detect_language_by_script("te quiero mi amor por la noche"), "es", "script es");

    printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
