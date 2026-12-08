import { PART_DAMAGE_SEVERITIES, VEHICLE_PARTS, labelFor } from '../../constants/domain'
import { formatCurrency } from '../../utils/helpers'

export function VehicleDamageFields({ damage, onTogglePart, onChangeSeverity }) {
  const selectedParts = VEHICLE_PARTS.filter(({ value }) => Object.hasOwn(damage, value))

  return (
    <div className="space-y-5 rounded-xl border border-gray-200 p-4">
      <fieldset aria-describedby="vehicle-damage-hint">
        <legend className="font-semibold text-gray-900">Select affected vehicle parts</legend>
        <p id="vehicle-damage-hint" className="mt-1 text-sm text-gray-600">
          Select all the parts you can identify on your insured vehicle. You can skip this if you&apos;re unsure.
        </p>
        <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {VEHICLE_PARTS.map(({ value, label }) => (
            <label key={value} className="flex cursor-pointer items-center gap-3 rounded-lg border border-gray-200 px-3 py-2 text-sm text-gray-800 hover:bg-gray-50">
              <input
                type="checkbox"
                className="h-4 w-4 shrink-0 accent-primary"
                checked={Object.hasOwn(damage, value)}
                onChange={() => onTogglePart(value)}
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>

      {selectedParts.length > 0 && (
        <section className="space-y-3 border-t border-gray-200 pt-4" aria-labelledby="part-severity-heading">
          <div>
            <h3 id="part-severity-heading" className="font-semibold text-gray-900">Specify damage severity for each part</h3>
            <p className="mt-1 text-sm text-gray-600">Choose Minor for surface marks, Moderate for dents or cracks, and Severe for broken or unusable parts.</p>
          </div>
          {selectedParts.map(({ value, label }) => (
            <fieldset key={value}>
              <legend className="text-sm font-medium text-gray-800">{label}</legend>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {PART_DAMAGE_SEVERITIES.map(({ value: severity, label: severityLabel }) => (
                  <label key={severity} className="cursor-pointer">
                    <input
                      type="radio"
                      name={`severity-${value}`}
                      value={severity}
                      checked={damage[value] === severity}
                      onChange={() => onChangeSeverity(value, severity)}
                      className="peer sr-only"
                    />
                    <span className="block rounded-full border border-gray-300 px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50 peer-checked:border-primary peer-checked:bg-primary peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-primary peer-focus-visible:ring-offset-2">
                      {severityLabel}
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
          {Object.hasOwn(damage, 'other') && (
            <p className="text-sm text-gray-600">Describe any other damaged components in the incident description.</p>
          )}
        </section>
      )}
    </div>
  )
}

export function VehicleDamageSummary({ damage, estimate }) {
  const selectedParts = VEHICLE_PARTS.filter(({ value }) => Object.hasOwn(damage, value))
  if (!selectedParts.length) return null

  const costs = new Map(estimate?.line_items.map(({ part, cost }) => [part, cost]))
  const needsInspection = estimate?.line_items.some(({ cost }) => cost === null)

  return (
    <section className="rounded-xl border border-gray-200 bg-white p-4 text-sm">
      <h3 className="font-semibold text-gray-900">Reported vehicle damage</h3>
      <ul className="mt-2 divide-y divide-gray-100">
        {selectedParts.map(({ value, label }) => (
          <li key={value} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2">
            <span className="text-gray-800">{label}</span>
            <span className="flex flex-wrap gap-x-3 text-gray-600">
              <span>{labelFor(PART_DAMAGE_SEVERITIES, damage[value])}</span>
              {costs.has(value) && (
                <span className="font-medium text-gray-800">
                  {costs.get(value) === null ? 'Inspection needed' : formatCurrency(costs.get(value))}
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
      {estimate?.total != null && (
        <div className="mt-2 border-t border-gray-200 pt-3">
          <div className="flex flex-wrap justify-between gap-2 font-semibold text-gray-900">
            <span>{needsInspection ? 'Preliminary subtotal' : 'Preliminary repair estimate'}</span>
            <span>{formatCurrency(estimate.total)}</span>
          </div>
          <p className="mt-1 text-xs text-gray-600">Based on the damage reported. A repair shop can confirm the cost after inspection.</p>
        </div>
      )}
    </section>
  )
}
