"""Benchmark resident MLX or PyTorch DiT from frozen music tokens to latents or decoded stereo PCM.

From the repository root, run PYTHONPATH=. python src/tools/dev/bench_dit_mlx.py --help.
The input JSON carries the same condition dictionary, ordered music-token integers and seed
as a live request. Offline replay can also consume a saved full-length noise array.
Set MLX_CONV_WINOGRAD=0 when passing --decoder-assets for the direct-convolution path.
"""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from acemusic.timeline import SAMPLES_PER_FRAME, Timeline


def replay(model, request, noise, streaming, *, decoder=None, on_pcm=None, array=None, to_numpy=np.asarray):
    """Run one song using the demo's fixed windows or a single full-context forward sequence."""
    if array is None:
        from mlx.core import array

    music_tokens = request["music_tokens"]
    timeline = Timeline(redo=16, fixed_window=True)
    windows = []
    first_pcm = None
    started = perf_counter()
    while len(timeline.latent) < len(music_tokens):
        window = timeline.next_window(len(music_tokens), closed=True)
        start, end = (window.start, window.end) if streaming else (0, len(music_tokens))
        previous = timeline.reference(window)
        result, stats = model.generate(
            music_tokens[start:end],
            request["condition"],
            array(previous),
            seed=request["seed"],
            redo=window.redo,
            steps=15,
            sampler="ab3",
            scale=1.0,
            full_context=not streaming,
            noise=None if streaming else noise,
        )
        values = to_numpy(result).astype(np.float32, copy=False)
        if not np.array_equal(values[: window.locked], previous[: window.locked]):
            raise ValueError("DiT changed the locked overlap")
        latent_ready = perf_counter() - started
        entry = dict(start=start, end=end, ready_seconds=latent_ready, **stats)
        if decoder is None:
            timeline.latent = np.concatenate((timeline.latent[:start], values))
        else:
            offset = timeline.committed - start * SAMPLES_PER_FRAME if streaming else 0
            decode_start = perf_counter()
            sent = 0
            if streaming and not windows:
                # The first chunk has no prior crossfade. Publish only its irrevocable prefix.
                pieces = []
                for chunk in decoder.iter_pcm(result):
                    piece = to_numpy(chunk)
                    if not pieces:
                        sent = min(len(piece), window.stable_pcm_end)
                        if sent:
                            first_pcm = perf_counter() - started
                            if on_pcm is not None:
                                on_pcm(piece[:sent])
                    pieces.append(piece)
                audio = np.concatenate(pieces)
            else:
                audio = to_numpy(decoder.decode(result, start_sample=offset))
            entry["decoder_seconds"] = perf_counter() - decode_start
            if streaming:
                _, audio = timeline.accept(window, values, audio, pcm_start=offset, codec_tail=0)
            else:
                timeline.latent = values
            if not len(audio) or not np.isfinite(audio).all():
                raise ValueError("invalid PCM")
            entry["pcm_ready_seconds"] = perf_counter() - started
            if first_pcm is None:
                first_pcm = entry["pcm_ready_seconds"]
            if on_pcm is not None:
                on_pcm(audio[sent:])
        windows.append(entry)
    elapsed = perf_counter() - started
    if timeline.latent.shape != (len(music_tokens), 128) or not np.isfinite(timeline.latent).all():
        raise ValueError("DiT returned invalid latents")
    return timeline.latent, dict(seconds=elapsed, first_pcm_seconds=first_pcm, windows=windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("mlx", "pytorch"), default="mlx")
    parser.add_argument("--device", help="PyTorch device, for example cuda, mps or cpu")
    parser.add_argument("--assets", type=Path, required=True, help="DiT model directory")
    parser.add_argument("--decoder-assets", type=Path, help="Include audio decoding and PCM assembly")
    parser.add_argument("--request", type=Path, required=True, help="JSON with music_tokens, condition and seed")
    parser.add_argument("--noise", type=Path, help="Optional full-song float32 NumPy noise for offline replay")
    parser.add_argument("--out", type=Path, required=True, help="New output directory for timings and latents")
    parser.add_argument("--trials", type=int, default=3, help="Measured rounds after one warm-up")
    args = parser.parse_args()
    request = json.loads(args.request.read_text())
    frames = len(request["music_tokens"])
    if not frames:
        parser.error("replay requires at least one music token")
    if args.trials < 1:
        parser.error("at least one measured trial is required")
    noise = np.load(args.noise, allow_pickle=False) if args.noise else None
    if noise is not None and (noise.shape != (frames, 128) or noise.dtype != np.float32):
        parser.error("offline noise must be a float32 array shaped (music-token count, 128)")
    args.out.mkdir(parents=True, exist_ok=False)
    start = perf_counter()
    decoder = None
    if args.backend == "mlx":
        import mlx.core as mx
        from acemusic.backend.mlx.dit import AceMusicFlashDiT

        model = AceMusicFlashDiT(args.assets)
        device_info = mx.device_info()
        array, to_numpy = mx.array, np.asarray
        if args.decoder_assets:
            from acemusic.backend.mlx.audio_decoder import AceMusicFlashAudioDecoder

            mx.set_cache_limit(2 * 1024**3)
            decoder = AceMusicFlashAudioDecoder(args.decoder_assets)
    else:
        import torch
        from acemusic.backend.pytorch.dit import AceMusicFlashDiT
        from acemusic.backend.pytorch.worker import select_device

        device = select_device(args.device)
        model = AceMusicFlashDiT(args.assets, device=device)
        device_info = str(device)

        def array(value):
            return torch.as_tensor(value, device=device)

        def to_numpy(value):
            return value.float().cpu().numpy()

        if args.decoder_assets:
            from acemusic.backend.pytorch.audio_decoder import AceMusicFlashAudioDecoder

            decoder = AceMusicFlashAudioDecoder(args.decoder_assets, device=device)
    if noise is not None:
        noise = array(noise)
    if model.settings["shift"] != 1:
        parser.error("expected a shift-1 DiT checkpoint")
    init_seconds = perf_counter() - start
    prepared = model.prepare_condition(request["condition"])
    report = dict(
        backend=args.backend,
        device=device_info,
        frames=frames,
        init_seconds=init_seconds,
        first_condition_seconds=prepared["seconds"],
        trials=[],
    )
    for trial in range(args.trials + 1):
        for streaming in (True, False) if trial % 2 == 0 else (False, True):
            name = "stream" if streaming else "offline"
            pcm_digest = hashlib.sha256()

            def record_pcm(audio):
                pcm_digest.update(np.ascontiguousarray(audio).view(np.uint8))

            latent, row = replay(
                model, request, noise, streaming, decoder=decoder, on_pcm=record_pcm, array=array, to_numpy=to_numpy
            )
            if decoder is not None:
                row["pcm_sha256"] = pcm_digest.hexdigest()
            path = args.out / f"{name}.npy"
            if trial == 0:
                np.save(path, latent)
            row.update(
                mode=name,
                warmup=trial == 0,
                trial=trial,
                matches_first=np.array_equal(np.load(path, allow_pickle=False), latent),
            )
            print(f"{name} trial {trial}: {row['seconds']:.3f} s", flush=True)
            report["trials"].append(row)
            (args.out / "timings.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
