import json
from pathlib import Path

from django.test import SimpleTestCase

from apps.assessments import fraud_rules
from apps.assessments.fraud_rules import combined_fraud_score

CONFIG_DIR = Path(fraud_rules.__file__).parent


class TriageHeuristicConfigTests(SimpleTestCase):
    def test_config_is_versioned_and_labelled_as_triage(self):
        self.assertEqual(fraud_rules.TRIAGE_HEURISTIC_VERSION, 'v2')
        self.assertEqual(fraud_rules.TRIAGE_HEURISTIC_LABEL, 'Triage Priority Score (Heuristic v2)')

    def test_weights_come_from_the_versioned_file(self):
        config = json.loads((CONFIG_DIR / 'triage_heuristic_v2.json').read_text(encoding='utf-8'))
        self.assertEqual(fraud_rules.RED_FLAG_POINTS, config['red_flag_points'])
        self.assertEqual(fraud_rules.ALERT_MIN_RED_FLAGS, 2)
        self.assertEqual(fraud_rules.MAX_COMBINED_SCORE, 99.0)

    def test_every_rule_has_a_weight_and_none_is_negative(self):
        self.assertEqual(set(fraud_rules.RED_FLAG_POINTS), {
            'repeat_vehicle', 'amount_over_vehicle_price', 'new_policy', 'frequent_claims',
            'theft_without_police_report', 'amount_over_estimate', 'recent_policy_change', 'policy_ending',
            'late_report', 'injury_without_police_report',
        })
        self.assertTrue(all(0 <= points <= 25 for points in fraud_rules.RED_FLAG_POINTS.values()))

    def test_unscored_flags_do_not_count_towards_the_moderate_minimum(self):
        zero = [code for code, points in fraud_rules.RED_FLAG_POINTS.items() if points == 0]
        self.assertGreaterEqual(len(zero), 2)
        flags = [{'code': code, 'points': 0} for code in zero[:2]]
        self.assertEqual(combined_fraud_score(5.0, flags), 5.0)
