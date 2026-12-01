"""US personal auto rating tables and state rules (docs/US_POLICY_SPEC.md §4–§5).

Imported into settings as US_STATE_RULES and US_RATING_TABLES so tests can override them.

Every figure is marked:
  SPEC        from statute or a regulator, as recorded in US_POLICY_SPEC.md §4
  PLACEHOLDER an internal choice, or a starting value from the Lumora generator's `pricing`
              block. Indicative only, not filed rates. Replace with the carrier's filed
              rates before any quote is used for a real contract.

State rules change, often yearly. Check each against the state's Department of Insurance
and update `rules_checked_on` when you do.
"""

LAUNCH_STATES = ('OH', 'TX', 'FL', 'GA', 'CA')

US_STATE_RULES = {
    'rules_checked_on': '2026-11-24',  # date the §4 table in US_POLICY_SPEC.md was written; not yet verified with each DOI
    'OH': {
        'name': 'Ohio',
        'min_bi': '25/50',                  # SPEC
        'min_pd': 25000,                    # SPEC
        'bi_required': True,                # SPEC
        'pip': {'required': False, 'must_offer': False, 'options': [0]},  # SPEC: not no-fault
        'um_must_offer': False,             # SPEC: optional
        'credit_allowed': True,             # SPEC
        'gender_allowed': True,             # SPEC (gender is not used by this engine anywhere)
        'good_driver_discount': '0.90',     # PLACEHOLDER
        'state_fees': [],                   # PLACEHOLDER: none modelled
        'zip3': [(430, 459)],               # USPS ZIP3 ranges for the state
    },
    'TX': {
        'name': 'Texas',
        'min_bi': '30/60',
        'min_pd': 25000,
        'bi_required': True,
        # SPEC: PIP $2,500 must be offered and can be rejected in writing.
        'pip': {'required': False, 'must_offer': True, 'options': [0, 2500, 5000, 10000]},
        'um_must_offer': True,              # SPEC: rejectable in writing
        'credit_allowed': True,             # SPEC: allowed, with limits
        'gender_allowed': True,
        'good_driver_discount': '0.90',
        'state_fees': [],
        'zip3': [(750, 799), (885, 885)],
    },
    'FL': {
        'name': 'Florida',
        'min_bi': None,                     # SPEC: no BI required for most drivers
        'min_pd': 10000,                    # SPEC
        'bi_required': False,
        'pip': {'required': True, 'must_offer': True, 'options': [10000]},  # SPEC: no-fault, PIP $10,000 required
        'um_must_offer': True,
        'credit_allowed': True,             # SPEC: allowed, but not as the only factor
        'gender_allowed': True,
        'good_driver_discount': '0.90',
        'state_fees': [],
        'zip3': [(320, 349)],
    },
    'GA': {
        'name': 'Georgia',
        'min_bi': '25/50',
        'min_pd': 25000,
        'bi_required': True,
        'pip': {'required': False, 'must_offer': False, 'options': [0]},
        'um_must_offer': True,              # SPEC: rejectable in writing; added-on vs reduced-by is not modelled yet
        'credit_allowed': True,
        'gender_allowed': True,
        'good_driver_discount': '0.90',
        'state_fees': [],
        'zip3': [(300, 319), (398, 399)],
    },
    'CA': {
        'name': 'California',
        'min_bi': '30/60',                  # SPEC: since 2025-01-01
        'min_pd': 15000,
        'bi_required': True,
        'pip': {'required': False, 'must_offer': False, 'options': [0]},
        'um_must_offer': True,
        'credit_allowed': False,            # SPEC: credit-based insurance scores not allowed
        'gender_allowed': False,            # SPEC
        # SPEC: Prop 103 requires a good-driver discount of at least 20%.
        'good_driver_discount': '0.80',
        'state_fees': [],
        'zip3': [(900, 961)],
    },
}

