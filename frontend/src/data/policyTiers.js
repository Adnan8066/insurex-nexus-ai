// US personal auto plans (same plans as the backend catalogue, apps/policies/plans.py).
// Premiums are sample annual estimates, not insurer quotes; each quote is rated for the
// customer's own state, ZIP code, drivers and vehicle.
export const policyTiers = [
  {
    id: 'PLAN-LIAB-001', name: 'Liability Only', category: 'Personal auto',
    type: 'auto_liability',
    coverageSections: ['Bodily injury liability', 'Property damage liability', 'Uninsured motorist (offered)'],
    mandatoryCovers: ['State minimum liability limits'], deductible: 0,
    addons: ['Medical payments', 'Towing and labor'], basePremium: 420,
  },
  {
    id: 'PLAN-FULL-001', name: 'Full Coverage', category: 'Personal auto',
    type: 'auto_comprehensive',
    coverageSections: [
      'Bodily injury and property damage liability', 'Uninsured motorist',
      'Collision (accidents)', 'Comprehensive (theft, fire, weather, glass, animals, vandalism)',
    ],
    mandatoryCovers: ['State minimum liability limits', 'Required by most lenders and lessors'], deductible: 500,
    addons: ['Rental reimbursement', 'Towing and labor', 'Full glass (no deductible)', 'Medical payments'], basePremium: 1160,
  },
  {
    id: 'PLAN-COLL-001', name: 'Liability + Collision', category: 'Personal auto',
    type: 'auto_collision',
    coverageSections: ['Bodily injury and property damage liability', 'Uninsured motorist', 'Collision (accidents)'],
    mandatoryCovers: ['State minimum liability limits', 'No comprehensive: theft and weather are not covered'], deductible: 500,
    addons: ['Towing and labor', 'Medical payments'], basePremium: 970,
  },
]
