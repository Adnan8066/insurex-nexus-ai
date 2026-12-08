import numpy as np
import pandas as pd
from django.test import SimpleTestCase

from ml_service import lumora_score_scale

from . import triage_benchmark as tb
from .fraud_rules import RED_FLAG_POINTS, combined_fraud_score

FLAG_CODES = [code for code in RED_FLAG_POINTS if code not in tb.UNMAPPED_FLAGS]


def claims_frame(rows):
    return pd.DataFrame(rows, columns=['claim_id', 'customer_id', 'vehicle_id', 'loss_datetime', 'report_datetime'])


def features_frame(rows):
    defaults = {
        'days_term_start_to_loss': 200.0, 'days_loss_to_term_end': 150.0, 'police_report_flag': 1.0,
        'n_injury_features': 0.0, 'claimed_amount': 2000.0, 'msrp': 30000.0, 'est_total': 1800.0,
        'loss_cause': 'AF_SINGLE',
    }
    return pd.DataFrame([{**defaults, **row} for row in rows]).set_index('claim_id')


class CombinedScoresTests(SimpleTestCase):
    def test_matches_the_app_formula_for_every_flag_mix(self):
        rng = np.random.default_rng(7)
        flags = pd.DataFrame(rng.random((400, len(FLAG_CODES))) < 0.2, columns=FLAG_CODES)
        model = rng.random(400) * 100
        expected = [
            combined_fraud_score(m, [{'code': c, 'points': RED_FLAG_POINTS[c]} for c in FLAG_CODES if row[c]])
            for m, (_, row) in zip(model, flags.iterrows())
        ]
        np.testing.assert_allclose(tb.combined_scores(model, flags), expected)

    def test_rules_alone_use_a_zero_model_score(self):
        flags = pd.DataFrame([[True, False], [True, True], [False, False]], columns=['a', 'b'])
        points = {'a': 10, 'b': 5}
        self.assertEqual(list(tb.combined_scores(np.zeros(3), flags, points, 2)), [10.0, 30.0, 0.0])

    def test_unscored_flags_do_not_count_towards_the_minimum(self):
        flags = pd.DataFrame([[True, True]], columns=['a', 'b'])
        self.assertEqual(list(tb.combined_scores(np.array([5.0]), flags, {'a': 10, 'b': 0}, 2)), [15.0])

    def test_fit_points_follow_the_lift(self):
        y = np.array([1] * 10 + [0] * 90)                       # base rate 10%
        strong = np.array([True] * 8 + [False] * 2 + [True] * 2 + [False] * 88)   # 80% fraud: lift 8
        weak = np.array([True] * 1 + [False] * 9 + [True] * 9 + [False] * 81)     # 10% fraud: lift 1
        points, lifts = tb.fit_points(pd.DataFrame({'strong': strong, 'weak': weak}), y)
        self.assertEqual(lifts, {'strong': 8.0, 'weak': 1.0})
        self.assertEqual(points, {'strong': 25, 'weak': 0})  # 10 x log2(8) = 30, capped at 25

    def test_scaled_scores_match_the_app_scale(self):
        scale = {'moderate_probability': 0.6, 'high_probability': 0.9, 'moderate_score': 30, 'high_score': 65}
        probabilities = [0.0, 0.3, 0.6, 0.75, 0.9, 0.99, 1.0]
        np.testing.assert_allclose(tb.scaled_scores(probabilities, scale),
                                   [lumora_score_scale(p, scale) for p in probabilities])


