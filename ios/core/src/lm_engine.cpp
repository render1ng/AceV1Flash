// lm_engine.cpp: see lm_engine.h. The sampling code follows src/cpp/tools/acemusic-lm.cpp
// line by line; the comments there explain the rule and the speculation in full.
#include "lm_engine.h"

#include "arg.h"
#include "common.h"
#include "gguf.h"
#include "llama.h"
#include "log.h"
#include "speculative.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <random>
#include <stdexcept>

namespace acemusic {

// ---- logging ------------------------------------------------------------------------------

static LogFunction g_log_function = nullptr;
static void *      g_log_user     = nullptr;

void set_log_function(LogFunction function, void * user) {
    g_log_function = function;
    g_log_user     = user;
}

static void emit_log(int level, const char * text) {
    if (g_log_function) {
        g_log_function(level, text, g_log_user);
    } else {
        fputs(text, stderr);
    }
}

void log_line(int level, const char * format, ...) {
    char    buffer[1024];
    va_list args;
    va_start(args, format);
    vsnprintf(buffer, sizeof(buffer), format, args);
    va_end(args);
    emit_log(level, buffer);
}

// llama.cpp logs one line per control token that is not end-of-generation (hundreds for the
// music vocabulary) and much debug detail; keep warnings and errors and the loader's info.
static void filtered_log(enum ggml_log_level level, const char * text, void *) {
    if (level == GGML_LOG_LEVEL_DEBUG || level == GGML_LOG_LEVEL_CONT || strstr(text, "is not marked as EOG")) {
        return;
    }
    emit_log((int) level, text);
}

// ---- the engine ---------------------------------------------------------------------------


struct Choice {
    llama_token token;
    double      p;
};

typedef std::vector<Choice> Distribution;

// The draft model's Markov head, read from its GGUF (see acemusic-lm.cpp).
struct MarkovHead {
    FILE *             file      = nullptr;
    size_t             w1_offset = 0, w2_offset = 0;
    int                rank  = 0;
    llama_token        first = -1, last = -1;
    std::vector<float> rows;
};

struct LmEngine::State {
    llama_model *            model   = nullptr;
    llama_context *          context = nullptr;
    const llama_vocab *      vocab   = nullptr;
    int                      n_vocab = 0, n_batch = 512;
    std::vector<llama_token> decoded;

