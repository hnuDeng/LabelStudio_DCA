"""
Feature drift detector.
"""

import math
from collections import Counter, defaultdict
from typing import Any, Collection, Dict, List, Tuple

import numpy as np

from backend.drift_detection.detectors.statistical import (
    ChiSquareDetector,
    KSTestDetector,
    WassersteinDetector,
)
from backend.drift_detection.models import DriftDetectionResult


class FeatureDriftDetector:
    """
    Detector for feature drift.

    Analyzes changes in task data features over time.
    """

    def __init__(self, threshold: float = 0.05, method: str = "ks_test"):
        """
        Initialize feature drift detector.

        Args:
            threshold: Significance level for KS and chi-square, or distance
                cutoff in feature units for Wasserstein. Categorical features
                use chi-square with its default level in Wasserstein mode.
            method: Detection method ('ks_test', 'chi_square', 'wasserstein')
        """
        self.threshold = threshold
        self.method = method

        self.categorical_detector = (
            ChiSquareDetector() if method == "wasserstein" else ChiSquareDetector(threshold)
        )
        self.detector = {
            "ks_test": KSTestDetector,
            "chi_square": ChiSquareDetector,
            "wasserstein": WassersteinDetector,
        }.get(method, KSTestDetector)(threshold)

    def extract_features(self, tasks: List[Dict[str, Any]]) -> Dict[str, np.ndarray]:
        """
        Extract features from tasks.

        Args:
            tasks: List of task data

        Returns:
            Dictionary mapping feature name to values
        """
        features = defaultdict(list)

        for task in tasks:
            data = task.get("data") or {}
            for key, value in data.items():
                if isinstance(value, str) or (
                    isinstance(value, (int, float)) and math.isfinite(value)
                ):
                    features[key].append(value)

        return {
            name: np.array(values, dtype=object if self.feature_kind(values) == "mixed" else None)
            for name, values in features.items()
        }

    @staticmethod
    def feature_kind(values: Collection[Any]) -> str:
        strings = sum(isinstance(value, str) for value in values)
        if not strings:
            return "numerical"
        return "categorical" if strings == len(values) else "mixed"

    def detect(
        self, baseline_tasks: List[Dict[str, Any]], current_tasks: List[Dict[str, Any]]
    ) -> Tuple[Dict[str, DriftDetectionResult], float, str]:
        """
        Detect feature drift.

        Args:
            baseline_tasks: Baseline task data
            current_tasks: Current task data

        Returns:
            Tuple of (feature results, overall score, drift level)
        """
        return self.compare_features(
            self.extract_features(baseline_tasks), self.extract_features(current_tasks)
        )

    def compare_features(
        self,
        baseline_features: Dict[str, np.ndarray],
        current_features: Dict[str, np.ndarray],
    ) -> Tuple[Dict[str, DriftDetectionResult], float, str]:
        """Compare extracted features from two samples."""
        results = {}
        for name in sorted(baseline_features.keys() | current_features.keys()):
            baseline = baseline_features.get(name, np.array([]))
            current = current_features.get(name, np.array([]))
            baseline_kind = self.feature_kind(baseline)
            details = {"reference_count": len(baseline), "current_count": len(current)}
            if not len(baseline) or not len(current):
                result = DriftDetectionResult.unassessed(
                    "Both samples need feature observations", **details
                )
            elif baseline_kind == "mixed" or baseline_kind != self.feature_kind(current):
                result = DriftDetectionResult.unassessed(
                    "Feature types must be consistent across both samples", **details
                )
            elif baseline_kind == "categorical" or isinstance(self.detector, ChiSquareDetector):
                result = self.categorical_detector.detect_counts(Counter(baseline), Counter(current))
            else:
                result = self.detector.detect(baseline, current)
            results[name] = result

        # Compute overall drift
        scores = [r.drift_score for r in results.values() if r.details["status"] == "assessed"]
        avg_score = float(np.mean(scores)) if scores else 0.0

        # Determine drift level
        if avg_score < 0.1:
            level = "none"
        elif avg_score < 0.3:
            level = "low"
        elif avg_score < 0.5:
            level = "medium"
        elif avg_score < 0.7:
            level = "high"
        else:
            level = "critical"

        return results, avg_score, level
