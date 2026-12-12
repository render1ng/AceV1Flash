"""Check the six refiner layers on MLX, including the reverse scan."""

import unittest
from types import SimpleNamespace
from unittest import mock

try:
    import mlx.core as mx
    from mlx_lm.models.qwen3_5 import DecoderLayer, TextModelArgs
except ImportError as exc:
    raise unittest.SkipTest(f"MLX runtime required: {exc}") from exc

import numpy as np

from acemusic.backend.mlx import dit


class RefinerTest(unittest.TestCase):
    def test_plain_complete_and_partial_weights(self):
        spec = {"num_hidden_layers": 24, "hidden_size": 2048, "num_attention_heads": 8, "linear_num_key_heads": 16}
        self.assertEqual(dit._refiner_constants({}, spec, bidirectional=False), {})
        with self.assertRaisesRegex(ValueError, "no refiner.*audio sounds wrong"):
            dit._refiner_constants({}, spec, bidirectional=True)
        kv = mx.zeros((16, 2048), dtype=mx.bfloat16)
        unit = mx.array(0.6)
        weights = {
            f"layers.{index}.{name}": value
            for index in range(18, 24)
            for name, value in (("refiner_key", kv), ("refiner_value", kv), ("refiner_scale", unit))
        }
        complete = dict(weights)
        prepared = dit._refiner_constants(complete, spec, bidirectional=True)
        self.assertEqual(set(prepared), set(range(18, 24)))
        self.assertEqual(prepared[19][0].shape, (8, 16, 256))
        self.assertEqual(prepared[21][1].shape, (16, 16, 128))
        self.assertFalse(complete)
        broken = dict(weights)
        broken.pop("layers.21.refiner_key")
        with self.assertRaisesRegex(ValueError, "six final"):
            dit._refiner_constants(broken, spec, bidirectional=True)
        with self.assertRaisesRegex(ValueError, "shape or dtype"):
            dit._refiner_constants({**weights, "layers.21.refiner_scale": unit[None]}, spec, bidirectional=True)
        with self.assertRaisesRegex(ValueError, "six final"):
            dit._refiner_constants(weights, spec, bidirectional=False)

    def test_full_attention_capture_matches_native(self):
        args = TextModelArgs.from_dict(
            {
                "model_type": "qwen3_5",
                "hidden_size": 64,
                "intermediate_size": 96,
                "num_attention_heads": 4,
                "num_key_value_heads": 2,
                "head_dim": 16,
            }
        )
        layer = DecoderLayer(args, 3).self_attn
        layer.q_norm = dit.OffsetRMSNorm(16, eps=args.rms_norm_eps)
        layer.k_norm = dit.OffsetRMSNorm(16, eps=args.rms_norm_eps)
        x = mx.random.normal((1, 9, 64))
        mask = mx.zeros((1, 1, 1, 9))
        expected = layer(x, mask)
        obtained, query = dit._attention_with_query(layer, x, mask)
        self.assertTrue(mx.allclose(expected, obtained).item())
        projected = layer.q_proj(x).reshape(1, 9, 4, 32)[..., :16]
        rotated = layer.rope(layer.q_norm(projected).transpose(0, 2, 1, 3))
        self.assertTrue(mx.array_equal(query, rotated.transpose(0, 2, 1, 3)).item())

    def test_gdn_capture_precedes_query_normalization(self):
        args = TextModelArgs.from_dict(
            {
                "model_type": "qwen3_5",
                "hidden_size": 64,
                "intermediate_size": 96,
                "num_attention_heads": 4,
                "num_key_value_heads": 2,
                "head_dim": 16,
                "linear_num_key_heads": 2,
                "linear_num_value_heads": 2,
                "linear_key_head_dim": 32,
                "linear_value_head_dim": 32,
            }
        )
        layer = DecoderLayer(args, 0).linear_attn
        x = mx.random.normal((1, 9, 64))

        # The capture is independent of the recurrence kernel.
        def kernel(q, k, v, decay, beta, state):
            return mx.zeros_like(v), state

        _, captured = dit._gdn(layer, x, kernel)
        padded = mx.pad(layer.in_proj_qkv(x), [(0, 0), (layer.conv_kernel_size - 1, 0), (0, 0)])
        expected = dit.nn.silu(layer.conv1d(padded))[..., :64].reshape(1, 9, 2, 32)
        self.assertTrue(mx.array_equal(captured, expected).item())

    def test_native_order_and_audio_only_against_numpy(self):
        rng = np.random.default_rng(33)
        h = rng.normal(size=(1, 9, 6)).astype(np.float32)
        key, value = (rng.normal(size=(16, 6)).astype(np.float32) for _ in range(2))
        constants = (
            mx.array(key).reshape(16, 2, 3).transpose(1, 0, 2),
            mx.array(value).reshape(16, 2, 3).transpose(1, 0, 2),
            mx.array(0.37),
        )

        # Only the second block contributes. It follows the native odd-index reverse scan.
        def zero_mlp(x):
            return mx.zeros_like(x)

        norm = SimpleNamespace(weight=mx.zeros((6,)))
        layers = [
            SimpleNamespace(
                is_linear=True, linear_attn=i, input_layernorm=norm, post_attention_layernorm=norm, mlp=zero_mlp
            )
            for i in (0, 1)
        ]
        tower = object.__new__(dit.Tower)
        tower.layers = layers
        tower.norm, tower.eps, tower.bidirectional = norm.weight, 1e-6, True
        tower.refiner_constants = {1: constants}
        tower.gdn_kernel = None

        def synthetic_gdn(layer_index, scanned, kernel):
            # Position-specific q lets a mistaken reversal leak into valid audio.
            q = scanned.reshape(1, 9, 2, 3)
            return mx.zeros_like(scanned), q

        reverse = mx.array([6, 5, 4, 3, 2, 1, 0, 7, 8])
        mask = mx.array([0.0] * 7 + [-np.inf] * 2).reshape(1, 1, 1, 9)
        with mock.patch.object(dit, "_gdn", synthetic_gdn):
            actual = tower.forward(mx.array(h), mask, reverse, audio_start=3)

        def normalize(x):
            return x / np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + 1e-6)

        expected = h.copy()
        q = normalize(h)[0, 3:7].reshape(4, 2, 3)
        keys = key.reshape(16, 2, 3)
        values = value.reshape(16, 2, 3)
        scores = np.einsum("thd,mhd->thm", q, keys) / np.sqrt(3)
        prob = np.exp(scores - scores.max(axis=-1, keepdims=True))
        prob /= prob.sum(axis=-1, keepdims=True)
        delta = np.einsum("thm,mhd->thd", prob, values).reshape(4, 6)
        expected[0, 3:7] += 0.37 * delta
        # Apple's matrix accelerator and NumPy can round the float32 attention
        # products differently. Text and padding did not enter that operation.
        array = np.asarray(actual)
        np.testing.assert_allclose(array, normalize(expected), atol=1e-3)
        np.testing.assert_allclose(array[0, :3], normalize(h)[0, :3], atol=2e-6)
        np.testing.assert_allclose(array[0, 7:], normalize(h)[0, 7:], atol=2e-6)


if __name__ == "__main__":
    unittest.main()