US_RATING_TABLES = {
    'rating_version': 'us-pa-v1',
    'currency': 'USD',
    # PLACEHOLDER: annual base rate per vehicle at the reference point
    # (BI 50/100, PD 50,000, UMBI 50/100, MedPay 5,000, $500 deductibles, $20,000 ACV,
    # class factor 1.00, territory 1.00). Calibrated so a clean 40-year-old with a
    # mid-size sedan lands near published state averages; not filed rates.
    'base_rates': {
        'OH': {'BI': '235', 'PD': '190', 'UMBI': '60', 'PIP': '0', 'MEDPAY': '26', 'COLL': '560', 'COMP': '215'},
        'TX': {'BI': '340', 'PD': '275', 'UMBI': '85', 'PIP': '95', 'MEDPAY': '34', 'COLL': '755', 'COMP': '330'},
        'FL': {'BI': '430', 'PD': '360', 'UMBI': '140', 'PIP': '320', 'MEDPAY': '45', 'COLL': '730', 'COMP': '280'},
        'GA': {'BI': '375', 'PD': '305', 'UMBI': '95', 'PIP': '0', 'MEDPAY': '36', 'COLL': '700', 'COMP': '300'},
        'CA': {'BI': '330', 'PD': '285', 'UMBI': '80', 'PIP': '0', 'MEDPAY': '32', 'COLL': '815', 'COMP': '235'},
    },
    # PLACEHOLDER: territory factor by garaging ZIP3, relative to the state base (1.00 when not listed).
    # Metro groupings follow the Lumora generator's refdata.
    'territory': {
        'OH': {'430': '1.00', '432': '1.02', '440': '1.05', '441': '1.08', '448': '0.82', '458': '0.82'},
        'TX': {'750': '1.10', '751': '1.10', '752': '1.12', '760': '1.05', '761': '1.05',
               '770': '1.18', '772': '1.20', '773': '1.15', '774': '1.12',
               '780': '0.98', '781': '0.98', '782': '1.00', '786': '0.95', '787': '0.96',
               '756': '0.75', '757': '0.75'},
        'FL': {'330': '1.30', '331': '1.35', '333': '1.25', '335': '1.05', '336': '1.08', '337': '1.02',
               '327': '1.00', '328': '1.02', '320': '0.92', '322': '0.94'},
        'GA': {'300': '1.12', '301': '1.10', '303': '1.18', '310': '0.80', '312': '0.82'},
        'CA': {'900': '1.28', '902': '1.22', '906': '1.18', '910': '1.15', '913': '1.15', '917': '1.12',
               '919': '0.98', '920': '0.98', '921': '1.00', '940': '1.08', '945': '1.05', '950': '1.06',
               '951': '1.04', '956': '0.95', '958': '0.96'},
    },
    # PLACEHOLDER (Lumora `youngest_driver_factor`): driver age band -> factor.
    'driver_age_factor': [(16, 20, '2.30'), (21, 24, '1.55'), (25, 29, '1.15'), (30, 59, '1.00'),
                          (60, 69, '0.94'), (70, 120, '1.12')],
    # PLACEHOLDER: years licensed -> factor (inexperience surcharge on top of age).
    'years_licensed_factor': [(0, 2, '1.20'), (3, 5, '1.05'), (6, 200, '1.00')],
    'violation_factor_each': '1.22',        # PLACEHOLDER (Lumora), counted up to 4
    'violation_max_counted': 4,
    'at_fault_factor_each': '1.30',         # PLACEHOLDER, counted up to 3
    'at_fault_max_counted': 3,
    # PLACEHOLDER: comprehensive losses depend less on the driver, so COMP takes the
    # class factor to this power (Lumora uses 0.6).
    'comp_driver_exponent': '0.6',
    # PLACEHOLDER (Lumora `credit_factor`): tier from credit score, used only where the state allows it.
    'credit_tiers': [(760, 'A', '0.80'), (700, 'B', '0.95'), (620, 'C', '1.12'), (300, 'D', '1.38')],
    # PLACEHOLDER (Lumora): usage and annual-mileage factors.
    'usage_factor': {'commute': '1.00', 'pleasure': '0.93', 'business': '1.10', 'rideshare': '1.90'},
    'mileage_bands': [(0, 7499, 'low', '0.90'), (7500, 15000, 'mid', '1.00'), (15001, 10**7, 'high', '1.15')],
    # PLACEHOLDER: vehicle symbol. ACV is estimated from MSRP and age; COLL and COMP scale with
    # (ACV / reference) ** exponent, times a segment relativity (Lumora SEGMENT_REL: coll, comp).
    'acv_reference': '20000',
    'acv_exponent': '0.75',
    'acv_yearly_retention': '0.85',
    'acv_floor_share': '0.15',
    'segment_factor': {
        'sedan_small': ('1.10', '0.95'), 'sedan_mid': ('1.05', '0.95'), 'suv_small': ('0.95', '0.95'),
        'suv_mid': ('1.00', '1.00'), 'suv_large': ('1.00', '1.05'), 'pickup': ('0.95', '1.05'),
        'minivan': ('0.85', '0.90'), 'wagon': ('0.85', '0.95'), 'luxury': ('1.00', '1.05'),
        'luxury_suv': ('0.95', '1.05'), 'sports': ('1.30', '1.10'), 'ev': ('1.05', '1.10'),
    },
    # PLACEHOLDER (Lumora BI_F): increased-limit factors, BI and UMBI.
    'bi_limit_factor': {'10/20': '0.70', '15/30': '0.75', '25/50': '0.85', '30/60': '0.88',
                        '50/100': '1.00', '100/300': '1.18', '250/500': '1.36'},
    'pd_limit_factor': {10000: '0.85', 15000: '0.88', 25000: '0.92', 50000: '1.00', 100000: '1.08'},
    'medpay_limit_factor': {1000: '0.55', 5000: '1.00', 10000: '1.30'},
    # PLACEHOLDER: PIP factor relative to the state's PIP base rate.
    'pip_limit_factor': {2500: '1.00', 5000: '1.35', 10000: '1.80'},
    'pip_base_limit': {'TX': 2500, 'FL': 10000},
    # PLACEHOLDER (Lumora COLL_DED_F / COMP_DED_F): deductible factors.
    'coll_deductible_factor': {250: '1.15', 500: '1.00', 1000: '0.84', 2000: '0.70'},
    'comp_deductible_factor': {0: '1.35', 250: '1.12', 500: '1.00', 1000: '0.84'},
    # PLACEHOLDER: flat annual prices for the per-vehicle extras.
    'rental_premium': '36',                 # $30/day, $900 maximum
    'rental_terms': '$30/day, $900 max',
    'towing_premium': '14',                 # $75 per disablement
    'towing_terms': '$75 per disablement',
    'glass0_premium': '48',                 # full glass, no deductible
    # PLACEHOLDER (Lumora): discounts.
    'discounts': {'multi_car': '0.90', 'homeowner': '0.95', 'paid_in_full': '0.93'},
    'good_driver_min_years_licensed': 3,    # PLACEHOLDER eligibility; CA's Prop 103 test is stricter
    'min_premium_per_vehicle': '420',       # PLACEHOLDER (Lumora), annual
    'term_months': (6, 12),
}