    common_params                      params;
    common_init_result_ptr             target;
    common_speculative_init_result_ptr drafter;
    common_speculative *               speculative   = nullptr;
    llama_context *                    draft_context = nullptr;
    bool                               exact         = true;
    bool                               draft_stale   = false;
    MarkovHead                         markov;
    bool                               owns_model = false;  // loaded directly, without common_init
};

static double seconds_since(std::chrono::steady_clock::time_point start) {
    return std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
}

static int seek_file(FILE * file, size_t offset) {
    return fseeko(file, (off_t) offset, SEEK_SET);
}

static void markov_open(MarkovHead & m, const std::string & path, int n_vocab) {
    struct gguf_init_params params = { true, nullptr };
    struct gguf_context *   gguf   = gguf_init_from_file(path.c_str(), params);
    if (!gguf) {
        throw std::runtime_error("cannot read the draft model's Markov head: " + path);
    }
    const size_t  data = gguf_get_data_offset(gguf);
    const int64_t w1   = gguf_find_tensor(gguf, "markov_w1.weight");
    const int64_t w2   = gguf_find_tensor(gguf, "markov_w2.weight");
    if (w1 < 0 || w2 < 0) {
        gguf_free(gguf);
        throw std::runtime_error("the draft GGUF has no Markov head: " + path);
    }
    m.w1_offset = data + gguf_get_tensor_offset(gguf, w1);
    m.w2_offset = data + gguf_get_tensor_offset(gguf, w2);
    m.rank      = (int) (gguf_get_tensor_size(gguf, w1) / sizeof(ggml_fp16_t) / n_vocab);
    gguf_free(gguf);
    m.file = fopen(path.c_str(), "rb");
    if (!m.file) {
        throw std::runtime_error("cannot open " + path);
    }
}

static void markov_read(MarkovHead & m, size_t offset, llama_token first, size_t count, float * out) {
    std::vector<ggml_fp16_t> half(count * m.rank);
    seek_file(m.file, offset + (size_t) first * m.rank * sizeof(ggml_fp16_t));
    const size_t got = fread(half.data(), sizeof(ggml_fp16_t), half.size(), m.file);
    (void) got;
    ggml_fp16_to_fp32_row(half.data(), out, (int64_t) half.size());
}

static void markov_correct(MarkovHead & m, float * logits, llama_token first, llama_token last, llama_token proposed,
                           llama_token assumed) {
    if (m.first != first || m.last != last) {
        m.rows.resize((size_t) (last - first + 1) * m.rank);
        markov_read(m, m.w2_offset, first, (size_t) (last - first + 1), m.rows.data());
        m.first = first;
        m.last  = last;
    }
    std::vector<float> change(m.rank), other(m.rank);
    markov_read(m, m.w1_offset, proposed, 1, change.data());
    markov_read(m, m.w1_offset, assumed, 1, other.data());
    for (int i = 0; i < m.rank; i++) {
        change[i] -= other[i];
    }
    for (llama_token id = first; id <= last; id++) {
        const float * row    = m.rows.data() + (size_t) (id - first) * m.rank;
        float         sum[8] = { 0 };
        for (int i = 0; i < m.rank; i += 8) {
            for (int k = 0; k < 8; k++) {
                sum[k] += row[i + k] * change[i + k];
            }
        }
        logits[id] += ((sum[0] + sum[1]) + (sum[2] + sum[3])) + ((sum[4] + sum[5]) + (sum[6] + sum[7]));
    }
}

// Bring the context's memory to exactly `ids` and return the logits after its last token.
static const float * decode_prompt(LmEngine::State & e, const std::vector<llama_token> & ids) {
    size_t shared = 0;
    if (e.exact) {
        while (shared < e.decoded.size() && shared < ids.size() && e.decoded[shared] == ids[shared]) {
            shared++;
        }
    }
    if (!e.exact || shared < e.decoded.size() || shared == ids.size()) {
        llama_memory_clear(llama_get_memory(e.context), true);
        e.decoded.clear();
        shared = 0;
    }
    for (size_t start = shared; start < ids.size(); start += e.n_batch) {
        const size_t count = std::min(ids.size() - start, (size_t) e.n_batch);
        llama_batch  batch = llama_batch_init((int) count, 0, 1);
        for (size_t i = 0; i < count; i++) {
            batch.token[i]     = ids[start + i];
            batch.pos[i]       = (llama_pos) (start + i);
            batch.n_seq_id[i]  = 1;
            batch.seq_id[i][0] = 0;
            batch.logits[i]    = start + i + 1 == ids.size();
        }
        batch.n_tokens = (int) count;
        const int status = llama_decode(e.context, batch);
        llama_batch_free(batch);
        if (status != 0) {
            e.exact = false;
            throw std::runtime_error("the language model's decode failed (out of context or memory)");
        }
    }
    e.decoded = ids;
    e.exact   = true;
    return llama_get_logits_ith(e.context, -1);
}

static void distribution(const LmEngine::State & e, const SampleRecipe & r, const float * logits,
                         const std::vector<llama_token> & stage, Distribution & out) {
    std::vector<std::pair<llama_token, float>> penalized;
    if (r.window > 0 && r.penalty != 1.0) {
        const size_t from = stage.size() > (size_t) r.window ? stage.size() - r.window : 0;
        for (size_t i = from; i < stage.size(); i++) {
            const llama_token id = stage[i];
            if (std::find_if(penalized.begin(), penalized.end(), [&](auto & entry) { return entry.first == id; }) ==
                penalized.end()) {
                const double factor = std::pow(r.penalty, (double) std::count(stage.begin() + from, stage.end(), id));
                penalized.emplace_back(id, (float) (logits[id] < 0 ? logits[id] * factor : logits[id] / factor));
            }
        }
    }
    const int                                  top_k = r.top_k > 0 ? r.top_k : e.n_vocab;
    std::vector<std::pair<float, llama_token>> heap;
    heap.reserve((size_t) top_k + 1);
    auto offer = [&](llama_token id) {
        float value = logits[id];
        if ((int) heap.size() == top_k && value <= heap.front().first) {
            return;
        }
        for (auto & entry : penalized) {
            if (entry.first == id) {
                value = entry.second;
            }
        }
        if ((int) heap.size() < top_k) {
            heap.emplace_back(value, id);
            std::push_heap(heap.begin(), heap.end(), std::greater<>());
        } else if (value > heap.front().first) {
            std::pop_heap(heap.begin(), heap.end(), std::greater<>());
            heap.back() = { value, id };
            std::push_heap(heap.begin(), heap.end(), std::greater<>());
        }
    };
    if (r.allow_first >= 0) {
        for (llama_token id = r.allow_first; id <= r.allow_last; id++) {
            offer(id);
        }
        for (llama_token id : r.stops) {
            offer(id);
        }
    } else {
        const llama_token blocked = r.block_first >= 0 ? r.block_first : e.n_vocab;
        for (llama_token id = 0; id < blocked; id++) {
            offer(id);
        }
        for (llama_token id = r.block_first >= 0 ? r.block_last + 1 : e.n_vocab; id < e.n_vocab; id++) {
            offer(id);
        }
    }
    std::sort(heap.begin(), heap.end(), std::greater<>());
    out.clear();
    double total = 0;
    for (auto & entry : heap) {
        out.push_back({ entry.second, std::exp(((double) entry.first - heap[0].first) / r.temperature) });
        total += out.back().p;
    }
    double kept = 0;
    size_t size = 0;
    while (size < out.size() && kept < r.top_p * total) {
        kept += out[size++].p;
    }
    out.resize(size);
    for (auto & choice : out) {
        choice.p /= kept;
    }
}

static double probability(const Distribution & d, llama_token token) {
    for (auto & choice : d) {
        if (choice.token == token) {
            return choice.p;
        }
    }
    return 0.0;
}

static llama_token pick(const Distribution & d, double point) {
    for (auto & choice : d) {
        point -= choice.p;
        if (point < 0) {
            return choice.token;
        }
    }
    return d.back().token;
}

static void set_output_range(LmEngine::State & e, const SampleRecipe & r) {
    int32_t first = 0, count = 0;
    if (r.allow_first >= 0) {
        llama_token low = r.allow_first, high = r.allow_last;
        for (llama_token id : r.stops) {
            low  = std::min(low, id);
            high = std::max(high, id);
        }
        first = low;
        count = high - low + 1;
    } else if (r.block_first >= 0 && r.block_last == e.n_vocab - 1) {
        count = r.block_first;
    }
    llama_set_output_range(e.context, first, count);
    if (e.draft_context) {
        llama_set_output_range(e.draft_context, first, count);
    }
}

static bool is_stop(const SampleRecipe & r, llama_token token) {
    return std::find(r.stops.begin(), r.stops.end(), token) != r.stops.end();
}

static SampleResult sample_plain(LmEngine::State & e, const SampleRecipe & r, std::vector<llama_token> ids,
                                 const std::function<bool(int)> & on_token, const std::atomic<bool> & cancel) {
    std::vector<llama_token>               stage(ids.end() - r.history, ids.end());
    std::mt19937_64                        random(r.seed);
    std::uniform_real_distribution<double> uniform(0.0, 1.0);
    Distribution                           choices;
    bool                                   halted = false;
    set_output_range(e, r);
    const auto    started = std::chrono::steady_clock::now();
    const float * logits  = decode_prompt(e, ids);
    int           produced;
    SampleResult  result;
    for (produced = 0;; produced++) {
        if (produced == r.limit) {
            result.end = SampleEnd::Length;
            break;
        }
        if (cancel.load()) {
            result.end = SampleEnd::Paused;
            break;
        }
        if (halted) {
            result.end = SampleEnd::Halted;
            break;
        }
        distribution(e, r, logits, stage, choices);
        const llama_token token = pick(choices, uniform(random));
        if (is_stop(r, token)) {
            result = { SampleEnd::Stop, token };
            break;
        }
        halted = !on_token(token);
        stage.push_back(token);
        ids.push_back(token);
        logits = decode_prompt(e, ids);
    }
    log_line(2, "[LM] stage: %d tokens in %.2f s\n", produced, seconds_since(started));
    return result;
}

static void prepare_speculative(LmEngine::State & e, const std::vector<llama_token> & ids) {
    const std::vector<llama_token> prompt(ids.begin(), ids.end() - 1);
    const bool extends = !e.draft_stale && e.exact && e.decoded.size() <= prompt.size() &&
                         std::equal(e.decoded.begin(), e.decoded.end(), prompt.begin());
    if (!extends) {
        llama_memory_clear(llama_get_memory(e.context), true);
        llama_memory_clear(llama_get_memory(e.draft_context), true);
        e.decoded.clear();
    }
    e.draft_stale = false;
    common_batch batch(e.context);
    for (size_t start = e.decoded.size(); start < prompt.size(); start += e.n_batch) {
        batch.clear();
        for (size_t i = start; i < std::min(prompt.size(), start + e.n_batch); i++) {
            batch.add(prompt[i], (llama_pos) i, 0, false);
        }
        llama_process(e.context, LLAMA_PROCESS_TYPE_DECODE, batch.get());
        common_speculative_process(e.speculative, batch);
    }
    e.decoded = prompt;
    e.exact   = true;
    common_speculative_begin(e.speculative, 0, e.decoded);
}

static SampleResult sample_speculative(LmEngine::State & e, const SampleRecipe & r, const std::vector<llama_token> & ids,
                                       const std::function<bool(int)> & on_token, const std::atomic<bool> & cancel) {
    std::vector<llama_token>               stage(ids.end() - r.history, ids.end());
    std::mt19937_64                        random(r.seed);
    std::uniform_real_distribution<double> uniform(0.0, 1.0);

    set_output_range(e, r);
    const auto started = std::chrono::steady_clock::now();
    prepare_speculative(e, ids);
    llama_tokens              prompt   = e.decoded;
    llama_token               id_last  = ids.back();
    int                       n_past   = (int) prompt.size();
    int                       produced = 0;
    llama_tokens              greedy;
    common_batch              batch(e.context);
    std::vector<float>        corrected(e.n_vocab);
    std::vector<Distribution> q;
    Distribution              p;
    int                       rounds = 0, proposals = 0, accepted = 0;
    bool                      halted = false;
    auto                      report = [&] {
        log_line(2, "[LM] draft model: %d tokens in %d rounds, %d of %d proposals held, %.2f s\n", produced, rounds,
                 accepted, proposals, seconds_since(started));
    };

    while (true) {
        // a round starts here: the memories hold exactly `prompt`
        SampleEnd end;
        bool      ending = true;
        if (produced == r.limit) {
            end = SampleEnd::Length;
        } else if (cancel.load()) {
            end = SampleEnd::Paused;
        } else if (halted) {
            end = SampleEnd::Halted;
        } else {
            ending = false;
        }
        if (ending) {
            e.decoded = prompt;
            report();
            return { end, -1 };
        }
        greedy.clear();
        if (r.draft > 0) {
            common_speculative_get_draft_params(e.speculative, 0) = {
                /* .drafting = */ true,
                /* .n_max    = */ std::max(1, std::min(r.draft, r.limit - produced - 1)),
                /* .pos0     = */ n_past,
                /* .id_last  = */ id_last,
                /* .prompt   = */ &prompt,
                /* .result   = */ &greedy,
            };
            common_speculative_draft(e.speculative);
            llama_memory_seq_rm(llama_get_memory(e.draft_context), 0, n_past, -1);
        }

        std::vector<llama_token> proposed, seen = stage;
        q.resize(greedy.size());
        for (size_t j = 0; j < greedy.size(); j++) {
            const float * logits = llama_get_logits_ith(e.draft_context, (int32_t) j);
            if (j > 0 && proposed[j - 1] != greedy[j - 1] && r.allow_first >= 0) {
                std::copy(logits, logits + e.n_vocab, corrected.begin());
                markov_correct(e.markov, corrected.data(), r.allow_first, r.allow_last, proposed[j - 1], greedy[j - 1]);
                logits = corrected.data();
            }
            distribution(e, r, logits, seen, q[j]);
            proposed.push_back(pick(q[j], uniform(random)));
            seen.push_back(proposed.back());
        }

        batch.clear();
        batch.add(id_last, n_past++, 0, true);
        for (size_t j = 0; j < proposed.size(); j++) {
            batch.add(proposed[j], (llama_pos) (n_past + j), 0, true);
        }
        llama_process(e.context, LLAMA_PROCESS_TYPE_DECODE, batch.get());
        common_speculative_process(e.speculative, batch);

        std::vector<llama_token> drawn;
        seen = stage;
        for (size_t j = 0; j <= proposed.size(); j++) {
            distribution(e, r, llama_get_logits_ith(e.context, (int32_t) j), seen, p);
            if (j == proposed.size()) {
                drawn.push_back(pick(p, uniform(random)));
                break;
            }
            const double target = probability(p, proposed[j]), draft = probability(q[j], proposed[j]);
            if (uniform(random) * draft < target) {
                drawn.push_back(proposed[j]);
                seen.push_back(proposed[j]);
                continue;
            }
            Distribution rest;
            double       total = 0;
            for (auto & choice : p) {
                const double extra = choice.p - probability(q[j], choice.token);
                if (extra > 0) {
                    rest.push_back({ choice.token, extra });
                    total += extra;
                }
            }
            for (auto & choice : rest) {
                choice.p /= total;
            }
            drawn.push_back(pick(rest, uniform(random)));
            break;
        }
        const int held = (int) drawn.size() - 1;
        rounds++;
        proposals += (int) proposed.size();
        accepted += held;
        common_speculative_accept(e.speculative, 0, (uint16_t) held);
        n_past += held;
        llama_memory_seq_rm(llama_get_memory(e.context), 0, n_past, -1);
        llama_memory_seq_rm(llama_get_memory(e.draft_context), 0, n_past, -1);

        for (size_t i = 0; i < drawn.size(); i++) {
            const bool stop = is_stop(r, drawn[i]);
            if (stop || produced == r.limit) {
                e.exact = false;
                report();
                return stop ? SampleResult{ SampleEnd::Stop, drawn[i] } : SampleResult{ SampleEnd::Length, -1 };
            }
            prompt.push_back(id_last);
            id_last = drawn[i];
            stage.push_back(drawn[i]);
            // Tokens drawn after the caller's end marker are not reported, as the Python
            // worker discarded them; the memory keeps them until the round ends.
            if (!halted) {
                halted = !on_token(drawn[i]);
            }
            produced++;
        }
    }
}

// ---- construction ---------------------------------------------------------------------------

static bool drafter_compatible(const std::string & model, const std::string & drafter, int depth) {
    gguf_context * metadata = gguf_init_from_file(model.c_str(), { true, nullptr });
    if (!metadata) {
        throw std::runtime_error("cannot read the language model GGUF: " + model);
    }
    const auto  epsilon = gguf_find_key(metadata, "qwen35.loop.ortho_epsilon");
    const bool  ortho   = epsilon >= 0 && gguf_get_val_f32(metadata, epsilon) > 0;
    gguf_free(metadata);
    gguf_context * draft = gguf_init_from_file(drafter.c_str(), { true, nullptr });
    if (!draft) {
        throw std::runtime_error("cannot read the draft model GGUF: " + drafter);
    }
    const std::string taps = "ace.flash.draft_taps." + std::to_string(depth);
    const bool        ok   = ortho ? gguf_find_key(draft, taps.c_str()) >= 0
                                   : depth == 2 && gguf_find_key(draft, "ace.flash.draft_taps.2") < 0;
    gguf_free(draft);
    return ok;
}

LmEngine::LmEngine(const LmConfig & config) : s_(std::make_unique<State>()) {
    State & e = *s_;
    if (config.loop_depth < 1 || config.loop_depth > 3) {
        throw std::runtime_error("loop depth must be 1, 2 or 3");
    }
    // The patched llama.cpp reads the depth when it builds the graph.
    setenv("ACEMUSIC_LOOP_DEPTH", std::to_string(config.loop_depth).c_str(), 1);
    FILE * probe = fopen(config.model.c_str(), "rb");
    if (!probe) {
        throw std::runtime_error("language model not found: " + config.model);
    }
    char magic[4] = { 0 };
    const size_t got = fread(magic, 1, 4, probe);
    fclose(probe);
    if (got != 4 || memcmp(magic, "GGUF", 4) != 0) {
        throw std::runtime_error("the language model is not a GGUF file (incomplete copy?): " + config.model);
    }
    std::string drafter = config.drafter;
    if (!config.vocab_only && !drafter.empty() && !drafter_compatible(config.model, drafter, config.loop_depth)) {
        log_line(3, "[LM] the draft model does not match this loop depth; sampling without it\n");
        drafter.clear();
    }
    llama_backend_init();
    llama_log_set(filtered_log, nullptr);
    int threads = config.threads;
    if (threads < 0 && config.gpu_layers != 0 && ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_GPU)) {
        threads = 1;
    }
    if (!drafter.empty() && !config.vocab_only) {
        std::vector<std::string> options = {
            "acemusic-lm", "-m", config.model, "-md", drafter, "--spec-type", "draft-dspark", "--spec-draft-n-max", "8",
            "--no-spec-draft-backend-sampling", "-c", std::to_string(config.context), "-b", std::to_string(e.n_batch),
            "-ngl", std::to_string(config.gpu_layers), "-ngld", std::to_string(config.gpu_layers),
        };
        std::vector<char *> words;
        for (auto & option : options) {
            words.push_back(&option[0]);
        }
        if (!common_params_parse((int) words.size(), words.data(), e.params, LLAMA_EXAMPLE_SPECULATIVE)) {
            throw std::runtime_error("llama.cpp rejected the speculative options");
        }
        if (threads > 0) {
            e.params.cpuparams.n_threads                         = threads;
            e.params.cpuparams_batch.n_threads                   = threads;
            e.params.speculative.draft.cpuparams.n_threads       = threads;
            e.params.speculative.draft.cpuparams_batch.n_threads = threads;
        }
        common_init();
        common_log_set_verbosity_thold(LOG_LEVEL_WARN);
        llama_log_set(filtered_log, nullptr);
        e.target = common_init_from_params(e.params);
        if (!e.target || !e.target->model() || !e.target->context()) {
            throw std::runtime_error("cannot load the language model (memory?): " + config.model);
        }
        e.model                = e.target->model();
        e.context              = e.target->context();
        common_params draft_params = common_base_params_to_speculative(e.params);
        e.drafter = common_speculative_init_from_params(draft_params, e.model, e.context);
        if (!e.drafter || !e.drafter->model() || !e.drafter->context()) {
            throw std::runtime_error("cannot load the draft model (memory?): " + drafter);
        }
        e.params.speculative.draft.ctx_tgt = e.context;
        e.params.speculative.draft.ctx_dft = e.drafter->context();
        e.draft_context                    = e.drafter->context();
        e.speculative                      = common_speculative_init(e.params.speculative, 1);
    } else {
        llama_model_params mparams = llama_model_default_params();
        mparams.vocab_only         = config.vocab_only;
        mparams.n_gpu_layers       = config.gpu_layers;
        e.model                    = llama_model_load_from_file(config.model.c_str(), mparams);
        if (!e.model) {
            throw std::runtime_error("cannot load the language model (memory?): " + config.model);
        }
        e.owns_model = true;
        if (!config.vocab_only) {
            llama_context_params cparams = llama_context_default_params();
            cparams.n_ctx                = config.context;
            cparams.n_batch              = e.n_batch;
            if (threads > 0) {
                cparams.n_threads       = threads;
                cparams.n_threads_batch = threads;
            }
            e.context = llama_init_from_model(e.model, cparams);
            if (!e.context) {
                llama_model_free(e.model);
                e.model = nullptr;
                throw std::runtime_error("cannot create the language model context (memory?)");
            }
        }
    }
    e.vocab   = llama_model_get_vocab(e.model);
    e.n_vocab = llama_vocab_n_tokens(e.vocab);
    if (e.speculative) {
        markov_open(e.markov, drafter, e.n_vocab);
    }
}

