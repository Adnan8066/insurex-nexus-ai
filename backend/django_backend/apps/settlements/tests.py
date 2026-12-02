from datetime import date, timedelta
from decimal import Decimal

from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.claims.models import Claim
from apps.claims.tests import make_customer_records
from apps.settlements.models import Settlement, SettlementPayment, SettlementStatus
from apps.settlements.services.payout import calculate_claim_payout, calculate_payout_for_claim


def staff(username, role):
    return User.objects.create_user(username=username, email=f'{username}@insure.test', password='x', role=role)


@override_settings(SETTLEMENT_EMPLOYEE_APPROVAL_LIMIT='10000', ALLOWED_HOSTS=['testserver'], SECURE_SSL_REDIRECT=False)
class SettlementControlTests(TestCase):
    def setUp(self):
        self.customer, self.policy, self.vehicle = make_customer_records('setcust', 'VINSETTLE00000001')
        self.policy.coverage = {'us_auto': {'state': 'OH', 'coll_deductible': 500, 'comp_deductible': 250, 'glass0': True}}
        self.policy.save()
        self.vehicle.msrp, self.vehicle.year = Decimal('30000'), timezone.localdate().year - 4
        self.vehicle.save()
        self.adjuster = staff('adjuster', Role.EMPLOYEE)
        self.checker = staff('checker', Role.EMPLOYEE)
        self.investigator = staff('sleuth', Role.INVESTIGATOR)
        self.admin = staff('boss', Role.ADMIN)
        self.claim = Claim.objects.create(
            claim_number='CLM-SET-0001', customer=self.customer, policy=self.policy, vehicle=self.vehicle,
            incident_date=timezone.localdate() - timedelta(days=3), incident_type='collision',
            incident_severity='moderate', location='Columbus, OH', claim_amount=Decimal('3000'),
            status='approved', assigned_adjuster=self.adjuster,
        )

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def create(self, user=None, amount='3000'):
        return self.client_for(user or self.adjuster).post(
            '/api/v1/settlements/', {'claim': self.claim.pk, 'estimated_amount': amount}, format='json')

    def test_amounts_are_calculated_not_typed_in(self):
        response = self.create()
        self.assertEqual(response.status_code, 201, response.content)
        settlement = Settlement.objects.get(claim=self.claim)
        self.assertEqual(settlement.deductible, Decimal('500.00'))  # collision deductible
        self.assertEqual(settlement.approved_amount, Decimal('2500.00'))
        self.assertEqual(settlement.created_by, self.adjuster)
        self.assertEqual(settlement.payout_calculation['coverage'], 'COLL')

    def test_only_employees_and_admins_change_settlements(self):
        self.assertEqual(self.create(self.investigator).status_code, 403)
        self.assertEqual(self.create(self.customer).status_code, 403)
        # An employee who is not the claim's adjuster cannot prepare its settlement.
        self.assertEqual(self.create(self.checker).status_code, 400)

    def test_maker_checker_and_approval_limit(self):
        self.create()
        settlement = Settlement.objects.get(claim=self.claim)
        url = f'/api/v1/settlements/{settlement.pk}/approve/'
        own = self.client_for(self.adjuster).post(url, {'approved_amount': '2500'}, format='json')
        self.assertEqual(own.status_code, 403)
        above = self.client_for(self.checker).post(url, {'approved_amount': '2600'}, format='json')
        self.assertEqual(above.status_code, 403)
        ok = self.client_for(self.checker).post(url, {'approved_amount': '2500'}, format='json')
        self.assertEqual(ok.status_code, 200, ok.content)
        settlement.refresh_from_db()
        self.assertEqual((settlement.status, settlement.approved_by), (SettlementStatus.APPROVED, self.checker))

    def test_large_settlements_need_an_admin(self):
        self.create(amount='15000')  # total loss on a ~$15,660 ACV car: payout ~$15,160
        settlement = Settlement.objects.get(claim=self.claim)
        url = f'/api/v1/settlements/{settlement.pk}/approve/'
        payout = settlement.approved_amount
        self.assertEqual(self.client_for(self.checker).post(url, {'approved_amount': str(payout)}, format='json').status_code, 403)
        self.assertEqual(self.client_for(self.admin).post(url, {'approved_amount': str(payout)}, format='json').status_code, 200)

    def test_no_changes_after_approval_and_no_deletes(self):
        self.create()
        settlement = Settlement.objects.get(claim=self.claim)
        self.client_for(self.checker).post(f'/api/v1/settlements/{settlement.pk}/approve/', {'approved_amount': '2500'}, format='json')
        url = f'/api/v1/settlements/{settlement.pk}/'
        self.assertEqual(self.client_for(self.admin).patch(url, {'notes': 'x'}, format='json').status_code, 403)
        self.assertEqual(self.client_for(self.admin).patch(url, {'approved_amount': '99999'}, format='json').status_code, 403)
        self.assertEqual(self.client_for(self.admin).delete(url).status_code, 405)

    def test_payment_runs_once_and_history_is_kept(self):
        self.create()
        settlement = Settlement.objects.get(claim=self.claim)
        base = f'/api/v1/settlements/{settlement.pk}'
        self.client_for(self.checker).post(f'{base}/approve/', {'approved_amount': '2500'}, format='json')
        first = self.client_for(self.adjuster).post(f'{base}/pay/', {'payment_method': 'check'}, format='json')
        self.assertEqual(first.status_code, 201, first.content)
        second = self.client_for(self.adjuster).post(f'{base}/pay/', {'payment_method': 'check'}, format='json')
        self.assertEqual(second.status_code, 409)
        done = self.client_for(self.adjuster).post(f'{base}/complete-payment/', {'payment_id': first.json()['id']}, format='json')
        self.assertEqual(done.status_code, 200)
        self.assertEqual(self.client_for(self.adjuster).post(f'{base}/pay/', {'payment_method': 'check'}, format='json').status_code, 400)
        self.assertEqual(SettlementPayment.objects.filter(settlement=settlement).count(), 1)
        with self.assertRaises(ProtectedError):
            settlement.claim.delete()


