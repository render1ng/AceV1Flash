"""Where a decoding round of the looped language model spends its time on this Mac.

Sections of the report:

- ``machine``: chip, measured memory bandwidth, weight bytes one token reads.
- ``forward``: one target forward at the widths decoding uses, split by ablation (the same
  forward with a part left out, one device sync per measurement): layer segments, token
  mixers against MLPs, the output head in each stage setting.
- ``graph``: how long Python takes to describe one forward before the device starts on it.
- ``verify``: the speculative verify and rollback against the plain forward of that width.
- ``draft``: the draft block split into backbone, head and sampling.
- ``sampling``: the accept test and the window penalty on logits of the real shape.
- ``rounds``: real music-token decoding, time per round and how many tokens a round commits.
- ``kernels``: which of mlx-dspark's optional kernels its own calibration turns on here,
  and the same decoding with them.

Timings are content independent; the context is a real music-token prompt.
"""

import argparse
import json
import statistics
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import mlx.core as mx
import mlx.nn as nn
from mlx.utils import tree_flatten

# The checkout goes on the path first, so the imports below it are meant to come late.
# ruff: noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from acemusic.backend.mlx import sampled_round
import importlib

calibrate = importlib.import_module("mlx_dspark.calibrate")  # the package also exports a function of this name
generate = importlib.import_module("mlx_dspark.generate")
from mlx_dspark.load import load_drafter
from mlx_dspark.target import Target
from mlx_lm import load
from mlx_lm.models.base import create_attention_mask, create_ssm_mask

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--target", required=True)
parser.add_argument("--drafter", required=True)
parser.add_argument("--session", required=True)
parser.add_argument("--bits", type=int, default=8)
parser.add_argument("--context", type=int, default=2048, help="music tokens in the context besides the prompt")
parser.add_argument("--out", required=True)
args = parser.parse_args()

state = json.loads(Path(args.session).read_text())["state"]
model, tokenizer = load(args.target, trust_remote_code=True)
if args.bits != 16:
    nn.quantize(model, group_size=64, bits=args.bits, mode="affine")
    mx.eval(model.parameters())
target = Target(model, tokenizer)
target.verify_tap()
drafter, config = load_drafter(args.drafter, quantize=args.bits != 16, bits=args.bits if args.bits != 16 else 4)
tap = list(config.target_layer_ids)
tower = model.language_model.model
first, last = tokenizer.convert_tokens_to_ids("<|00000|>"), tokenizer.convert_tokens_to_ids("<|32767|>")
music = list(range(first, last + 1)) + [tokenizer.eos_token_id, tokenizer.convert_tokens_to_ids("<|im_end|>")]
HEADS = {
    "music tokens only": dict(allow=music),
    "full vocabulary": dict(),
    "text (music range masked)": dict(block=(first, last)),
}
report = {"bits": args.bits}


def say(label, value, unit="ms"):
    print(f"  {label:58s} {value:9.3f} {unit}", flush=True)
    return value


def timed(build, repeat=24, drop=6):
    """Median milliseconds of ``build()`` evaluated with everything it leaves in the caches."""
    samples = []
    for _ in range(repeat):
        started = time.perf_counter()
        build()
        mx.synchronize()
        samples.append(1000 * (time.perf_counter() - started))
    return statistics.median(samples[drop:])


def size(tree):
    return sum(value.nbytes for _, value in tree_flatten(tree))


# ---- machine -------------------------------------------------------------------------
print("machine")
visits = [size(layer.parameters()) for layer in tower.layers]
table = tower.embed_tokens.table
head_full = size(table.parameters())
head_music = head_full * len(music) / table.weight.shape[0]
bandwidth = calibrate.measure_bandwidth_gb_s()
report["machine"] = {
    "chip": mx.device_info().get("architecture"),
    "bandwidth_gb_s": bandwidth,
    "layer_bytes_per_token_gb": sum(visits) / 1e9,
    "core_second_visit_gb": sum(visits[16:24]) / 1e9,
    "head_full_gb": head_full / 1e9,
    "head_music_gb": head_music / 1e9,
    "drafter_gb": size(drafter.parameters()) / 1e9,
}
for key, value in report["machine"].items():
    print(f"  {key:58s} {value}")
