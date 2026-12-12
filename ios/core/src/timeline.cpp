#include "timeline.h"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace acemusic {

Timeline::Timeline(int redo, bool fixed_window) : redo_(redo), fixed_window_(fixed_window) {
    if (redo != 12 && redo != 16 && redo != 32) {
        throw std::invalid_argument("redo must be 12, 16 or 32 frames");
    }
}

std::optional<Window> Timeline::next_window(int available, bool closed) const {
    const int previous = latent_frames();
    if (available <= previous) {
        return std::nullopt;
    }
    const int overlap = std::min(previous, WINDOW_CONTEXT);
    int       target;
    if (fixed_window_) {
        target = previous - overlap + WINDOW_FRAMES;
    } else {
        target = (previous || retake_) ? previous + WINDOW_HOP : WINDOW_CONTEXT;
    }
    if (!closed && available < target) {
        return std::nullopt;
    }
    const int end  = std::min(available, target);
    const int redo = retake_ ? 0 : std::min(overlap, redo_);
    return Window{ previous - overlap, end, overlap, redo, closed && end == available };
}

std::vector<float> Timeline::reference(const Window & w) const {
    return std::vector<float>(latent_.begin() + (size_t) w.start * LATENT_CHANNELS,
                              latent_.begin() + (size_t) (w.start + w.overlap) * LATENT_CHANNELS);
}

PcmPiece Timeline::accept(const Window & w, const std::vector<float> & latent, const std::vector<float> & pcm,
                          int64_t pcm_start, int codec_tail) {
    if (latent_frames() != w.start + w.overlap) {
        throw std::runtime_error("stale DiT window");
    }
    const int     length   = w.end - w.start;
    const int64_t expected = (int64_t) length * SAMPLES_PER_FRAME - codec_tail;
    const int64_t frames   = (int64_t) pcm.size() / 2;
    if ((codec_tail != 0 && codec_tail != CODEC_TAIL) || pcm_start < 0 || pcm_start > expected ||
        latent.size() != (size_t) length * LATENT_CHANNELS || frames != expected - pcm_start) {
        throw std::runtime_error("invalid latent or decoded sample range");
    }
    for (float v : latent) {
        if (!std::isfinite(v)) {
            throw std::runtime_error("non-finite latent or PCM");
        }
    }
    for (float v : pcm) {
        if (!std::isfinite(v)) {
            throw std::runtime_error("non-finite latent or PCM");
        }
    }
    const std::vector<float> ref = reference(w);
    if (!std::equal(latent.begin(), latent.begin() + (size_t) w.locked() * LATENT_CHANNELS, ref.begin())) {
        throw std::runtime_error("locked prefix changed");
    }
    const int64_t offset = committed_ - (int64_t) w.start * SAMPLES_PER_FRAME - pcm_start;
    if (offset < 0 || offset > frames) {
        throw std::runtime_error("decoded window does not cover next PCM sample");
    }
    std::vector<float> continuation(pcm.begin() + offset * 2, pcm.end());
    const int64_t      fade = std::min((int64_t) pending_.size() / 2, (int64_t) continuation.size() / 2);
    for (int64_t i = 0; i < fade; i++) {
        // np.linspace(0, 1, fade, dtype=float32): i * step in float64, the last value exactly 1
        const double step   = fade > 1 ? 1.0 / (double) (fade - 1) : 0.0;
        const float  weight = fade > 1 ? (i == fade - 1 ? 1.0f : (float) ((double) i * step)) : 0.0f;
        for (int c = 0; c < 2; c++) {
            const size_t at  = (size_t) i * 2 + c;
            continuation[at] = (1 - weight) * pending_[at] + weight * continuation[at];
        }
    }
    const int64_t count = std::min((int64_t) continuation.size() / 2, std::max<int64_t>(0, w.stable_pcm_end() - committed_));
    PcmPiece      out;
    out.begin   = committed_;
    out.samples.assign(continuation.begin(), continuation.begin() + count * 2);
    committed_ += count;
    pending_.assign(continuation.begin() + count * 2, continuation.end());
    latent_.resize((size_t) w.start * LATENT_CHANNELS);
    latent_.insert(latent_.end(), latent.begin(), latent.end());
    first_packet_latent_.clear();
    retake_ = false;
    return out;
}

PcmPiece Timeline::finish() {
    PcmPiece out;
    out.begin   = committed_;
    out.samples = std::move(pending_);
    committed_ += out.frames();
    pending_.clear();
    return out;
}

}  // namespace acemusic
