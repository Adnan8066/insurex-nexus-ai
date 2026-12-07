import numpy as np
import pandas as pd
from django.test import SimpleTestCase

from common import fraud_features as v1
from common import fraud_features_v2 as v2


def _claims(rows):
    """Minimal v1 raw claim frame: (claim_id, customer_id, vehicle_id, loss datetime)."""
    base = {col: None for col in v1.RAW_CLAIM_COLUMNS}
    frame = pd.DataFrame([{**base, 'claim_id': cid, 'customer_id': cust, 'vehicle_id': veh,
                           'loss_datetime': pd.Timestamp(loss), 'report_datetime': pd.Timestamp(loss),
                           'bind_datetime': pd.Timestamp('2024-01-01'), 'term_start': pd.Timestamp('2024-01-01'),
                           'term_end': pd.Timestamp('2025-01-01'), 'model_year': 2018, 'msrp': 30000,
                           'declared_annual_miles': 12000, 'odometer_at_loss': 50000, 'loss_cause': 'AF_MULTI'}
                          for cid, cust, veh, loss in rows])
    return frame[v1.RAW_CLAIM_COLUMNS]


def _lines(claim_ids):
    return pd.DataFrame([{'claim_id': cid, 'coverage': 'COLL', 'claimant_id': 'INS', 'loss_amount': 1000.0,
                          'acv': 9000.0, 'rental_days': None, 'attorney_retained_date': None,
                          'tow_storage_amount': 50.0} for cid in claim_ids], columns=v2.RAW_LINE_COLUMNS)


class PriorLinkCountTests(SimpleTestCase):
    def test_counts_only_earlier_claims(self):
        loss = pd.Series(pd.to_datetime(['2024-01-01', '2024-02-01', '2024-03-01', '2024-03-01']),
                         index=['A', 'B', 'C', 'D'])
        links = pd.DataFrame({'claim_id': ['A', 'B', 'C', 'D', 'D'],
                              'kind': ['attorney'] * 5,
                              'entity': ['ATT1', 'ATT1', 'ATT1', 'ATT1', 'ATT2']})
        out = v2.prior_link_counts(links, loss, ['attorney']).prior_claims_attorney
        # Same loss time: ties break by claim_id, so C counts before D.
        self.assertEqual(out.to_dict(), {'A': 0.0, 'B': 1.0, 'C': 2.0, 'D': 3.0})

    def test_no_link_is_missing_and_blank_ignored(self):
        loss = pd.Series(pd.to_datetime(['2024-01-01', '2024-02-01']), index=['A', 'B'])
        links = pd.DataFrame({'claim_id': ['A', 'B'], 'kind': ['tp_vin', 'tp_vin'], 'entity': ['', '  ']})
        out = v2.prior_link_counts(links, loss, ['tp_vin']).prior_claims_tp_vin
        self.assertTrue(out.isna().all())


class CountAsOfTests(SimpleTestCase):
    def test_counts_events_at_or_before_each_query(self):
        events_key = pd.Series(['addr1', 'addr1', 'addr1', 'addr2'])
        events_t = pd.Series(pd.to_datetime(['2020-01-01', '2024-06-01', '2025-01-01', '2020-01-01']))
        query_key = pd.Series(['addr1', 'addr1', 'addr2', None])
        query_t = pd.Series(pd.to_datetime(['2024-06-01', '2023-01-01', '2024-01-01', '2024-01-01']))
        out = v2.count_as_of(events_key, events_t, query_key, query_t)
        self.assertEqual(out.iloc[:3].tolist(), [2.0, 1.0, 1.0])
        self.assertTrue(np.isnan(out.iloc[3]))


class BuildFeaturesTests(SimpleTestCase):
    def setUp(self):
        self.claims = _claims([('A', 'C1', 'V1', '2024-03-01'), ('B', 'C2', 'V2', '2024-04-01')])
        self.lines = _lines(['A', 'B'])
        self.links = pd.DataFrame({'claim_id': ['A', 'B'], 'kind': ['repair_vendor'] * 2, 'entity': ['S1', 'S1']})
        self.vendors = pd.DataFrame({'claim_id': ['A', 'B'], 'established_date': ['2024-01-01'] * 2,
                                     'drp_flag': [True, True], 'labor_rate': [60.0, 60.0]})
        self.households = pd.DataFrame({'claim_id': ['A', 'B'], 'address_households': [1, 3],
                                        'phone_households': [1, 1], 'phone_out_of_state': [0, 1]})
        self.estimates = pd.DataFrame({'claim_id': ['A', 'A'], 'line_amount': [800.0, 200.0],
                                       'is_supplement': [False, True], 'operation': ['REPLACE', 'REPAIR'],
                                       'body_labor_hours': [2.0, 1.0], 'zone': ['FRONT', 'FRONT'],
                                       'labor_rate': [60.0, 60.0]})
        self.medical = pd.DataFrame(columns=v2.RAW_MEDICAL_COLUMNS)

    def test_early_stage_columns_and_values(self):
        out = v2.build_features(self.claims, self.lines, self.links, self.vendors, self.households, stage='early')
        self.assertEqual(list(out.columns), v2.feature_columns('early'))
        self.assertEqual(out.prior_claims_repair_vendor.to_dict(), {'A': 0.0, 'B': 1.0})
        self.assertEqual(out.loc['A', 'vendor_min_age_days'], 60.0)
        self.assertEqual(out.loc['B', 'address_households'], 3.0)
        self.assertEqual(out.loc['A', 'tow_storage'], 50.0)

    def test_documents_stage_adds_estimate_and_medical(self):
        out = v2.build_features(self.claims, self.lines, self.links, self.vendors, self.households,
                                self.estimates, self.medical, stage='documents')
        self.assertEqual(list(out.columns), v2.feature_columns('documents'))
        self.assertEqual(out.loc['A', 'est_total'], 1000.0)
        self.assertAlmostEqual(out.loc['A', 'est_supplement_share'], 0.2)
        self.assertEqual(out.loc['A', 'est_replace_share'], 0.5)
        self.assertTrue(np.isnan(out.loc['B', 'est_total']))
        self.assertTrue(np.isnan(out.loc['A', 'med_bills']))

    def test_documents_stage_needs_documents(self):
        with self.assertRaises(ValueError):
            v2.build_features(self.claims, self.lines, self.links, self.vendors, self.households, stage='documents')

    def test_unknown_stage(self):
        with self.assertRaises(ValueError):
            v2.feature_columns('late')
