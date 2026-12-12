"""Write golden.json: the Python executor's answers for the cases the C++ port must match.

Run from the repository root after changing either side:

    python ios/core/tests/make_golden.py

It imports the upstream modules directly (PyYAML and NumPy are the only requirements).
"""

import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from acemusic.lm import contract  # noqa: E402
from acemusic.lm.conditions import Condition, format_condition  # noqa: E402
from acemusic.lm.stages import completed_abc_prefix, completed_metadata, given_plan_prefix  # noqa: E402
from acemusic.options import score_metas  # noqa: E402
from acemusic.timeline import SAMPLES_PER_FRAME, Timeline  # noqa: E402


def typed(value):
    """A loaded YAML value as [kind, str(value)], the shape the C++ YamlValue holds."""
    if value is None:
        return ["null", "None"]
    if isinstance(value, bool):
        return ["bool", str(value)]
    if isinstance(value, int):
        return ["int", str(value)]
    if isinstance(value, float):
        return ["float", str(value)]
    return ["string", str(value)]


def attempt(function, *args):
    try:
        return {"ok": function(*args)}
    except (ValueError, TypeError) as error:
        return {"error": type(error).__name__}


PROMPTS = [
    ("upbeat k-pop dance track, female vocals", "[Verse]\n안녕 내 사랑\n[Chorus]\n오늘 밤 함께해"),
    ("  lofi beat  ", ""),
    ("cinematic orchestra", "[Intro]\n[Instrumental]\n[Outro]"),
    ("jazz", "[00:12][Verse]\n  line one  \r\nline two\r\rline three\n\n"),
    ("rock", "[*]\n"),
    ("ballad", " first second\x85third\n"),
    ("long " * 300, "la " * 600),
    ("emoji 🎸 song", "🎤 sing it\n"),
]

PLANS = [
    "<think>\nbpm: 120\ncaption: An upbeat pop song with bright synths\nduration: 180\nkeyscale: C major\nlanguage: en\ntimesignature: 4\n</think>",
    "<think>\nbpm: 92.5\ncaption: A slow ballad\n  with folded lines\n  and more\nduration: 214\nkeyscale: D minor\nlanguage: ko\ntimesignature: '3'\n</think>",
    "<think>\nbpm: 100\ncaption: \"quoted: caption with colon\"\nduration: 3:30\nkeyscale: F# minor\nlanguage: unknown\ntimesignature: 6/8\n</think>",
    "<think>\nbpm: 80\ncaption: N/A\nduration: 45\nkeyscale: B♭ major\nlanguage: ja\n</think>",
    "<think>\nbpm: 128\ncaption: bad: colon inside\nduration: 120\n</think>",
    "<think>\nbpm: 140\ncaption: ok\nduration: '200'\nlanguage: null\ntimesignature: 4 # comment\n</think>",
    "<think>\nbpm: 0x10\ncaption: hex\nduration: 1e3\n</think>",
    "<think>\nbpm: 120\ncaption: yes\nduration: 1.5e+2\nkeyscale: ~\n</think>",
    "<think>\njust text\n</think>",
    "<think>\n</think>",
    "<think>\nbpm: 120\ncaption: 'it''s single quoted'\nduration: 60.0\n</think>",
]

ABC = [
    "X:1\nM:4/4\nK:C\nC D E F | G A B c | c2",
    "X:1\nK:G\n\"Am|7\" A B c d |\n% comment | with bar\nw: la | la\ne f g a ||",
    "X:1\nK:D\n| z4 |",
    "X:1\nK:D\n|]",
    "no header | C D |",
    "X:1\nK:Am\nA B :| c d |: e f |",
    "K:C\n   \n  %x|y\nC|",
]

GIVEN = [
    ("<think>\nbpm: 120\ncaption: x\nduration: 90\nkeyscale: C major\n</think>", {"bpm": "120", "duration": "90"}),
    ("<think>\nbpm: 100\ncaption: x\nduration: 90\nkeyscale: C major\n</think>", {"bpm": "120"}),
    ("<think>\nbpm: 120\ncaption: x\nkeyscale: C major\n</think>", {"duration": "60"}),
    ("<think>\nbpm: 120\ncaption: x\n</think>", {"timesignature": "3"}),
    ("<think>\nbpm: 120\ncaption: x\nduration: 90\n</think>", {"keyscale": "E♭ minor", "duration": "90"}),
]

PREVIEWS = [
    "<think>\nbpm: 120\ncapt",
    "<think>\nbpm: 120\ncaption: a song\ndur",
    "<think>\nbpm: 120\ncaption: a: b\nduration: 3",
    "<think>\nbpm: 120\n",
]

SCORES = [
    "X:1\nM:3/4\nQ:1/4=96\nK:Bbm\nB c d |",
    "X:1\nM:6/8\nQ:3/8=60\nK:F#\nF G A |",
    "X:1\nQ:1/8=101\nK:Cmaj\nC |",
    "X:1\nK:H\nC |",
]