LmEngine::~LmEngine() {
    State & e = *s_;
    if (e.markov.file) {
        fclose(e.markov.file);
    }
    if (e.speculative) {
        common_speculative_free(e.speculative);
    }
    if (e.owns_model) {
        if (e.context) {
            llama_free(e.context);
        }
        llama_model_free(e.model);
    }
    // common_init_result_ptr and the draft result free their models and contexts.
    e.drafter.reset();
    e.target.reset();
}

std::vector<int> LmEngine::tokenize(const std::string & text) const {
    std::vector<llama_token> ids(text.size() + 8);
    int count = llama_tokenize(s_->vocab, text.data(), (int) text.size(), ids.data(), (int) ids.size(), false, true);
    if (count < 0) {
        ids.resize(-count);
        count = llama_tokenize(s_->vocab, text.data(), (int) text.size(), ids.data(), (int) ids.size(), false, true);
    }
    ids.resize(std::max(count, 0));
    return std::vector<int>(ids.begin(), ids.end());
}

std::string LmEngine::detokenize(const std::vector<int> & ids) const {
    if (ids.empty()) {
        return "";
    }
    std::string text(ids.size() * 16 + 64, '\0');
    int count = llama_detokenize(s_->vocab, ids.data(), (int) ids.size(), &text[0], (int) text.size(), false, true);
    if (count < 0) {
        text.resize(-count);
        count = llama_detokenize(s_->vocab, ids.data(), (int) ids.size(), &text[0], (int) text.size(), false, true);
    }
    text.resize(std::max(count, 0));
    return text;
}

