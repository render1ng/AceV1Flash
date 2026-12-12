# Reproduce the results

English · [简体中文](i18n/zh/docs/REPRODUCE.md) · [日本語](i18n/ja/docs/REPRODUCE.md) · [한국어](i18n/ko/docs/REPRODUCE.md)

Everything in [Results](RESULTS.md) can be measured again with public prompts and public scorers.

| What | Where |
| --- | --- |
| WildSongBench: prompts, exact inputs, seeds and the scorer for SongBench, PER, MuLan, AllMusicCaps and Q3O | [m-a-p/WildSongBench](https://huggingface.co/datasets/m-a-p/WildSongBench), section [Reproduce](https://huggingface.co/datasets/m-a-p/WildSongBench#reproduce-standard-yue2) |
| ACE Music SongBench prompts | `acemusic examples --json`, the 200 examples shipped in [`acemusic/data/examples.json`](../acemusic/data/examples.json) |
| SongEval | [ASLP-lab/SongEval](https://github.com/ASLP-lab/SongEval) |
| AudioBox Aesthetics (PQ) | [facebookresearch/audiobox-aesthetics](https://github.com/facebookresearch/audiobox-aesthetics) |
| Speed on your machine | `acemusic profile`, see [Benchmark your machine](PROFILE.md) |

For WildSongBench, follow the dataset's instructions and replace its generation step with `acemusic run`: two songs per prompt row `i`, seeds `831001 + i` and `831019 + i`.

## How much the numbers move

- The same seed gives a different song on MLX, vLLM and C++; compare means over the whole set.
- Over resamples of the prompts the SongBench mean has a standard deviation of about 0.03 and PER about 0.013. Differences of that size are level.
- The YuE2 paper decoded with YuE2's earlier decoder, which SongBench scores about 0.2 higher on the same latents; see [YuE2's two decoders](RESULTS.md#yue2s-two-decoders).

### WSB192 loop comparison

Run the model at depths 1, 2 and 3. Enable score planning for every run. For each prompt, select the lower-PER of two candidates, breaking ties by edit count and then by candidate index. Score the same selected audio on every metric. Compute PER as total edits divided by total reference phonemes. For uncertainty, resample the 192 prompt indices with replacement 10,000 times (seed 20261208), using the same draw for each configuration and recomputing the PER ratio on each draw. Report the 2.5th and 97.5th percentiles. Sample variance across prompts uses 191 degrees of freedom.
