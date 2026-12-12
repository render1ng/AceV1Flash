"""Does the sampled round still emit tokens from the target's distribution?

Speculative sampling is exact for any draft distribution q as long as the accept test
uses the q the draft was really sampled from and the target distribution p it claims.
``acemusic.backend.mlx.sampled_round`` changes q (stage vocabulary, window penalty) and where
the accept test runs (stage vocabulary), so this checks the result against an independent
numpy statement of p: window penalty over the last generated tokens, temperature, top-k,
then top-p.

On a real music-token context, for each configuration:

- arithmetic: the p the round computes against the numpy reference;
- first token of a round: draft from a noisy q, accept or redraw, many trials; the
  empirical distribution against the reference p of row 0;
- second token: the first draft token is fixed to x0 and the trials where it was accepted
  are kept; their next token against the reference p of row 1, whose window holds x0.
  This is the check that each verify row is penalized with the right draft prefix.

Distance is total variation. ``control`` is the distance the same number of direct draws
from the reference shows (mean and maximum over 20 repeats), i.e. what sampling noise
alone gives. ``unpenalized`` is the distance to the reference without the penalty and
``window not advanced`` the distance to row 1 penalized as if x0 had not been drafted;
both must be large, they show the test can tell the difference. The window is synthetic
(see below) so that the penalty moves a lot of probability; the logits are real.
"""

import argparse
import importlib
import json
import sys
from pathlib import Path

import mlx.core as mx
import mlx.nn as nn
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from acemusic.backend.mlx import batch_round, sampled_round
from mlx_dspark.load import load_drafter
from mlx_dspark.model import DSparkDrafter
from mlx_dspark.target import Target
from mlx_lm import load

generate = importlib.import_module("mlx_dspark.generate")

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--target", required=True)
parser.add_argument("--drafter", required=True)
parser.add_argument("--session", required=True)
parser.add_argument("--bits", type=int, default=8)
parser.add_argument("--trials", type=int, default=40000)
parser.add_argument(
    "--tests",
    nargs="+",
    default=["first token", "second token"],
    help="the second-token test keeps only the few percent of trials where x0 was accepted",
)
parser.add_argument("--seed", type=int, default=1)
parser.add_argument("--only-batched", action="store_true", help="skip the single-request configurations")
parser.add_argument("--out", required=True)
args = parser.parse_args()

TEMPERATURE, TOP_K, TOP_P, PENALTY, WINDOW = 1.0, 100, 0.95, 1.2, 50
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
head = model.language_model.model.embed_tokens
tap = list(config.target_layer_ids)


def reference(logits, window, penalty=PENALTY):
    """p over the whole vocabulary, float64, written from the rule and nothing else."""
    logits = np.array(logits, dtype=np.float64)
    for token in set(window[-WINDOW:]):
        factor = penalty ** window[-WINDOW:].count(token)
        logits[token] = logits[token] * factor if logits[token] < 0 else logits[token] / factor
    logits = logits / TEMPERATURE
    finite = np.isfinite(logits)
    p = np.zeros_like(logits)
    p[finite] = np.exp(logits[finite] - logits[finite].max())
    p /= p.sum()
    # The reference decoder's truncation (vLLM's top-k / top-p kernel): exactly k tokens,
    # ties at the k-th value filled from the lowest ids; renormalize; then tokens from the
    # most likely down until their mass reaches top-p, ties again by lowest id.
    order = np.lexsort((np.arange(p.size), -p))  # by value descending, then id ascending
    keep = order[:TOP_K]
    q = p[keep] / p[keep].sum()
    taken = int(np.searchsorted(np.cumsum(q), TOP_P, side="left")) + 1
    result = np.zeros_like(p)
    result[keep[:taken]] = p[keep[:taken]]
    return result / result.sum()


def distance(counts, p):
    return 0.5 * np.abs(counts / counts.sum() - p).sum()


def control(p, draws, rng):
    values = [distance(rng.multinomial(draws, p).astype(np.float64), p) for _ in range(20)]
    return float(np.mean(values)), float(np.max(values))


# A real context: the prompt plus 512 music tokens.
generated = list(state["ids"][:512])
context, pending = list(state["prefix"]) + generated[:-1], generated[-1]


def forward(tokens):
    """Target logits for these rows after the context, from a fresh prefill every time."""
    cache = target.make_cache()
    stage.enter()
    for start in range(0, len(context), 2048):
        logits, _ = target.run(mx.array([context[start : start + 2048]]), cache, tap)
        mx.eval(logits)
    wide, _ = target.run(mx.array([tokens]), cache, tap)
    wide, scored = wide[0], head.scored[0]
    mx.eval(wide, scored)
    return wide, scored


