"""Sampling rules of the portable Transformers baseline, checked without model weights."""

import importlib.util
import unittest

HAVE_TORCH = importlib.util.find_spec("torch") is not None


@unittest.skipUnless(HAVE_TORCH, "torch is not installed")
class TransformersSampling(unittest.TestCase):
    """The released top-k / top-p rule and the window repetition penalty."""

    def setUp(self):
        from acemusic.backend.pytorch import lm_transformers

        self.rules = lm_transformers

    def test_top_k_keeps_exactly_k_and_ties_go_to_the_lowest_ids(self):
        import torch

        probs = torch.tensor([0.2, 0.2, 0.2, 0.4])
        out = self.rules.truncate(probs, top_p=1.0, top_k=2)
        # The largest value first; of the three tied 0.2s the lowest id fills the place.
        self.assertEqual([value > 0 for value in out.tolist()], [True, False, False, True])
        self.assertAlmostEqual(float(out.sum()), 1.0, places=6)

    def test_top_p_includes_the_token_that_crosses(self):
        import torch

        probs = torch.tensor([0.5, 0.3, 0.15, 0.05])
        out = self.rules.truncate(probs, top_p=0.7, top_k=0)
        self.assertEqual([value > 0 for value in out.tolist()], [True, True, False, False])
        self.assertAlmostEqual(float(out[0]), 0.625, places=6)

    def test_window_penalty_counts_only_the_window(self):
        import torch

        logits = torch.tensor([1.0, -1.0, 0.5])
        # The window holds one 0 and one 1: the positive logit halves, the negative doubles.
        out = self.rules.penalize(logits, [0, 0, 1], penalty=2.0, window=2)
        self.assertEqual([round(float(value), 6) for value in out.tolist()], [0.5, -2.0, 0.5])

    def test_window_penalty_is_off_at_penalty_one(self):
        import torch

        logits = torch.tensor([1.0, -1.0])
        self.assertIs(self.rules.penalize(logits, [0, 1], penalty=1.0, window=100), logits)


if __name__ == "__main__":
    unittest.main()
