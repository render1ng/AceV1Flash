"""Protect sample alignment, short tails and retake immutability."""

import unittest

import numpy as np

from acemusic.timeline import CODEC_TAIL, SAMPLES_PER_FRAME, Timeline


def render(window, value, overlap):
    """Use deterministic dummy samples to assert exact timeline boundaries."""
    length = window.end - window.start
    latent = np.full((length, 128), value, np.float32)
    latent[: window.locked] = overlap[: window.locked]
    pcm = np.full((length * SAMPLES_PER_FRAME - CODEC_TAIL, 2), value, np.float32)
    return latent, pcm


class TimelineTests(unittest.TestCase):
    def test_fixed_windows_preserve_hop_and_trim_tail(self):
        flow = Timeline(16, fixed_window=True)
        self.assertIsNone(flow.next_window(766, False))
        position = 0
        for available, closed, expected in (
            (768, False, (0, 768)),
            (1280, False, (512, 1280)),
            (1301, True, (1024, 1301)),
        ):
            window = flow.next_window(available, closed)
            self.assertEqual((window.start, window.end), expected)
            start, pcm = flow.accept(window, *render(window, 1, flow.reference(window)))
            self.assertEqual(start, position)
            position += len(pcm)
        self.assertEqual(position, 1301 * SAMPLES_PER_FRAME - CODEC_TAIL)
        self.assertEqual(len(flow.pending), 0)

    def test_bridge_blends_all_256_frames_while_dit_rewrites_only_16(self):
        flow = Timeline(redo=16, fixed_window=True)
        first = flow.next_window(768, closed=False)
        latent, _ = render(first, 0, flow.reference(first))
        pcm = np.zeros((768 * SAMPLES_PER_FRAME, 2), np.float32)
        _, published = flow.accept(first, latent, pcm, codec_tail=0)
        self.assertEqual(len(published), 512 * SAMPLES_PER_FRAME)

        window = flow.next_window(900, closed=True)
        self.assertEqual((window.start, window.locked, window.redo), (512, 240, 16))
        latent, _ = render(window, 1, flow.reference(window))
        pcm = np.ones(((window.end - window.start) * SAMPLES_PER_FRAME, 2), np.float32)
        start, published = flow.accept(window, latent, pcm, codec_tail=0)
        self.assertEqual(start, 512 * SAMPLES_PER_FRAME)
        fade = np.linspace(0, 1, 256 * SAMPLES_PER_FRAME, dtype=np.float32)
        np.testing.assert_array_equal(published[: len(fade), 0], fade)
        self.assertTrue(np.all(published[len(fade) :] == 1))
        self.assertEqual(flow.committed, 900 * SAMPLES_PER_FRAME)

    def test_live_sequence_and_finish(self):
        flow = Timeline(16)
        emitted = []
        for available, expected in [(256, (0, 256)), (768, (0, 768)), (1280, (512, 1280))]:
            window = flow.next_window(available, False)
            self.assertEqual((window.start, window.end), expected)
            index, audio = flow.accept(window, *render(window, len(emitted) + 1, flow.reference(window)))
            self.assertEqual(index, sum(len(chunk) for chunk in emitted))
            emitted.append(audio)
        index, tail = flow.finish()
        self.assertEqual(index, sum(len(chunk) for chunk in emitted))
        self.assertEqual(index + len(tail), 1280 * SAMPLES_PER_FRAME - CODEC_TAIL)
        self.assertEqual(emitted[1][0, 0], 1)
        self.assertEqual(emitted[1][-1, 0], 2)

    def test_terminal_odd_frame_and_retake(self):
        flow = Timeline(32)
        self.assertIsNone(flow.next_window(199, False))
        window = flow.next_window(199, True)
        _, audio = flow.accept(window, *render(window, 1, flow.reference(window)))
        self.assertEqual(len(audio), 199 * SAMPLES_PER_FRAME - CODEC_TAIL)
        branch = flow.fork(100, audio)
        self.assertEqual(len(branch.pending), len(audio) - 100 * SAMPLES_PER_FRAME)
        new = branch.next_window(230, True)
        self.assertEqual((new.start, new.overlap, new.locked), (0, 100, 100))
        index, replacement = branch.accept(new, *render(new, 3, branch.reference(new)))
        self.assertEqual(index, 100 * SAMPLES_PER_FRAME)
        self.assertEqual(replacement[0, 0], 1)
        self.assertEqual(replacement[-1, 0], 3)
        self.assertEqual(index + len(replacement), 230 * SAMPLES_PER_FRAME - CODEC_TAIL)
        self.assertTrue(np.all(audio[:index] == 1))
