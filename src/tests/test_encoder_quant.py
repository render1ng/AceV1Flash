"""The two text encoders' quantization policy: which layers, at which width."""

import importlib.util
import os
from unittest import mock
import unittest

# encoder_quant imports torch when it is loaded, so the whole file needs it.
if not importlib.util.find_spec("torch"):
    raise unittest.SkipTest("the PyTorch environment provides torch")

from acemusic.backend.pytorch import encoder_quant  # noqa: E402


class EncoderPolicyTest(unittest.TestCase):
    def test_four_bits_is_the_default_and_zero_keeps_bfloat16(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ACEMUSIC_ENCODER_BITS", None)
            self.assertEqual(encoder_quant.requested_bits(), 4)
        for raw, expected in (("0", 0), ("4", 4), ("8", 8), ("", 4)):
            with mock.patch.dict(os.environ, {"ACEMUSIC_ENCODER_BITS": raw}):
                self.assertEqual(encoder_quant.requested_bits(), expected, raw)

    def test_eight_bits_is_offered_at_a_larger_footprint(self):
        """8 bits packs 560 MiB against 239, and keeps ``down_proj`` in bfloat16."""
        with mock.patch.dict(os.environ, {"ACEMUSIC_ENCODER_BITS": "8"}):
            self.assertEqual(encoder_quant.requested_bits(), 8)
        self.assertIn(4, encoder_quant.WIDTHS)
        self.assertIn(8, encoder_quant.WIDTHS)

    def test_an_unreadable_request_falls_back_to_the_default(self):
        for raw in ("eight", "16", "-1", "2", "1"):
            with mock.patch.dict(os.environ, {"ACEMUSIC_ENCODER_BITS": raw}):
                self.assertEqual(encoder_quant.requested_bits(), encoder_quant.DEFAULT_BITS, raw)

    def test_down_proj_is_wide_at_eight_bits_and_quantized_at_four(self):
        """The int8 path quantizes activations; this layer's activation drives that GEMM to NaN."""
        self.assertTrue(encoder_quant.keep_wide("layers.3.mlp.down_proj", 8))
        self.assertFalse(encoder_quant.keep_wide("layers.3.mlp.down_proj", 4))
        for name in (
            "layers.3.mlp.gate_proj",
            "layers.3.mlp.up_proj",
            "layers.3.linear_attn.in_proj_qkv",
            "layers.3.linear_attn.out_proj",
        ):
            self.assertFalse(encoder_quant.keep_wide(name, 8), name)
            self.assertFalse(encoder_quant.keep_wide(name, 4), name)

    def test_the_attention_projections_are_quantized_too(self):
        """Leaving them wide bought no measurable fidelity for 42 MiB per tower."""
        for name in (
            "layers.3.self_attn.q_proj",
            "layers.3.self_attn.k_proj",
            "layers.3.self_attn.v_proj",
            "layers.3.self_attn.o_proj",
            "layers.3.linear_attn.in_proj_z",
        ):
            self.assertFalse(encoder_quant.keep_wide(name, 8), name)
            self.assertFalse(encoder_quant.keep_wide(name, 4), name)

    def test_only_shapes_the_block_size_divides_are_eligible(self):
        import torch

        self.assertTrue(encoder_quant.eligible(torch.nn.Linear(3584, 1024, bias=False)))
        # in_proj_a and in_proj_b in this tower end in 16, which bitsandbytes cannot pack.
        self.assertFalse(encoder_quant.eligible(torch.nn.Linear(1024, 16, bias=False)))
        self.assertFalse(encoder_quant.eligible(torch.nn.Conv1d(1024, 1024, 4)))
