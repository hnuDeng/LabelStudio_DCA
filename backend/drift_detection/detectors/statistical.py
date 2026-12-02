"""Statistical drift detectors."""

from typing import Any, Mapping

import numpy as np
from scipy.stats import chi2_contingency, ks_2samp, wasserstein_distance

from backend.drift_detection.detectors.base import BaseDriftDetector
from backend.drift_detection.models import DriftDetectionResult


def _numeric_data(data: np.ndarray) -> np.ndarray:
    try:
        values = np.asarray(data, dtype=float)
    except (TypeError, ValueError, OverflowError):
        return np.array([])
    if values.ndim != 1:
        return np.array([])
    return values[np.isfinite(values)]


class KSTestDetector(BaseDriftDetector):
    """Two-sample Kolmogorov-Smirnov test for numerical features."""

    def detect(
        self, reference_data: np.ndarray, current_data: np.ndarray, **kwargs: Any
    ) -> DriftDetectionResult:
        reference, current = _numeric_data(reference_data), _numeric_data(current_data)
        details = {
            "method": "ks_test",
            "reference_count": len(reference),
            "current_count": len(current),
        }
        if min(len(reference), len(current)) < 5:
            return DriftDetectionResult.unassessed(
                "At least five finite observations per sample are required", **details
            )

        pooled = np.concatenate((reference, current))
        method = "asymp" if len(np.unique(pooled)) < len(pooled) else "auto"
        statistic, p_value = ks_2samp(reference, current, method=method)
        return DriftDetectionResult(
            has_drift=bool(p_value <= self.threshold),
            drift_score=float(statistic),
            p_value=float(p_value),
            statistic=float(statistic),
            details={"status": "assessed", **details},
        )


class ChiSquareDetector(BaseDriftDetector):
    """Pearson chi-square test for two samples of aligned category counts."""

    def detect_counts(
        self, reference_counts: Mapping[Any, int], current_counts: Mapping[Any, int]
    ) -> DriftDetectionResult:
        categories = sorted(reference_counts.keys() | current_counts.keys())
        result = self.detect(
            np.array([reference_counts.get(category, 0) for category in categories]),
            np.array([current_counts.get(category, 0) for category in categories]),
        )
        result.details.update(
            baseline_distribution=dict(reference_counts),
            current_distribution=dict(current_counts),
            labels=categories,
        )
        return result

    def detect(
        self, reference_data: np.ndarray, current_data: np.ndarray, **kwargs: Any
    ) -> DriftDetectionResult:
        details = {"method": "chi_square"}
        try:
            table = np.asarray([reference_data, current_data], dtype=float)
        except (TypeError, ValueError, OverflowError):
            return DriftDetectionResult.unassessed("Expected aligned category counts", **details)
        if (
            table.ndim != 2
            or not np.isfinite(table).all()
            or np.any(table < 0)
            or np.any(table != np.floor(table))
        ):
            return DriftDetectionResult.unassessed(
                "Expected aligned, nonnegative integer category counts", **details
            )

        totals = table.sum(axis=1)
        details.update(reference_count=int(totals[0]), current_count=int(totals[1]))
        if not np.all(totals):
            return DriftDetectionResult.unassessed("Both samples need category data", **details)

        table = table[:, np.any(table > 0, axis=0)]
        if table.shape[1] < 2:
            return DriftDetectionResult.unassessed("Only one observed category", **details)

        statistic, p_value, _, expected = chi2_contingency(table, correction=False)
        if np.any(expected < 5):
            return DriftDetectionResult.unassessed(
                "Expected category counts below five", **details
            )

        proportions = table / totals[:, None]
        variation = min(float(np.abs(proportions[0] - proportions[1]).sum() / 2), 1.0)
        return DriftDetectionResult(
            has_drift=bool(p_value <= self.threshold),
            drift_score=variation,
            p_value=float(p_value),
            statistic=float(statistic),
            details={"status": "assessed", **details},
        )


class WassersteinDetector(BaseDriftDetector):
    """Empirical Wasserstein distance with a threshold in the feature's units."""

    def detect(
        self, reference_data: np.ndarray, current_data: np.ndarray, **kwargs: Any
    ) -> DriftDetectionResult:
        reference, current = _numeric_data(reference_data), _numeric_data(current_data)
        details = {
            "method": "wasserstein",
            "reference_count": len(reference),
            "current_count": len(current),
        }
        if not len(reference) or not len(current):
            return DriftDetectionResult.unassessed(
                "Both samples need finite observations", **details
            )

        distance = float(wasserstein_distance(reference, current))
        if not np.isfinite(distance):
            return DriftDetectionResult.unassessed("Distance exceeds the numerical range", **details)
        return DriftDetectionResult(
            has_drift=distance > self.threshold,
            drift_score=distance / (1 + distance),
            statistic=distance,
            details={"status": "assessed", **details},
        )
