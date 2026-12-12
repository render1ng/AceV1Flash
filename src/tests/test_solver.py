"""Check the DiT flow integrator."""

import unittest

from acemusic.solver import ab3, ab_weights


class SolverTests(unittest.TestCase):
    def test_uniform_ab3_coefficients(self):
        for actual, wanted in zip(ab_weights([0.5, 0.6, 0.7], 0.5, 0.4), [23 / 12, -16 / 12, 5 / 12], strict=True):
            self.assertAlmostEqual(actual, wanted)

    def test_shifted_grid_uses_sixteen_calls(self):
        calls = []
        grid = [3 * u / (1 + 2 * u) for u in (1 - k / 15 for k in range(16))]

        def velocity(_state, time, index, midpoint):
            calls.append((time, index, midpoint))
            return 2 * time + 1

        result = ab3(0, grid, velocity, lambda state, value, h: state - value * h)
        self.assertAlmostEqual(result, -2)
        self.assertEqual(len(calls), 16)
        self.assertEqual(sum(midpoint for _, _, midpoint in calls), 1)
