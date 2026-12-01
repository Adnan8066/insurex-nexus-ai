"""Demo US personal auto plans shown to customers for viewing and comparison.

These are illustrative plans for the demonstration app. The "from" prices are sample
annual premiums for a clean 40-year-old driver with a mid-size sedan in Columbus, OH,
from the indicative rating tables (config/us_rating.py). They are not insurer quotes.
"""

DEMO_NOTICE = ('Demonstration plans for OH, TX, FL, GA and CA. Premium estimates are sample values, '
               'not insurer quotes. Your price depends on your state, ZIP code, drivers and vehicle.')

PLAN_CATALOGUE = [
    {
        'id': 'PLAN-LIAB-001',
        'name': 'Liability Only',
        'type': 'auto_liability',
        'category': 'Personal auto',
        'coverage_sections': [
            'Bodily injury liability (state minimum or higher)',
            'Property damage liability',
            'Uninsured motorist (offered; can be rejected in writing)',
            'PIP where the state requires or offers it (FL, TX)',
        ],
        'mandatory_covers': ['State minimum liability limits'],
        'physical_damage_cover': False,
        'addons': ['Medical payments', 'Towing and labor'],
        'base_premium_estimate_usd': 420,
        'deductible_usd': 0,
        'liability_limits_example': '25/50/25 (OH minimum)',
        'roadside_assistance': False,
    },
    {
        'id': 'PLAN-FULL-001',
        'name': 'Full Coverage',
        'type': 'auto_comprehensive',
        'category': 'Personal auto',
        'coverage_sections': [
            'Bodily injury and property damage liability',
            'Uninsured motorist',
            'Collision (accidents)',
            'Comprehensive (theft, fire, weather, glass, animals, vandalism)',
        ],
        'mandatory_covers': ['State minimum liability limits', 'Required by most lenders and lessors'],
        'physical_damage_cover': True,
        'addons': ['Rental reimbursement', 'Towing and labor', 'Full glass (no deductible)', 'Medical payments'],
        'base_premium_estimate_usd': 1160,
        'deductible_usd': 500,
        'liability_limits_example': '100/300/100',
        'roadside_assistance': True,
    },
    {
        'id': 'PLAN-COLL-001',
        'name': 'Liability + Collision',
        'type': 'auto_collision',
        'category': 'Personal auto',
        'coverage_sections': [
            'Bodily injury and property damage liability',
            'Uninsured motorist',
            'Collision (accidents)',
        ],
        'mandatory_covers': ['State minimum liability limits', 'No comprehensive: theft and weather are not covered'],
        'physical_damage_cover': True,
        'addons': ['Towing and labor', 'Medical payments'],
        'base_premium_estimate_usd': 970,
        'deductible_usd': 500,
        'liability_limits_example': '100/300/100',
        'roadside_assistance': False,
    },
]
