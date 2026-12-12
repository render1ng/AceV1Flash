// The initialization report of acemusic-lm: what was asked of llama.cpp and what it answered.
//
// llama.cpp maps its own INFO diagnostics to trace level, so at the default threshold the
// loader's parameter dump - the tensor placement, the context it builds, flash attention, the
// buffers of each device - never reaches this program's stderr. The report below prints what was
// requested, what the loaded model and the created contexts came back with, and keeps the
// threshold at trace while the models load so the loader's own lines are logged too.

#pragma once

#include "common.h"
#include "llama.h"
#include "log.h"
#include "speculative.h"

#include <cstdio>
#include <string>
#include <thread>

static const char * name_of(enum llama_split_mode value) {
    switch (value) {
        case LLAMA_SPLIT_MODE_NONE:
            return "none";
        case LLAMA_SPLIT_MODE_LAYER:
            return "layer";
        case LLAMA_SPLIT_MODE_ROW:
            return "row";
        case LLAMA_SPLIT_MODE_TENSOR:
            return "tensor";
    }
    return "unknown";
}

static const char * name_of(enum llama_load_mode value) {
    switch (value) {
        case LLAMA_LOAD_MODE_AUTO:
            return "auto";
        case LLAMA_LOAD_MODE_NONE:
            return "none";
        case LLAMA_LOAD_MODE_MMAP:
            return "mmap";
        case LLAMA_LOAD_MODE_MLOCK:
            return "mlock";
        case LLAMA_LOAD_MODE_MMAP_MLOCK:
            return "mmap+mlock";
        case LLAMA_LOAD_MODE_DIRECT_IO:
            return "direct-io";
    }
    return "unknown";
}

static const char * name_of(enum llama_lazy_mode value) {
    switch (value) {
        case LLAMA_LAZY_MODE_OFF:
            return "off";
        case LLAMA_LAZY_MODE_AUTO:
            return "auto";
        case LLAMA_LAZY_MODE_ON:
            return "on";
    }
    return "unknown";
}

static const char * name_of(enum llama_flash_attn_type value) {
    switch (value) {
        case LLAMA_FLASH_ATTN_TYPE_AUTO:
            return "auto";
        case LLAMA_FLASH_ATTN_TYPE_DISABLED:
            return "disabled";
        case LLAMA_FLASH_ATTN_TYPE_ENABLED:
            return "enabled";
    }
    return "unknown";
}

static const char * name_of(enum llama_rope_scaling_type value) {
    switch (value) {
        case LLAMA_ROPE_SCALING_TYPE_UNSPECIFIED:
            return "unspecified";
        case LLAMA_ROPE_SCALING_TYPE_NONE:
            return "none";
        case LLAMA_ROPE_SCALING_TYPE_LINEAR:
            return "linear";
        case LLAMA_ROPE_SCALING_TYPE_YARN:
            return "yarn";
        case LLAMA_ROPE_SCALING_TYPE_LONGROPE:
            return "longrope";
    }
    return "unknown";
}

static const char * name_of(enum llama_rope_type value) {
    switch (value) {
        case LLAMA_ROPE_TYPE_NONE:
            return "none";
        case LLAMA_ROPE_TYPE_NORM:
            return "norm";
        case LLAMA_ROPE_TYPE_NEOX:
            return "neox";
        case LLAMA_ROPE_TYPE_MROPE:
            return "mrope";
        case LLAMA_ROPE_TYPE_IMROPE:
            return "imrope";
        case LLAMA_ROPE_TYPE_VISION:
            return "vision";
    }
    return "unknown";
}

static const char * name_of(enum llama_pooling_type value) {
    switch (value) {
        case LLAMA_POOLING_TYPE_UNSPECIFIED:
            return "unspecified";
        case LLAMA_POOLING_TYPE_NONE:
            return "none";
        case LLAMA_POOLING_TYPE_MEAN:
            return "mean";
        case LLAMA_POOLING_TYPE_CLS:
            return "cls";
        case LLAMA_POOLING_TYPE_LAST:
            return "last";
        case LLAMA_POOLING_TYPE_RANK:
            return "rank";
    }
    return "unknown";
}

static const char * name_of(enum llama_attention_type value) {
    switch (value) {
        case LLAMA_ATTENTION_TYPE_UNSPECIFIED:
            return "unspecified";
        case LLAMA_ATTENTION_TYPE_CAUSAL:
            return "causal";
        case LLAMA_ATTENTION_TYPE_NON_CAUSAL:
            return "non-causal";
    }
    return "unknown";
}

static const char * name_of(enum llama_context_type value) {
    switch (value) {
        case LLAMA_CONTEXT_TYPE_DEFAULT:
            return "default";
        case LLAMA_CONTEXT_TYPE_MTP:
            return "mtp";
    }
    return "unknown";
}

