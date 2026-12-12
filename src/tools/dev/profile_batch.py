"""Where a batched speculative round spends its time, by batch size.

For 1, 2 and 4 music-token requests on a real context, each piece of the round in
``acemusic.backend.mlx.batch_round`` is timed on its own (median, one device sync each):

- the target's verify forward over ``[B, 1 + drafted]``, and inside it the layer visits
  with the MLPs or the token mixers left out, and the same forward with a plain
  causal mask instead of the per-row mask;
- the commit: the masked rerun of the linear-attention recurrence;
- the draft: padding the rows' draft contexts into one batch, the backbone, head and sampling;
- the accept test.

The pieces are evaluated in isolation, so their sum is an upper bound on the round.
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

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from acemusic.backend.mlx import batch_round, sampled_round
from mlx_dspark.batch_engine import (
    BatchCache,
    _batched_ctx,
    _ctx_block_mask,
    _merge_row_caches,
    batched_forward,
    build_batch_mask,
)
from mlx_dspark.generate import _prefill_tapped
from mlx_dspark.load import load_drafter
from mlx_dspark.target import Target
from mlx_lm import load

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--target", required=True)
parser.add_argument("--drafter", required=True)
parser.add_argument("--session", required=True)
parser.add_argument("--bits", type=int, default=8)
parser.add_argument("--drafted", type=int, default=4)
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
sampled_round.install()
first, last = tokenizer.convert_tokens_to_ids("<|00000|>"), tokenizer.convert_tokens_to_ids("<|32767|>")
music = list(range(first, last + 1)) + [tokenizer.eos_token_id, tokenizer.convert_tokens_to_ids("<|im_end|>")]
stage = sampled_round.StageVocabulary(model, drafter, music)
stage.enter()
tower = model.language_model.model
head = tower.embed_tokens
tap = list(config.target_layer_ids)
prefix, ids = list(state["prefix"]), list(state["ids"])
PROMPTS = [prefix + ids[:1024], prefix + ids[:700], prefix + ids[:1400], prefix + ids[:300]]
MLP = type(tower.layers[0].mlp)
MIXERS = [type(layer.linear_attn if layer.is_linear else layer.self_attn) for layer in tower.layers[:4]]
MIXERS = list(dict.fromkeys(MIXERS))
RULE, SAMPLING = (1.2, 50), (1.0, 100, 0.95)


@contextmanager
def left_out(classes):
    saved = {cls: cls.__call__ for cls in classes}
    for cls in classes:
        cls.__call__ = lambda self, x, *a, **k: x
    try:
        yield
    finally:
        for cls, call in saved.items():
            cls.__call__ = call


def timed(build, repeat=20, drop=5):
    samples = []
    for _ in range(repeat):
        started = time.perf_counter()
        build()
        mx.synchronize()
        samples.append(1000 * (time.perf_counter() - started))
    return statistics.median(samples[drop:])


report = {"bits": args.bits, "drafted": args.drafted}
rows = 1 + args.drafted
for size in (1, 2, 4):
    print(f"batch of {size}, {rows} verify rows each")
    row_caches, contexts = [], []
    for prompt in PROMPTS[:size]:
        cache, context = target.make_cache(), drafter.make_ctx_cache()
        logits, _ = _prefill_tapped(target, prompt, cache, tap, drafter=drafter, ctx_caches=context)
        mx.eval(logits, [c.k for c in context])
        row_caches.append(cache)
        contexts.append(context)
    target.reset_spec()
    caches = _merge_row_caches(row_caches)
    mx.eval([c.keys for c in caches if isinstance(c, BatchCache)])
    attention = [c for c in caches if isinstance(c, BatchCache)]
    linear = [c for c in caches if not isinstance(c, BatchCache)]
    verify_ids = mx.array([ids[2000 + 7 * r : 2000 + 7 * r + rows] for r in range(size)])
    recorded = [None]

    def restore(convolutions, mixers=True):
        if mixers:
            for cache in attention:
                cache.trim([rows] * size)
        for cache, conv in zip(linear, convolutions):
            cache[0] = conv

    def verify(mask=None, mixers=True):
        convolutions = [cache[0] for cache in linear]
        with target._capture_linear(None) as captured:
            logits, fused = batched_forward(target, verify_ids, caches, tap, mask=mask)
        mx.eval(head.scored, fused)
        recorded[0] = captured
        restore(convolutions, mixers)

    row = report[f"batch {size}"] = {}

    def say(label, value):
        row[label] = value
        print(f"  {label:58s} {value:7.2f} ms", flush=True)

    whole = timed(verify)
    say("verify forward", whole)
    with left_out([MLP]):
        say("  of which the MLPs", whole - timed(verify))
    with left_out(MIXERS):
        say("  of which the token mixers", whole - timed(lambda: verify(mixers=False)))
    for cls in MIXERS:
        with left_out([cls]):
            attention_left_out = "Attention" in cls.__name__ and "Delta" not in cls.__name__
            say(f"    {cls.__name__}", whole - timed(lambda: verify(mixers=not attention_left_out)))
    if size == 1:
        say("verify forward, plain causal mask", timed(lambda: verify(mask="causal")))
    else:
        offsets = attention[0].offsets
        longest = [max(offsets)] * size
        say("verify forward, mask built once outside", timed(lambda m=build_batch_mask(offsets, rows): verify(mask=m)))

    verify()
    keep = [(r % rows) + 1 for r in range(size)]

    def commit():
        states = [(cache[0], cache[1]) for cache in linear]
        offsets = [list(cache.offsets) for cache in attention]
        for cache in attention:  # the commit trims what the verify appended
            cache.offsets = [o + rows for o in cache.offsets]
        batch_round._commit(target, caches, recorded[0], keep, rows)
        mx.eval([cache[1] for cache in linear], [cache[0] for cache in linear])
        for cache, saved in zip(linear, states):
            cache[0], cache[1] = saved
        for cache, saved in zip(attention, offsets):
            cache.offsets = saved

    say("commit (masked recurrence rerun, 24 layers)", timed(commit))

    anchors = [int(verify_ids[r, 0]) for r in range(size)]
    width = drafter.draft_width(args.drafted)
    block = mx.array([[anchor] + [config.mask_token_id] * (width - 1) for anchor in anchors])
    say("draft: pad the rows' contexts into a batch", timed(lambda: mx.eval([c.k for c in _batched_ctx(contexts)[0]])))
    context, lengths = _batched_ctx(contexts)
    mx.eval([c.k for c in context], [c.v for c in context])
    mask = _ctx_block_mask(lengths, width)
    say(
        "draft: backbone",
        timed(lambda: mx.eval(drafter.backbone(drafter.embed(block), mx.array(lengths), context, mask))),
    )
    hidden = drafter.backbone(drafter.embed(block), mx.array(lengths), context, mask)
    mx.eval(hidden)
    say("draft: head", timed(lambda: mx.eval(drafter.compute_logits(drafter.head_slice(hidden, args.drafted)))))
    base = drafter.compute_logits(drafter.head_slice(hidden, args.drafted))
    mx.eval(base)
    windows = [[stage.index_of[t] for t in ids[1000 + 60 * r : 1050 + 60 * r]] for r in range(size)]
    say(
        "draft: sampling with the penalty",
        timed(lambda: mx.eval(*batch_round.draft_block(drafter, base, anchors, windows, RULE, *SAMPLING))),
    )
    tokens, choices, q = batch_round.draft_block(drafter, base, anchors, windows, RULE, *SAMPLING)
    scores = mx.random.normal((size, rows, len(music))).astype(mx.bfloat16)
    mx.eval(tokens, choices, q, scores)
    say(
        "accept test with the penalty",
        timed(
            lambda: mx.eval(
                *batch_round.accept(batch_round._distribution(scores, windows, choices, RULE, *SAMPLING), q, choices)
            )
        ),
    )
    row["context tokens"] = [len(p) for p in PROMPTS[:size]]
Path(args.out).write_text(json.dumps(report, indent=1))
