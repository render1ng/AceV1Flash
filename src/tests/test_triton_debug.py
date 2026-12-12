"""The Triton diagnostic switch only changes the environment, and only when asked."""

import os
from unittest.mock import patch
import unittest

from acemusic.host.triton_debug import COMPILE, DEBUG, DUMP, install


class TritonDebug(unittest.TestCase):
    def test_nothing_changes_unless_the_switch_is_set(self):
        with patch.dict(os.environ, {}, clear=True):
            install()
            self.assertNotIn("TRITON_PRINT_AUTOTUNING", os.environ)

    def test_the_switch_asks_triton_to_report_and_to_measure(self):
        with patch.dict(os.environ, {DEBUG: "1"}, clear=True):
            install()
            # Triton prints one block per autotuned kernel.
            self.assertEqual(os.environ["TRITON_PRINT_AUTOTUNING"], "1")
            # fla would otherwise restore tuned configurations and hide the autotune.
            self.assertEqual(os.environ["FLA_CACHE_MODE"], "disabled")
            # No recompilation and no dump unless they are asked for separately.
            self.assertNotIn("TRITON_ALWAYS_COMPILE", os.environ)
            self.assertNotIn("TRITON_KERNEL_DUMP", os.environ)

    def test_a_warm_cache_is_bypassed_only_when_compilation_is_forced(self):
        with patch.dict(os.environ, {DEBUG: "1", COMPILE: "1"}, clear=True):
            install()
            self.assertEqual(os.environ["TRITON_ALWAYS_COMPILE"], "1")

    def test_a_dump_directory_receives_the_generated_kernels(self):
        with patch.dict(os.environ, {DEBUG: "1", DUMP: os.devnull}, clear=True):
            with patch("acemusic.host.triton_debug.os.makedirs") as makedirs:
                install()
            makedirs.assert_called_once_with(os.devnull, exist_ok=True)
            self.assertEqual(os.environ["TRITON_KERNEL_DUMP"], "1")
            self.assertEqual(os.environ["TRITON_DUMP_DIR"], os.devnull)

    def test_values_already_in_the_environment_win(self):
        with patch.dict(os.environ, {DEBUG: "1", "TRITON_PRINT_AUTOTUNING": "0"}, clear=True):
            install()
            self.assertEqual(os.environ["TRITON_PRINT_AUTOTUNING"], "0")


if __name__ == "__main__":
    unittest.main()
