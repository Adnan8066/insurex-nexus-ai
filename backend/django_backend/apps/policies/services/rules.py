"""Business rules for US personal auto quotes (docs/US_POLICY_SPEC.md §3).

`prepare_auto_quote` turns a quote request into rating inputs, applying defaults and
checking the rules. Failed rules raise RatingError with plain-English reasons; nothing is
rated until every rule passes. Rules that need an underwriter, not a refusal, are
returned as referrals.

  R1  BI and PD limits are at least the state minimum
  R2  Coverages the state requires are present (FL: PIP and PD)
  R3  Coverages the state must offer (UM; PIP in TX) are selected or rejected in writing
  R4  UMBI never exceeds BI
  R5  A vehicle with a lienholder has COLL and COMP
  R6  RENTAL and GLASS0 need COMP on that vehicle
  R7  Term is 6 or 12 months (the end date is set from it)
  R8  Garaging ZIP is in the policy state, otherwise referred to an underwriter
  R10 Rating factors the state forbids are never used (credit in CA; gender is never used)
  Plan rules: the plan type matches the physical-damage coverages chosen.

R9 (every household driver listed or excluded) needs household driver records; it is
added with the Driver model in Phase 2.
"""

from datetime import date

from django.conf import settings
from django.utils.dateparse import parse_date

from .rating import RatingError, rate_policy

# Physical-damage coverages each plan must have (True), must not have (False).
PLAN_PHYSICAL_DAMAGE = {
    'auto_liability': {'COLL': False, 'COMP': False},
    'auto_collision': {'COLL': True, 'COMP': False},
    'auto_comprehensive': {'COLL': True, 'COMP': True},
}
DEFAULT_DEDUCTIBLE = 500
USAGES = ('commute', 'pleasure', 'business', 'rideshare')


def _split(limit):
    per_person, per_accident = (int(part) for part in str(limit).split('/'))
    return per_person, per_accident


def state_for_zip(zip_code):
    """Launch state for a 5-digit ZIP, or None when it is outside the launch states."""
    if not zip_code or len(str(zip_code)) != 5 or not str(zip_code).isdigit():
        return None
    zip3 = int(str(zip_code)[:3])
    for state in settings.US_STATE_RULES:
        if state == 'rules_checked_on':
            continue
        if any(low <= zip3 <= high for low, high in settings.US_STATE_RULES[state]['zip3']):
            return state
    return None


def _bool(value):
    return value in (True, 'true', 'True', 1, '1', 'yes')


def _int_or_none(value):
    if value in (None, '', 'none', 'None'):
        return None
    return int(value)


def _drivers(raw, start, errors):
    drivers = []
    if not isinstance(raw, list) or not raw:
        errors.append('List at least one driver.')
        return drivers
    for number, item in enumerate(raw, start=1):
        name = (item or {}).get('name') or f'Driver {number}'
        dob = parse_date(str((item or {}).get('date_of_birth') or ''))
        if dob is None:
            errors.append(f'{name}: enter a date of birth.')
            continue
        age = start.year - dob.year - ((start.month, start.day) < (dob.month, dob.day))
        if age < 16:
            errors.append(f'{name}: drivers must be at least 16.')
            continue
        try:
            years_licensed = int(item.get('years_licensed'))
            violations = int(item.get('violations_3yr') or 0)
            at_fault = int(item.get('at_fault_accidents_3yr') or 0)
        except (TypeError, ValueError):
            errors.append(f'{name}: years licensed, violations and at-fault accidents must be whole numbers.')
            continue
        if years_licensed < 0 or violations < 0 or at_fault < 0 or years_licensed > age - 14:
            errors.append(f'{name}: check years licensed, violations and at-fault accidents.')
            continue
        drivers.append({'name': name, 'date_of_birth': dob, 'years_licensed': years_licensed,
                        'violations_3yr': violations, 'at_fault_accidents_3yr': at_fault})
    return drivers


