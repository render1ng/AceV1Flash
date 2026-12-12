"""How much of a decoding round runs on the host instead of the GPU?

A sampled round builds one lazy graph (draft, verify, accept) in Python, hands it to the
device with a single ``mx.eval``, then commits the result in Python. While Python runs,
the GPU has nothing queued for this request. This script times every host-side piece of
the real loop on a music-token decode:

- ``wait``: inside ``mx.eval`` / ``.item()`` — the device is working (or being waited for);
- the named pieces: building the draft, verify and accept graphs, the rollback, the draft
  context update, detokenizing for stop strings, the penalty window;
- ``other``: what is left of the wall time (loop bookkeeping, list conversions).

Nothing is changed in the loop; the functions are wrapped with timers.
"""

import argparse
import importlib
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import mlx.core as mx
import mlx.nn as nn

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from acemusic.backend.mlx import sampled_round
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
parser.add_argument("--tokens", type=int, default=2048)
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

spent = defaultdict(float)
stack = []


def timed(name, function):
    """Charge the call's own time to ``name``; time spent in nested timed calls goes to them."""

    def call(*a, **k):
        started = time.perf_counter()
        stack.append(0.0)
        try:
            return function(*a, **k)
        finally:
            elapsed = time.perf_counter() - started
            inner = stack.pop()
            spent[name] += elapsed - inner
            if stack:
                stack[-1] += elapsed

    return call


class Device:
    """``mlx.core`` as the loop sees it, with the blocking calls timed."""

    def __getattr__(self, name):
        return getattr(mx, name)

    eval = staticmethod(timed("wait: mx.eval", mx.eval))
    async_eval = staticmethod(timed("schedule: mx.async_eval", mx.async_eval))


def run(seed):
    with sampled_round.use(1.2, 50):
        return generate.speculative_generate(
            target,
            tokenizer,
            drafter,
            prompt_ids=list(state["prefix"]),
            seed=seed,
            max_new_tokens=args.tokens,
            max_draft_tokens=4,
            lookup_drafts=False,
            temperature=1.0,
            top_k=100,
            top_p=0.95,
        )


run(0)  # warm, untimed
plain = run(1)
generate.mx = Device()
target.verify = timed("build: verify graph", target.verify)
target.rollback = timed("host: rollback", target.rollback)
drafter.embed = timed("build: draft graph", drafter.embed)
drafter.backbone = timed("build: draft graph", drafter.backbone)
drafter.compute_logits = timed("build: draft graph", drafter.compute_logits)
DSparkDrafter.sample_block_probs = timed("build: draft sampling graph", DSparkDrafter.sample_block_probs)
drafter.update_context = timed("build: draft context update", drafter.update_context)
generate._spec_sample_accept_arr = timed("build: accept graph", generate._spec_sample_accept_arr)
generate._Streamer.update = timed("host: detokenize and stop strings", generate._Streamer.update)
generate._Penalizer.add = timed("host: penalty window", generate._Penalizer.add)
array_type = type(mx.array(0))
spent.clear()
started = time.perf_counter()
result = run(1)
wall = time.perf_counter() - started - result.prefill_seconds
rounds = result.num_rounds
named = sum(spent.values())
# The prefill's waits are inside ``wait``; take the prefill out of both.
spent["wait: mx.eval"] -= result.prefill_seconds
spent["other: loop bookkeeping, .item() and list conversions"] = wall - (named - result.prefill_seconds)
report = {
    "bits": args.bits,
    "rounds": rounds,
    "tokens": result.num_tokens,
    "tokens_per_second_untimed": plain.decode_tokens_per_sec,
    "tokens_per_second_timed": result.decode_tokens_per_sec,
    "ms_per_round": 1000 * wall / rounds,
    "ms_per_round_by_piece": {name: 1000 * value / rounds for name, value in sorted(spent.items())},
}
print(
    f"{result.num_tokens} tokens in {rounds} rounds; {plain.decode_tokens_per_sec:.1f} token/s untimed, "
    f"{result.decode_tokens_per_sec:.1f} with the timers; {report['ms_per_round']:.2f} ms per round"
)
for name, value in report["ms_per_round_by_piece"].items():
    print(f"  {name:56s} {value:6.3f} ms  {100 * value / report['ms_per_round']:5.1f}%")
Path(args.out).write_text(json.dumps(report, indent=1))
