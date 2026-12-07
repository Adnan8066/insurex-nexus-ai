import tempfile
from io import StringIO
from pathlib import Path

import pandas as pd
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.claims.models import Claim, ClaimFeature
from apps.customers.models import Customer
from apps.policies.models import Policy
from apps.vehicles.models import Vehicle

CUSTOMER = dict(first_name='Ann', middle_name='', last_name='Lee', suffix='', gender='F', date_of_birth='1980-01-02',
                address='1 Main St', city='Dallas', state='TX', zip='75201', phone='(214) 555-0100',
                email='shared@mailbox.example', credit_tier='B', homeowner=True, customer_since='2015-01-01',
                channel='DIRECT_ONLINE', producer_id='PRD-DIRECT')
VEHICLE = dict(make='Honda', model='Civic', body_type='Sedan', segment='sedan_small', msrp=24000, adas_equipped=True,
               lienholder_flag=False, declared_usage='COMMUTE', declared_annual_miles=12000, garaging_zip='75201',
               vin='1HGCM82633A000001')
TERM = dict(term_id='TRM1', policy_number='LMA-TX-0000001', customer_id='CUS1', renewal_seq=0, new_business_flag=True,
            term_start='2025-01-01', term_end='2025-12-31', cancel_date='', cancel_reason='', channel='DIRECT_ONLINE',
            producer_id='PRD-DIRECT', state='TX', garaging_zip='75201', bi_limit='30/60', pd_limit=25000, pip_limit=0,
            medpay_limit=0, um_flag=True, payment_plan='MONTHLY_EFT', prior_carrier='', prior_lapse_days=40,
            bind_datetime='2024-12-20 10:00:00', written_premium=2000, earned_premium=2000, commission_amount=0,
            n_vehicles=2, nsf_payment_count=1)
CLAIM = dict(claim_id='CLM1', claim_number='LMC-2025-00000001', term_id='TRM1', customer_id='CUS1', vehicle_id='VEH1',
             operator_driver_id='DRV1', operator_listed=True, operator_first_name='', operator_last_name='',
             operator_address='', operator_age=45, loss_datetime='2025-01-05 22:30:00',
             report_datetime='2025-01-20 09:00:00', reported_by='INSURED', report_channel='PHONE',
             loss_cause='AF_SINGLE', loss_state='TX', loss_city='Dallas', loss_zip='75201',
             loss_location_type='HIGHWAY', fault_indicator='AT_FAULT', vehicles_involved=1, occupants_in_vehicle=1,
             police_report_flag=False, police_report_number='', odometer_at_loss=30000, catastrophe_code='',
             description='Hit a guard rail.', adjuster_id='EMP1', paid_total=9000, reserve_total=0, incurred_total=9000,
             recovery_total=0, net_incurred=9000, claim_status='CLOSED', closed_date='2025-02-10',
             total_loss_flag=False, attorney_represented=True)
FEATURE = dict(loss_subtype='COLLISION', claimant_id='CLT1', claimant_role='INSURED', injury_type='', tp_vehicle_vin='',
               tp_vehicle_desc='', repair_vendor_id='', attorney_id='', attorney_retained_date='', acv=20000,
               theft_recovered=False, total_loss_flag=False, deductible_applied=500, limit_applied='',
               tow_storage_amount=0, rental_days='', reserve_amount=0, salvage_recovery=0,
               subrogation_potential=False, subrogation_status='', subrogation_recovery=0, status='CLOSED_PAID',
               open_date='2025-01-20', close_date='2025-02-10')

PROVIDER = dict(name='Provider', metro='DALLAS', state='TX', city='Dallas', address='5 Shop Rd', zip='75202',
                phone='(214) 555-0150', tax_id='1', bank_account_token='BA1', drp_flag=True, labor_rate='')
PERSON = dict(first_name='X', middle_name='', last_name='Y', gender='M', date_of_birth='1990-01-01',
              phone='(469) 555-0123', zip='75210', city='Dallas', state='TX')
ESTIMATE = dict(feature_id='FEA1', claim_id='CLM1', part_name='Bumper', part_type='OEM', quantity=1,
                refinish_hours=0, labor_rate=72, paint_rate=60, sublet_vendor_id='', written_date='2025-01-22')
BILL = dict(provider_id='PTY2', service_desc='', diagnosis_group='SPRAIN_STRAIN_NECK', units=1)