# The logits are real; the window is built so that the penalty and its row alignment matter:
# it holds the 20 likeliest tokens of row 0 and of row 1, and its oldest entry is row 1's
# likeliest token, which leaves the 50-token window exactly when x0 enters it.
def ranked(logits):
    return [int(t) for t in np.argsort(-reference(logits, [], 1.0), kind="stable")[:40]]


rng = np.random.default_rng(0)
wide, _ = forward([pending])
top0 = ranked(np.array(wide[0].astype(mx.float32)))
x0 = top0[20]
filler = [int(t) for t in rng.choice(music[:-2], 3)]
rows = [pending, x0] + filler
wide, scored = forward(rows)
repeat, _ = forward([pending])
wide_np = np.array(wide.astype(mx.float32))
top1 = [t for t in ranked(wide_np[1]) if t != x0]
window = [top1[0]]
for token in top0[:20] + top1[1:20] + [int(t) for t in rng.permutation(music[:-2])]:
    if token not in window and token != x0 and len(window) < WINDOW:
        window.append(token)
p0, p1 = reference(wide_np[0], window), reference(wide_np[1], window + [x0])
references = {"first token": p0, "second token": p1}
plain = {"first token": reference(wide_np[0], window, 1.0), "second token": reference(wide_np[1], window + [x0], 1.0)}
stale = {"first token": None, "second token": reference(wide_np[1], window)}  # window not advanced by x0
report = {
    "bits": args.bits,
    "trials": args.trials,
    "p0(x0)": float(p0[x0]),
    "row 0 logits, 1 row against 5 rows, max difference": float(
        mx.abs(mx.where(mx.isfinite(wide[0]), wide[0] - repeat[0], 0).astype(mx.float32)).max()
    ),
    "outside the music tokens": float(p0.sum() - p0[music].sum()),
}
print(f"context {len(context)} tokens, x0 = {tokenizer.convert_ids_to_tokens(x0)}, p0(x0) = {p0[x0]:.3f}")

# Arithmetic of the round's own p on the stage vocabulary against the reference.
history = [stage.index_of[token] for token in window]
draft_index = stage.to_index[mx.array(rows[1:])]
penalized = sampled_round.penalize_rows(scored, history, draft_index, PENALTY, WINDOW)
p_round = generate.truncate_probs(mx.softmax(penalized.astype(mx.float32) / TEMPERATURE, axis=-1), TOP_P, TOP_K)
p_round = np.array(p_round)
report["arithmetic max |p - reference|"] = {
    "row 0": float(np.abs(p_round[0] - p0[stage.ids]).max()),
    "row 1": float(np.abs(p_round[1] - p1[stage.ids]).max()),
}
print("arithmetic, max |p - reference|:", report["arithmetic max |p - reference|"])

# Draft logits: the target's own rows plus noise, an imperfect proposal like a real draft.
noise = mx.random.normal(scored.shape, key=mx.random.key(7)) * 1.5
draft_stage = (scored.astype(mx.float32) + noise)[: len(rows) - 1]  # rows 0..3 on the stage vocabulary
draft_wide = mx.full((len(rows) - 1, wide.shape[-1]), -1e9, dtype=mx.float32)
draft_wide[:, stage.to_token] = draft_stage
forced_stage = mx.full(draft_stage.shape[1:], -mx.inf)
forced_stage[stage.index_of[x0]] = 0
forced_wide = mx.full((wide.shape[-1],), -mx.inf)
forced_wide[x0] = 0
mx.eval(draft_stage, draft_wide, forced_stage, forced_wide)

CONFIGURATIONS = {
    "library round (full draft head, no draft penalty)": (False, False, False),
    "stage draft head + draft penalty": (True, True, False),
    "stage draft head + draft penalty + stage accept test": (True, True, True),
}
report["configurations"] = {}
if args.only_batched:
    CONFIGURATIONS = {}