CONDITIONS = [
    dict(caption="pop", lyrics="[Verse]\nhello", duration_seconds=179.2, bpm=120, timesignature="4", keyscale="C major", vocal_language="en"),
    dict(caption="ballad", lyrics="[Intro]\n[Outro]", duration_seconds=60.0, bpm=None, timesignature=None, keyscale=None, vocal_language="ko"),
    dict(caption="x", lyrics="words", duration_seconds=30.0, bpm=92.5, timesignature="4 time signature", keyscale="-1", vocal_language="ja, en"),
    dict(caption="x", lyrics="words", duration_seconds=30.0, bpm=-1, timesignature="time signature", keyscale="", vocal_language="fr"),
]


def timeline_case(redo, available_steps, total):
    """Feed formula latents and PCM through a Timeline; return each published piece."""
    timeline = Timeline(redo)
    pieces = []
    available = 0
    window_index = 0
    for step in available_steps + [total]:
        available = min(step, total)
        closed = available == total
        while True:
            window = timeline.next_window(available, closed)
            if window is None:
                if closed:
                    begin, pcm = timeline.finish()
                    pieces.append([int(begin), len(pcm), float(np.float64(pcm).sum()), float((np.float64(pcm) ** 2).sum())])
                break
            length = window.end - window.start
            rows = np.arange(window.start, window.end, dtype=np.float32)[:, None]
            cols = np.arange(128, dtype=np.float32)[None, :]
            latent = np.sin(rows * 0.01 + cols * 0.1 + window_index).astype(np.float32)
            latent[: window.locked] = timeline.reference(window)[: window.locked]
            pcm_start = 0
            samples = np.arange(window.start * SAMPLES_PER_FRAME + pcm_start, window.end * SAMPLES_PER_FRAME, dtype=np.float64)
            pcm = np.stack([np.sin(samples * 0.001 + window_index), np.cos(samples * 0.0013 + window_index)], 1).astype(np.float32)
            begin, published = timeline.accept(window, latent, pcm, pcm_start=pcm_start, codec_tail=0)
            pieces.append([int(begin), len(published), float(np.float64(published).sum()), float((np.float64(published) ** 2).sum())])
            window_index += 1
        if closed:
            break
    return {"redo": redo, "steps": available_steps, "total": total, "pieces": pieces}


def main():
    golden = {
        "prompts": [
            {"caption": c, "lyrics": l, "user": contract.prepare_user_prompt(c.strip(), l.strip()),
             "chat": contract.build_chat_prompt(contract.prepare_user_prompt(c.strip(), l.strip()) + "\n\n# Reference\nnone\nuse_abc: true")}
            for c, l in PROMPTS
        ],
        "plans": [],
        "abc": [{"text": t, "prefix": completed_abc_prefix(t)} for t in ABC],
        "given": [{"text": t, "given": g, "prefix": given_plan_prefix(t, g)} for t, g in GIVEN],
        "previews": [{"text": t, "meta": {k: typed(v) for k, v in completed_metadata(t, contract.parse_cot_metadata).items()}} for t in PREVIEWS],
        "scores": [{"text": t, "metas": {k: str(v) for k, v in score_metas(t).items()}} for t in SCORES],
        "conditions": [],
        "budgets": [{"seconds": s, **attempt(contract.code_generation_budget, s)} for s in (0.08, 0.04, 12.5, 180, 600, 601, 1e9)],
        "format_g15": [{"value": v, "text": format(v, ".15g")} for v in (180.0, 12.5, 30.0, 1 / 3, 599.99999999999, 1e20)],
        "timelines": [
            timeline_case(16, [100, 256, 300, 768, 900, 1280], 1500),
            timeline_case(12, [256, 768], 700),
            timeline_case(32, [], 3000),
            timeline_case(16, [256], 256),
        ],
    }
    for plan in PLANS:
        entry = {"text": plan}
        try:
            meta = contract.parse_cot_metadata(plan)
            entry["meta"] = {k: typed(v) for k, v in meta.items()}
            try:
                entry["duration"] = contract.inferred_duration_seconds(meta, units_per_second=1)
                entry["automatic"] = contract.automatic_code_generation_budget(meta, units_per_second=1)[1]
            except (ValueError, TypeError) as error:
                entry["duration_error"] = type(error).__name__
            try:
                entry["replaced_60"] = contract.replace_cot_duration(plan, 60, units_per_second=1)
                entry["replaced_caption"] = contract.replace_cot_field(plan, "caption", "new caption")
                entry["replaced_language"] = contract.replace_cot_field(plan, "language", "ko")
            except (ValueError, TypeError) as error:
                entry["replace_error"] = type(error).__name__
        except (ValueError, TypeError) as error:
            entry["error"] = type(error).__name__
        golden["plans"].append(entry)
    for values in CONDITIONS:
        prompt, lyric = format_condition(Condition(**values))
        golden["conditions"].append({"input": values, "prompt": prompt, "lyric": lyric})
    out = Path(__file__).with_name("golden.json")
    out.write_text(json.dumps(golden, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
