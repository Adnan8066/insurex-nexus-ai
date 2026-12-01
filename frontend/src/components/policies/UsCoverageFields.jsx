import { Input, Select } from '../forms/FormFields'
import {
  BI_LIMITS, COLL_DEDUCTIBLES, COMP_DEDUCTIBLES, LAUNCH_STATES, MEDPAY_LIMITS, PD_LIMITS,
  PLAN_PHYSICAL_DAMAGE, emptyDriver,
} from '../../data/usAutoRules'

const usd = (value) => `$${Number(value).toLocaleString('en-US')}`
const splitLimit = (limit) => (limit ? limit.split('/').map(Number) : [0, 0])
const atLeast = (limit, minimum) => {
  const [person, accident] = splitLimit(limit)
  const [minPerson, minAccident] = splitLimit(minimum)
  return person >= minPerson && accident >= minAccident
}

// Coverage, limits and drivers for a US personal auto quote. The server prices the
// quote and checks every state rule again; this only offers the valid choices.
export function UsCoverageFields({ policyType, coverage, onCoverageChange, drivers, onDriversChange }) {
  const state = LAUNCH_STATES.find((item) => item.value === coverage.state) || LAUNCH_STATES[0]
  const plan = PLAN_PHYSICAL_DAMAGE[policyType] || PLAN_PHYSICAL_DAMAGE.auto_liability
  const handle = (event) => {
    const { name, value, type, checked } = event.target
    onCoverageChange({ ...coverage, [name]: type === 'checkbox' ? checked : value })
  }
  const changeState = (event) => {
    const next = LAUNCH_STATES.find((item) => item.value === event.target.value)
    const pip = next.pip.required ? String(next.pip.options[0]) : next.pip.mustOffer ? '2500' : '0'
    onCoverageChange({ ...coverage, state: next.value, pip, pipRejectionSignedBy: '' })
  }
  const biOptions = [
    ...(state.minBi ? [] : [{ value: 'none', label: 'No bodily injury cover (allowed in Florida)' }]),
    ...BI_LIMITS.filter((limit) => !state.minBi || atLeast(limit, state.minBi))
      .map((limit) => ({ value: limit, label: `${limit}${limit === state.minBi ? ' (state minimum)' : ''}` })),
  ]
  const pdOptions = PD_LIMITS.filter((limit) => limit >= state.minPd)
    .map((limit) => ({ value: String(limit), label: `${usd(limit)}${limit === state.minPd ? ' (state minimum)' : ''}` }))
  const pipOptions = [
    ...(state.pip.required ? [] : [{ value: '0', label: state.pip.mustOffer ? 'Rejected in writing' : 'None' }]),
    ...state.pip.options.map((limit) => ({ value: String(limit), label: usd(limit) })),
  ]
  const umOptions = [
    ...(coverage.bi !== 'none' ? [{ value: 'equal_bi', label: 'Same as bodily injury' }] : []),
    ...(state.minBi && coverage.bi !== 'none' ? [{ value: 'state_min', label: `State minimum (${state.minBi})` }] : []),
    { value: 'rejected', label: state.umMustOffer ? 'Rejected in writing' : 'Not included' },
  ]
  const extras = [
    ...(plan.comp ? [['rental', 'Rental reimbursement ($30/day, $900 max)'], ['glass0', 'Full glass, no deductible']] : []),
    ['towing', 'Towing and labor ($75)'], ['homeowner', 'Owns a home (discount)'], ['multiCar', 'Other cars insured with us (discount)'],
  ]
  const updateDriver = (index, name, value) =>
    onDriversChange(drivers.map((driver, i) => (i === index ? { ...driver, [name]: value } : driver)))

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Select label="Policy state" name="state" value={coverage.state} onChange={changeState} options={LAUNCH_STATES}
          hint="The state where the vehicle is garaged." />
        <Select label="Policy term" name="termMonths" value={coverage.termMonths} onChange={handle}
          options={[{ value: '12', label: '12 months' }, { value: '6', label: '6 months' }]} />
        <Select label="Bodily injury liability ($000 per person / per accident)" name="bi" value={coverage.bi} onChange={handle} options={biOptions} />
        <Select label="Property damage liability" name="pd" value={coverage.pd} onChange={handle} options={pdOptions} />
        <Select label="Uninsured motorist BI" name="umbi" value={coverage.umbi} onChange={handle} options={umOptions} />
        {coverage.umbi === 'rejected' && state.umMustOffer && (
          <Input label="UM rejection signed by" name="umRejectionSignedBy" value={coverage.umRejectionSignedBy} onChange={handle} required
            hint={`${state.label} requires a signed written rejection.`} />
        )}
        {(state.pip.required || state.pip.mustOffer) && (
          <Select label="Personal injury protection (PIP)" name="pip" value={coverage.pip} onChange={handle} options={pipOptions}
            hint={state.pip.required ? `${state.label} requires PIP.` : `${state.label} insurers must offer PIP.`} />
        )}
        {state.pip.mustOffer && !state.pip.required && coverage.pip === '0' && (
          <Input label="PIP rejection signed by" name="pipRejectionSignedBy" value={coverage.pipRejectionSignedBy} onChange={handle} required />
        )}
        <Select label="Medical payments" name="medpay" value={coverage.medpay} onChange={handle}
          options={MEDPAY_LIMITS.map((limit) => ({ value: String(limit), label: limit ? usd(limit) : 'None' }))} />
        {plan.coll && (
          <Select label="Collision deductible" name="collDeductible" value={coverage.collDeductible} onChange={handle}
            options={COLL_DEDUCTIBLES.map((value) => ({ value: String(value), label: usd(value) }))} />
        )}
        {plan.comp && (
          <Select label="Comprehensive deductible" name="compDeductible" value={coverage.compDeductible} onChange={handle}
            options={COMP_DEDUCTIBLES.map((value) => ({ value: String(value), label: usd(value) }))} />
        )}
      </div>
      <fieldset className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <legend className="input-label">Extras and discounts</legend>
        {extras.map(([name, label]) => (
          <label key={name} className="flex items-center gap-2 text-sm text-gray-700">
            <input type="checkbox" name={name} checked={Boolean(coverage[name])} onChange={handle} /> {label}
          </label>
        ))}
      </fieldset>
      <fieldset className="space-y-3">
        <legend className="input-label">Drivers in the household</legend>
        {drivers.map((driver, index) => (
          <div key={index} className="grid grid-cols-1 gap-3 rounded-lg border border-gray-200 p-3 sm:grid-cols-5">
            <Input label="Name" value={driver.name} onChange={(e) => updateDriver(index, 'name', e.target.value)} />
            <Input label="Date of birth" type="date" value={driver.dateOfBirth} onChange={(e) => updateDriver(index, 'dateOfBirth', e.target.value)} required />
            <Input label="Years licensed" type="number" min="0" value={driver.yearsLicensed} onChange={(e) => updateDriver(index, 'yearsLicensed', e.target.value)} required />
            <Input label="Violations (3 yrs)" type="number" min="0" value={driver.violations} onChange={(e) => updateDriver(index, 'violations', e.target.value)} />
            <Input label="At-fault accidents (3 yrs)" type="number" min="0" value={driver.atFault} onChange={(e) => updateDriver(index, 'atFault', e.target.value)} />
            {drivers.length > 1 && (
              <button type="button" className="text-left text-sm text-red-700 sm:col-span-5"
                onClick={() => onDriversChange(drivers.filter((_, i) => i !== index))}>Remove driver</button>
            )}
          </div>
        ))}
        <button type="button" className="text-sm font-medium text-primary" onClick={() => onDriversChange([...drivers, emptyDriver()])}>
          + Add driver
        </button>
      </fieldset>
    </div>
  )
}

export default UsCoverageFields