class UsPayoutTests(TestCase):
    def setUp(self):
        self.customer, self.policy, self.vehicle = make_customer_records('paycust', 'VINPAYOUT00000001')
        self.policy.coverage = {'us_auto': {'coll_deductible': 500, 'comp_deductible': 250, 'glass0': True}}
        self.policy.save()
        self.vehicle.msrp, self.vehicle.year = Decimal('30000'), 2022
        self.vehicle.save()

    def claim(self, incident_type='collision', severity='moderate'):
        return Claim(customer=self.customer, policy=self.policy, vehicle=self.vehicle, incident_date=date(2026, 10, 1),
                     incident_type=incident_type, incident_severity=severity, claim_amount=Decimal('1'))

    def test_repair_pays_cost_minus_the_right_deductible_with_no_depreciation(self):
        collision = calculate_payout_for_claim(self.claim(), Decimal('3000'))
        self.assertEqual((collision.coverage, collision.deductible, collision.payout), ('COLL', Decimal('500.00'), Decimal('2500.00')))
        hail = calculate_payout_for_claim(self.claim('hail'), Decimal('3000'))
        self.assertEqual((hail.coverage, hail.payout), ('COMP', Decimal('2750.00')))
        glass = calculate_payout_for_claim(self.claim('glass'), Decimal('725'))
        self.assertEqual(glass.payout, Decimal('725.00'))

    def test_total_loss_pays_acv_minus_deductible(self):
        # ACV = $30,000 x 0.85^4 = $15,660.19; a $12,000 repair is above 75% of it.
        result = calculate_payout_for_claim(self.claim(), Decimal('12000'))
        self.assertTrue(result.total_loss)
        self.assertEqual(result.actual_cash_value, Decimal('15660.19'))
        self.assertEqual(result.payout, Decimal('15160.19'))
        self.assertTrue(calculate_payout_for_claim(self.claim(severity='total_loss'), Decimal('1000')).total_loss)

    def test_missing_coverage_pays_nothing_and_says_why(self):
        self.policy.coverage = {'us_auto': {'coll_deductible': None, 'comp_deductible': None}}
        result = calculate_payout_for_claim(self.claim(), Decimal('3000'))
        self.assertFalse(result.covered)
        self.assertEqual(result.payout, Decimal('0.00'))
        self.assertIn('does not include collision', result.notes[0])

    def test_pure_calculation_rejects_negative_inputs(self):
        with self.assertRaises(ValueError):
            calculate_claim_payout(repair_cost=-1, deductible=0)