def prepare_auto_quote(*, policy_type, rating, vehicle, credit_score=None, start_date=None,
                       payment_frequency='annual'):
    """Validate a quote request and return (rate_policy kwargs, selections, referrals).

    `rating` is policy_terms['rating'] from the request; `vehicle` is the Vehicle record.
    """
    tables = settings.US_RATING_TABLES
    rating = dict(rating or {})
    errors, referrals = [], []
    start = start_date or date.today()
    if policy_type not in PLAN_PHYSICAL_DAMAGE:
        raise RatingError('Only personal auto plans can be rated.')

    # Vehicle details used for rating.
    garaging_zip = (vehicle.garaging_zip or '').strip()
    zip_state = state_for_zip(garaging_zip)
    if not garaging_zip:
        errors.append('Add the garaging ZIP code to the vehicle record.')
    state = (rating.get('state') or zip_state or '').upper()
    if state not in settings.US_STATE_RULES:
        raise RatingError(errors + ['Choose a policy state: OH, TX, FL, GA or CA.'])
    rules = settings.US_STATE_RULES[state]
    if garaging_zip and zip_state != state:  # R8
        referrals.append(f'Garaging ZIP {garaging_zip} is not in {rules["name"]}. '
                         'An underwriter must review it before the policy is issued.')
    usage = vehicle.declared_usage or 'commute'
    if usage not in USAGES:
        errors.append('Vehicle usage must be commute, pleasure, business or rideshare.')
    if vehicle.declared_annual_miles is None:
        errors.append('Add the declared annual mileage to the vehicle record.')

    # R7: term.
    try:
        term_months = int(rating.get('term_months') or 12)
    except (TypeError, ValueError):
        term_months = 0
    if term_months not in tables['term_months']:
        errors.append('The policy term must be 6 or 12 months.')

    # Policy-level coverages.
    bi_raw = rating.get('bi', 'state_min')
    if bi_raw in (None, '', 'none'):
        bi = None
    elif bi_raw == 'state_min':
        bi = rules['min_bi'] or '10/20'  # FL: Lumora's financial-responsibility floor
    else:
        bi = str(bi_raw)
    if bi is not None and bi not in tables['bi_limit_factor']:
        errors.append(f'BI limit {bi} is not offered.')
        bi = None
    if bi is None and rules['bi_required']:
        errors.append(f'{rules["name"]} requires bodily injury liability.')  # R1
    if bi and rules['min_bi']:
        if any(chosen < minimum for chosen, minimum in zip(_split(bi), _split(rules['min_bi']))):
            errors.append(f'BI {bi} is below the {rules["name"]} minimum of {rules["min_bi"]}.')  # R1

    pd_raw = rating.get('pd', 'state_min')
    pd = rules['min_pd'] if pd_raw in (None, '', 'state_min') else _int_or_none(pd_raw)
    if pd not in tables['pd_limit_factor']:
        errors.append(f'PD limit {pd} is not offered.')
    elif pd < rules['min_pd']:
        errors.append(f'PD ${pd:,} is below the {rules["name"]} minimum of ${rules["min_pd"]:,}.')  # R1/R2

    um_choice = rating.get('umbi', 'equal_bi' if bi else 'rejected')
    if um_choice == 'rejected':
        umbi = None
    elif um_choice == 'equal_bi':
        umbi = bi
    elif um_choice == 'state_min':
        umbi = rules['min_bi'] or '10/20'
    else:
        umbi = str(um_choice)
    if umbi is not None and umbi not in tables['bi_limit_factor']:
        errors.append(f'UM limit {umbi} is not offered.')
        umbi = None
    if umbi and (not bi or any(u > b for u, b in zip(_split(umbi), _split(bi)))):
        errors.append('Uninsured motorist limits cannot be higher than the BI limits.')  # R4
    um_rejected_by = (rating.get('um_rejection_signed_by') or '').strip()
    if umbi is None and rules['um_must_offer'] and not um_rejected_by:
        errors.append(f'{rules["name"]} requires uninsured motorist cover to be offered. '
                      'Select it, or record who rejected it in writing.')  # R3

    pip_rules = rules['pip']
    pip_default = pip_rules['options'][-1] if pip_rules['required'] else (2500 if pip_rules['must_offer'] else 0)
    try:
        pip = int(rating.get('pip', pip_default) or 0)
    except (TypeError, ValueError):
        pip = -1
    if pip and pip not in pip_rules['options']:
        errors.append(f'PIP ${pip:,} is not offered in {rules["name"]}.')
    if pip_rules['required'] and not pip:
        errors.append(f'{rules["name"]} requires personal injury protection (PIP).')  # R2
    pip_rejected_by = (rating.get('pip_rejection_signed_by') or '').strip()
    if pip_rules['must_offer'] and not pip_rules['required'] and not pip and not pip_rejected_by:
        errors.append(f'{rules["name"]} requires PIP to be offered. '
                      'Select it, or record who rejected it in writing.')  # R3

    try:
        medpay = int(rating.get('medpay') or 0)
    except (TypeError, ValueError):
        medpay = -1
    if medpay and medpay not in tables['medpay_limit_factor']:
        errors.append(f'MedPay ${medpay:,} is not offered.')

    # Vehicle-level coverages.
    plan = PLAN_PHYSICAL_DAMAGE[policy_type]
    coll = _int_or_none(rating.get('coll_deductible', DEFAULT_DEDUCTIBLE if plan['COLL'] else None))
    comp = _int_or_none(rating.get('comp_deductible', DEFAULT_DEDUCTIBLE if plan['COMP'] else None))
    for code, value, table in (('COLL', coll, 'coll_deductible_factor'), ('COMP', comp, 'comp_deductible_factor')):
        if plan[code] and value is None:
            errors.append(f'This plan includes {"collision" if code == "COLL" else "comprehensive"}; choose a deductible.')
        if not plan[code] and value is not None:
            errors.append(f'This plan does not include {"collision" if code == "COLL" else "comprehensive"}.')
        if value is not None and value not in tables[table]:
            errors.append(f'A ${value:,} {"collision" if code == "COLL" else "comprehensive"} deductible is not offered.')
    if vehicle.lienholder_flag and (coll is None or comp is None):  # R5
        errors.append('A financed or leased vehicle needs both collision and comprehensive.')
    rental, towing, glass0 = _bool(rating.get('rental')), _bool(rating.get('towing')), _bool(rating.get('glass0'))
    if (rental or glass0) and comp is None:  # R6
        errors.append('Rental reimbursement and full glass need comprehensive on the vehicle.')
    if (coll is not None or comp is not None) and not vehicle.msrp:
        errors.append('Add the MSRP to the vehicle record to price collision and comprehensive.')

    drivers = _drivers(rating.get('drivers'), start, errors)
    if errors:
        raise RatingError(errors)

    one_payment = {12: {'annual'}, 6: {'annual', 'semi_annual'}}[term_months]
    kwargs = {
        'state': state,
        'coverages': {'bi': bi, 'pd': pd, 'umbi': umbi, 'pip': pip, 'medpay': medpay},
        'vehicles': [{
            'label': f'{vehicle.year} {vehicle.make} {vehicle.model}',
            'year': vehicle.year, 'msrp': vehicle.msrp, 'segment': vehicle.segment,
            'garaging_zip': garaging_zip, 'annual_miles': vehicle.declared_annual_miles, 'usage': usage,
            'coll_deductible': coll, 'comp_deductible': comp,
            'rental': rental, 'towing': towing, 'glass0': glass0,
        }],
        'drivers': drivers,
        # R10: credit is passed through, and the engine drops it where the state forbids it.
        'credit_score': credit_score,
        'homeowner': _bool(rating.get('homeowner')),
        'multi_car': _bool(rating.get('multi_car')),
        'paid_in_full': payment_frequency in one_payment,
        'term_months': term_months,
        'as_of': start,
    }
    selections = {
        'state': state, 'term_months': term_months, 'bi': bi, 'pd': pd, 'umbi': umbi,
        'um_rejection_signed_by': um_rejected_by if umbi is None else '',
        'pip': pip, 'pip_rejection_signed_by': pip_rejected_by if not pip else '', 'medpay': medpay,
        'coll_deductible': coll, 'comp_deductible': comp, 'rental': rental, 'towing': towing, 'glass0': glass0,
        'homeowner': kwargs['homeowner'], 'multi_car': kwargs['multi_car'],
        'drivers': [{**d, 'date_of_birth': d['date_of_birth'].isoformat()} for d in drivers],
    }
    return kwargs, selections, referrals


def quote_auto_policy(**kwargs):
    """Validate and rate. Returns (PremiumQuote, selections)."""
    rate_kwargs, selections, referrals = prepare_auto_quote(**kwargs)
    quote = rate_policy(**rate_kwargs)
    quote.breakdown['referrals'] = referrals
    vehicle = quote.breakdown['vehicles'][0]
    if 'acv_estimate' in vehicle:
        quote.breakdown['coverage_limit'] = vehicle['acv_estimate']
        quote.breakdown['coverage_limit_label'] = 'Estimated vehicle value (ACV)'
    else:
        bi = selections['bi']
        quote.breakdown['coverage_limit'] = str(_split(bi)[1] * 1000) if bi else str(selections['pd'])
        quote.breakdown['coverage_limit_label'] = ('Bodily injury limit per accident' if bi
                                                   else 'Property damage limit')
    return quote, selections
