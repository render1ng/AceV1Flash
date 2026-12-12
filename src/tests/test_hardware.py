"""Device discovery degrades to unknown facts, never invented GPU free memory."""

import unittest
from unittest.mock import patch

from acemusic.host.hardware import apple_available, detect, nvidia_gpus


class Hardware(unittest.TestCase):
    def test_apple_available_is_explicit_reusable_page_estimate(self):
        text = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               100.
Pages inactive:                           200.
Pages speculative:                         50.
Pages purgeable:                          999.
"""
        self.assertEqual(apple_available(text), 350 * 16384)
        self.assertIsNone(apple_available("unavailable"))

    def test_multiple_gpus_keep_separate_memory_and_unknowns(self):
        gpus = nvidia_gpus("0, NVIDIA A, 24000, 18000\n1, NVIDIA B, N/A, N/A")
        self.assertEqual(gpus[0]["available_bytes"], 18000 * 2**20)
        self.assertIsNone(gpus[1]["total_bytes"])
        self.assertEqual(gpus[1]["name"], "NVIDIA B")
        self.assertEqual(nvidia_gpus("driver not available"), [])

    def test_missing_platform_tools_do_not_block_startup(self):
        with (
            patch("acemusic.host.hardware.platform.system", return_value="Darwin"),
            patch("acemusic.host.hardware.platform.machine", return_value="arm64"),
            patch("acemusic.host.hardware.output", return_value=""),
        ):
            result = detect()
        self.assertIsNone(result["device"])
        self.assertIsNone(result["gpus"][0]["available_bytes"])
        self.assertEqual(result["gpus"][0]["memory_kind"], "Unified memory")


if __name__ == "__main__":
    unittest.main()
