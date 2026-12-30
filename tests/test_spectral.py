import unittest

import numpy as np

from src.preprocessing.spectral import (
    common_grid,
    interpolate_spectrum,
    normalize_intensity,
    preprocess_spectrum,
)


class SpectralPreprocessingTests(unittest.TestCase):
    def test_fixed_grid(self):
        grid = common_grid()
        self.assertEqual((len(grid), grid[0], grid[-1]), (898, 204, 1998))
        np.testing.assert_array_equal(np.diff(grid), 2)

    def test_interpolation_sorts_pairs(self):
        result = interpolate_spectrum([6, 2, 4], [12, 4, 8], [2, 3, 4, 5, 6])
        np.testing.assert_allclose(result, [4, 6, 8, 10, 12])

    def test_interpolation_rejects_invalid_axes(self):
        cases = (
            ([2, 4, 4], [1, 3, 4], [2, 4]),
            ([2, 4, 6], [1, np.nan, 3], [2, 4]),
            ([2, 4, 6], [1, 2, 3], [1, 4]),
            ([2, 4, 6], [1, 2, 3], [6, 4]),
            ([2, 4, 6], [1, 2], [2, 4]),
        )
        for axis, intensity, grid in cases:
            with self.subTest(axis=axis, intensity=intensity, grid=grid):
                with self.assertRaises(ValueError):
                    interpolate_spectrum(axis, intensity, grid)

    def test_normalizations(self):
        intensity = [1.0, 2.0, 5.0, 9.0]
        vector = normalize_intensity(intensity, "vector")
        snv = normalize_intensity(intensity, "snv")
        self.assertAlmostEqual(np.linalg.norm(vector), 1.0)
        self.assertAlmostEqual(snv.mean(), 0.0)
        self.assertAlmostEqual(snv.std(), 1.0)
        with self.assertRaises(ValueError):
            normalize_intensity([0.0, 0.0])
        with self.assertRaises(ValueError):
            normalize_intensity([2.0, 2.0], "snv")

    def test_baseline_and_smoothing_preserve_synthetic_peak(self):
        grid = common_grid()
        peak_center = 1100
        background = 2 + 0.0006 * (grid - grid[0]) + 0.25 * np.sin(grid / 450)
        peak = 6 * np.exp(-0.5 * ((grid - peak_center) / 14) ** 2)
        noise = np.random.default_rng(42).normal(0, 0.035, grid.size)

        result = preprocess_spectrum(grid, background + peak + noise, grid)
        away_from_peak = np.abs(grid - peak_center) > 70
        baseline_error = result.baseline[away_from_peak] - background[away_from_peak]
        self.assertLess(np.sqrt(np.mean(baseline_error**2)), 0.15)
        self.assertLess(result.smoothed[away_from_peak].std(), result.corrected[away_from_peak].std())
        self.assertLessEqual(abs(grid[result.smoothed.argmax()] - peak_center), 4)
        self.assertGreater(result.smoothed.max(), 5)
        self.assertAlmostEqual(np.linalg.norm(result.normalized), 1.0)


if __name__ == "__main__":
    unittest.main()