floor = 1000 * (sum(visits) + head_music) / (bandwidth * 1e9)
report["machine"]["bandwidth_floor_ms_music_head"] = say("weight read at measured bandwidth, music head", floor)

# ---- forward, by ablation ------------------------------------------------------------
MLP = type(tower.layers[0].mlp)
MIXERS = {type(layer.linear_attn if layer.is_linear else layer.self_attn) for layer in tower.layers}


@contextmanager
def left_out(classes):
    """The forward with these modules replaced by the identity."""
    saved = {cls: cls.__call__ for cls in classes}
    for cls in classes:
        cls.__call__ = lambda self, x, *a, **k: x
    try:
        yield
    finally:
        for cls, call in saved.items():
            cls.__call__ = call


def body(ids, cache, upto=32):
    hidden = tower.embed_tokens(ids)
    fa_mask = create_attention_mask(hidden, cache[tower.fa_idx])
    ssm_mask = create_ssm_mask(hidden, cache[tower.ssm_idx])
    for layer, entry in list(zip(tower.layers, cache))[:upto]:
        hidden = layer(hidden, mask=ssm_mask if layer.is_linear else fa_mask, cache=entry)
    return hidden


def cache_arrays(cache):
    out = []
    for entry in cache:
        out.extend(
            value
            for value in (entry.state if isinstance(entry.state, (list, tuple)) else [entry.state])
            if value is not None
        )
    return out


context = list(state["prefix"]) + list(state["ids"][: args.context])
probe = list(state["ids"][args.context : args.context + 16])
cache = target.make_cache()
for start in range(0, len(context), 2048):
    logits, _ = target.run(mx.array([context[start : start + 2048]]), cache, tap)
    mx.eval(logits, cache_arrays(cache))
depth = [entry.offset for entry in cache if hasattr(entry, "trim") and hasattr(entry, "offset")]
attention = [entry for entry in cache if Target._is_trimmable(entry)]
base = attention[0].offset


def restore():
    for entry in attention:
        if entry.offset > base:
            entry.trim(entry.offset - base)


def forward_ms(width, upto=32, head=True):
    ids = mx.array([probe[:width]])

    def build():
        hidden = body(ids, cache, upto)
        if head and upto == 32:
            hidden = tower.embed_tokens.as_linear(tower.norm(hidden))
        mx.eval(hidden, cache_arrays(cache))
        restore()

    return timed(build)


print(f"forward, context {base} tokens")
report["forward"] = {"context": base}
is_linear = [layer.is_linear for layer in tower.layers]
for width in (1, 5, 8):
    row = report["forward"][f"width {width}"] = {}
    print(f" width {width}")
    model.set_head(allow=music)
    cuts = {upto: forward_ms(width, upto) for upto in (0, 8, 16, 24, 32)}
    row["embedding and sync only"] = say("embedding and sync only", cuts[0])
    row["layers 0-7"] = say("layers 0-7", cuts[8] - cuts[0])
    row["core, first visit"] = say("core 8-15, first visit", cuts[16] - cuts[8])
    row["core, second visit"] = say("core 8-15, second visit", cuts[24] - cuts[16])
    row["layers 16-23"] = say("layers 16-23", cuts[32] - cuts[24] - 0)
    whole = forward_ms(width, head=False)
    with left_out([MLP]):
        without_mlp = forward_ms(width, head=False)
    with left_out(MIXERS):
        without_mixers = forward_ms(width, head=False)
    row["all layers, no head"] = say("all 32 layer visits, no head", whole)
    row["MLPs"] = say("  of which the 32 MLPs", whole - without_mlp)
    row["token mixers"] = say("  of which the 32 token mixers", whole - without_mixers)
    for cls in MIXERS:
        with left_out([cls]):
            count = sum(
                1 for layer in tower.layers if isinstance(getattr(layer, "linear_attn", None) or layer.self_attn, cls)
            )
            row[cls.__name__] = say(f"    {count} x {cls.__name__}", whole - forward_ms(width, head=False))
    for name, setting in HEADS.items():
        model.set_head(**setting)
        row[f"head: {name}"] = say(f"head: {name}", forward_ms(width) - whole)
model.set_head(allow=music)

