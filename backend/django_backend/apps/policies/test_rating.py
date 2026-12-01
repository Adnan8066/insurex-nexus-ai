"""US rating engine and business rules (docs/US_POLICY_SPEC.md §3–§5)."""

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from apps.policies.services.rating import RatingError, credit_tier, estimated_acv, territory_factor
from apps.policies.services.rules import quote_auto_policy, state_for_zip
from apps.vehicles.models import Vehicle

START = date(2026, 12, 1)
ZIPS = {'OH': '43215', 'TX': '75201', 'FL': '33101', 'GA': '30303', 'CA': '90012'}
CLEAN_DRIVER = {'name': 'Pat', 'date_of_birth': '1986-05-01', 'years_licensed': 22}


def make_vehicle(state='OH', **overrides):
    fields = dict(year=2023, make='Toyota', model='Camry', msrp=Decimal('32000'), segment='sedan_mid',
                  garaging_zip=ZIPS[state], declared_annual_miles=12000, declared_usage='commute')
    fields.update(overrides)
    return Vehicle(**fields)


def quote(policy_type='auto_comprehensive', state='OH', rating=None, credit_score=720,
          payment_frequency='monthly', vehicle=None):
    rating = {'drivers': [CLEAN_DRIVER], **(rating or {})}
    return quote_auto_policy(policy_type=policy_type, rating=rating, vehicle=vehicle or make_vehicle(state),
                             credit_score=credit_score, start_date=START, payment_frequency=payment_frequency)


def errors_of(**kwargs):
    try:
        quote(**kwargs)
    except RatingError as exc:
        return ' '.join(exc.errors)
    raise AssertionError('Expected the quote to be refused.')


class RealisticRangeTests(SimpleTestCase):
    """Phase 5 'done when': a sample driver's quotes in several states land in a realistic range."""

    def test_full_coverage_by_state(self):
        expected = {'OH': (900, 1700), 'TX': (1500, 2600), 'FL': (2400, 4000), 'GA': (1500, 2600), 'CA': (1500, 2800)}
        for state, (low, high) in expected.items():
            with self.subTest(state=state):
                premium = quote(state=state, rating={'bi': '100/300', 'pd': 100000})[0].premium
                self.assertTrue(low <= premium <= high, f'{state}: {premium}')

    def test_state_minimum_liability_is_cheaper_than_full_coverage(self):
        for state in ZIPS:
            with self.subTest(state=state):
                liability = quote('auto_liability', state)[0].premium
                self.assertLess(liability, quote(state=state)[0].premium)
                self.assertGreaterEqual(liability, Decimal('420.00'))  # minimum premium per vehicle

    def test_teen_driver_costs_much_more(self):
        teen = {'drivers': [{'date_of_birth': '2008-06-01', 'years_licensed': 1}]}
        self.assertGreater(quote(rating=teen)[0].premium, quote()[0].premium * 2)


class FormulaTests(SimpleTestCase):
    def test_lines_sum_to_total(self):
        result, _ = quote(rating={'rental': True, 'towing': True, 'glass0': True, 'medpay': 5000, 'homeowner': True})
        self.assertEqual(result.premium, sum(Decimal(line['amount']) for line in result.breakdown['lines']))
        self.assertEqual(result.breakdown['tariff_source'], 'INDICATIVE_DEMO_TARIFF')
        self.assertEqual(result.breakdown['currency'], 'USD')

    def test_six_month_term_is_half_of_twelve(self):
        twelve = quote()[0].premium
        six, selections = quote(rating={'term_months': 6})
        self.assertEqual(selections['term_months'], 6)
        self.assertAlmostEqual(float(six.premium), float(twelve) / 2, delta=0.05)

    def test_higher_deductible_lowers_premium(self):
        low = quote(rating={'coll_deductible': 250, 'comp_deductible': 250})[0].premium
        high = quote(rating={'coll_deductible': 1000, 'comp_deductible': 1000})[0].premium
        self.assertLess(high, low)

    def test_violations_and_accidents_raise_premium(self):
        risky = quote(rating={'drivers': [{**CLEAN_DRIVER, 'violations_3yr': 2, 'at_fault_accidents_3yr': 1}]})[0]
        self.assertGreater(risky.premium, quote()[0].premium)
        self.assertNotIn('Good driver', ' '.join(line['label'] for line in risky.breakdown['lines']))

    def test_paid_in_full_discount_only_for_one_payment(self):
        annual = quote(payment_frequency='annual')[0].breakdown['lines']
        monthly = quote(payment_frequency='monthly')[0].breakdown['lines']
        self.assertTrue(any(line['label'].startswith('Paid-in-full') for line in annual))
        self.assertFalse(any(line['label'].startswith('Paid-in-full') for line in monthly))

    def test_territory_and_acv(self):
        self.assertEqual(territory_factor('FL', '33101')[0], Decimal('1.35'))
        self.assertEqual(territory_factor('OH', '45999')[0], Decimal('1.00'))  # unlisted ZIP3
        self.assertEqual(estimated_acv(Decimal('32000'), 2026, START), (Decimal('32000.00'), 0))
        self.assertEqual(estimated_acv(Decimal('32000'), 1990, START)[0], Decimal('4800.00'))  # 15% floor

    def test_zip_to_state(self):
        self.assertEqual({state_for_zip(z) for z in ZIPS.values()}, set(ZIPS))
        self.assertIsNone(state_for_zip('10001'))
        self.assertIsNone(state_for_zip('4321'))