def write_book(folder):
    tables = {
        'customers': [dict(CUSTOMER, customer_id='CUS1'), dict(CUSTOMER, customer_id='CUS2', first_name='Bo')],
        # The two vehicles share a VIN, as happens rarely in Lumora.
        'vehicles': [dict(VEHICLE, vehicle_id='VEH1', customer_id='CUS1', model_year=2020),
                     dict(VEHICLE, vehicle_id='VEH2', customer_id='CUS1', model_year=2018)],
        'policy_terms': [TERM],
        'policy_vehicles': [
            dict(term_id='TRM1', vehicle_id=vehicle, coll_deductible=500, comp_deductible=1000, rental_coverage=True,
                 towing_coverage=False, earned_exposure_years=1, premium_bi=1, premium_pd=1, premium_pip=0,
                 premium_medpay=0, premium_um=1, premium_coll=1, premium_comp=1, vehicle_premium=1000,
                 earned_premium=1000)
            for vehicle in ('VEH1', 'VEH2')
        ],
        # CLM2 comes later and shares CLM1's repair shop, attorney, medical provider and claimant phone.
        'claims': [CLAIM, dict(CLAIM, claim_id='CLM2', claim_number='LMC-2025-00000002', vehicle_id='VEH2',
                               loss_datetime='2025-03-01 10:00:00', report_datetime='2025-03-02 09:00:00',
                               loss_cause='AF_MULTI', vehicles_involved=2)],
        'claim_features': [dict(FEATURE, feature_id='FEA1', claim_id='CLM1', coverage='COLL', loss_amount=8000,
                                paid_amount=7500, repair_vendor_id='PTY1', tow_storage_amount=350),
                           dict(FEATURE, feature_id='FEA2', claim_id='CLM1', coverage='PIP', loss_amount=1000,
                                acv='', paid_amount=1000, injury_type='SPRAIN_STRAIN_NECK', attorney_id='PTY3',
                                attorney_retained_date='2025-01-25'),
                           dict(FEATURE, feature_id='FEA3', claim_id='CLM2', coverage='COLL', loss_amount=4000,
                                paid_amount=3500, claimant_id='INS-CUS1', repair_vendor_id='PTY1'),
                           dict(FEATURE, feature_id='FEA4', claim_id='CLM2', coverage='BI', loss_amount=6000, acv='',
                                paid_amount=6000, claimant_id='CLT2', claimant_role='THIRD_PARTY_DRIVER',
                                injury_type='SPRAIN_STRAIN_NECK', tp_vehicle_vin='2T1BURHE0JC000002',
                                attorney_id='PTY3', attorney_retained_date='2025-03-05')],
        'service_providers': [
            dict(PROVIDER, provider_id='PTY1', provider_type='BODY_SHOP', drp_flag=False, labor_rate=72,
                 established_date='2024-12-01'),
            dict(PROVIDER, provider_id='PTY2', provider_type='CHIRO', established_date='2010-01-01'),
            dict(PROVIDER, provider_id='PTY3', provider_type='ATTORNEY', established_date='2000-01-01'),
        ],
        # The two claimants share a phone number.
        'claim_persons': [dict(PERSON, person_id='CLT1', address='3 Elm St'),
                          dict(PERSON, person_id='CLT2', address='4 Oak Ave')],
        'estimate_lines': [
            dict(ESTIMATE, estimate_line_id=f'EST{n}', line_no=n, zone=zone, operation=operation,
                 body_labor_hours=hours, part_amount=amount, line_amount=amount, is_supplement=supplement)
            for n, zone, operation, hours, amount, supplement in (
                (1, 'FRONT', 'REPLACE', 3.0, 1500.0, False), (2, 'FRONT', 'REPAIR', 2.0, 500.0, False),
                (3, 'REAR', 'REPLACE', 1.5, 1000.0, True))
        ],
        'medical_bills': [
            dict(BILL, bill_id=bill, feature_id=feature, claim_id=claim, claimant_id=claimant, service_date=date,
                 service_code=code, billed_amount=amount, allowed_amount=amount)
            for bill, feature, claim, claimant, date, code, amount in (
                ('MBL1', 'FEA2', 'CLM1', 'CLT1', '2025-01-07', 'CHIRO', 300.0),
                ('MBL2', 'FEA2', 'CLM1', 'CLT1', '2025-02-07', 'MRI', 1200.0),
                ('MBL3', 'FEA4', 'CLM2', 'CLT2', '2025-03-04', 'PT', 250.0))
        ],
        'siu_investigations': [dict(investigation_id='SIU1', claim_id='CLM1', referral_date='2025-01-21',
                                    referral_source='RULES', investigator_id='EMP2', outcome='CONFIRMED_FRAUD',
                                    closed_date='2025-02-01')],
    }
    for name, rows in tables.items():
        pd.DataFrame(rows).to_csv(Path(folder) / f'{name}.csv', index=False)