# ---- graph construction ---------------------------------------------------------------
print("graph construction in Python, nothing evaluated")
report["graph"] = {}
for width in (1, 5):
    ids = mx.array([probe[:width]])
    held = []

    def build():
        held.append(tower.embed_tokens.as_linear(tower.norm(body(ids, cache))))

    samples = []
    for _ in range(12):
        started = time.perf_counter()
        build()
        samples.append(1000 * (time.perf_counter() - started))
        mx.eval(held.pop(), cache_arrays(cache))
        restore()
    report["graph"][f"width {width}"] = say(f"target forward, width {width}", statistics.median(samples[3:]))

# ---- verify path against the plain forward -------------------------------------------
print("verify and rollback (music head), keeping 3 of the rows")
report["verify"] = {}
for width in (5, 8):
    ids = mx.array([probe[:width]])

    def plain():
        logits, fused = target.run(ids, cache, tap)
        mx.eval(logits, fused, cache_arrays(cache))
        restore()

    def verify():
        logits, fused = target.verify(ids, cache, tap)
        mx.eval(logits, fused)
        target.rollback(cache, width - 3, [])

    a = timed(plain)
    b = timed(verify)
    target.reset_spec()
    mx.eval(cache_arrays(cache))
    restore()
    report["verify"][f"width {width}"] = {
        "plain forward with tap": say(f"width {width}: plain forward with tap", a),
        "verify + rollback": say(f"width {width}: verify + rollback", b),
    }
report["verify"]["fold kernel hits"] = getattr(target, "_fold_kernel_hits", None)
report["verify"]["fold kernel usable"] = bool(target._fold_ok)
print(
    f"  recurrence fold kernel usable: {target._fold_ok}, hits in the last verify: {report['verify']['fold kernel hits']}"
)

# ---- draft block ---------------------------------------------------------------------
print("draft block (context 512)")
report["draft"] = {"own head": drafter.lm_head is not None}
print(f"  the draft has its own output head: {drafter.lm_head is not None}")
fused = mx.random.normal((1, 512, len(tap) * config.hidden_size)).astype(mx.bfloat16)
contexts = drafter.make_ctx_cache()
drafter.update_context(fused, ctx_offset=0, ctx_caches=contexts)
mx.eval([entry.k for entry in contexts])
if drafter.lm_head is None:
    drafter.bind_lm_head(target.lm_head_proj)
for cap in (4, 7):
    block = mx.array([[probe[0]] * drafter.draft_width(cap)])
    hidden = drafter.backbone(drafter.embed(block), 512, contexts)
    mx.eval(hidden)
    row = report["draft"][f"cap {cap}"] = {}
    row["backbone"] = say(
        f"cap {cap}: backbone, {block.shape[1]} rows",
        timed(lambda: mx.eval(drafter.backbone(drafter.embed(block), 512, contexts))),
    )
    row["head"] = say(
        f"cap {cap}: head over {cap} rows",
        timed(lambda: mx.eval(drafter.compute_logits(drafter.head_slice(hidden, cap)))),
    )
    base_logits = drafter.compute_logits(drafter.head_slice(hidden, cap))[0]
    mx.eval(base_logits)
    row["sampling"] = say(
        f"cap {cap}: block sampling (greedy form)",
        timed(lambda: mx.eval(drafter.sample_block(base_logits, first_prev_token=probe[0]))),
    )
    row["whole"] = say(
        f"cap {cap}: whole draft",
        timed(
            lambda: mx.eval(
                drafter.sample_block(
                    drafter.compute_logits(
                        drafter.head_slice(drafter.backbone(drafter.embed(block), 512, contexts), cap)
                    )[0],
                    first_prev_token=probe[0],
                )
            )
        ),
    )