static const char * name_of(enum llama_dflash_variant value) {
    switch (value) {
        case LLAMA_DFLASH_VARIANT_NONE:
            return "none";
        case LLAMA_DFLASH_VARIANT_DFLASH:
            return "dflash";
        case LLAMA_DFLASH_VARIANT_DFLASH2:
            return "dflash2";
        case LLAMA_DFLASH_VARIANT_DSPARK:
            return "dspark";
        case LLAMA_DFLASH_VARIANT_LILICORR:
            return "lilicorr";
    }
    return "unknown";
}

static const char * name_of(enum ggml_backend_dev_type value) {
    switch (value) {
        case GGML_BACKEND_DEVICE_TYPE_CPU:
            return "cpu";
        case GGML_BACKEND_DEVICE_TYPE_GPU:
            return "gpu";
        case GGML_BACKEND_DEVICE_TYPE_IGPU:
            return "igpu";
        case GGML_BACKEND_DEVICE_TYPE_ACCEL:
            return "accel";
        case GGML_BACKEND_DEVICE_TYPE_META:
            return "meta";
    }
    return "unknown";
}

static const char * name_of(enum common_speculative_type value) {
    switch (value) {
        case COMMON_SPECULATIVE_TYPE_NONE:
            return "none";
        case COMMON_SPECULATIVE_TYPE_DRAFT_SIMPLE:
            return "draft-simple";
        case COMMON_SPECULATIVE_TYPE_DRAFT_EAGLE3:
            return "draft-eagle3";
        case COMMON_SPECULATIVE_TYPE_DRAFT_MTP:
            return "draft-mtp";
        case COMMON_SPECULATIVE_TYPE_DRAFT_DFLASH:
            return "draft-dflash";
        case COMMON_SPECULATIVE_TYPE_DRAFT_DSPARK:
            return "draft-dspark";
        case COMMON_SPECULATIVE_TYPE_DRAFT_DFLASH2:
            return "draft-dflash2";
        case COMMON_SPECULATIVE_TYPE_DRAFT_LILICORR:
            return "draft-lilicorr";
        case COMMON_SPECULATIVE_TYPE_NGRAM_SIMPLE:
            return "ngram-simple";
        case COMMON_SPECULATIVE_TYPE_NGRAM_MAP_K:
            return "ngram-map-k";
        case COMMON_SPECULATIVE_TYPE_NGRAM_MAP_K4V:
            return "ngram-map-k4v";
        case COMMON_SPECULATIVE_TYPE_NGRAM_MOD:
            return "ngram-mod";
        case COMMON_SPECULATIVE_TYPE_NGRAM_CACHE:
            return "ngram-cache";
        case COMMON_SPECULATIVE_TYPE_COUNT:
            break;
    }
    return "unknown";
}

static void report_devices() {
    const size_t count = ggml_backend_dev_count();
    fprintf(stderr, "[LM] ggml devices: %zu\n", count);
    for (size_t index = 0; index < count; index++) {
        ggml_backend_dev_t device      = ggml_backend_dev_get(index);
        size_t             free_bytes  = 0;
        size_t             total_bytes = 0;
        ggml_backend_dev_memory(device, &free_bytes, &total_bytes);
        fprintf(stderr, "[LM]   %-8s %s [%s] %zu MiB total, %zu MiB free\n", ggml_backend_dev_name(device),
                ggml_backend_dev_description(device), name_of(ggml_backend_dev_type(device)), total_bytes >> 20,
                free_bytes >> 20);
    }
}

// A settings list as "key=value" pairs, so one line holds one group and stays grepable.
static void report_model_params(const char * role, const struct llama_model_params & params) {
    std::string devices = "all";
    if (params.devices) {
        devices.clear();
        for (int index = 0; params.devices[index]; index++) {
            if (!devices.empty()) {
                devices += ",";
            }
            devices += ggml_backend_dev_name(params.devices[index]);
        }
    }
    std::string split;
    if (params.tensor_split) {
        for (size_t index = 0; index < llama_max_devices(); index++) {
            if (params.tensor_split[index] <= 0.0f) {
                continue;
            }
            if (!split.empty()) {
                split += ",";
            }
            split += std::to_string(params.tensor_split[index]);
        }
    }
    fprintf(stderr,
            "[LM] %s model params: n_gpu_layers=%d split_mode=%s main_gpu=%d devices=%s tensor_split=%s "
            "load_mode=%s lazy_mode=%s vocab_only=%d check_tensors=%d use_extra_bufts=%d no_host=%d "
            "no_alloc=%d load_mtp=%d kv_overrides=%s tensor_buft_overrides=%s\n",
            role, params.n_gpu_layers, name_of(params.split_mode), params.main_gpu, devices.c_str(),
            split.empty() ? "none" : split.c_str(), name_of(params.load_mode), name_of(params.lazy_mode),
            params.vocab_only, params.check_tensors, params.use_extra_bufts, params.no_host, params.no_alloc,
            params.load_mtp, params.kv_overrides ? "set" : "no", params.tensor_buft_overrides ? "set" : "no");
}

