// text.h: the language model's prompt format, the plan's YAML fields, the ABC score helpers
// and the DiT's text conditions, ported from the Python executor so that an iPad can run a
// song without Python.
//
// Reference (same names unless noted):
//   acemusic/lm/contract.py    prepare_user_prompt, build_chat_prompt, parse_cot_metadata, ...
//   acemusic/lm/stages.py      completed_abc_prefix, given_plan_prefix, completed_metadata
//   acemusic/lm/conditions.py  format_condition, dit_language
//   acemusic/options.py        score_metas
//
// Every function returns byte-identical text to the Python one for the inputs the language
// model writes; the cases checked are in tests/golden.json (written by tests/make_golden.py
// from the Python implementation).
#pragma once

#include <functional>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace acemusic {

constexpr int    MUSIC_TOKEN_RATE_HZ            = 25;
constexpr int    MUSIC_TOKEN_VOCAB              = 32768;
constexpr double MIN_AUTOMATIC_DURATION_SECONDS = 30;
constexpr double MAX_DURATION_SECONDS           = 600;
constexpr int    MAX_CODE_NEW_TOKENS            = 600 * 25;
constexpr long long COT_RETRY_SEED_STRIDE       = 1000003;

// The plan's YAML parse failed or held an unusable value: the stage protocol retries the plan.
struct PlanError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

// ---- UTF-8 -------------------------------------------------------------------------------
// The first `count` code points of `text` (Python's text[:count]).
std::string utf8_prefix(const std::string & text, size_t count);
// Python's str.strip() for the whitespace the prompts can contain.
std::string strip(const std::string & text);

// ---- contract.py ------------------------------------------------------------------------
bool        is_instrumental_lyric(const std::string & value);
std::string prepare_user_prompt(const std::string & caption, const std::string & lyrics);
std::string build_chat_prompt(const std::string & user_prompt);
// floor(seconds * 25) after the contract's range checks.
int         code_generation_budget(double duration_seconds, int configured_max = MAX_CODE_NEW_TOKENS);
long long   cot_retry_seed(long long seed, int attempt);
// Python's format(value, ".15g").
std::string format_g15(double value);
// Python's repr() of a float ("120.0", "92.5", "1e+16").
std::string python_float(double value);

// One YAML scalar of the plan, as PyYAML's safe_load types it.
struct YamlValue {
    enum Kind { Null, Bool, Int, Float, String } kind = Null;
    std::string text;    // Python's str() of the loaded value
    double      number = 0;
    bool        is_number() const { return kind == Int || kind == Float; }
};

// The flat mapping inside <think>...</think>; keys in order of appearance.
struct PlanYaml {
    struct Field {
        std::string key;
        YamlValue   value;
        size_t      value_start = 0, value_end = 0;  // byte span of the value in the parsed body
    };
    std::vector<Field> fields;
    const Field * find(const std::string & key) const;  // the last field of that name
};

// Parse the subset of YAML the plan uses (a flat mapping of scalars, with folded or quoted
// multi-line values). Throws PlanError where PyYAML raises or returns a non-mapping.
PlanYaml parse_yaml_mapping(const std::string & body);

// parse_cot_metadata: caption (usable only), bpm, keyscale, timesignature (as text), duration,
// language; values that are null, "" or "N/A" are left out.
using PlanMeta = std::map<std::string, YamlValue>;
PlanMeta    parse_cot_metadata(const std::string & cot_text);
// extract_cot: the text through </think>, and whether the marker was there.
std::pair<std::string, bool> extract_cot(const std::string & text);
double      inferred_duration_seconds(const PlanMeta & meta);
// automatic_code_generation_budget's resolved duration (units per second 1).
double      automatic_duration(const PlanMeta & meta);
std::string replace_cot_field(const std::string & cot_text, const std::string & key, const std::string & value);
std::string replace_cot_duration(const std::string & cot_text, double duration_seconds);

// ---- stages.py ----------------------------------------------------------------------------
std::string completed_abc_prefix(const std::string & text);
// std::nullopt where every given field reads as given (Python's None).
std::optional<std::string> given_plan_prefix(const std::string & text, const std::map<std::string, std::string> & given);
// The complete fields of a plan still being written, for the preview; {} until two exist.
PlanMeta    completed_metadata(const std::string & text);

// ---- options.py ---------------------------------------------------------------------------
// keyscale ("B♭ major"), timesignature ("3") and bpm (number text) from an ABC header.
std::map<std::string, std::string> score_metas(const std::string & abc);

// ---- conditions.py ------------------------------------------------------------------------
struct Condition {
    std::string caption, lyrics;
    double      duration_seconds = 0;
    YamlValue   bpm, timesignature, keyscale, vocal_language;
    std::string caption_source = "cot";
};

// Language identification of lyrics among the DiT's training languages; returns a code such
// as "ko". The app passes Apple's NaturalLanguage recognizer; without one a Unicode-script
// heuristic is used (see detect_language_by_script).
using LanguageDetector = std::function<std::string(const std::string & words)>;
extern const char * const TRAINING_LANGUAGES[];
extern const int          TRAINING_LANGUAGE_COUNT;
std::string detect_language_by_script(const std::string & words);
std::string dit_language(const YamlValue & planned, const std::string & lyrics, const LanguageDetector & detect);
// (caption prompt, lyric prompt) for the DiT's two text encoders.
std::pair<std::string, std::string> format_condition(const Condition & c, const LanguageDetector & detect);

}  // namespace acemusic
