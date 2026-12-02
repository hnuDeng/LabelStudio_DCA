"""
Drift Detection API interfaces.
"""

import logging
from typing import Any, Dict, List, Optional
from datetime import datetime, timedelta

import numpy as np

from backend.drift_detection.models import (
    DriftBaseline,
    DriftReport,
    DriftAlert,
    DriftMonitorConfig,
    DriftDetectionResult,
    DriftLevel,
    AlertType,
    AlertStatus,
)
from backend.drift_detection.detectors import (
    FeatureDriftDetector,
    LabelDriftDetector,
)

logger = logging.getLogger(__name__)


def _result_details(result: DriftDetectionResult) -> Dict[str, Any]:
    values = result.to_dict()
    details = values.pop("details")
    return {**details, **values}


class DriftDetectionAPI:
    """
    API interface for Drift Detection module.
    """

    def __init__(self):
        """Initialize API and load from DB."""
        self.baselines: Dict[int, DriftBaseline] = {}
        self.reports: Dict[int, DriftReport] = {}
        self.alerts: Dict[int, DriftAlert] = {}
        self.configs: Dict[int, DriftMonitorConfig] = {}
        self._next_report_id = 1
        self._next_alert_id = 1

        # Load from DB
        from backend.database import SessionLocal, DBDriftBaseline
        with SessionLocal() as db:
            db_baselines = db.query(DBDriftBaseline).all()
            for dbb in db_baselines:
                feature_statistics = {}
                feature_observations = {}
                for name, stored in (dbb.feature_statistics or {}).items():
                    if isinstance(stored, dict):
                        summary = dict(stored)
                        observations = summary.pop("observations", None)
                        if isinstance(observations, list):
                            feature_observations[name] = observations
                        feature_statistics[name] = summary
                baseline = DriftBaseline(
                    id=dbb.id,
                    project_id=dbb.project_id,
                    name=dbb.name,
                    description="",
                    feature_statistics=feature_statistics,
                    feature_observations=feature_observations,
                    label_distribution=dbb.label_distribution or {},
                    sample_count=dbb.sample_count,
                    created_by=None,
                )
                self.baselines[baseline.id] = baseline

    def create_baseline(
        self,
        project_id: int,
        name: str,
        tasks: List[Dict[str, Any]],
        annotations: List[Dict[str, Any]],
        description: str = "",
        user_id: Optional[int] = None,
    ) -> DriftBaseline:
        """Create a drift baseline."""
        # Compute feature statistics
        feature_detector = FeatureDriftDetector()
        features = feature_detector.extract_features(tasks)

        feature_statistics = {}
        feature_observations = {}
        for feature_name, values in features.items():
            feature_observations[feature_name] = values.tolist()
            kind = feature_detector.feature_kind(values)
            if kind == "numerical":
                numeric = values.astype(float)
                with np.errstate(over="ignore", invalid="ignore"):
                    summary = {
                        "mean": float(np.mean(numeric)),
                        "std": float(np.std(numeric)),
                        "min": float(np.min(numeric)),
                        "max": float(np.max(numeric)),
                    }
                feature_statistics[feature_name] = {
                    key: value if np.isfinite(value) else None for key, value in summary.items()
                }
            else:
                feature_statistics[feature_name] = {"kind": kind}

        # Compute label distribution
        label_detector = LabelDriftDetector()
        label_distribution = label_detector.extract_labels(annotations)

        # Persist to DB
        from backend.database import SessionLocal, DBDriftBaseline
        with SessionLocal() as db:
            db_baseline = DBDriftBaseline(
                project_id=project_id,
                name=name,
                feature_statistics={
                    feature_name: {**summary, "observations": feature_observations[feature_name]}
                    for feature_name, summary in feature_statistics.items()
                },
                label_distribution=label_distribution,
                sample_count=len(tasks),
            )
            db.add(db_baseline)
            db.flush()
            baseline_id = db_baseline.id
            db.commit()

        baseline = DriftBaseline(
            id=baseline_id,
            project_id=project_id,
            name=name,
            description=description,
            feature_statistics=feature_statistics,
            feature_observations=feature_observations,
            label_distribution=label_distribution,
            sample_count=len(tasks),
            created_by=user_id,
        )
        self.baselines[baseline.id] = baseline

        logger.info(f"Created drift baseline {baseline.id} for project {project_id}")

        return baseline

    def get_baseline(self, baseline_id: int) -> Optional[DriftBaseline]:
        """Get baseline by ID."""
        return self.baselines.get(baseline_id)

    def list_baselines(self, project_id: Optional[int] = None) -> List[DriftBaseline]:
        """List baselines."""
        baselines = list(self.baselines.values())

        if project_id is not None:
            baselines = [b for b in baselines if b.project_id == project_id]

        return baselines

    def run_detection(
        self,
        project_id: int,
        baseline_id: int,
        current_tasks: List[Dict[str, Any]],
        current_annotations: List[Dict[str, Any]],
        window_hours: int = 24,
    ) -> Optional[DriftReport]:
        """
        Run drift detection.

        Args:
            project_id: Project ID
            baseline_id: Baseline ID
            current_tasks: Current task data
            current_annotations: Current annotation data
            window_hours: Time window in hours

        Returns:
            DriftReport or None
        """
        baseline = self.baselines.get(baseline_id)
        if baseline is None or baseline.project_id != project_id:
            logger.error("Baseline %s not found for project %s", baseline_id, project_id)
            return None

        # Detect feature drift
        feature_detector = FeatureDriftDetector()

        baseline_features = {
            name: np.array(observations, dtype=object)
            for name, observations in baseline.feature_observations.items()
        }
        current_features = feature_detector.extract_features(current_tasks)
        feature_results, feature_score, _ = feature_detector.compare_features(
            baseline_features, current_features
        )
        for name in sorted(baseline.feature_statistics.keys() - baseline_features.keys()):
            feature_results[name] = DriftDetectionResult.unassessed(
                "Baseline contains summary statistics without feature observations",
                status="unavailable",
                reference_count=None,
                current_count=len(current_features.get(name, ())),
            )

        # Detect label drift
        label_detector = LabelDriftDetector()

        label_result = label_detector.detect_distributions(
            baseline.label_distribution, label_detector.extract_labels(current_annotations)
        )

        # Compute overall drift
        overall_score = (feature_score + label_result.drift_score) / 2

        # Determine drift level
        if overall_score > 0.7:
            drift_level = DriftLevel.CRITICAL
        elif overall_score > 0.5:
            drift_level = DriftLevel.HIGH
        elif overall_score > 0.3:
            drift_level = DriftLevel.MEDIUM
        elif overall_score > 0.1:
            drift_level = DriftLevel.LOW
        else:
            drift_level = DriftLevel.NONE

        # Create report
        now = datetime.now()
        report = DriftReport(
            id=self._next_report_id,
            project_id=project_id,
            baseline_id=baseline_id,
            drift_level=drift_level,
            feature_drift_score=feature_score,
            label_drift_score=label_result.drift_score,
            overall_drift_score=overall_score,
            details={
                "feature_drift": {
                    name: _result_details(result) for name, result in feature_results.items()
                },
                "label_drift": _result_details(label_result),
            },
            window_start=now - timedelta(hours=window_hours),
            window_end=now,
            task_count=len(current_tasks),
        )

        self.reports[report.id] = report
        self._next_report_id += 1

        # Create alert if needed
        if drift_level in (DriftLevel.HIGH, DriftLevel.CRITICAL) and (
            label_result.has_drift or any(result.has_drift for result in feature_results.values())
        ):
            self.create_alert(
                project_id=project_id,
                report_id=report.id,
                alert_type=(
                    AlertType.FEATURE
                    if feature_score > label_result.drift_score
                    else AlertType.LABEL
                ),
                message=f"Significant {drift_level.value} drift detected (score: {overall_score:.2f})",
            )

        logger.info(
            f"Drift detection completed for project {project_id}: "
            f"level={drift_level.value}, score={overall_score:.3f}"
        )

        return report

    def create_alert(
        self,
        project_id: int,
        report_id: Optional[int],
        alert_type: AlertType,
        message: str,
    ) -> DriftAlert:
        """Create a drift alert."""
        alert = DriftAlert(
            id=self._next_alert_id,
            project_id=project_id,
            report_id=report_id,
            alert_type=alert_type,
            message=message,
        )

        self.alerts[alert.id] = alert
        self._next_alert_id += 1

        return alert

    def get_alerts(
        self, project_id: Optional[int] = None, status: Optional[str] = None
    ) -> List[DriftAlert]:
        """Get alerts."""
        alerts = list(self.alerts.values())

        if project_id is not None:
            alerts = [a for a in alerts if a.project_id == project_id]

        if status is not None:
            alerts = [a for a in alerts if a.status.value == status]

        return alerts

    def acknowledge_alert(self, alert_id: int, user_id: int) -> Optional[DriftAlert]:
        """Acknowledge an alert."""
        alert = self.alerts.get(alert_id)
        if alert:
            alert.acknowledge(user_id)
        return alert

    def resolve_alert(self, alert_id: int) -> Optional[DriftAlert]:
        """Resolve an alert."""
        alert = self.alerts.get(alert_id)
        if alert:
            alert.resolve()
        return alert

    def get_reports(self, project_id: Optional[int] = None) -> List[DriftReport]:
        """Get reports."""
        reports = list(self.reports.values())

        if project_id is not None:
            reports = [r for r in reports if r.project_id == project_id]

        return sorted(reports, key=lambda r: r.created_at, reverse=True)


# Global API instance
drift_detection_api = DriftDetectionAPI()