static void report_context_params(const char * role, const struct llama_context_params & params) {
    fprintf(stderr,
            "[LM] %s context params: n_ctx=%u n_batch=%u n_ubatch=%u n_seq_max=%u n_rs_seq=%u "
            "n_outputs_max=%u n_outputs_max_per_seq=%u n_threads=%d n_threads_batch=%d\n",
            role, params.n_ctx, params.n_batch, params.n_ubatch, params.n_seq_max, params.n_rs_seq,
            params.n_outputs_max, params.n_outputs_max_per_seq, params.n_threads, params.n_threads_batch);
    fprintf(stderr,
            "[LM]   type_k=%s type_v=%s flash_attn=%s rope_scaling=%s rope_freq_base=%g rope_freq_scale=%g "
            "yarn=%g/%g/%g/%g/%u pooling=%s attention=%s ctx_type=%s\n",
            ggml_type_name(params.type_k), ggml_type_name(params.type_v), name_of(params.flash_attn_type),
            name_of(params.rope_scaling_type), params.rope_freq_base, params.rope_freq_scale, params.yarn_ext_factor,
            params.yarn_attn_factor, params.yarn_beta_fast, params.yarn_beta_slow, params.yarn_orig_ctx,
            name_of(params.pooling_type), name_of(params.attention_type), name_of(params.ctx_type));
    fprintf(stderr,
            "[LM]   embeddings=%d offload_kqv=%d op_offload=%d no_perf=%d swa_full=%d kv_unified=%d "
            "moe_cache_size=%zu moe_cache_cpu_share=%g ctx_other=%s\n",
            params.embeddings, params.offload_kqv, params.op_offload, params.no_perf, params.swa_full,
            params.kv_unified, params.moe_cache_size, params.moe_cache_cpu_share, params.ctx_other ? "set" : "no");
}

// What the loader made of the request: the model's own metadata and shape. `shapes` is false for
// a vocabulary-only load, whose hyperparameters hold no layers and abort on a shape query.
static void report_model(const char * role, const std::string & path, const struct llama_model * model, bool shapes) {
    char description[128] = "";
    char architecture[64] = "";
    char name[128]        = "";
    llama_model_desc(model, description, sizeof(description));
    llama_model_meta_val_str(model, "general.architecture", architecture, sizeof(architecture));
    llama_model_meta_val_str(model, "general.name", name, sizeof(name));
    fprintf(stderr, "[LM] %s model loaded: %s\n", role, path.c_str());
    fprintf(stderr, "[LM]   %s | architecture=%s name=%s\n", description, architecture, name);
    fprintf(stderr, "[LM]   n_params=%.3f B size=%.2f GiB n_vocab=%d\n", (double) llama_model_n_params(model) / 1e9,
            (double) llama_model_size(model) / (1024.0 * 1024.0 * 1024.0),
            llama_vocab_n_tokens(llama_model_get_vocab(model)));
    if (!shapes) {
        fprintf(stderr, "[LM]   vocabulary only: no tensors loaded, no shape to report\n");
        return;
    }
    fprintf(stderr, "[LM]   n_embd=%d (in=%d out=%d) n_layer=%d nextn=%d n_head=%d n_head_kv=%d n_swa=%d\n",
            llama_model_n_embd(model), llama_model_n_embd_inp(model), llama_model_n_embd_out(model),
            llama_model_n_layer(model), llama_model_n_layer_nextn(model), llama_model_n_head(model),
            llama_model_n_head_kv(model), llama_model_n_swa(model));
    fprintf(stderr,
            "[LM]   n_ctx_train=%d rope=%s rope_freq_scale_train=%g recurrent=%d hybrid=%d "
            "encoder=%d decoder=%d dflash=%s\n",
            llama_model_n_ctx_train(model), name_of(llama_model_rope_type(model)),
            llama_model_rope_freq_scale_train(model), (int) llama_model_is_recurrent(model),
            (int) llama_model_is_hybrid(model), (int) llama_model_has_encoder(model),
            (int) llama_model_has_decoder(model), name_of(llama_model_dflash_variant(model)));
}