class LumoraRedFlagTests(SimpleTestCase):
    def test_each_flag_follows_the_app_rule(self):
        claims = claims_frame([
            ('A', 'c1', 'v1', '2025-01-10 10:00', '2025-01-10 12:00'),
            ('B', 'c2', 'v2', '2025-03-01 10:00', '2025-04-05 09:00'),   # reported 35 days later
            ('C', 'c3', 'v3', '2025-05-01 10:00', '2025-05-01 11:00'),
            ('D', 'c3', 'v4', '2025-08-01 10:00', '2025-08-01 11:00'),
            ('E', 'c3', 'v3', '2025-09-01 10:00', '2025-09-01 11:00'),   # 3rd claim in a year, same car as C
        ])
        features = features_frame([
            {'claim_id': 'A', 'days_term_start_to_loss': 5},
            {'claim_id': 'B', 'days_loss_to_term_end': 10, 'loss_cause': 'THEFT', 'police_report_flag': 0},
            {'claim_id': 'C', 'claimed_amount': 40000.0},
            {'claim_id': 'D', 'est_total': 1000.0, 'n_injury_features': 1, 'police_report_flag': 0},
            {'claim_id': 'E'},
        ])
        flags = tb.lumora_red_flags(features, claims)
        raised = {cid: {code for code in flags.columns if flags.loc[cid, code]} for cid in flags.index}
        self.assertEqual(raised['A'], {'new_policy'})
        self.assertEqual(raised['B'], {'policy_ending', 'late_report', 'theft_without_police_report'})
        self.assertEqual(raised['C'], {'amount_over_vehicle_price', 'amount_over_estimate'})
        self.assertEqual(raised['D'], {'amount_over_estimate', 'injury_without_police_report'})
        # C is 123 days before E: within 6 months for the vehicle; two earlier customer claims in 12 months.
        self.assertEqual(raised['E'], {'frequent_claims', 'repeat_vehicle'})

    def test_history_counts_only_earlier_claims(self):
        claims = claims_frame([
            ('A', 'c1', 'v1', '2025-01-01', '2025-01-01'),
            ('B', 'c1', 'v1', '2025-02-01', '2025-02-01'),
        ])
        flags = tb.lumora_red_flags(features_frame([{'claim_id': 'A'}, {'claim_id': 'B'}]), claims)
        self.assertFalse(flags.loc['A', 'repeat_vehicle'])
        self.assertTrue(flags.loc['B', 'repeat_vehicle'])

    def test_no_estimate_never_raises_amount_over_estimate(self):
        claims = claims_frame([('A', 'c1', 'v1', '2025-01-01', '2025-01-01')])
        flags = tb.lumora_red_flags(features_frame([{'claim_id': 'A', 'est_total': np.nan}]), claims)
        self.assertFalse(flags.loc['A', 'amount_over_estimate'])


class MetricTests(SimpleTestCase):
    def test_at_capacity_reviews_the_top_share(self):
        scores = np.array([90, 80, 70, 10, 5, 1, 0, 0, 0, 0], dtype=float)
        y = np.array([1, 0, 1, 0, 0, 1, 0, 0, 0, 0])
        excess = np.array([100, 0, 50, 0, 0, 50, 0, 0, 0, 0], dtype=float)
        result = tb.at_capacity(scores, y, excess, 0.3)
        self.assertEqual(result['reviewed_claims'], 3)
        self.assertAlmostEqual(result['precision'], 0.6667)
        self.assertAlmostEqual(result['recall'], 0.6667)
        self.assertAlmostEqual(result['fraud_dollars_found_share'], 0.75)
        self.assertEqual(result['tied_at_cutoff'], 1)

    def test_ties_at_the_cutoff_are_counted(self):
        scores = np.array([99, 99, 99, 99, 1], dtype=float)
        result = tb.at_capacity(scores, np.array([1, 0, 0, 0, 0]), np.zeros(5), 0.4)
        self.assertEqual(result['tied_at_cutoff'], 4)

    def test_bands_use_the_app_thresholds(self):
        out = tb.bands(np.array([70, 40, 30, 10]), np.array([1, 1, 0, 0]))
        self.assertEqual(out['high']['share_of_claims'], 0.25)
        self.assertEqual(out['moderate_or_high']['share_of_claims'], 0.75)
        self.assertAlmostEqual(out['moderate_or_high']['fraud_rate'], 0.6667)
