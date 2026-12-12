// timeline.h: absolute music-token, latent and PCM coordinates of a streamed song.
// Port of acemusic/timeline.py (Window, Timeline; retake forks are not ported).
#pragma once

#include <cstdint>
#include <optional>
#include <utility>
#include <vector>

namespace acemusic {

constexpr int FRAME_RATE        = 25;
constexpr int SAMPLE_RATE       = 48000;
constexpr int SAMPLES_PER_FRAME = SAMPLE_RATE / FRAME_RATE;  // 1920
constexpr int CODEC_TAIL        = 480;
constexpr int WINDOW_CONTEXT    = 256;
constexpr int WINDOW_HOP        = 512;
constexpr int WINDOW_FRAMES     = WINDOW_CONTEXT + WINDOW_HOP;
constexpr int LATENT_CHANNELS   = 128;

struct Window {
    int  start, end, overlap, redo;
    bool final;
    int     locked() const { return overlap - redo; }
    // Absolute sample boundary safe to publish before the next window arrives.
    int64_t stable_pcm_end() const {
        const int frames = final ? end : (end - WINDOW_CONTEXT > 0 ? end - WINDOW_CONTEXT : 0);
        return (int64_t) frames * SAMPLES_PER_FRAME;
    }
};

// Interleaved stereo PCM starting at an absolute sample.
struct PcmPiece {
    int64_t            begin = 0;
    std::vector<float> samples;  // [frames * 2]
    int64_t frames() const { return (int64_t) samples.size() / 2; }
};

class Timeline {
  public:
    explicit Timeline(int redo = 16, bool fixed_window = false);

    // Wait for the exact window unless the source reached its end.
    std::optional<Window> next_window(int available, bool closed) const;
    // The previous overlap's latents, [overlap, 128].
    std::vector<float>    reference(const Window & w) const;
    // Blend editable PCM at absolute positions and publish the stable prefix.
    PcmPiece accept(const Window & w, const std::vector<float> & latent, const std::vector<float> & pcm,
                    int64_t pcm_start = 0, int codec_tail = CODEC_TAIL);
    // Release the saved tail when the song ends.
    PcmPiece finish();

    int latent_frames() const { return (int) (latent_.size() / LATENT_CHANNELS); }

    std::vector<float> latent_;               // [frames, 128]
    std::vector<float> first_packet_latent_;  // the first playable packet's latents
    int64_t            committed_ = 0;
    std::vector<float> pending_;              // interleaved stereo after `committed_`
    int                redo_;
    bool               fixed_window_;
    bool               retake_ = false;
};

}  // namespace acemusic
