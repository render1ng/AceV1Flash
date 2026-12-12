"""Where the audio decoder spends its time on one 128-frame chunk (M5-class GPUs).

Every kernel call of the tensor-kernel path is evaluated and synchronised on its own, so
the rows add up to slightly more than an unprofiled chunk; the last line gives the
unprofiled time for one chunk and for a 768-frame window. Run with ``MLX_CONV_WINOGRAD=0``.
"""

import argparse
import collections
import json
import statistics
import sys
import time
from pathlib import Path

import mlx.core as mx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from acemusic.backend.mlx.audio_decoder import AceMusicFlashAudioDecoder

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--decoder", type=Path, required=True)
parser.add_argument("--latent", type=Path, required=True, help="a [frames, 128] latent saved by the service")
parser.add_argument("--out", type=Path, required=True)
args = parser.parse_args()

decoder = AceMusicFlashAudioDecoder(args.decoder)
latent = mx.array(np.load(args.latent).astype(np.float32))
chunk = latent[: decoder.chunk][None]
rows = collections.defaultdict(list)


def timed(label, layer):
    def call(*inputs, **named):
        mx.eval([value for value in (*inputs, *named.values()) if isinstance(value, mx.array)])
        mx.synchronize()
        started = time.perf_counter()
        result = layer(*inputs, **named)
        mx.eval(list(result) if isinstance(result, tuple) else result)
        mx.synchronize()
        rows[label].append(1000 * (time.perf_counter() - started))
        return result

    return call


for kind, table in (("projection", decoder.projection), ("conv1", decoder.conv1), ("upsample", decoder.merged)):
    for name in list(table):
        table[name] = timed(f"{name} {kind}", table[name])
decoder.output = timed("output convolution", decoder.output)
for _ in range(7):
    mx.eval(decoder._spectrum(chunk.astype(decoder.dtype)))
report = {
    "chunk_frames": decoder.chunk,
    "calls_ms": {label: statistics.median(values[2:]) for label, values in rows.items()},
}
for label, value in report["calls_ms"].items():
    print(f"  {label:34s} {value:7.2f} ms")


def unprofiled(frames, repeat):
    samples = []
    for _ in range(repeat):
        mx.synchronize()
        started = time.perf_counter()
        mx.eval(decoder.decode(latent[:frames]))
        mx.synchronize()
        samples.append(time.perf_counter() - started)
    return statistics.median(samples[1:])


report.update(
    one_chunk_seconds=unprofiled(decoder.chunk, 6),
    window_768_seconds=unprofiled(768, 4),
    peak_memory_gib=mx.get_peak_memory() / 2**30,
)
print(
    f"one chunk {report['one_chunk_seconds']:.3f} s | 768-frame window {report['window_768_seconds']:.2f} s | "
    f"peak memory {report['peak_memory_gib']:.2f} GiB"
)
args.out.write_text(json.dumps(report, indent=1))