std::string LmEngine::piece(int token) const {
    char      buffer[512];
    const int bytes = llama_token_to_piece(s_->vocab, token, buffer, sizeof(buffer), 0, true);
    return std::string(buffer, bytes > 0 ? bytes : 0);
}

int LmEngine::token_id(const std::string & token) const {
    auto ids = tokenize(token);
    return ids.size() == 1 ? ids[0] : -1;
}

int LmEngine::n_vocab() const {
    return s_->n_vocab;
}

bool LmEngine::has_drafter() const {
    return s_->speculative != nullptr;
}

std::string LmEngine::weight_type() const {
    char description[128];
    llama_model_desc(s_->model, description, sizeof(description));
    const char * type = strrchr(description, ' ');
    return type ? type + 1 : description;
}

SampleResult LmEngine::sample(const SampleRecipe & recipe, const std::vector<int> & ids,
                              const std::function<bool(int)> & on_token, const std::atomic<bool> & cancel) {
    if (!s_->context) {
        throw std::runtime_error("the language model was loaded for its vocabulary only");
    }
    if ((int) ids.size() < recipe.history || ids.empty()) {
        throw std::invalid_argument("sample needs a prompt");
    }
    if (s_->speculative && recipe.draft > 0) {
        return sample_speculative(*s_, recipe, ids, on_token, cancel);
    }
    s_->draft_stale = s_->speculative != nullptr;
    return sample_plain(*s_, recipe, ids, on_token, cancel);
}

}  // namespace acemusic
