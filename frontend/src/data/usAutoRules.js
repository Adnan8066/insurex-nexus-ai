// US personal auto options for the launch states. Mirrors backend config/us_rating.py
// (the server checks every rule again and does the pricing; these only drive the form).
export const LAUNCH_STATES = [
  { value: 'OH', label: 'Ohio', minBi: '25/50', minPd: 25000, umMustOffer: false, pip: { required: false, mustOffer: false, options: [] } },
  { value: 'TX', label: 'Texas', minBi: '30/60', minPd: 25000, umMustOffer: true, pip: { required: false, mustOffer: true, options: [2500, 5000, 10000] } },
  { value: 'FL', label: 'Florida', minBi: null, minPd: 10000, umMustOffer: true, pip: { required: true, mustOffer: true, options: [10000] } },
  { value: 'GA', label: 'Georgia', minBi: '25/50', minPd: 25000, umMustOffer: true, pip: { required: false, mustOffer: false, options: [] } },
  { value: 'CA', label: 'California', minBi: '30/60', minPd: 15000, umMustOffer: true, pip: { required: false, mustOffer: false, options: [] } },
]

export const BI_LIMITS = ['10/20', '15/30', '25/50', '30/60', '50/100', '100/300', '250/500']
export const PD_LIMITS = [10000, 15000, 25000, 50000, 100000]
export const MEDPAY_LIMITS = [0, 1000, 5000, 10000]
export const COLL_DEDUCTIBLES = [250, 500, 1000, 2000]
export const COMP_DEDUCTIBLES = [0, 250, 500, 1000]

export const VEHICLE_SEGMENTS = [
  { value: 'sedan_small', label: 'Small sedan' }, { value: 'sedan_mid', label: 'Mid-size sedan' },
  { value: 'suv_small', label: 'Small SUV' }, { value: 'suv_mid', label: 'Mid-size SUV' },
  { value: 'suv_large', label: 'Large SUV' }, { value: 'pickup', label: 'Pickup' },
  { value: 'minivan', label: 'Minivan' }, { value: 'wagon', label: 'Wagon' },
  { value: 'luxury', label: 'Luxury car' }, { value: 'luxury_suv', label: 'Luxury SUV' },
  { value: 'sports', label: 'Sports car' }, { value: 'ev', label: 'Electric vehicle' },
]
export const VEHICLE_USAGES = [
  { value: 'commute', label: 'Commute' }, { value: 'pleasure', label: 'Pleasure' },
  { value: 'business', label: 'Business' }, { value: 'rideshare', label: 'Rideshare' },
]

// Launch state for a 5-digit ZIP (USPS ZIP3 ranges), or '' outside the launch states.
const ZIP3_RANGES = { OH: [[430, 459]], TX: [[750, 799], [885, 885]], FL: [[320, 349]], GA: [[300, 319], [398, 399]], CA: [[900, 961]] }
export function stateForZip(zip) {
  if (!/^\d{5}$/.test(zip || '')) return ''
  const zip3 = Number(zip.slice(0, 3))
  return Object.keys(ZIP3_RANGES).find((state) => ZIP3_RANGES[state].some(([low, high]) => zip3 >= low && zip3 <= high)) || ''
}

// Plans with collision and/or comprehensive.
export const PLAN_PHYSICAL_DAMAGE = {
  auto_liability: { coll: false, comp: false },
  auto_collision: { coll: true, comp: false },
  auto_comprehensive: { coll: true, comp: true },
}

export function defaultCoverage(stateCode) {
  const state = LAUNCH_STATES.find((item) => item.value === stateCode) || LAUNCH_STATES[0]
  return {
    state: state.value,
    termMonths: '12',
    bi: '100/300',
    pd: '100000',
    umbi: 'equal_bi',
    umRejectionSignedBy: '',
    pip: state.pip.required ? String(state.pip.options[0]) : state.pip.mustOffer ? '2500' : '0',
    pipRejectionSignedBy: '',
    medpay: '0',
    collDeductible: '500',
    compDeductible: '500',
    rental: false,
    towing: false,
    glass0: false,
    homeowner: false,
    multiCar: false,
  }
}

export const emptyDriver = () => ({ name: '', dateOfBirth: '', yearsLicensed: '', violations: '0', atFault: '0' })

// The `rating` object the quote API expects in policy_terms.rating.
export function toRatingPayload(coverage, drivers, policyType) {
  const plan = PLAN_PHYSICAL_DAMAGE[policyType] || PLAN_PHYSICAL_DAMAGE.auto_liability
  const physical = plan.comp
  return {
    state: coverage.state,
    term_months: Number(coverage.termMonths),
    bi: coverage.bi,
    pd: coverage.pd === 'state_min' ? 'state_min' : Number(coverage.pd),
    umbi: coverage.umbi,
    um_rejection_signed_by: coverage.umbi === 'rejected' ? coverage.umRejectionSignedBy : '',
    pip: Number(coverage.pip),
    pip_rejection_signed_by: Number(coverage.pip) === 0 ? coverage.pipRejectionSignedBy : '',
    medpay: Number(coverage.medpay),
    coll_deductible: plan.coll ? Number(coverage.collDeductible) : null,
    comp_deductible: plan.comp ? Number(coverage.compDeductible) : null,
    rental: physical && coverage.rental,
    towing: coverage.towing,
    glass0: physical && coverage.glass0,
    homeowner: coverage.homeowner,
    multi_car: coverage.multiCar,
    drivers: drivers.map((driver) => ({
      name: driver.name,
      date_of_birth: driver.dateOfBirth,
      years_licensed: Number(driver.yearsLicensed),
      violations_3yr: Number(driver.violations) || 0,
      at_fault_accidents_3yr: Number(driver.atFault) || 0,
    })),
  }
}