// The values the context really uses, which fitting may have changed from the request.
static void report_context(const char * role, struct llama_context * context) {
    fprintf(stderr,
            "[LM] %s context created: n_ctx=%u n_ctx_seq=%u n_batch=%u n_ubatch=%u n_seq_max=%u n_rs_seq=%u "
            "n_threads=%d n_threads_batch=%d pooling=%s\n",
            role, llama_n_ctx(context), llama_n_ctx_seq(context), llama_n_batch(context), llama_n_ubatch(context),
            llama_n_seq_max(context), llama_n_rs_seq(context), llama_n_threads(context), llama_n_threads_batch(context),
            name_of(llama_pooling_type(context)));
}

// The options given to llama.cpp's own parser with the draft model.
static void report_requested(const common_params & params) {
    std::string types;
    for (enum common_speculative_type type : params.speculative.types) {
        if (!types.empty()) {
            types += ",";
        }
        types += name_of(type);
    }
    std::string split;
    for (int index = 0; index < 128; index++) {
        if (params.tensor_split[index] <= 0.0f) {
            continue;
        }
        if (!split.empty()) {
            split += ",";
        }
        split += std::to_string(params.tensor_split[index]);
    }
    const size_t margin = params.fit_params_target.empty() ? 0 : params.fit_params_target[0];
    fprintf(stderr, "[LM] requested: model=%s\n", params.model.path.c_str());
    fprintf(stderr, "[LM]   draft=%s\n", params.speculative.draft.mparams.path.c_str());
    fprintf(stderr,
            "[LM]   n_ctx=%d n_batch=%d n_ubatch=%d n_parallel=%d n_outputs_max=%d "
            "n_outputs_max_per_seq=%d\n",
            params.n_ctx, params.n_batch, params.n_ubatch, params.n_parallel, params.n_outputs_max,
            params.n_outputs_max_per_seq);
    fprintf(stderr, "[LM]   n_gpu_layers=%d draft_n_gpu_layers=%d split_mode=%s main_gpu=%d tensor_split=%s\n",
            params.n_gpu_layers, params.speculative.draft.n_gpu_layers, name_of(params.split_mode), params.main_gpu,
            split.empty() ? "none" : split.c_str());
    fprintf(stderr,
            "[LM]   load_mode=%s lazy_mode=%s n_threads=%d n_threads_batch=%d poll=%u priority=%d "
            "strict_cpu=%d cpumask=%s\n",
            name_of(params.load_mode), name_of(params.lazy_mode), params.cpuparams.n_threads,
            params.cpuparams_batch.n_threads, params.cpuparams.poll, (int) params.cpuparams.priority,
            params.cpuparams.strict_cpu, params.cpuparams.mask_valid ? "set" : "all");
    fprintf(stderr,
            "[LM]   flash_attn=%s type_k=%s type_v=%s offload_kqv=%d op_offload=%d swa_full=%d "
            "kv_unified=%d\n",
            name_of(params.flash_attn_type), ggml_type_name(params.cache_type_k), ggml_type_name(params.cache_type_v),
            !params.no_kv_offload, !params.no_op_offload, params.swa_full, params.kv_unified);
    fprintf(stderr, "[LM]   rope_scaling=%s rope_freq_base=%g rope_freq_scale=%g yarn=%g/%g/%g/%g/%d\n",
            name_of(params.rope_scaling_type), params.rope_freq_base, params.rope_freq_scale, params.yarn_ext_factor,
            params.yarn_attn_factor, params.yarn_beta_fast, params.yarn_beta_slow, params.yarn_orig_ctx);
    fprintf(stderr, "[LM]   fit_params=%d fit_params_min_ctx=%d fit_margin=%zu MiB\n", params.fit_params,
            params.fit_params_min_ctx, margin >> 20);
    fprintf(stderr, "[LM]   speculative=%s n_max=%d n_min=%d p_min=%g backend_sampling=%d probabilistic=%d\n",
            types.c_str(), params.speculative.draft.n_max, params.speculative.draft.n_min,
            params.speculative.draft.p_min, params.speculative.draft.backend_sampling,
            params.speculative.draft.probabilistic);
}

// The same, for the path that builds the parameters itself.
static void report_direct(const std::string & model,
                          const std::string & drafter,
                          int                 context,
                          int                 gpu_layers,
                          bool                vocab_only,
                          int                 n_batch,
                          int                 threads) {
    fprintf(stderr, "[LM] requested: model=%s\n", model.c_str());
    fprintf(stderr, "[LM]   drafter=%s context=%d gpu_layers=%d vocab_only=%d n_batch=%d n_threads=%d\n",
            drafter.empty() ? "none" : drafter.c_str(), context, gpu_layers, vocab_only, n_batch, threads);
    fprintf(stderr, "[LM]   %u logical cores | %s\n", std::thread::hardware_concurrency(), llama_print_system_info());
}
