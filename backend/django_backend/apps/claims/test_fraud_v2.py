"""Fraud model v2 in the app: import of its inputs, parity with training, scoring and the quality gate."""
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from django.core.management import call_command
from django.test import TestCase

from apps.claims.models import Claim, ClaimFeature, ClaimParty, EstimateLine, MedicalBill, ServiceProvider
from apps.claims.test_import_lumora import write_book
from common import fraud_features_v2 as v2


def read_book(folder):
    """read_table for the training modules, over the CSV book written by write_book."""
    dtypes = {'zip': str, 'garaging_zip': str, 'loss_zip': str, 'phone': str}
    return lambda name, columns: pd.read_csv(Path(folder) / f'{name}.csv', usecols=columns, dtype=dtypes)


class BookTestCase(TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        write_book(self.folder.name)

    def run_import(self):
        output = StringIO()
        call_command('import_lumora', '--dir', self.folder.name, stdout=output)
        return output.getvalue()


class ImportFraudV2InputsTests(BookTestCase):
    def test_imports_v2_tables_once_and_stores_only_contact_hashes(self):
        self.run_import()
        self.run_import()
        self.assertEqual(ServiceProvider.objects.count(), 3)
        self.assertEqual(EstimateLine.objects.count(), 3)
        self.assertEqual(MedicalBill.objects.count(), 3)
        self.assertEqual(ClaimParty.objects.count(), 2)
        party = ClaimParty.objects.get(external_ref='CLT1')
        self.assertEqual(party.phone_key, v2.contact_key('(469) 555-0123'))
        self.assertNotIn('555', party.phone_key + party.address_key)
        line = ClaimFeature.objects.get(external_ref='FEA4')
        self.assertEqual((line.tp_vehicle_vin, line.attorney_ref), ('2T1BURHE0JC000002', 'PTY3'))

    def test_second_run_backfills_lines_imported_before_v2(self):
        self.run_import()
        ClaimFeature.objects.update(repair_vendor_ref='', tp_vehicle_vin='')
        self.run_import()
        self.assertEqual(ClaimFeature.objects.get(external_ref='FEA1').repair_vendor_ref, 'PTY1')
        self.assertEqual(ClaimFeature.objects.get(external_ref='FEA4').tp_vehicle_vin, '2T1BURHE0JC000002')

    def test_book_without_v2_tables_still_imports(self):
        for name in ('service_providers', 'claim_persons', 'estimate_lines', 'medical_bills'):
            (Path(self.folder.name) / f'{name}.csv').unlink()
        self.assertIn('No medical_bills table', self.run_import())
        self.assertTrue(Claim.objects.filter(external_ref='CLM2').exists())


class FraudV2FeatureParityTests(BookTestCase):
    """The app must build v2's inputs exactly as training does from the Lumora files."""

    def test_both_stages_match_training_for_every_claim(self):
        from apps.assessments.fraud_input_v2 import fraud_v2_features_for_claim, stage_for_claim

        self.run_import()
        raw = v2.lumora_raw_frames(read_book(self.folder.name))
        expected = {stage: v2.build_features(raw['claims'], raw['lines'], raw['links'], raw['vendors'],
                                             raw['households'], raw['estimates'], raw['medical'], stage=stage)
                    for stage in v2.STAGES}

        for ref in ('CLM1', 'CLM2'):
            claim = Claim.objects.get(external_ref=ref)
            self.assertEqual(stage_for_claim(claim), 'documents')
            for stage in v2.STAGES:
                actual, _ = fraud_v2_features_for_claim(claim, raw['area_states'], stage)
                actual, wanted = actual.iloc[0], expected[stage].loc[ref]
                for column in v2.numeric_columns(stage):
                    self.assertTrue(np.isclose(float(actual[column]), float(wanted[column]), equal_nan=True),
                                    f'{ref} {stage} {column}: app {actual[column]} != training {wanted[column]}')
                for column in v2.CATEGORICAL:
                    self.assertEqual(str(actual[column]), str(wanted[column]), f'{ref} {column}')

        later = expected['documents'].loc['CLM2']
        self.assertEqual(later.prior_claims_repair_vendor, 1)
        self.assertEqual(later.prior_claims_attorney, 1)
        self.assertEqual(later.prior_claims_claimant_phone, 1)
        self.assertEqual(later.prior_claims_medical_provider, 1)
        self.assertEqual(later.address_households, 2)
        first = expected['documents'].loc['CLM1']
        self.assertEqual(first.prior_claims_repair_vendor, 0)
        self.assertEqual(first.est_supplement_amount, 1000)
        self.assertEqual(first.tow_storage, 350)
        self.assertEqual(first.vendor_min_age_days, 35)


class LumoraFraudV2ScoringTests(BookTestCase):
    def test_imported_claim_is_scored_by_v2_when_installed(self):
        from ml_service import lumora_fraud_v2_available
        if not lumora_fraud_v2_available():
            self.skipTest('Lumora fraud model v2 not installed (train_fraud_model_v2.py --promote)')
        from apps.assessments.ai_views import detect_fraud_internal

        self.run_import()
        result = detect_fraud_internal(Claim.objects.get(external_ref='CLM2'))
        self.assertEqual(result['model'], 'lumora_fraud_v2')
        self.assertEqual(result['stage'], 'documents')
        self.assertEqual(result['feature_set'], v2.FEATURE_SET_VERSION)
        self.assertTrue(0 <= result['model_score'] <= 100)

    def test_falls_back_to_v1_when_v2_cannot_score(self):
        from ml_service import MLModelUnavailable, lumora_fraud_available
        if not lumora_fraud_available():
            self.skipTest('Lumora fraud model not installed (train_fraud_model.py --promote)')
        from apps.assessments.ai_views import detect_fraud_internal

        self.run_import()
        with mock.patch('ml_service.lumora_fraud_v2_available', return_value=True), \
                mock.patch('ml_service.lumora_fraud_v2_artifact', return_value={}), \
                mock.patch('ml_service.score_lumora_fraud_v2', side_effect=MLModelUnavailable('no')):
            result = detect_fraud_internal(Claim.objects.get(external_ref='CLM1'))
        self.assertEqual(result['model'], 'lumora_fraud')


class LumoraFraudV2GateTests(TestCase):
    def _report(self, **early):
        block = {'roc_auc': 0.9, 'at_capacity': {'precision': 0.9}, 'score_scale': {'high_probability': 0.9}}
        return {'feature_set': v2.FEATURE_SET_VERSION, 'rules': {'at_capacity': {'precision': 0.2}},
                'v1': {'at_capacity': {'precision': 0.7}},
                'stages': {'early': dict(block, **early), 'documents': block}}

    def _errors(self, report):
        from apps.claims.management.commands.mlops_ci_check import Command
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'lumora_fraud_v2_report.json'
            path.write_text(json.dumps(report))
            return Command.lumora_v2_gate_errors(path)

    def test_passing_report(self):
        self.assertEqual(self._errors(self._report()), [])

    def test_stage_that_does_not_beat_v1_fails(self):
        errors = self._errors(self._report(at_capacity={'precision': 0.6}))
        self.assertEqual(len(errors), 1)
        self.assertIn('early', errors[0])
