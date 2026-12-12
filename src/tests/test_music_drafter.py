"""Offline setup and vocabulary checks for the optional vLLM drafter."""

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from acemusic.backend.pytorch.lm_reduce_drafter import prepare, reduce_drafter


def entry(path):
    data = path.read_bytes()
    return {"bytes": len(data), "digest": hashlib.sha256(data).hexdigest()}


@unittest.skipUnless(importlib.util.find_spec("torch"), "the vLLM environment provides torch")
class MusicDrafterTests(unittest.TestCase):
    def test_prepare_reuse_and_repair_for_each_precision(self):
        import torch
        from safetensors.torch import load_file, save_file
        from tokenizers import Tokenizer
        from tokenizers.models import WordLevel
        from transformers import PreTrainedTokenizerFast

        table = torch.arange(12, dtype=torch.bfloat16).reshape(4, 3)
        bias_name = "markov_head.markov_w2.weight"
        bias = torch.arange(8).reshape(4, 2)
        state = {
            "embed_tokens.weight": table.clone(),
            "lm_head.weight": table.clone(),
            bias_name: bias,
            "backbone.weight": torch.ones(1),
        }
        for name, bits in (("lm", 16), ("lm-int8", 8), ("lm-int4", 4)):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                target, source = root / name, root / "drafter"
                target.mkdir()
                source.mkdir()
                vocab = {"hello": 0, "world": 1, "<|endoftext|>": 2, "<|music|>": 3}
                tokenizer = PreTrainedTokenizerFast(tokenizer_object=Tokenizer(WordLevel(vocab)))
                tokenizer.save_pretrained(target)
                # Released INT4/8 targets keep their input embedding in BF16.
                lm = {"model.language_model.embed_tokens.weight": table}
                if bits < 16:
                    lm["model.layers.0.mlp.up_proj.weight_packed"] = torch.ones(2, dtype=torch.int32)
                save_file(lm, target / "model.safetensors")
                save_file(state, source / "model.safetensors")
                (source / "config.json").write_text('{"vocab_size":4}')

                # Independent reference for all tensor rows, including the ID mapping.
                reference = root / "reference"
                reference.mkdir()
                expected = {
                    "lm_head.weight": table[2:],
                    bias_name: bias[2:],
                    "d2t": torch.tensor([2, 2]),
                    "backbone.weight": state["backbone.weight"],
                }
                save_file(expected, reference / "model.safetensors", metadata={"format": "pt"})
                (reference / "config.json").write_bytes(b'{\n  "vocab_size": 4,\n  "draft_vocab_size": 2\n}')
                (target / "config.json").write_text("{}")
                # Real training checkpoints also hold one optimizer shard per rank.
                (source / "training_state.rank0.pt").write_bytes(b"training only")
                direct = root / "direct"
                reduce_drafter(source, target, direct)
                self.assertEqual({p.name for p in direct.iterdir()}, {"config.json", "model.safetensors"})

                cache = prepare(source, target)
                actual = load_file(cache / "model.safetensors")
                self.assertEqual(actual.keys(), expected.keys())
                for key, tensor in expected.items():
                    self.assertTrue(torch.equal(actual[key], tensor), key)
                self.assertEqual(entry(cache / "config.json"), entry(reference / "config.json"))
                with patch("acemusic.backend.pytorch.lm_reduce_drafter.reduce_drafter") as convert:
                    prepare(source, target)
                    convert.assert_not_called()

                (cache / "model.safetensors").write_bytes(b"interrupted")
                prepare(source, target)
                self.assertEqual(entry(cache / "model.safetensors"), entry(reference / "model.safetensors"))

                # A mismatched target must fail before replacing the previous usable cache.
                lm["model.language_model.embed_tokens.weight"] = table + 1
                save_file(lm, target / "model.safetensors")
                with self.assertRaisesRegex(ValueError, "differs from the target"):
                    prepare(source, target)
                self.assertEqual(entry(cache / "model.safetensors"), entry(reference / "model.safetensors"))

    def test_an_fp8_drafter_keeps_its_quantized_layers(self):
        import json

        import torch
        from safetensors.torch import load_file, save_file
        from tokenizers import Tokenizer
        from tokenizers.models import WordLevel
        from transformers import PreTrainedTokenizerFast

        # drafter-fp8 and drafter-mxfp8: the table, the head and the Markov bias stay BF16,
        # the backbone is FP8 with its scales, and the config names the quantization.
        table = torch.arange(12, dtype=torch.bfloat16).reshape(4, 3)
        quantized = torch.tensor([0.5, -1.0, 2.0]).to(torch.float8_e4m3fn)
        scale = torch.tensor([0.25], dtype=torch.float32)
        state = {
            "embed_tokens.weight": table.clone(),
            "lm_head.weight": table.clone(),
            "markov_head.markov_w2.weight": torch.arange(8, dtype=torch.bfloat16).reshape(4, 2),
            "layers.0.mlp.up_proj.weight": quantized,
            "layers.0.mlp.up_proj.weight_scale": scale,
        }
        quantization = {"format": "float-quantized", "ignore": ["lm_head"]}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target, source = root / "lm-fp8", root / "drafter-fp8"
            target.mkdir()
            source.mkdir()
            vocab = {"hello": 0, "world": 1, "<|endoftext|>": 2, "<|music|>": 3}
            PreTrainedTokenizerFast(tokenizer_object=Tokenizer(WordLevel(vocab))).save_pretrained(target)
            save_file({"model.language_model.embed_tokens.weight": table}, target / "model.safetensors")
            (target / "config.json").write_text("{}")
            save_file(state, source / "model.safetensors")
            (source / "config.json").write_text(json.dumps({"vocab_size": 4, "quantization_config": quantization}))

            cache = prepare(source, target)
            actual = load_file(cache / "model.safetensors")
            self.assertEqual(actual["layers.0.mlp.up_proj.weight"].dtype, torch.float8_e4m3fn)
            self.assertTrue(torch.equal(actual["layers.0.mlp.up_proj.weight"].view(torch.uint8), quantized.view(torch.uint8)))
            self.assertTrue(torch.equal(actual["layers.0.mlp.up_proj.weight_scale"], scale))
            self.assertTrue(torch.equal(actual["lm_head.weight"], table[2:]))
            self.assertNotIn("embed_tokens.weight", actual)
            config = json.loads((cache / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(config["quantization_config"], quantization)
            self.assertEqual(config["draft_vocab_size"], 2)
