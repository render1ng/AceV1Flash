"""Write a compressed-tensors language model with LLM Compressor's own recipes.

    python src/tools/compress_lm.py --source models/lm --out models/lm-w8a16 --scheme W8A16

The recipes are the ones the LLM Compressor repository ships: GPTQ for the weight-only
schemes, SmoothQuant plus GPTQ for INT8 W8A8, and the dynamic quantization modifier for FP8.
Nothing here re-implements the quantization: the checkpoint is exactly what
``oneshot`` + ``save_pretrained(save_compressed=True)`` produces, which is the deployment
format vLLM's compressed-tensors path reads.

The released checkpoint is the multimodal wrapper's text tower (``model.language_model.*``)
and carries no vision weights, so the text-only causal class is built from ``text_config``
and the saved shards are renamed back under that prefix. ``loop/``, the tokenizer and every
other non-weight file is copied unchanged.

INT8 W8A16 is a preset only in name: LLM Compressor stores 8-bit weights the same
``pack-quantized`` way it stores 4-bit ones, so both load through the same runtime path.
"""

import argparse
import json
from pathlib import Path
import shutil

import torch


def build(checkpoint, dtype):
    """The 24 physical layers as a text-only causal model, loaded from the released tower."""
    from safetensors.torch import load_file
    from transformers import Qwen3_5ForCausalLM, Qwen3_5TextConfig

    raw = json.loads((checkpoint / "config.json").read_text(encoding="utf-8"))
    options = dict(raw.get("text_config") or raw)
    options["dtype"] = dtype
    config = Qwen3_5TextConfig(**options)
    model = Qwen3_5ForCausalLM(config)

    state, prefix = {}, "model.language_model."
    for shard in sorted(checkpoint.glob("*.safetensors")):
        for name, value in load_file(str(shard)).items():
            if not name.startswith(prefix):
                raise ValueError(f"{shard.name}: unexpected tensor {name}")
            state["model." + name[len(prefix) :]] = value.to(dtype)
    result = model.load_state_dict(state, strict=False)
    if result.unexpected_keys:
        raise ValueError(f"the checkpoint keys do not match Qwen3.5: {result.unexpected_keys[:4]}")
    # The head is tied, so its tensor may be absent from the released file.
    missing = [name for name in result.missing_keys if name != "lm_head.weight"]
    if missing:
        raise ValueError(f"the checkpoint does not cover: {missing[:4]}")
    return model, raw


def recipe(name):
    """The modifier list of the matching LLM Compressor example."""
    from llmcompressor.modifiers.gptq import GPTQModifier
    from llmcompressor.modifiers.quantization import QuantizationModifier
    from llmcompressor.modifiers.transform.smoothquant import SmoothQuantModifier

    if name == "FP8_DYNAMIC":
        return QuantizationModifier(targets="Linear", scheme="FP8_DYNAMIC", ignore=["lm_head"])
    if name == "W8A8":
        return [
            SmoothQuantModifier(smoothing_strength=0.8),
            GPTQModifier(targets="Linear", scheme="W8A8", ignore=["lm_head"]),
        ]
    # W4A16 and W8A16: GPTQ, group size 128, symmetric — the presets both runtimes share.
    return GPTQModifier(targets="Linear", scheme=name, ignore=["lm_head"])


def restore_prefix(directory, source):
    """Rename saved tensors onto this repository's checkpoint convention, in place."""
    from safetensors.torch import load_file, save_file

    renamed = {}
    for shard in sorted(directory.glob("*.safetensors")):
        tensors = load_file(str(shard))
        out = {}
        for name, value in tensors.items():
            if name.startswith("lm_head."):
                continue  # tied to the embedding
            if not name.startswith("model."):
                raise ValueError(f"{shard.name}: unexpected saved tensor {name}")
            out["model.language_model." + name[len("model.") :]] = value
        save_file(out, str(shard), metadata={"format": "pt"})
        renamed[shard.name] = out
    index = directory / "model.safetensors.index.json"
    if index.is_file():
        old = json.loads(index.read_text(encoding="utf-8"))
        weight_map = {}
        for name, shard in old["weight_map"].items():
            if name.startswith("lm_head."):
                continue
            weight_map["model.language_model." + name[len("model.") :]] = shard
        index.write_text(
            json.dumps({"metadata": old.get("metadata", {}), "weight_map": weight_map}, indent=2), encoding="utf-8"
        )

    # Keep the released config (the multimodal wrapper and the loop layout) and add only the
    # quantization metadata the runtime reads.
    saved_config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    config = json.loads((source / "config.json").read_text(encoding="utf-8"))
    for key in ("quantization_config", "compression_config"):
        if key in saved_config:
            config[key] = saved_config[key]
    (directory / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

    for path in source.iterdir():
        if path.name == "config.json" or path.suffix == ".safetensors":
            continue
        target = directory / path.name
        if target.exists():
            continue
        if path.is_dir():
            shutil.copytree(path, target)
        else:
            shutil.copy2(path, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, required=True, help="released bfloat16 checkpoint")
    parser.add_argument("--out", type=Path, required=True, help="directory for the compressed one")
    parser.add_argument("--scheme", default="W8A16", choices=("W4A16", "W8A16", "W8A8", "FP8_DYNAMIC"))
    parser.add_argument("--dataset", default="perfectblend", help="calibration dataset")
    parser.add_argument("--splits", default="train[:512]")
    parser.add_argument("--samples", type=int, default=512)
    parser.add_argument("--max-seq-length", type=int, default=2048)
    parser.add_argument("--device", default="cuda")
    args = parser.parse_args()

    from llmcompressor import oneshot

    dtype = torch.bfloat16
    model, raw = build(args.source, dtype)
    model.to(args.device)
    oneshot(
        model=model,
        recipe=recipe(args.scheme),
        dataset=args.dataset,
        splits=args.splits,
        num_calibration_samples=args.samples,
        max_seq_length=args.max_seq_length,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(args.out), save_compressed=True)
    del model
    restore_prefix(args.out, args.source)
    print(f"wrote {args.scheme} to {args.out}")


if __name__ == "__main__":
    main()