class StateRuleTests(SimpleTestCase):
    def test_r1_limits_below_state_minimum_are_refused(self):
        self.assertIn('below the California minimum of 30/60', errors_of(state='CA', rating={'bi': '25/50'}))
        self.assertIn('below the Ohio minimum', errors_of(state='OH', rating={'pd': 10000}))

    def test_r1_bi_required_except_florida(self):
        no_bi = {'bi': 'none', 'umbi': 'rejected', 'um_rejection_signed_by': 'Pat'}
        self.assertIn('requires bodily injury', errors_of(state='TX', rating=no_bi))
        result, selections = quote('auto_liability', 'FL', rating=no_bi)
        self.assertIsNone(selections['bi'])
        self.assertGreater(result.premium, 0)

    def test_r2_florida_requires_pip(self):
        self.assertIn('requires personal injury protection', errors_of(state='FL', rating={'pip': 0}))
        self.assertEqual(quote(state='FL')[1]['pip'], 10000)

    def test_r3_um_and_texas_pip_need_written_rejection(self):
        self.assertIn('uninsured motorist cover to be offered', errors_of(state='GA', rating={'umbi': 'rejected'}))
        _, selections = quote(state='GA', rating={'umbi': 'rejected', 'um_rejection_signed_by': 'Pat'})
        self.assertIsNone(selections['umbi'])
        self.assertEqual(selections['um_rejection_signed_by'], 'Pat')
        self.assertIsNone(quote(state='OH', rating={'umbi': 'rejected'})[1]['umbi'])  # optional in Ohio
        self.assertIn('PIP to be offered', errors_of(state='TX', rating={'pip': 0}))
        self.assertEqual(quote(state='TX', rating={'pip': 0, 'pip_rejection_signed_by': 'Pat'})[1]['pip'], 0)
        self.assertEqual(quote(state='TX')[1]['pip'], 2500)

    def test_r4_um_cannot_exceed_bi(self):
        self.assertIn('cannot be higher than the BI', errors_of(rating={'bi': '50/100', 'umbi': '100/300'}))

    def test_r5_financed_vehicle_needs_full_coverage(self):
        self.assertIn('financed or leased', errors_of(policy_type='auto_collision',
                                                      vehicle=make_vehicle(lienholder_flag=True)))

    def test_r6_rental_and_glass_need_comprehensive(self):
        self.assertIn('need comprehensive', errors_of(policy_type='auto_collision', rating={'rental': True}))

    def test_r7_term_must_be_6_or_12_months(self):
        self.assertIn('6 or 12 months', errors_of(rating={'term_months': 3}))

    def test_r8_out_of_state_zip_is_referred_not_refused(self):
        result, _ = quote(state='OH', rating={'state': 'GA'})
        self.assertEqual(result.breakdown['state'], 'GA')
        self.assertIn('underwriter', result.breakdown['referrals'][0])

    def test_r10_no_credit_in_california(self):
        good, poor = quote(state='CA', credit_score=820)[0], quote(state='CA', credit_score=540)[0]
        self.assertEqual(good.premium, poor.premium)
        self.assertFalse(good.breakdown['credit']['used'])
        self.assertEqual(credit_tier('OH', 540)[1]['tier'], 'D')
        self.assertLess(quote(credit_score=820)[0].premium, quote(credit_score=540)[0].premium)

    def test_california_good_driver_discount_is_20_percent(self):
        labels = [line['label'] for line in quote(state='CA')[0].breakdown['lines']]
        self.assertIn('Good driver discount (20%)', labels)

    def test_plan_must_match_physical_damage(self):
        self.assertIn('does not include collision', errors_of(policy_type='auto_liability', rating={'coll_deductible': 500}))
        self.assertIn('choose a deductible', errors_of(rating={'comp_deductible': None}))

    def test_vehicle_and_driver_details_are_required(self):
        text = errors_of(rating={'drivers': []}, vehicle=make_vehicle(msrp=None, declared_annual_miles=None))
        for expected in ('at least one driver', 'MSRP', 'annual mileage'):
            self.assertIn(expected, text)
        self.assertIn('Choose a policy state', errors_of(vehicle=make_vehicle(garaging_zip='10001')))  # New York
