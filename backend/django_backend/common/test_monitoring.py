import numpy as np
import pandas as pd
from django.test import SimpleTestCase, TestCase

from common.monitoring import drift_level, drift_report, psi, reference_profile


class DriftMathTests(SimpleTestCase):
    def setUp(self):
        rng = np.random.default_rng(0)
        self.train = pd.DataFrame({
            'amount': rng.normal(3000, 800, 5000),
            'cause': rng.choice(['GLASS', 'AF_MULTI', 'THEFT'], 5000, p=[0.5, 0.4, 0.1]),
        })
        self.profile = reference_profile(self.train, ['amount'], ['cause'])

    def test_same_distribution_is_stable(self):
        rng = np.random.default_rng(1)
        live = pd.DataFrame({'amount': rng.normal(3000, 800, 2000),
                             'cause': rng.choice(['GLASS', 'AF_MULTI', 'THEFT'], 2000, p=[0.5, 0.4, 0.1])})
        drift = drift_report(self.profile, live)
        self.assertTrue(all(value < 0.1 for value in drift.values()), drift)

    def test_large_shift_is_flagged(self):
        live = pd.DataFrame({'amount': np.full(500, 9000.0), 'cause': ['THEFT'] * 500})
        drift = drift_report(self.profile, live)
        self.assertEqual(drift_level(drift['amount']), 'large')
        self.assertEqual(drift_level(drift['cause']), 'large')

    def test_psi_of_identical_shares_is_zero(self):
        self.assertEqual(psi([0.2, 0.3, 0.5], [0.2, 0.3, 0.5]), 0.0)


class MonitoringRunTests(TestCase):
    def test_too_few_claims_is_reported_not_guessed(self):
        from apps.assessments.models import ModelPerformance
        from apps.assessments.monitoring import run_model_monitoring

        result = run_model_monitoring(days=30)
        self.assertEqual(result['fraud']['status'], 'insufficient_data')
        saved = ModelPerformance.objects.get(model_type='fraud_detection', is_active=True)
        self.assertEqual(saved.metrics['kind'], 'live_monitoring')
