import unittest

import numpy as np
import pandas as pd

from src.features.extraction import PEAK_COLUMNS, extract_features
from src.features.prepare_gold import grouped_holdout
from src.preprocessing.spectral import common_grid


class FeatureTests(unittest.TestCase):
    def test_derivatives_use_raman_coordinates(self):
        grid = common_grid()
        result = extract_features([grid**2], grid)
        np.testing.assert_allclose(result[0][0], 2 * grid)
        np.testing.assert_allclose(result[1][0], 2)

    def test_peak_descriptor_identifies_a_known_peak(self):
        grid = common_grid()
        peak = np.exp(-0.5 * ((grid - 800) / 10) ** 2)
        _, _, result = extract_features([peak], grid)
        descriptors = dict(zip(PEAK_COLUMNS, result[0]))
        self.assertEqual(descriptors["peak_600_1000_count"], 1)
        self.assertEqual(descriptors["peak_600_1000_position"], 800)
        self.assertAlmostEqual(descriptors["peak_600_1000_prominence"], 1.0)
        self.assertEqual(descriptors["peak_1000_1400_position"], 0)

    def test_holdout_keeps_each_source_in_one_partition(self):
        classes = ("PE", "PP", "PS", "PET")
        targets = pd.Series(np.tile(classes, 10))
        groups = pd.Series(np.repeat(np.arange(10), len(classes)))
        result = grouped_holdout(targets, groups)
        np.testing.assert_array_equal(result, grouped_holdout(targets, groups))
        self.assertTrue(set(groups[result == "train"]).isdisjoint(groups[result == "test"]))
        self.assertEqual(set(targets[result == "train"]), set(classes))
        self.assertEqual(set(targets[result == "test"]), set(classes))
