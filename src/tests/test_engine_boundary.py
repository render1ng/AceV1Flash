"""Check ownership and recovery without loading model weights."""

import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from acemusic.engine import Computation
from acemusic.options import validate_options


class EngineBoundary(unittest.TestCase):
    def test_measurements_are_forwarded_without_changing_computation(self):
        with tempfile.TemporaryDirectory() as directory:
            facts = []
            computation = Computation(
                Path(directory),
                validate_options({"caption": "Test"}),
                "a" * 32,
                "b" * 32,
                facts.append,
            )
            computation.state = {"stage": "music", "ids": [1, 2], "music_tokens": [1, 2]}
            computation.emit("lm_progress", stage="music", tokens=2, seconds=0.5)
            self.assertEqual(computation.state, {"stage": "music", "ids": [1, 2], "music_tokens": [1, 2]})
            self.assertEqual(facts[-1]["kind"], "progress")
            self.assertEqual(facts[-1]["data"]["tokens"], 2)
            self.assertEqual(facts[-1]["data"]["seconds"], 0.5)
            self.assertIn("elapsed", facts[-1]["data"])

    def test_checkpoint_has_computation_only_and_no_python_event_log(self):
        with tempfile.TemporaryDirectory() as directory:
            facts = []
            root = Path(directory)
            computation = Computation(
                root,
                validate_options({"caption": "Test"}),
                "a" * 32,
                "b" * 32,
                facts.append,
            )
            computation.emit("status", status="running")
            computation.state = {"stage": "music", "ids": [], "music_tokens": []}
            computation.status = "paused"
            computation.save()
            with np.load(computation.checkpoint, allow_pickle=False) as saved:
                metadata = json.loads(saved["metadata"].item())
            self.assertNotIn("status", metadata)
            self.assertFalse((computation.directory / "events.jsonl").exists())
            self.assertFalse((computation.directory / "state.npz").exists())
            self.assertEqual([fact["kind"] for fact in facts], ["started", "checkpoint", "finished"])
            self.assertEqual([fact["sequence"] for fact in facts], [1, 2, 3])
            self.assertEqual(metadata["attempt"], "b" * 32)

    def test_restore_reports_inconsistent_audio_without_trimming_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = Computation(
                root,
                validate_options({"caption": "Test"}),
                "a" * 32,
                "b" * 32,
                lambda _: None,
            )
            original.state = {"stage": "plan", "ids": []}
            original.save()
            original.pcm.write_bytes(b"\0" * 16)
            resumed = Computation(root, original.options, original.id, "c" * 32, lambda _: None)
            with self.assertRaisesRegex(ValueError, "stored PCM length does not match the saved cursor"):
                resumed.load(original.checkpoint.name)
            self.assertEqual(resumed.pcm.read_bytes(), b"\0" * 16)
            self.assertEqual(resumed.checkpoint.name, "compute-" + "c" * 32 + ".npz")

    def test_legacy_checkpoint_uses_original_restore_validation(self):
        from acemusic.session import Session

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = Session(root, validate_options({"caption": "Legacy"}))
            original.state = {"stage": "plan", "ids": []}
            original.status = "paused"
            original.emit("status", status="paused", samples=0)
            original.save()
            before = {path.name: path.read_bytes() for path in original.directory.iterdir()}
            computation = Computation(root, original.options, original.id, "b" * 32, lambda _: None)
            computation.load("state.npz")
            self.assertEqual(computation.state, original.state)
            self.assertEqual(
                before,
                {path.name: path.read_bytes() for path in original.directory.iterdir()},
            )
            original.pcm.write_bytes(b"\0" * 16)
            for restore in (
                lambda: Session.restore(root, original.id),
                lambda: computation.load("state.npz"),
            ):
                with self.assertRaisesRegex(ValueError, "stored PCM length does not match the saved cursor"):
                    restore()

    def test_engine_does_not_import_the_python_business_service(self):
        import ast
        import acemusic.engine as engine

        tree = ast.parse(Path(engine.__file__).read_text())
        forbidden = {"workbench", "server", "settings", "prompts"}
        imports = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertFalse(imports & forbidden)


if __name__ == "__main__":
    unittest.main()
