"""Resolve the C++ worker pair without loading models or using a developer's checkout."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from acemusic.backend.cpp import engine


class CppPrograms(unittest.TestCase):
    def test_selects_a_complete_pair_and_respects_explicit_directory(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = root / "repo" / "src" / "cpp" / "build"
            installed = root / "data" / "cpp"
            source.mkdir(parents=True)
            installed.mkdir(parents=True)
            for program in (engine.LM_PROGRAM, engine.AUDIO_PROGRAM):
                (installed / program).touch()
            (source / engine.LM_PROGRAM).touch()

            with (
                patch.object(engine, "REPOSITORY", root / "repo"),
                patch.object(engine, "DATA", root / "data"),
                patch.dict(os.environ, {"ACEMUSIC_CPP_DIR": ""}),
            ):
                self.assertEqual(engine.program_directory(), installed)
                (source / engine.AUDIO_PROGRAM).touch()
                self.assertEqual(engine.program_directory(), source)
                os.environ["ACEMUSIC_CPP_DIR"] = str(installed)
                self.assertEqual(engine.program_directory(), installed)
                (installed / engine.LM_PROGRAM).unlink()
                with self.assertRaisesRegex(FileNotFoundError, "ACEMUSIC_CPP_DIR"):
                    engine.program_directory()