# ---- accept test and penalty on real shapes ------------------------------------------
print("accept test and penalty")
report["sampling"] = {}
vocab = table.weight.shape[0]
for name, rows, top_k, rule in (("music tokens", 5, 100, (1.2, 50)), ("ABC", 8, 30, (1.005, 100))):
    logits = mx.random.normal((rows, vocab)).astype(mx.bfloat16)
    if name == "music tokens":
        mask = mx.full((vocab,), -mx.inf, dtype=mx.bfloat16)
        mask[mx.array(music)] = 0
        logits = logits + mask
    draft = mx.array(music[: rows - 1] if name == "music tokens" else list(range(100, 100 + rows - 1)))
    q = mx.softmax(mx.random.normal((rows - 1, vocab)), axis=-1)
    history = list(range(first, first + rule[1])) if name == "music tokens" else list(range(100, 200))
    mx.eval(logits, draft, q)
    row = report["sampling"][name] = {}
    row["accept test"] = say(
        f"{name}: accept test, {rows} rows, top-k {top_k}",
        timed(
            lambda: mx.eval(
                *generate._spec_sample_accept_arr.__wrapped__(logits, draft, q, 1.0, 0.9, top_k)
                if hasattr(generate._spec_sample_accept_arr, "__wrapped__")
                else generate._spec_sample_accept_arr(logits, draft, q, 1.0, 0.9, top_k)
            )
        ),
    )
    row["penalty"] = say(
        f"{name}: window penalty alone",
        timed(lambda: mx.eval(sampled_round.penalize_rows(logits, history, draft, *rule))),
    )
    row["softmax only"] = say(f"{name}: one softmax over the rows", timed(lambda: mx.eval(mx.softmax(logits, axis=-1))))

# ---- real rounds ---------------------------------------------------------------------
print("real music-token decoding, aligned recipe")
sampled_round.install()
report["rounds"] = {}
prompt = list(state["prefix"])


def decode(cap):
    results = []
    for seed in range(3):
        with sampled_round.use(1.2, 50):
            results.append(
                generate.speculative_generate(
                    target,
                    tokenizer,
                    drafter,
                    prompt_ids=prompt,
                    seed=seed,
                    max_new_tokens=1024,
                    max_draft_tokens=cap,
                    lookup_drafts=False,
                    temperature=1.0,
                    top_k=100,
                    top_p=0.95,
                )
            )
    return results[1:]


def rounds(label, cap):
    results = decode(cap)
    committed = [n for r in results for n in r.accept_lengths]
    histogram = {str(n): committed.count(n) / len(committed) for n in range(1, cap + 2)}
    row = report[label][f"cap {cap}"] = {
        "tokens_per_second": statistics.mean(r.decode_tokens_per_sec for r in results),
        "ms_per_round": statistics.mean(1000 * r.decode_seconds / r.num_rounds for r in results),
        "tokens_per_round": statistics.mean(r.num_tokens / r.num_rounds for r in results),
        "tokens_committed_share": histogram,
    }
    print(
        f"  cap {cap}: {row['tokens_per_second']:.1f} token/s = {row['tokens_per_round']:.2f} tokens/round "
        f"/ {row['ms_per_round']:.2f} ms; tokens committed: "
        + ", ".join(f"{n}:{share:.0%}" for n, share in histogram.items()),
        flush=True,
    )


for cap in (3, 4, 7):
    rounds("rounds", cap)

# ---- mlx-dspark's optional kernels ----------------------------------------------------
print("optional kernels, as mlx-dspark's own calibration decides on this machine")
calibrate.apply_small_m(target, drafter, target_repo=args.target, drafter_repo=args.drafter)
calibrate.apply_sdpa_split(target, target_repo=args.target)
calibrate.apply_multirow_attn(target, drafter)
report["kernels"] = {
    "small-M matmul": generate.SMALL_M_IDS is not None,
    "attention split": generate.SDPA_SPLIT_CFG is not None,
    "multi-row attention": generate.MULTIROW_CFG is not None,
}
print(" ", report["kernels"], flush=True)
if generate.MULTIROW_CFG is not None:
    # Forced on by MLX_DSPARK_FORCE_MULTIROW: the same forward inside and outside the kernel's scope.
    from mlx_dspark.multirow_attn import multirow_attention

    model.set_head(allow=music)
    for width in (5, 8):
        stock = forward_ms(width)
        with multirow_attention(generate.MULTIROW_CFG):
            routed = forward_ms(width)
        report["kernels"][f"forward width {width}"] = {
            "stock": say(f"forward width {width}, stock attention", stock),
            "multi-row kernel": say(f"forward width {width}, multi-row kernel", routed),
        }

Path(args.out).write_text(json.dumps(report, indent=1))
