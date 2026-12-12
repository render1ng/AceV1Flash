"""Measurement events count accepted IDs without changing generated state or sampling."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from acemusic.lm.stages import Paused
from acemusic.options import validate_options
from tests.test_lm_prompt import ScriptedLM


class MeasuredLM(ScriptedLM):
    """Deterministic stages with the same delta callback contract as real runtimes."""

    def sample(self, state, *, seed, limit, cancel, emit):
        before = len(state["ids"])
        if state["stage"] == "abc":
            state["ids"].extend(self.encode("X:1\nM:4/4\nK:C\nCDEF|\n</abc>"))
            result = ("stop", "</abc>")
        else:
            result = super().sample(state, seed=seed, limit=limit, cancel=cancel, emit=emit)
        ids = state["ids"][before:]
        # A delta's text is cumulative; its IDs contain only the new accepted suffix.
        emit("delta", stage=state["stage"], ids=ids[:2], text="ab", music_tokens=[])
        emit(
            "delta",
            stage=state["stage"],
            ids=ids[2:],
            text=self.decode(state["ids"]),
            music_tokens=state["music_tokens"],
        )
        if getattr(self, "pause", False):
            raise Paused
        return result


class TelemetryTest(unittest.TestCase):
    def run_model(self, model, *, state=None, abc=True):
        events = []
        options = validate_options({"caption": "A song", "abc": abc})
        tick = iter(i / 4 for i in range(1000))
        with (
            TemporaryDirectory() as folder,
            patch("acemusic.lm.stages.perf_counter", side_effect=lambda: next(tick)),
        ):
            result = model.run(
                {"options": options, "state": state, "cancel": str(Path(folder) / "cancel")},
                lambda event, **fields: events.append((event, deepcopy(fields))),
            )
        return result, events

    def test_each_stage_counts_new_ids_and_keeps_completed_state(self):
        result, events = self.run_model(MeasuredLM())
        self.assertEqual(result["status"], "complete")
        for stage in ("plan", "abc", "music"):
            deltas = [fields for event, fields in events if event == "delta" and fields["stage"] == stage]
            finished = next(fields for event, fields in events if event == "stage_end" and fields["stage"] == stage)
            self.assertEqual(finished["tokens"], sum(len(delta["ids"]) for delta in deltas))
            self.assertGreater(finished["seconds"], 0)
            progress = [fields for event, fields in events if event == "lm_progress" and fields["stage"] == stage]
            self.assertEqual(progress[0]["tokens"], 0)
            self.assertEqual(progress[-1]["tokens"], finished["tokens"])
        final = [fields["state"] for event, fields in events if event == "checkpoint"][-1]
        self.assertEqual(final["music_tokens"], [1, 2, 3])
        self.assertTrue(final["lm_complete"])
        self.assertEqual(final["abc"], "X:1\nM:4/4\nK:C\nCDEF|\n")

    def test_resumed_prefix_is_excluded_and_pause_keeps_partial_measurement(self):
        model = MeasuredLM()
        model.pause = True
        state = {"stage": "music", "prefix": [], "ids": [100001] * 20, "music_tokens": [1] * 20}
        result, events = self.run_model(model, state=state)
        self.assertEqual(result["status"], "paused")
        progress = [fields for event, fields in events if event == "lm_progress"]
        self.assertEqual(progress[-1]["tokens"], 3)
        self.assertEqual(len(state["ids"]), 23)
        self.assertFalse(any(event == "stage_end" for event, _ in events))

    def test_music_progress_is_reported_without_abc(self):
        result, events = self.run_model(MeasuredLM(), abc=False)
        self.assertEqual(result["status"], "complete")
        self.assertFalse(any(fields.get("stage") == "abc" for _, fields in events))
        progress = [fields for event, fields in events if event == "lm_progress" and fields["stage"] == "music"]
        self.assertEqual([item["tokens"] for item in progress], [0, 3])
        end = next(fields for event, fields in events if event == "stage_end" and fields["stage"] == "music")
        self.assertEqual(end["tokens"], 3)

    def test_pause_between_stages_does_not_attribute_previous_tokens_to_next_stage(self):
        model, events = MeasuredLM(), []
        with TemporaryDirectory() as folder:
            cancel = Path(folder) / "cancel"

            def emit(event, **fields):
                events.append((event, deepcopy(fields)))
                if event == "metadata":
                    model.controls.apply({"control": "cancel", "job_id": str(cancel)})

            result = model.run(
                {"options": validate_options({"caption": "A song", "abc": True}), "cancel": str(cancel)}, emit
            )
        self.assertEqual(result["status"], "paused")
        stages = [fields["stage"] for event, fields in events if event == "lm_progress"]
        self.assertTrue(stages)
        self.assertEqual(set(stages), {"plan"})


if __name__ == "__main__":
    unittest.main()
