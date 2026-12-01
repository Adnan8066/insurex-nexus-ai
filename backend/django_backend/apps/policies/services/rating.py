"""US personal auto premium estimates (docs/US_POLICY_SPEC.md §5).

Premium is calculated per vehicle and per coverage, then summed:

    coverage premium = base rate[state, coverage]
                     x territory factor[garaging ZIP3]
                     x driver class factor        (age, years licensed, violations, at-fault accidents)
                     x vehicle factor             (ACV from MSRP and age, and segment; COLL/COMP only)
                     x limit or deductible factor
                     x credit tier factor         (only where the state allows it)
                     x usage and mileage factor
                     x term factor                (6- or 12-month term)
    vehicle premium  = sum of coverage premiums x discounts (multi-car, homeowner, paid in full, good driver),
                       never below the minimum premium per vehicle
    policy premium   = sum of vehicle premiums + state fees

Rates and state rules come from settings.US_RATING_TABLES and settings.US_STATE_RULES
(config/us_rating.py). Figures there are marked SPEC or PLACEHOLDER; quotes are
indicative estimates, not filed rates. The business rules checked before rating
(R1-R8, R10 and plan rules) are in rules.py.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings

CENT = Decimal('0.01')
ONE = Decimal('1')
FOUR_PLACES = Decimal('0.0001')

COVERAGE_LABELS = {
    'BI': 'Bodily injury liability',
    'PD': 'Property damage liability',
    'UMBI': 'Uninsured/underinsured motorist BI',
    'PIP': 'Personal injury protection',
    'MEDPAY': 'Medical payments',
    'COLL': 'Collision',
    'COMP': 'Comprehensive',
    'RENTAL': 'Rental reimbursement',
    'TOW': 'Towing and labor',
    'GLASS0': 'Full glass (no deductible)',
}


class RatingError(ValueError):
    """A quote that cannot be rated. `errors` lists every problem in plain English."""

    def __init__(self, errors):
        self.errors = list(errors) if isinstance(errors, (list, tuple)) else [str(errors)]
        super().__init__(' '.join(self.errors))


@dataclass(frozen=True)
class PremiumQuote:
    premium: Decimal
    breakdown: dict
    referrals: list = field(default_factory=list)

    def as_dict(self):
        return self.breakdown


def tables():
    return settings.US_RATING_TABLES


def state_rules(state):
    return settings.US_STATE_RULES[state]


def money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def dec(value):
    return Decimal(str(value))


def _band(bands, value):
    for low, high, factor in bands:
        if low <= value <= high:
            return dec(factor)
    raise RatingError(f'No rating band for {value}.')


def age_on(date_of_birth, as_of):
    years = as_of.year - date_of_birth.year
    if (as_of.month, as_of.day) < (date_of_birth.month, date_of_birth.day):
        years -= 1
    return years


def territory_factor(state, garaging_zip):
    """Factor for the garaging ZIP3; 1.00 when the ZIP3 is not listed for the state."""
    zip3 = str(garaging_zip or '')[:3]
    return dec(tables()['territory'].get(state, {}).get(zip3, '1.00')), zip3


def driver_class(driver, as_of):
    """Class factor for one driver, with the parts that make it up."""
    t = tables()
    age = age_on(driver['date_of_birth'], as_of)
    years_licensed = int(driver['years_licensed'])
    violations = int(driver.get('violations_3yr') or 0)
    at_fault = int(driver.get('at_fault_accidents_3yr') or 0)
    age_f = _band(t['driver_age_factor'], age)
    licensed_f = _band(t['years_licensed_factor'], years_licensed)
    violation_f = dec(t['violation_factor_each']) ** min(violations, t['violation_max_counted'])
    at_fault_f = dec(t['at_fault_factor_each']) ** min(at_fault, t['at_fault_max_counted'])
    good_driver = (violations == 0 and at_fault == 0
                   and years_licensed >= t['good_driver_min_years_licensed'])
    return {
        'name': driver.get('name') or 'Driver',
        'age': age,
        'years_licensed': years_licensed,
        'violations_3yr': violations,
        'at_fault_accidents_3yr': at_fault,
        'factors': {'age': str(age_f), 'years_licensed': str(licensed_f),
                    'violations': str(violation_f.quantize(FOUR_PLACES)),
                    'at_fault_accidents': str(at_fault_f.quantize(FOUR_PLACES))},
        'class_factor': age_f * licensed_f * violation_f * at_fault_f,
        'good_driver': good_driver,
    }


def credit_tier(state, credit_score):
    """(factor, detail). Never used where the state forbids credit-based rating (R10)."""
    rules = state_rules(state)
    if not rules['credit_allowed']:
        return ONE, {'used': False, 'reason': f'{rules["name"]} does not allow credit-based rating.'}
    if credit_score is None:
        return ONE, {'used': False, 'reason': 'No credit-based insurance score on file; neutral factor used.'}
    tiers = tables()['credit_tiers']
    for minimum, tier, factor in tiers:
        if int(credit_score) >= minimum:
            return dec(factor), {'used': True, 'tier': tier, 'factor': factor}
    _, tier, factor = tiers[-1]
    return dec(factor), {'used': True, 'tier': tier, 'factor': factor}


def estimated_acv(msrp, model_year, as_of):
    """Actual cash value estimate: MSRP reduced for each year of age, with a floor (PLACEHOLDER)."""
    t = tables()
    age = max(0, as_of.year - int(model_year))
    share = max(dec(t['acv_yearly_retention']) ** age, dec(t['acv_floor_share']))
    return money(dec(msrp) * share), age


def usage_mileage_factor(usage, annual_miles):
    t = tables()
    usage_f = dec(t['usage_factor'][usage])
    for low, high, band, factor in t['mileage_bands']:
        if low <= int(annual_miles) <= high:
            return usage_f * dec(factor), {'usage': usage, 'usage_factor': str(usage_f),
                                           'mileage_band': band, 'mileage_factor': factor}
    raise RatingError('Annual mileage is out of range.')


def _coverage_list(coverages, vehicle):
    """(code, limit text, limit or deductible factor) for each rated coverage on this vehicle."""
    t = tables()
    rows = []
    if coverages.get('bi'):
        rows.append(('BI', coverages['bi'], dec(t['bi_limit_factor'][coverages['bi']])))
    rows.append(('PD', f'${coverages["pd"]:,}', dec(t['pd_limit_factor'][coverages['pd']])))
    if coverages.get('umbi'):
        rows.append(('UMBI', coverages['umbi'], dec(t['bi_limit_factor'][coverages['umbi']])))
    if coverages.get('pip'):
        rows.append(('PIP', f'${coverages["pip"]:,}', dec(t['pip_limit_factor'][coverages['pip']])))
    if coverages.get('medpay'):
        rows.append(('MEDPAY', f'${coverages["medpay"]:,}', dec(t['medpay_limit_factor'][coverages['medpay']])))
    if vehicle.get('coll_deductible') is not None:
        ded = int(vehicle['coll_deductible'])
        rows.append(('COLL', f'${ded:,} deductible', dec(t['coll_deductible_factor'][ded])))
    if vehicle.get('comp_deductible') is not None:
        ded = int(vehicle['comp_deductible'])
        rows.append(('COMP', f'${ded:,} deductible', dec(t['comp_deductible_factor'][ded])))
    return rows


def _rate_vehicle(state, coverages, vehicle, class_factor, credit_f, term_factor, as_of):
    """Coverage premiums for one vehicle at the given driver class factor."""
    t = tables()
    base = t['base_rates'][state]
    terr_f, zip3 = territory_factor(state, vehicle['garaging_zip'])
    use_f, use_detail = usage_mileage_factor(vehicle['usage'], vehicle['annual_miles'])
    physical = vehicle.get('coll_deductible') is not None or vehicle.get('comp_deductible') is not None
    acv = acv_age = None
    acv_f = seg_coll = seg_comp = ONE
    if physical:
        acv, acv_age = estimated_acv(vehicle['msrp'], vehicle['year'], as_of)
        acv_f = (acv / dec(t['acv_reference'])) ** dec(t['acv_exponent'])
        seg = t['segment_factor'].get(vehicle.get('segment') or '', ('1.00', '1.00'))
        seg_coll, seg_comp = dec(seg[0]), dec(seg[1])
    comp_class = class_factor ** dec(t['comp_driver_exponent'])

    lines = []
    for code, limit_text, limit_f in _coverage_list(coverages, vehicle):
        factors = {'base': base[code], 'territory': str(terr_f), 'limit_or_deductible': str(limit_f),
                   'credit': str(credit_f), 'usage_mileage': str(use_f.quantize(FOUR_PLACES)),
                   'term': str(term_factor.quantize(FOUR_PLACES))}
        product = dec(base[code]) * terr_f * limit_f * credit_f * use_f * term_factor
        if code == 'COMP':
            product *= comp_class * acv_f * seg_comp
            factors.update(driver_class=str(comp_class.quantize(FOUR_PLACES)),
                           vehicle=str((acv_f * seg_comp).quantize(FOUR_PLACES)))
        elif code == 'COLL':
            product *= class_factor * acv_f * seg_coll
            factors.update(driver_class=str(class_factor.quantize(FOUR_PLACES)),
                           vehicle=str((acv_f * seg_coll).quantize(FOUR_PLACES)))
        else:
            product *= class_factor
            factors.update(driver_class=str(class_factor.quantize(FOUR_PLACES)))
        lines.append({'code': code, 'label': COVERAGE_LABELS[code], 'limit': limit_text,
                      'factors': factors, 'premium': money(product)})

    for code, flag, price_key, terms_key in (('RENTAL', 'rental', 'rental_premium', 'rental_terms'),
                                             ('TOW', 'towing', 'towing_premium', 'towing_terms'),
                                             ('GLASS0', 'glass0', 'glass0_premium', None)):
        if vehicle.get(flag):
            lines.append({'code': code, 'label': COVERAGE_LABELS[code], 'limit': t[terms_key] if terms_key else '',
                          'factors': {'flat': t[price_key], 'term': str(term_factor.quantize(FOUR_PLACES))},
                          'premium': money(dec(t[price_key]) * term_factor)})
    detail = {'territory_zip3': zip3, 'territory_factor': str(terr_f), **use_detail}
    if acv is not None:
        detail.update(acv_estimate=str(acv), vehicle_age_years=acv_age, segment=vehicle.get('segment') or 'unknown')
    return lines, detail


def rate_policy(*, state, coverages, vehicles, drivers, credit_score=None, homeowner=False,
                multi_car=False, paid_in_full=False, term_months=12, as_of=None):
    """Rate a policy whose inputs have passed rules.validate(). Returns a PremiumQuote."""
    t = tables()
    rules = state_rules(state)
    as_of = as_of or date.today()
    term_factor = dec(term_months) / dec(12)
    credit_f, credit_detail = credit_tier(state, credit_score)
    rated = sorted((driver_class(d, as_of) for d in drivers), key=lambda d: d['class_factor'], reverse=True)

    # Highest-rated driver goes on the highest-rated vehicle (PLACEHOLDER: an internal choice).
    # Extra vehicles get the lowest-rated driver.
    def reference_cost(vehicle):
        lines, _ = _rate_vehicle(state, coverages, vehicle, ONE, ONE, ONE, as_of)
        return sum(line['premium'] for line in lines)
    order = sorted(range(len(vehicles)), key=lambda i: reference_cost(vehicles[i]), reverse=True)
    assignment = {index: rated[min(rank, len(rated) - 1)] for rank, index in enumerate(order)}

    policy_discounts = []
    if multi_car or len(vehicles) > 1:
        policy_discounts.append(('Multi-car discount', dec(t['discounts']['multi_car'])))
    if homeowner:
        policy_discounts.append(('Homeowner discount', dec(t['discounts']['homeowner'])))
    if paid_in_full:
        policy_discounts.append(('Paid-in-full discount', dec(t['discounts']['paid_in_full'])))

    minimum = money(dec(t['min_premium_per_vehicle']) * term_factor)
    flat_lines, vehicle_rows = [], []
    for index, vehicle in enumerate(vehicles):
        driver = assignment[index]
        lines, detail = _rate_vehicle(state, coverages, vehicle, driver['class_factor'], credit_f, term_factor, as_of)
        prefix = f'{vehicle["label"]}: ' if len(vehicles) > 1 else ''
        running = sum((line['premium'] for line in lines), Decimal('0.00'))
        discounts = list(policy_discounts)
        if driver['good_driver']:
            discounts.append(('Good driver discount', dec(rules['good_driver_discount'])))
        discount_rows = []
        for label, factor in discounts:
            amount = money(running * (ONE - factor))
            running -= amount
            discount_rows.append({'label': f'{label} ({(ONE - factor) * 100:.0f}%)', 'amount': -amount})
        adjustment = max(Decimal('0.00'), minimum - running)
        for line in lines:
            limit = f' {line["limit"]}' if line['limit'] else ''
            flat_lines.append({'label': f'{prefix}{line["label"]}{limit}', 'amount': line['premium']})
        for row in discount_rows:
            flat_lines.append({'label': f'{prefix}{row["label"]}', 'amount': row['amount']})
        if adjustment:
            flat_lines.append({'label': f'{prefix}Minimum premium adjustment', 'amount': adjustment})
        vehicle_rows.append({
            'label': vehicle['label'],
            'assigned_driver': driver['name'],
            **detail,
            'coverages': [{**line, 'premium': str(line['premium'])} for line in lines],
            'discounts': [{**row, 'amount': str(row['amount'])} for row in discount_rows],
            'minimum_premium_adjustment': str(adjustment),
            'vehicle_premium': str(running + adjustment),
        })

    for fee in rules.get('state_fees', []):
        flat_lines.append({'label': fee['label'], 'amount': money(fee['amount'])})

    total = sum((line['amount'] for line in flat_lines), Decimal('0.00'))
    first = vehicles[0]
    deductible = first.get('coll_deductible')
    if deductible is None:
        deductible = first.get('comp_deductible') or 0
    breakdown = {
        'rating_version': t['rating_version'],
        'currency': t['currency'],
        'estimate_only': True,
        # Every quote says where its rates come from, so demo figures are never shown as filed rates.
        'tariff_source': 'INDICATIVE_DEMO_TARIFF',
        'state': state,
        'state_name': rules['name'],
        'state_rules_checked_on': settings.US_STATE_RULES['rules_checked_on'],
        'term_months': int(term_months),
        'coverages': {key: coverages.get(key) for key in ('bi', 'pd', 'umbi', 'pip', 'medpay')},
        'credit': credit_detail,
        'drivers': [{**{k: v for k, v in d.items() if k != 'class_factor'},
                     'class_factor': str(d['class_factor'].quantize(FOUR_PLACES))} for d in rated],
        'vehicles': vehicle_rows,
        'deductible': str(deductible),
        'lines': [{'label': line['label'], 'amount': str(line['amount'])} for line in flat_lines],
        'subtotal': str(total),
        'total': str(total),
        'annual_equivalent': str(money(total / term_factor)),
    }
    return PremiumQuote(premium=total, breakdown=breakdown)