for name, (stage_draft, draft_penalty, stage_accept) in CONFIGURATIONS.items():
    print(name)
    sampled_round.DRAFT_PENALTY, sampled_round.STAGE_ACCEPT = draft_penalty, stage_accept
    wide, scored = forward(rows)  # also leaves this forward's scores in the head
    if not stage_draft:
        stage.leave()
        model.set_head(allow=music)
    with sampled_round.use(PENALTY, WINDOW):
        pen = generate._Penalizer()
    pen.add(window)
    mx.random.seed(args.seed)
    row = report["configurations"][name] = {}
    for test in args.tests:
        base = draft_stage if stage_draft else draft_wide
        if test == "second token":
            base = mx.concatenate([(forced_stage if stage_draft else forced_wide)[None], base[1:]])
        counts = np.zeros(wide.shape[-1])
        kept = 0
        for start in range(0, args.trials, 200):
            batch = []
            for _ in range(200):
                tokens, q = DSparkDrafter.sample_block_probs(drafter, base, pending, TEMPERATURE, TOP_P, TOP_K)
                accepted, replacement = generate._spec_sample_accept_arr(wide, tokens, q, TEMPERATURE, TOP_P, TOP_K)
                batch.append(mx.concatenate([accepted.reshape(1), replacement.reshape(1), tokens[:2]]))
            for accepted, replacement, t0, t1 in np.array(mx.stack(batch)).tolist():
                if test == "first token":
                    counts[t0 if accepted >= 1 else replacement] += 1
                    kept += 1
                elif accepted >= 1:
                    counts[t1 if accepted >= 2 else replacement] += 1
                    kept += 1
        mean, worst = control(references[test], kept, rng)
        row[test] = {
            "draws": kept,
            "distance": distance(counts, references[test]),
            "control mean": mean,
            "control max": worst,
            "unpenalized": distance(counts, plain[test]),
            "window not advanced": None if stale[test] is None else distance(counts, stale[test]),
            "outside the music tokens": int(counts.sum() - counts[music].sum()),
        }
        print(
            f"  {test}: {kept} draws, distance {row[test]['distance']:.4f}, control {mean:.4f} (max {worst:.4f}), "
            f"to the unpenalized target {row[test]['unpenalized']:.4f}"
            + (
                ""
                if stale[test] is None
                else f", to a window not advanced by x0 {row[test]['window not advanced']:.4f}"
            ),
            flush=True,
        )

# The batched round (acemusic.backend.mlx.batch_round): two rows on the same logits, each with
# its own window, so a row reading another row's window or draft would show.
print("batched round, 2 rows with different windows")
wide, scored = forward(rows)
other = [int(t) for t in rng.permutation(music[:-2])[: WINDOW - 25]]
window_b = [t for t in window[25:] if t != x0] + [t for t in other if t != x0]
windows = [window, window_b[:WINDOW]]
row_references = [
    {"first token": reference(wide_np[0], w), "second token": reference(wide_np[1], w + [x0])} for w in windows
]
indexed = [[stage.index_of[token] for token in w] for w in windows]
rule = (PENALTY, WINDOW)
mx.random.seed(args.seed)
report["batched"] = {}
for test in args.tests:
    base = draft_stage if test == "first token" else mx.concatenate([forced_stage[None], draft_stage[1:]])
    base = mx.stack([base, base])
    counts, kept = [np.zeros(wide.shape[-1]) for _ in windows], [0, 0]
    for start in range(0, args.trials, 100):
        batch = []
        for _ in range(100):
            tokens, choices, q = batch_round.draft_block(
                drafter, base, [pending, pending], indexed, rule, TEMPERATURE, TOP_K, TOP_P
            )
            p = batch_round._distribution(mx.stack([scored, scored]), indexed, choices, rule, TEMPERATURE, TOP_K, TOP_P)
            accepted, following = batch_round.accept(p, q, choices)
            batch.append(mx.concatenate([accepted[:, None], stage.to_token[following][:, None], tokens[:, :2]], axis=1))
        for trial in np.array(mx.stack(batch)).tolist():
            for row, (accepted, replacement, t0, t1) in enumerate(trial):
                if test == "first token":
                    counts[row][t0 if accepted >= 1 else replacement] += 1
                    kept[row] += 1
                elif accepted >= 1:
                    counts[row][t1 if accepted >= 2 else replacement] += 1
                    kept[row] += 1
    for row in range(2):
        mean, worst = control(row_references[row][test], kept[row], rng)
        mine = distance(counts[row], row_references[row][test])
        swapped = distance(counts[row], row_references[1 - row][test])
        report["batched"][f"row {row}, {test}"] = {
            "draws": kept[row],
            "distance": mine,
            "control mean": mean,
            "control max": worst,
            "to the other row's target": swapped,
        }
        print(
            f"  row {row}, {test}: {kept[row]} draws, distance {mine:.4f}, control {mean:.4f} (max {worst:.4f}), "
            f"to the other row's target {swapped:.4f}",
            flush=True,
        )
Path(args.out).write_text(json.dumps(report, indent=1))
