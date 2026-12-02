import tests

"""
Tests for Drift Detection module.
"""

import unittest
import numpy as np

from backend.drift_detection.detectors.statistical import (
    KSTestDetector,
    ChiSquareDetector,
    WassersteinDetector,
)
from backend.drift_detection.detectors.feature_drift import FeatureDriftDetector
from backend.drift_detection.detectors.label_drift import LabelDriftDetector


class TestKSTestDetector(unittest.TestCase):
    """Tests for KS Test Detector."""

    def setUp(self):
        self.detector = KSTestDetector(threshold=0.05)

    def test_no_drift(self):
        """Test detection with no drift."""
        rng = np.random.default_rng(42)
        baseline = rng.normal(0, 1, 1000)
        current = rng.normal(0, 1, 1000)

        result = self.detector.detect(baseline, current)

        self.assertFalse(result.has_drift)
        self.assertLess(result.drift_score, 0.3)

    def test_with_drift(self):
        """Test detection with drift."""
        rng = np.random.default_rng(42)
        baseline = rng.normal(0, 1, 1000)
        current = rng.normal(3, 1, 1000)

        result = self.detector.detect(baseline, current)

        self.assertTrue(result.has_drift)
        self.assertGreater(result.drift_score, 0.5)


    def test_equal_means_can_have_different_distributions(self):
        result = self.detector.detect(np.tile([-2, 2], 25), np.zeros(50))

        self.assertTrue(result.has_drift)
        self.assertAlmostEqual(result.statistic, 0.5)
        self.assertLess(result.p_value, 0.001)

    def test_single_observation_has_no_p_value(self):
        result = self.detector.detect(np.array([0]), np.arange(10))

        self.assertIsNone(result.p_value)
        self.assertEqual(result.details.get("status"), "insufficient")


class TestChiSquareDetector(unittest.TestCase):
    def test_sample_size_difference_does_not_change_proportions(self):
        result = ChiSquareDetector().detect(np.array([25, 25, 0]), np.array([50, 50, 0]))

        self.assertFalse(result.has_drift)
        self.assertEqual(result.statistic, 0.0)
        self.assertEqual(result.p_value, 1.0)

    def test_small_expected_count_has_no_p_value(self):
        result = ChiSquareDetector().detect(np.array([20, 0]), np.array([19, 1]))

        self.assertIsNone(result.p_value)
        self.assertEqual(result.details.get("status"), "insufficient")


class TestWassersteinDetector(unittest.TestCase):
    """Tests for Wasserstein Detector."""

    def setUp(self):
        self.detector = WassersteinDetector(threshold=0.05)

    def test_no_drift(self):
        """Test detection with no drift."""
        rng = np.random.default_rng(0)
        baseline = rng.normal(0, 1, 10000)
        current = rng.normal(0, 1, 10000)

        result = self.detector.detect(baseline, current)

        self.assertFalse(result.has_drift)

    def test_with_drift(self):
        """Test detection with drift."""
        rng = np.random.default_rng(42)
        baseline = rng.normal(0, 1, 1000)
        current = rng.normal(3, 1, 1000)

        result = self.detector.detect(baseline, current)

        self.assertTrue(result.has_drift)


    def test_distance_measures_distribution_shape_without_a_p_value(self):
        result = self.detector.detect(np.tile([-2, 2], 25), np.zeros(50))

        self.assertTrue(result.has_drift)
        self.assertEqual(result.statistic, 2.0)
        self.assertIsNone(result.p_value)


class TestFeatureDriftDetector(unittest.TestCase):
    """Tests for Feature Drift Detector."""

    def setUp(self):
        self.detector = FeatureDriftDetector(threshold=0.05)

    def test_detect_feature_drift(self):
        """Test feature drift detection."""
        baseline_tasks = [
            {'data': {'feature1': i, 'feature2': i * 2}}
            for i in range(100)
        ]

        current_tasks = [
            {'data': {'feature1': i + 10, 'feature2': i * 2 + 20}}
            for i in range(100)
        ]

        results, score, level = self.detector.detect(baseline_tasks, current_tasks)

        self.assertIn('feature1', results)
        self.assertIn('feature2', results)
        self.assertGreater(score, 0)


    def test_category_comparison_uses_original_values(self):
        baseline = [{"data": {"category": value}} for value in ["a"] * 20 + ["b"] * 20]
        current = [{"data": {"category": value}} for value in ["b"] * 20 + ["c"] * 20]

        results, _, _ = self.detector.detect(baseline, current)

        self.assertTrue(results["category"].has_drift)
        self.assertEqual(results["category"].details.get("baseline_distribution"), {"a": 20, "b": 20})
        self.assertAlmostEqual(results["category"].statistic, 40.0)

    def test_requested_wasserstein_method_is_used_for_numerical_features(self):
        baseline = [{"data": {"feature": value}} for value in [-2, 2] * 5]
        current = [{"data": {"feature": 0}} for _ in range(10)]

        results, _, _ = FeatureDriftDetector(method="wasserstein").detect(baseline, current)

        self.assertEqual(results["feature"].statistic, 2.0)
        self.assertIsNone(results["feature"].p_value)

    def test_wasserstein_distance_cutoff_does_not_change_categorical_significance(self):
        tasks = [{"data": {"category": value}} for value in ["a", "b"] * 20]
        detector = FeatureDriftDetector(method="wasserstein", threshold=2.0)

        results, _, _ = detector.detect(tasks, tasks)

        self.assertFalse(results["category"].has_drift)

    def test_extracted_numeric_features_support_numpy_statistics(self):
        tasks = [{"data": {"feature": value}} for value in [1, 3]]

        features = self.detector.extract_features(tasks)

        self.assertTrue(np.isfinite(features["feature"]).all())


class TestLabelDriftDetector(unittest.TestCase):
    """Tests for Label Drift Detector."""

    def setUp(self):
        self.detector = LabelDriftDetector(threshold=0.05)

    def test_no_label_drift(self):
        """Test with no label drift."""
        baseline = [
            {'result': [{'value': {'choices': ['positive']}}]}
            for _ in range(50)
        ] + [
            {'result': [{'value': {'choices': ['negative']}}]}
            for _ in range(50)
        ]

        current = [
            {'result': [{'value': {'choices': ['positive']}}]}
            for _ in range(48)
        ] + [
            {'result': [{'value': {'choices': ['negative']}}]}
            for _ in range(52)
        ]

        result = self.detector.detect(baseline, current)

        self.assertFalse(result.has_drift)

    def test_with_label_drift(self):
        """Test with label drift."""
        baseline = [
            {'result': [{'value': {'choices': ['positive']}}]}
            for _ in range(80)
        ] + [
            {'result': [{'value': {'choices': ['negative']}}]}
            for _ in range(20)
        ]

        current = [
            {'result': [{'value': {'choices': ['positive']}}]}
            for _ in range(20)
        ] + [
            {'result': [{'value': {'choices': ['negative']}}]}
            for _ in range(80)
        ]

        result = self.detector.detect(baseline, current)

        self.assertTrue(result.has_drift)
        self.assertGreater(result.drift_score, 0.5)
        self.assertAlmostEqual(result.statistic, 72.0)


if __name__ == '__main__':
    unittest.main()
