"""One deterministic model substitute for the Rust service tests.

Only computation is replaced: the Rust service runs its real HTTP routes, queue, task control,
persistence, library and prompt code, and the Python executor its real request handling.
"""

import os
from pathlib import Path
import sys
from threading import Thread
from time import sleep

import numpy as np

from acemusic.timeline import HOP, WINDOW_FRAMES, SAMPLES_PER_FRAME


class ReadyWorker:
    def __init__(self, ready):
        self.ready = ready

    def close(self):
        pass

    def send(self, request):
        pass

    def read(self):
        sleep(0.25)
        return {"event": "result", "status": "complete"}


class ModelFixture:
    can_initialize = True
    max_batch = 2
    staged = False

    def __init__(self, commands, logs, **kwargs):
        self.logs = logs
        self.workers = {
            "lm": ReadyWorker(
                {
                    "checkpoint": "fixture",
                    "weight_precision": "4-bit",
                    "backend": "fixture",
                    "max_batch": 2,
                }
            ),
            "dit": ReadyWorker({"backend": "fixture", "device": "cpu"}),
        }

    def open_lm(self, bits):
        if (self.logs.parent / f"fail-lm-{bits}").exists():
            raise RuntimeError(f"Fixture cannot load {bits}-bit")
        return ReadyWorker(
            {
                "checkpoint": "fixture",
                "weight_precision": "BF16" if bits == 16 else f"{bits}-bit",
                "backend": "fixture",
                "max_batch": 2,
            }
        )

    def run(self, session):
        # The test releases warmup explicitly, so cold-start comparisons do not race timeouts.
        gate = os.environ.get("ACEMUSIC_TEST_WARMUP_GATE")
        if gate and session.options["seed"] == 831001:
            while not Path(gate).exists() and not session.cancelled.is_set():
                sleep(0.01)
            if Path(gate).exists() and Path(gate).read_text() == "missing-windows":
                session.status = "complete"
                return
        session.status = "running"
        session.emit("status", status="running", seed=session.options["seed"])
        options = session.options
        duration = options.get("duration") or 1.28
        frames = int(duration * 25) // 2 * 2
        count = frames * SAMPLES_PER_FRAME if options["music"] else 0
        state = session.state or dict(
            stage="music",
            ids=list(range(frames)),
            music_tokens=[0] * frames,
            music_id_range=[0, 100000],
            condition={"fixture": True},
            metadata={"bpm": 90},
            abc_prompt_ids=[1],
            abc_tokens=[2, 3],
            plan="fixture plan",
            abc="X:1\nM:4/4\nL:1/8\nK:C\nCDEF GABc|" if options["abc"] else "",
        )
        session.state = state
        if state["stage"] == "abc":
            state.update(
                stage="music",
                abc=state.pop("abc_cut"),
                music_tokens=[0] * frames,
                ids=list(range(frames)),
                abc_prompt_ids=[1],
                abc_tokens=[2, 3],
            )
        if not session.timeline.committed:
            session.emit("metadata", metadata={"bpm": 90})
            if options["abc"]:
                session.emit("abc", text=state["abc"])
        pcm = np.full((count, 2), options["seed"] % 10 / 100.0, dtype=np.float32)
        start = session.timeline.committed
        middle = max(start, count // 2)
        if middle > start:
            session.append(start, pcm[start:middle])
            session.timeline.committed = middle
            # A live Retake must see the latent that produced the already published PCM.
            session.timeline.latent = np.zeros((middle // SAMPLES_PER_FRAME, 128), np.float32)
        # A known interval allows the same control command to reach either implementation.
        if options["caption"] == "hold":
            for _ in range(500):
                if session.cancelled.is_set():
                    break
                sleep(0.01)
        if not session.cancelled.is_set() and count > middle:
            session.append(middle, pcm[middle:])
            session.timeline.committed = count
        if session.cancelled.is_set() and (self.logs.parent / "slow-cancel").exists():
            sleep(0.3)
        session.timeline.latent = np.zeros((session.timeline.committed // SAMPLES_PER_FRAME, 128), np.float32)
        session.status = "paused" if session.cancelled.is_set() else "complete"
        if session.status == "complete":
            state["lm_complete"] = True
        # Exercise the real warmup gate with the expected windows.
        if frames >= WINDOW_FRAMES + HOP:
            session.emit("decoder", start=0, end=WINDOW_FRAMES)
            session.emit("decoder", start=HOP, end=frames)
        session.emit("status", status=session.status, samples=session.timeline.committed)
        session.save()

    def run_group(self, sessions):
        threads = [Thread(target=self.run, args=(session,)) for session in sessions]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    def close(self):
        pass


if __name__ == "__main__":
    from acemusic import options
    from acemusic.cover.library import SheetSage2

    def transcribe_fixture(self, folder, *arguments):
        """Replace transcription computation only; both services keep their real score flow."""
        if "--check" in arguments:
            return {"ok": True}
        return {
            "abc": "  X:1\nM:4/4\nK:C\nCDEF|  \n",
            "transcribe_seconds": 1.25,
            "seconds": 0.32,
            "warnings": ["fixture output"],
        }

    SheetSage2.run = transcribe_fixture

    options.secrets.randbits = lambda _: 5
    # Invoked as ACEMUSIC_PYTHON: remove `-m acemusic.engine`.
    if sys.argv.pop(1) == "-m":
        sys.argv.pop(1)
    from acemusic import engine

    engine.Pipeline = ModelFixture
    engine.main()