class ImportLumoraTests(TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        write_book(self.folder.name)

    def run_import(self, *extra):
        out = StringIO()
        call_command('import_lumora', '--dir', self.folder.name, *extra, stdout=out)
        return out.getvalue()

    def test_imports_book_and_second_run_creates_nothing(self):
        self.run_import()
        self.run_import()

        self.assertEqual(Customer.objects.filter(customer_number__in=['CUS1', 'CUS2']).count(), 2)
        # A shared email or VIN gets a per-record placeholder, since both are unique in the app.
        self.assertEqual(Customer.objects.get(customer_number='CUS2').user.email, 'cus2@lumora.example')
        self.assertEqual(Vehicle.objects.get(external_ref='VEH2').vin, 'LUMVEH2')
        self.assertEqual(Policy.objects.filter(external_ref__startswith='TRM1:').count(), 2)

        claim = Claim.objects.get(external_ref='CLM1')
        self.assertEqual(claim.policy.external_ref, 'TRM1:VEH1')
        self.assertEqual(claim.policy.payment_plan, 'MONTHLY_EFT')
        self.assertEqual(claim.policy.nsf_payment_count, 1)
        self.assertEqual(claim.incident_type, 'collision')
        self.assertEqual(claim.incident_severity, 'major')  # 8,000 own damage on a 20,000 ACV car
        self.assertEqual(str(claim.claim_amount), '9000.00')
        self.assertTrue(claim.injuries)
        self.assertEqual(claim.reported_by, 'INSURED')
        self.assertEqual(claim.odometer_at_loss, 30000)
        self.assertEqual(claim.status, 'closed')
        self.assertIs(claim.total_loss_outcome, False)
        self.assertEqual(claim.fraud_outcome, 'fraud')
        self.assertEqual(ClaimFeature.objects.filter(claim=claim).count(), 2)
        self.assertEqual(claim.vehicle.policy_id, claim.policy_id)

    def test_dry_run_saves_nothing(self):
        output = self.run_import('--dry-run')
        self.assertIn('Dry run', output)
        self.assertFalse(Claim.objects.filter(external_ref='CLM1').exists())

    def test_refuses_ground_truth_folder(self):
        truth = Path(self.folder.name) / 'ground_truth'
        truth.mkdir()
        with self.assertRaises(CommandError):
            call_command('import_lumora', '--dir', str(truth), stdout=StringIO())


class FraudFeatureParityTests(TestCase):
    """The app must compute the fraud model's inputs exactly as training does from the Lumora files."""

    def test_features_from_database_match_features_from_lumora_files(self):
        import numpy as np

        from apps.assessments.fraud_input import fraud_features_for_claim
        from common.fraud_features import CATEGORICAL, NUMERIC, build_features, lumora_raw_frames

        with tempfile.TemporaryDirectory() as folder:
            write_book(folder)
            call_command('import_lumora', '--dir', folder, stdout=StringIO())
            raw, lines = lumora_raw_frames(
                lambda name, columns: pd.read_csv(Path(folder) / f'{name}.csv', usecols=columns,
                                                  dtype={'garaging_zip': str, 'loss_zip': str}))
            expected = build_features(raw, lines).loc['CLM1']

        actual = fraud_features_for_claim(Claim.objects.get(external_ref='CLM1')).iloc[0]
        for column in NUMERIC:
            self.assertTrue(np.isclose(float(actual[column]), float(expected[column]), equal_nan=True),
                            f'{column}: app {actual[column]} != training {expected[column]}')
        for column in CATEGORICAL:
            self.assertEqual(str(actual[column]), str(expected[column]), column)
        self.assertEqual(actual['claimed_amount'], 9000)
        self.assertEqual(actual['nsf_payment_count'], 1)


class LumoraFraudScoringTests(TestCase):
    def test_score_scale_puts_capacity_cut_on_high_band(self):
        from ml_service import lumora_score_scale
        scale = {'moderate_probability': 0.7, 'high_probability': 0.9, 'moderate_score': 30, 'high_score': 65}
        self.assertEqual(lumora_score_scale(0.0, scale), 0)
        self.assertEqual(lumora_score_scale(0.7, scale), 30)
        self.assertEqual(lumora_score_scale(0.9, scale), 65)
        self.assertEqual(lumora_score_scale(1.0, scale), 100)
        self.assertAlmostEqual(lumora_score_scale(0.8, scale), 47.5)

    def _require_model(self):
        from ml_service import lumora_fraud_available
        if not lumora_fraud_available():
            self.skipTest('Lumora fraud model not installed (train_fraud_model.py --promote)')

    def test_imported_claim_is_scored_by_installed_lumora_model(self):
        self._require_model()
        from apps.assessments.ai_views import detect_fraud_internal

        with tempfile.TemporaryDirectory() as folder:
            write_book(folder)
            call_command('import_lumora', '--dir', folder, stdout=StringIO())
        from unittest import mock
        with mock.patch('ml_service.lumora_fraud_v2_available', return_value=False):  # v1 path
            result = detect_fraud_internal(Claim.objects.get(external_ref='CLM1'))

        self.assertEqual(result['model'], 'lumora_fraud')
        self.assertTrue(0 <= result['model_score'] <= 100)
        self.assertTrue(0 <= result['fraud_probability'] <= 100)
        self.assertLessEqual(len(result['explanations']), 3)
        for reason in result['explanations']:
            self.assertGreater(reason['points'], 0)
            self.assertIn('added', reason['text'])
        # The late-report rule uses the reported time (15 days after the loss), not the import time.
        for flag in result['red_flags']:
            if flag['code'] == 'late_report':
                self.assertIn('15 days', flag['message'])

    def test_app_claim_without_us_details_can_be_scored(self):
        self._require_model()
        from apps.assessments.fraud_input import fraud_features_for_claim
        from apps.claims.tests import make_customer_records
        from ml_service import score_lumora_fraud

        customer, policy, vehicle = make_customer_records('usappcust', 'VINAPPCLAIM000001')
        claim = Claim.objects.create(
            claim_number='CLM-APP-0001', customer=customer, policy=policy, vehicle=vehicle,
            incident_date=policy.start_date, incident_type='collision', incident_severity='moderate',
            location='Somewhere', claim_amount=5000,
        )
        features = fraud_features_for_claim(claim)
        self.assertEqual(features.iloc[0]['loss_state_differs'], 0)
        self.assertEqual(features.iloc[0]['claimed_amount'], 5000)
        self.assertTrue(0 <= score_lumora_fraud(features)['score'] <= 100)


class LumoraRepairCostTests(TestCase):
    def test_repair_features_from_database_match_lumora_files(self):
        import numpy as np

        from apps.assessments.repair_input import repair_features_for_claim
        from common.repair_features import CATEGORICAL, NUMERIC, build_features, lumora_raw_frame

        with tempfile.TemporaryDirectory() as folder:
            write_book(folder)
            call_command('import_lumora', '--dir', folder, stdout=StringIO())
            raw, target = lumora_raw_frame(
                lambda name, columns: pd.read_csv(Path(folder) / f'{name}.csv', usecols=columns,
                                                  dtype={'loss_zip': str}))
            expected = build_features(raw).loc['CLM1']

        self.assertEqual(target['CLM1'], 8000)  # own damage (COLL) only, not the PIP line
        actual = repair_features_for_claim(Claim.objects.get(external_ref='CLM1')).iloc[0]
        for column in NUMERIC:
            self.assertTrue(np.isclose(float(actual[column]), float(expected[column]), equal_nan=True),
                            f'{column}: app {actual[column]} != training {expected[column]}')
        for column in CATEGORICAL:
            self.assertEqual(str(actual[column]), str(expected[column]), column)
        self.assertEqual(actual['has_coll'], 1)
        self.assertEqual(actual['injuries'], 1)

    def test_app_claim_gets_us_estimate_with_range(self):
        from ml_service import lumora_repair_cost_available
        if not lumora_repair_cost_available():
            self.skipTest('Lumora repair-cost model not installed (train_repair_cost_model.py --promote)')
        from apps.assessments.ai_views import predict_repair_cost_internal

        with tempfile.TemporaryDirectory() as folder:
            write_book(folder)
            call_command('import_lumora', '--dir', folder, stdout=StringIO())
        result = predict_repair_cost_internal(Claim.objects.get(external_ref='CLM1'))

        self.assertEqual(result['breakdown']['model'], 'lumora_repair_cost')
        self.assertGreater(result['cost'], 0)
        self.assertLessEqual(result['breakdown']['range_low'], result['cost'])
        self.assertGreaterEqual(result['breakdown']['range_high'], result['cost'])
