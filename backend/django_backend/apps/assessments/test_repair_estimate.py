from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from apps.assessments.ai_views import predict_repair_cost_internal
from apps.assessments.repair_estimate import RepairEstimateUnavailable, estimate_repair_cost, estimate_reported_damage
from apps.claims.models import Claim
from apps.claims.tests import make_customer_records


class RepairEstimateTests(TestCase):
    """The rule-based US estimate, which app claims use when the US repair-cost model is not installed."""

    def setUp(self):
        lumora = mock.patch('ml_service.lumora_repair_cost_available', return_value=False)
        lumora.start()
        self.addCleanup(lumora.stop)
        self.customer, self.policy, self.vehicle = make_customer_records('repaircust', 'VINREPAIR00000001')
        self.vehicle.make, self.vehicle.model, self.vehicle.year = 'Honda', 'Civic', 2022
        self.vehicle.msrp = Decimal('30000')
        self.vehicle.save()

    def claim(self, severity='minor', incident_type='collision', **extra):
        return Claim.objects.create(
            claim_number=f'CLM-R{Claim.objects.count():06d}', customer=self.customer, policy=self.policy,
            vehicle=self.vehicle, incident_date=date(2026, 10, 1), incident_type=incident_type,
            incident_severity=severity, location='Columbus, OH', claim_amount=Decimal('3000'), **extra,
        )

    def test_severity_sets_share_of_vehicle_value(self):
        # 4-year-old car: ACV = $30,000 x 0.85^4 = $15,660.19.
        minor = estimate_repair_cost(self.claim('minor'))
        self.assertEqual(minor['breakdown']['actual_cash_value'], 15660.19)
        self.assertEqual(minor['cost'], 939.61)  # 6%
        self.assertEqual(estimate_repair_cost(self.claim('moderate'))['cost'], 2349.03)  # 15%
        self.assertEqual(estimate_repair_cost(self.claim('major'))['cost'], 5481.07)  # 35%
        self.assertFalse(minor['breakdown']['total_loss'])

    def test_total_loss_pays_acv_and_glass_is_a_flat_cost(self):
        total = estimate_repair_cost(self.claim('total_loss', 'theft'))
        self.assertEqual((total['cost'], total['time_estimate']), (15660.19, None))
        self.assertTrue(total['breakdown']['total_loss'])
        glass = estimate_repair_cost(self.claim('major', 'glass'))
        self.assertEqual((glass['cost'], glass['time_estimate']), (725.0, 1))

    def test_repair_above_75_percent_of_acv_is_a_total_loss(self):
        self.vehicle.msrp, self.vehicle.year = Decimal('4000'), 2000  # ACV floor: 15% of MSRP = $600
        self.vehicle.save()
        result = estimate_repair_cost(self.claim('minor', 'glass'))
        self.assertEqual(result['cost'], 600.0)
        self.assertTrue(result['breakdown']['total_loss'])

    def test_uses_purchase_price_when_no_msrp(self):
        self.vehicle.msrp, self.vehicle.purchase_price = None, Decimal('30000')
        self.vehicle.save()
        self.assertEqual(estimate_repair_cost(self.claim('moderate'))['cost'], 2349.03)

    def test_app_claims_use_estimate_not_dataset_model(self):
        with mock.patch('apps.assessments.ai_views.predict_repair_cost_ml') as model:
            result = predict_repair_cost_internal(self.claim('moderate'))
        model.assert_not_called()
        self.assertEqual(result['cost'], 2349.03)

    def test_assessment_prices_reported_parts_with_each_parts_severity(self):
        claim = self.claim(vehicle_damage={'front_bumper': 'minor'})
        self.assertEqual(predict_repair_cost_internal(claim)['cost'], 221.25)
        claim.vehicle_damage = {'front_bumper': 'severe', 'left_headlight': 'minor'}
        with mock.patch('ml_service.lumora_repair_cost_available', return_value=True) as available:
            result = predict_repair_cost_internal(claim)
        available.assert_not_called()
        self.assertEqual(result['cost'], 1059.50)
        self.assertEqual(result['breakdown']['method'], 'reported_vehicle_damage')

    def test_unidentified_damage_and_reported_total_loss_keep_existing_assessment_paths(self):
        other = self.claim(vehicle_damage={'other': 'severe'})
        self.assertIsNone(estimate_reported_damage(other)['total'])
        self.assertEqual(predict_repair_cost_internal(other)['cost'], 939.61)

        total_loss = self.claim(severity='total_loss', vehicle_damage={'front_bumper': 'severe'})
        self.assertEqual(predict_repair_cost_internal(total_loss)['cost'], 15660.19)

    def test_falls_back_to_model_without_vehicle_value_or_for_imported_rows(self):
        self.vehicle.msrp = None
        self.vehicle.save()
        with self.assertRaises(RepairEstimateUnavailable):
            estimate_repair_cost(self.claim())
        fake = {'cost': 1.0, 'breakdown': {}, 'time_estimate': None, 'comparable_count': None}
        with mock.patch('apps.assessments.ai_views.predict_repair_cost_ml', return_value=fake) as model:
            self.assertEqual(predict_repair_cost_internal(self.claim()), fake)
            imported = self.claim(ai_assessment={'source_dataset': 'insurance_claims', 'source_data': {'age': 40}})
            self.assertEqual(predict_repair_cost_internal(imported), fake)
        self.assertEqual(model.call_count, 2)
