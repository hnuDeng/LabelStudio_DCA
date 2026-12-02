import tests

import unittest
from backend.database import DBDriftBaseline, SessionLocal
from backend.drift_detection.api import DriftDetectionAPI

class TestDriftDetectionAPI(unittest.TestCase):
    def setUp(self):
        self.api = DriftDetectionAPI()

    def test_create_baseline(self):
        # We need mock task data that the FeatureDriftDetector can parse
        tasks = [{"data": {"feat1": 0.0, "feat2": 1.0}} for _ in range(10)]
        annotations = [{"result": [{"value": {"choices": ["A"]}}]} for _ in range(10)]

        baseline = self.api.create_baseline(
            project_id=1,
            name="test_baseline",
            tasks=tasks,
            annotations=annotations
        )
        self.assertEqual(baseline.project_id, 1)
        self.assertEqual(baseline.name, "test_baseline")
        self.assertEqual(baseline.sample_count, 10)

    def test_run_detection(self):
        tasks = [{"data": {"feat1": 0.0}} for _ in range(10)]
        annotations = [{"result": [{"value": {"choices": ["A"]}}]} for _ in range(10)]

        baseline = self.api.create_baseline(1, "test", tasks, annotations)

        # Test drift detection
        shifted_tasks = [{"data": {"feat1": 100.0}} for _ in range(10)]
        shifted_annotations = [{"result": [{"value": {"choices": ["B"]}}]} for _ in range(10)]

        report = self.api.run_detection(1, baseline.id, shifted_tasks, shifted_annotations)
        self.assertIsNotNone(report)
        self.assertTrue(hasattr(report, "drift_level"))
        self.assertTrue(hasattr(report, "overall_drift_score"))

    def test_reloaded_baseline_preserves_distribution_shape(self):
        tasks = [{"data": {"feature": value}} for value in [-2, 2] * 25]
        baseline = self.api.create_baseline(1, "distribution", tasks, [])
        reloaded = DriftDetectionAPI()

        same = reloaded.run_detection(1, baseline.id, tasks, [])
        changed = reloaded.run_detection(
            1, baseline.id, [{"data": {"feature": 0}} for _ in tasks], []
        )

        self.assertIs(same.details["feature_drift"]["feature"].get("has_drift"), False)
        result = changed.details["feature_drift"]["feature"]
        self.assertTrue(result.get("has_drift"))
        self.assertAlmostEqual(result["statistic"], 0.5)

    def test_summary_only_baseline_reports_feature_unavailable(self):
        with SessionLocal() as db:
            row = DBDriftBaseline(
                project_id=1,
                name="historical",
                feature_statistics={"feature": {"mean": 0, "min": -2, "max": 2, "std": 2}},
                label_distribution={"a": 20, "b": 20},
                sample_count=40,
            )
            db.add(row)
            db.flush()
            baseline_id = row.id
            db.commit()

        tasks = [{"data": {"feature": 5}} for _ in range(40)]
        annotations = [{"result": [{"value": {"choices": ["b"]}}]} for _ in tasks]
        report = DriftDetectionAPI().run_detection(1, baseline_id, tasks, annotations)

        feature = report.details["feature_drift"]["feature"]
        self.assertEqual(feature.get("status"), "unavailable")
        self.assertIsNone(feature["p_value"])
        self.assertIn("observations", feature["reason"])
        self.assertTrue(report.details["label_drift"].get("has_drift"))

    def test_cannot_run_detection_with_another_projects_baseline(self):
        baseline = self.api.create_baseline(1, "other project", [], [])

        self.assertIsNone(self.api.run_detection(2, baseline.id, [], []))
        self.assertEqual(self.api.get_reports(2), [])

    def test_get_alerts(self):
        alerts = self.api.get_alerts(1)
        self.assertEqual(len(alerts), 0)

        # Acknowledge logic
        # We can just manually create an alert
        alert = self.api.create_alert(1, 1, "feature", "Test alert")
        alerts_active = self.api.get_alerts(1, status="active")
        self.assertEqual(len(alerts_active), 1)

        self.api.acknowledge_alert(alert.id, user_id=10)
        alerts_after = self.api.get_alerts(1, status="acknowledged")
        self.assertEqual(len(alerts_after), 1)
