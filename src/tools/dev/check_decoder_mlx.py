"""Compare the MLX audio decoder with audio the PyTorch decoder produced from the same latent."""

import argparse
from pathlib import Path
from time import perf_counter

import mlx.core as mx
import numpy as np

from acemusic.backend.mlx.audio_decoder import AceMusicFlashAudioDecoder

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--assets", type=Path, required=True)
parser.add_argument("--latent", type=Path, required=True, help="[frames, 128] .npy")
parser.add_argument("--reference", type=Path, required=True, help="[samples, 2] float32 .npy from the PyTorch decoder")
parser.add_argument("--out", type=Path)
parser.add_argument("--chunk-batch", type=int, default=1)
parser.add_argument("--dtype", choices=("float32", "float16"), default="float32")
args = parser.parse_args()

mx.set_cache_limit(4 * 1024**3)
decoder = AceMusicFlashAudioDecoder(args.assets, chunk_batch=args.chunk_batch, dtype=getattr(mx, args.dtype))
latent = mx.array(np.load(args.latent))
for trial in range(3):
    mx.reset_peak_memory()
    started = perf_counter()
    audio = decoder.decode(latent)
    mx.eval(audio)
    print(
        f"run {trial}: {perf_counter() - started:.2f} s for {latent.shape[0] / 25:.1f} s of audio,"
        f" peak memory {mx.get_peak_memory() / 2**30:.1f} GiB",
        flush=True,
    )
audio = np.asarray(audio)
reference = np.load(args.reference)
assert reference.shape == audio.shape, (reference.shape, audio.shape)
error = audio - reference
snr = 10 * np.log10((reference**2).sum() / (error**2).sum())
print(f"max abs diff {np.abs(error).max():.2e}, SNR {snr:.1f} dB, reference rms {np.sqrt((reference**2).mean()):.4f}")
if args.out:
    np.save(args.out, audio)
