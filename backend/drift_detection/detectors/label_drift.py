"""
Label drift detector.
"""

from collections import Counter
from typing import Any, Dict, List

from backend.drift_detection.detectors.statistical import ChiSquareDetector
from backend.drift_detection.models import DriftDetectionResult


class LabelDriftDetector:
    """
    Detector for label drift.

    Analyzes changes in annotation label distributions over time.
    """

    def __init__(self, threshold: float = 0.05):
        """
        Initialize label drift detector.

        Args:
            threshold: Significance threshold
        """
        self.threshold = threshold
        self.detector = ChiSquareDetector(threshold)

    def extract_labels(self, annotations: List[Dict[str, Any]]) -> Dict[str, int]:
        """
        Extract label distribution from annotations.

        Args:
            annotations: List of annotations

        Returns:
            Dictionary mapping label to count
        """
        label_counts = Counter()

        for ann in annotations:
            result = ann.get("result", [])
            for item in result:
                value = item.get("value", {})

                if "choices" in value:
                    choices = value["choices"]
                    if isinstance(choices, list):
                        for choice in choices:
                            label_counts[choice] += 1
                    elif isinstance(choices, dict):
                        for choice in choices:
                            label_counts[choice] += 1

                if "labels" in value:
                    labels = value["labels"]
                    if isinstance(labels, list):
                        for label in labels:
                            label_counts[label] += 1

        return dict(label_counts)

    def detect(
        self,
        baseline_annotations: List[Dict[str, Any]],
        current_annotations: List[Dict[str, Any]],
    ) -> DriftDetectionResult:
        """
        Detect label drift.

        Args:
            baseline_annotations: Baseline annotations
            current_annotations: Current annotations

        Returns:
            DriftDetectionResult
        """
        return self.detect_distributions(
            self.extract_labels(baseline_annotations),
            self.extract_labels(current_annotations),
        )

    def detect_distributions(
        self, baseline: Dict[str, int], current: Dict[str, int]
    ) -> DriftDetectionResult:
        """Compare label counts without expanding them into annotations."""
        result = self.detector.detect_counts(baseline, current)
        if not baseline or not current:
            result.details["message"] = "Insufficient label data"
        return result
