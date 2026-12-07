from datetime import date
from types import SimpleNamespace

from django.test import SimpleTestCase

from .explain import explain_assessment, explain_fraud, explain_repair_cost, explain_total_loss, dollars


def _claim(**overrides):
    values = dict(claim_amount=150000, incident_severity='major', incident_date=date(2026, 3, 1),
                  vehicle=SimpleNamespace(year=2018))
    values.update(overrides)
    return SimpleNamespace(**values)


class RupeesTests(SimpleTestCase):
    def test_indian_digit_grouping(self):
        self.assertEqual(dollars(950), '$950')
        self.assertEqual(dollars(54500), '$54,500')
        self.assertEqual(dollars(760000), '$760,000')
        self.assertEqual(dollars(12345678), '$12,345,678')
        self.assertEqual(dollars(-1200), '-$1,200')


class FraudExplanationTests(SimpleTestCase):
    def test_red_flags_and_model_reasons_ranked_without_repeats(self):
        result = explain_fraud({
            'score': 72,
            'red_flags': [{'code': 'late_report', 'message': 'Reported 9 days after the incident', 'points': 10}],
            'explanations': [
                {'feature': 'reporting_delay_days', 'value': 9, 'points': 12.0},
                {'feature': 'photos_reused_from_other_claims', 'value': 1, 'points': 30.0},
                {'feature': 'days_policy_to_incident', 'value': 10, 'points': 15.0},
            ],
        })
        self.assertEqual(
            result['summary'],
            'Fraud score 72 of 100 (high risk), mainly because 1 photo was already used on another claim, '
            'the policy started only 10 days before the incident and the claim was reported 9 days after the incident.',
        )
        # The model's late-report reason repeats the red flag, so it is dropped.
        self.assertEqual(len(result['reasons']), 3)
        self.assertEqual(result['reasons'][0]['source'], 'photos')

    def test_low_score_without_reasons(self):
        result = explain_fraud({'score': 8, 'red_flags': [], 'explanations': []})
        self.assertEqual(result['summary'], 'Fraud score 8 of 100 (low risk): nothing in this claim stands out from genuine claims.')

    def test_low_score_with_small_reasons_does_not_sound_suspicious(self):
        result = explain_fraud({'score': 14, 'explanations': [{'feature': 'past_claims_count', 'value': 1, 'points': 3}]})
        self.assertEqual(result['summary'], 'Fraud score 14 of 100 (low risk). Nothing serious stands out '
                                            '(minor points: the customer has 1 earlier claim).')

    def test_medium_score_without_reasons(self):
        self.assertIn('no single detail stands out', explain_fraud({'score': 45})['summary'])


class RepairAndTotalLossTests(SimpleTestCase):
    def test_rule_based_estimate_and_inflated_claim(self):
        result = explain_repair_cost(_claim(claim_amount=7520), {
            'cost': 2349.03, 'time_estimate': 7,
            'breakdown': {'severity': 'major', 'actual_cash_value': 15660.19, 'total_loss': False},
        })
        self.assertIn('Estimated repair $2,349 for major damage to a car worth about $15,660', result['summary'])
        self.assertIn('Typical repair time: 7 days.', result['details'])
        self.assertIn('3.2 times this estimate', result['details'][-1])

    def test_total_loss_paid_at_acv(self):
        result = explain_repair_cost(_claim(), {
            'cost': 15660.19, 'breakdown': {'total_loss': True, 'actual_cash_value': 15660.19},
        })
        self.assertIn('treated as a total loss', result['summary'])

    def test_model_estimate_shows_likely_range(self):
        result = explain_repair_cost(_claim(claim_amount=6000), {
            'cost': 6810, 'breakdown': {'model': 'lumora_repair_cost', 'range_low': 2570, 'range_high': 14280},
        })
        self.assertIn('Likely range $2,570 to $14,280', result['details'][0])

    def test_model_estimate_without_breakdown(self):
        result = explain_repair_cost(_claim(claim_amount=60000), {'cost': 65863.92, 'breakdown': {}})
        self.assertEqual(result['summary'], 'Estimated repair $65,864, predicted by the AI model from similar past claims.')
        self.assertIn('in line with this estimate', result['details'][0])

    def test_total_loss(self):
        result = explain_total_loss(_claim(), 35, {'breakdown': {}})
        self.assertEqual(result['summary'], '35% chance the car is a write-off (possibly a write-off).')
        self.assertEqual(result['details'], ['The customer reported major damage.', 'The car is 8 years old.'])

    def test_full_explanation_has_one_summary_per_score(self):
        result = explain_assessment(_claim(), {'cost': 50000, 'breakdown': {}}, {'score': 10}, {'probability': 5})
        self.assertEqual(set(result), {'summary', 'fraud', 'fraud_model', 'repair_cost', 'total_loss'})
        self.assertTrue(result['summary'].startswith('Fraud score 10 of 100'))

    def test_explanation_names_the_fraud_model_that_scored(self):
        fraud = {'score': 40, 'model': 'lumora_fraud_v2', 'stage': 'documents', 'heuristic_version': 'v1'}
        info = explain_assessment(_claim(), {'cost': 5000, 'breakdown': {}}, fraud, {'probability': 5})['fraud_model']
        self.assertEqual(info['label'], 'US fraud model v2 (documents stage)')
        self.assertEqual(info['rules_version'], 'v1')
        v1 = explain_assessment(_claim(), {'cost': 5000, 'breakdown': {}}, {'score': 40, 'model': 'lumora_fraud'},
                                {'probability': 5})['fraud_model']
        self.assertEqual(v1['label'], 'US fraud model v1')
