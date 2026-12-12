"""Are a batched round's caches what a single request's would be?

Rows of a batch accept different numbers of draft tokens each round, so every round rolls
each row back by its own amount: attention caches per row, linear-attention states by a
masked rerun of the recurrence. If any of that were off by a token, the row's next
logits would no longer be those of its own token sequence.

This runs three music-token requests with prompts of different lengths together and,
every few rounds, compares each row's next-token logits from the batch's caches with the
logits of a fresh single-request forward over that row's prompt and committed tokens.
A batched matmul takes another kernel path than a single-row one, so small differences
are expected (the plain batched decode shows up to about 0.25); a cache error shows as a
difference of several units and a different top token.
"""

import argparse
import json
import sys
from pathlib import Path

import mlx.core as mx
import mlx.nn as nn

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from acemusic.backend.mlx import batch_round, sampled_round
from mlx_dspark.batch_engine import BatchCache, batched_forward
from mlx_dspark.load import load_drafter
from mlx_dspark.target import Target
from mlx_lm import load

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--target", required=True)
parser.add_argument("--drafter", required=True)
parser.add_argument("--session", required=True)
parser.add_argument("--bits", type=int, default=8)
parser.add_argument("--tokens", type=int, default=300)
parser.add_argument("--every", type=int, default=20)
parser.add_argument("--draft-tokens", type=int, default=4)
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
head = model.language_model.model.embed_tokens
tap = list(config.target_layer_ids)
prefix, ids = list(state["prefix"]), list(state["ids"])
prompts = [prefix, prefix + ids[:137], prefix + ids[:1024]]
limits = [args.tokens, args.tokens - 90, args.tokens + 60]  # rows finish at different times
samples, rounds = [], [0]


def single(tokens):
    """Next-token scores of one request holding exactly these tokens, from a fresh cache."""
    cache = target.make_cache()
    for start in range(0, len(tokens) - 1, 2048):
        logits, _ = target.run(mx.array([tokens[start : min(start + 2048, len(tokens) - 1)]]), cache, tap)
        mx.eval(logits)
    target.run(mx.array([tokens[-1:]]), cache, tap)
    scores = head.scored[0, 0]
    mx.eval(scores)
    return scores


def inspect(active, caches, trackers):
    rounds[0] += 1
    if rounds[0] % args.every:
        return
    # The batch's own next step, then put the caches back as they were.
    saved = [None if isinstance(cache, BatchCache) else cache[0] for cache in caches]
    anchors = mx.array([[trackers[r].out_ids[0][-1]] for r in active])
    with target._capture_linear(None):
        batched_forward(target, anchors, caches, tap)
    batch_scores = head.scored[:, 0].astype(mx.float32)
    mx.eval(batch_scores)
    for cache, conv in zip(caches, saved):
        if conv is None:
            cache.trim([1] * len(active))
        else:
            cache[0] = conv
    for position, r in enumerate(active):
        reference = single(prompts[r] + trackers[r].out_ids[0]).astype(mx.float32)
        difference = float(mx.abs(batch_scores[position] - reference).max())
        same_top = int(mx.argmax(batch_scores[position])) == int(mx.argmax(reference))
        samples.append(
            dict(
                round=rounds[0],
                request=r,
                generated=len(trackers[r].out_ids[0]),
                rows=len(active),
                max_difference=difference,
                same_top_token=same_top,
            )
        )
        print(
            f"  round {rounds[0]:4d}  request {r}  {len(trackers[r].out_ids[0]):4d} tokens  batch of {len(active)}  "
            f"max difference {difference:.3f}  top token {'same' if same_top else 'DIFFERENT'}",
            flush=True,
        )


results, _ = batch_round.batch_speculate(
    target,
    tokenizer,
    drafter,
    prompts,
    limits=limits,
    stops=None,
    seed=3,
    temperature=1.0,
    top_k=100,
    top_p=0.95,
    rule=(1.2, 50),
    draft_tokens=args.draft_tokens,
    stage=stage,
    inspect=inspect,
)
outside = sum(1 for result in results for token in result.token_ids if token not in stage.index_of)
report = {
    "bits": args.bits,
    "samples": samples,
    "max_difference": max(s["max_difference"] for s in samples),
    "top_token_same": sum(s["same_top_token"] for s in samples),
    "compared": len(samples),
    "tokens": [result.num_tokens for result in results],
    "limits": limits,
    "tokens_per_round": [result.num_tokens / result.num_rounds for result in results],
    "tokens outside the stage": outside,
}
print({key: value for key, value in report.items() if key != "samples"})
Path(args.out).write_text(json.dumps(report, indent=1))
