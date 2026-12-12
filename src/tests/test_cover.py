"""A given score (a cover): option checks, the score's header in the plan's spelling, plan edits."""

import unittest

from acemusic.lm import contract
from acemusic.options import score_metas, validate_options

SCORE = """X:1
T:
M:4/4
L:1/16
Q:1/4=120
V: Vocal clef=treble name="Vocal Melody" snm="Vocal"
V: Ins clef=treble name="Ins Melody" snm="Inst."
K:Bb
% verse
V: Vocal
"Bb"B2c2c2c2c4E2F2-|"Eb"F2d4d6z4|
V: Ins
Z|z12z2d2|
"""


class CoverTest(unittest.TestCase):
    def test_score_header_in_plan_spelling(self):
        self.assertEqual(score_metas(SCORE), {"keyscale": "B♭ major", "timesignature": "4", "bpm": 120})
        self.assertEqual(
            score_metas("M:6/8\nQ:3/8=60\nK:F#m\n"), {"keyscale": "F# minor", "timesignature": "6", "bpm": 90}
        )
        self.assertEqual(score_metas("K:Ddor\n"), {})

    def test_score_option(self):
        options = validate_options({"caption": "folk", "score": SCORE, "abc": False})
        self.assertTrue(options["abc"])
        self.assertTrue(options["score"].endswith("z2d2|"))
        self.assertEqual(options["keyscale"], "B♭ major")
        # Values the request gives itself win over the score's header.
        options = validate_options({"caption": "folk", "score": SCORE, "bpm": 96})
        self.assertEqual(options["bpm"], 96.0)
        with self.assertRaises(ValueError):
            validate_options({"caption": "folk", "score": "X:1\nT:\n"})

    def test_plan_field_replacement(self):
        plan = "<think>\nbpm: 176\ncaption: A song\n  that wraps.\nduration: 55\nkeyscale: E major\ntimesignature: 4\n</think>"
        plan = contract.replace_cot_field(plan, "keyscale", "B♭ major")
        plan = contract.replace_cot_field(plan, "bpm", "120")
        self.assertEqual(
            contract.parse_cot_metadata(plan),
            {"caption": "A song that wraps.", "bpm": 120, "keyscale": "B♭ major", "timesignature": "4", "duration": 55},
        )
        self.assertIn("caption: A song\n  that wraps.\n", plan)


class UploadedSongTest(unittest.TestCase):
    def test_reloads_without_latent(self):
        """An uploaded song has audio but no DiT latent; it must open again after a restart."""
        import tempfile
        from pathlib import Path
        import numpy as np
        from acemusic.session import Session

        with tempfile.TemporaryDirectory() as folder:
            options = validate_options({"caption": "upload"})
            options.update(caption="", upload="song.flac")
            session = Session(Path(folder), options)
            audio = np.zeros((48_000, 2), np.float32)
            session.timeline.committed = len(audio)
            session.append(0, audio, retained=True)
            session.status = "complete"
            session.save()
            restored = Session.restore(Path(folder), session.id)
            self.assertEqual(restored.timeline.committed, len(audio))
            self.assertEqual(restored.status, "complete")


if __name__ == "__main__":
    unittest.main()
