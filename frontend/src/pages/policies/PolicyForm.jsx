import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Save } from 'lucide-react'
import { addYears, format } from 'date-fns'
import { Button } from '../../components/ui/Button'
import { Input, Select } from '../../components/forms/FormFields'
import { policyService, vehicleService } from '../../services'
import { useAuth } from '../../context/useAuth'
import { policyTiers } from '../../data/policyTiers'
import { defaultCoverage, emptyDriver, toRatingPayload } from '../../data/usAutoRules'
import { UsCoverageFields } from '../../components/policies/UsCoverageFields'
import { QuoteBreakdown } from '../../components/policies/QuoteBreakdown'
import { formatCurrency } from '../../utils/helpers'
import { formatApiError } from '../../services/api'
import { POLICY_STATUSES, POLICY_TYPES } from '../../constants/domain'
import { Alert } from '../../components/ui/Alert'

// Local calendar dates (toISOString() would give the UTC date, which is off by a day near midnight).
const today = () => format(new Date(), 'yyyy-MM-dd')
const nextYear = () => format(addYears(new Date(), 1), 'yyyy-MM-dd')

export function PolicyForm() {
  const navigate = useNavigate()
  const { id } = useParams()
  const [searchParams] = useSearchParams()
  const { user } = useAuth()
  const isEdit = Boolean(id)
  const canAssignCustomer = ['admin', 'employee'].includes(user?.role)
  const [customers, setCustomers] = useState([])
  const [agents, setAgents] = useState([])
  const [vehicles, setVehicles] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [quote, setQuote] = useState(null)
  // US rating details for auto quotes (state, limits, deductibles, drivers).
  const [usCoverage, setUsCoverage] = useState(() => defaultCoverage())
  const [drivers, setDrivers] = useState(() => [emptyDriver()])
  const [formData, setFormData] = useState({
    customer: searchParams.get('customer') || '',
    agent: user?.role === 'employee' ? String(user.id) : '',
    vehicle: '',
    policyTierId: '',
    coverage: {},
    type: 'auto_comprehensive',
    status: 'pending',
    startDate: today(),
    endDate: nextYear(),
    premium: '',
    deductible: '500',
    assetValue: '',
    coverageLimit: '',
    paymentFrequency: 'annual',
    autoRenew: true,
    propertyAddress: '',
    propertyType: '',
    propertyYearBuilt: '',
    propertySquareFootage: '',
  })

  const selectedCustomer = canAssignCustomer ? formData.customer : user?.id
  const selectedTier = policyTiers.find((tier) => tier.id === formData.policyTierId)
  const selectedVehicle = vehicles.find((vehicle) => String(vehicle.id) === String(formData.vehicle))
  const isCustomPolicy = formData.policyTierId === 'custom'
  const isAutoPolicy = formData.type.startsWith('auto_')
  const customerOptions = useMemo(
    () => customers.map((customer) => ({ value: String(customer.id), label: `${customer.name} (${customer.email})` })),
    [customers],
  )
  const agentOptions = useMemo(
    () => agents.map((agent) => ({ value: String(agent.id), label: `${agent.name} (${agent.email})` })),
    [agents],
  )
  const vehicleOptions = useMemo(
    () => vehicles.map((vehicle) => ({ value: String(vehicle.id), label: vehicle.label || `${vehicle.year} ${vehicle.make} ${vehicle.model} (${vehicle.license_plate})` })),
    [vehicles],
  )

  useEffect(() => {
    let active = true
    const loadForm = async () => {
      try {
        if (canAssignCustomer) {
          const options = await policyService.getPolicyFormOptions()
          if (active) {
            setCustomers(options.customers || [])
            setAgents(options.agents || [])
          }
        }
        if (isEdit) {
          const policy = await policyService.getPolicy(id)
          if (active) {
            setFormData((current) => ({
              ...current,
              customer: String(policy.customer || ''),
              agent: String(policy.agent || ''),
              vehicle: String(policy.vehicle || ''),
              policyTierId: policy.coverage?.policy_plan?.id || 'custom',
              coverage: policy.coverage || {},
              type: policy.type,
              status: policy.status,
              startDate: policy.start_date,
              endDate: policy.end_date,
              premium: policy.premium,
              deductible: policy.deductible,
              paymentFrequency: policy.payment_frequency,
              autoRenew: policy.auto_renew,
              propertyAddress: policy.property_address || '',
              propertyType: policy.property_type || '',
              propertyYearBuilt: policy.property_year_built || '',
              propertySquareFootage: policy.property_square_footage || '',
            }))
          }
        }
      } catch (err) {
        if (active) setError(formatApiError(err, 'Unable to load the policy form data.'))
      }
    }
    loadForm()
    return () => { active = false }
  }, [canAssignCustomer, id, isEdit])

  useEffect(() => {
    let active = true
    const loadVehicles = async () => {
      setVehicles([])
      if (!selectedCustomer) return
      try {
        let rows
        if (canAssignCustomer) {
          const options = await policyService.getPolicyFormOptions({ customer: selectedCustomer, ...(isEdit ? { policy: id } : {}) })
          rows = options.vehicles || []
        } else {
          const response = await vehicleService.getVehicles()
          rows = (Array.isArray(response) ? response : response.results || []).map((vehicle) => ({
            id: vehicle.id,
            label: `${vehicle.year} ${vehicle.make} ${vehicle.model} (${vehicle.license_plate})`,
          }))
        }
        if (active) setVehicles(rows)
      } catch (err) {
        if (active) setError(formatApiError(err, 'Unable to load vehicles for this customer.'))
      }
    }
    loadVehicles()
    return () => { active = false }
  }, [canAssignCustomer, id, isEdit, selectedCustomer])

  const handleChange = (event) => {
    const { name, value, type, checked } = event.target
    const nextSelectedVehicle = name === 'vehicle'
      ? vehicles.find((vehicle) => String(vehicle.id) === String(value))
      : selectedVehicle
    setQuote(null)
    if (name === 'policyTierId') {
      const tier = policyTiers.find((option) => option.id === value)
      setFormData((current) => ({
        ...current,
        policyTierId: value,
        ...(tier ? {
          type: tier.type,
          premium: String(tier.basePremium),
          deductible: String(tier.deductible),
        } : {}),
      }))
      return
    }
    setFormData((current) => ({
      ...current,
      [name]: type === 'checkbox' ? checked : value,
      ...(name === 'vehicle' && nextSelectedVehicle?.purchase_price ? {
        assetValue: String(nextSelectedVehicle.purchase_price),
        coverageLimit: String(nextSelectedVehicle.purchase_price),
      } : {}),
      ...(name === 'customer' && !isEdit ? { vehicle: '' } : {}),
    }))
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      const coverage = selectedTier ? {
        ...formData.coverage,
        policy_plan: {
          id: selectedTier.id,
          name: selectedTier.name,
          category: selectedTier.category,
          coverage_sections: selectedTier.coverageSections,
          mandatory_covers: selectedTier.mandatoryCovers,
          addons: selectedTier.addons,
          base_premium_estimate_usd: selectedTier.basePremium,
          estimate_source: 'User-provided draft; not an insurer quote',
        },
      } : Object.fromEntries(Object.entries(formData.coverage || {}).filter(([key]) => key !== 'policy_plan'))

      if (!isEdit) {
        if (quote) {
          await policyService.bindPolicyQuote(quote.id)
          navigate('/policies')
          return
        }
        const selectedCustomerRecord = customers.find((customer) => String(customer.id) === String(formData.customer))
        const quoteResult = await policyService.createPolicyQuote({
          customer: canAssignCustomer ? Number(formData.customer) : Number(user.id),
          policy_type: formData.type,
          applicant_details: selectedCustomerRecord ? { name: selectedCustomerRecord.name, email: selectedCustomerRecord.email } : { name: user.name || '', email: user.email || '' },
          asset_details: {
            vehicle_id: formData.vehicle ? Number(formData.vehicle) : null,
            vehicle_description: selectedVehicle?.label || '',
            declared_value: Number(formData.assetValue),
          },
          risk_factors: { source: 'premium from the vehicle record and US rating rules' },
          // The server rates the quote and sets the value, limit, deductible and dates itself.
          asset_value: Number(selectedVehicle?.msrp) || 1,
          coverage_limit: Number(selectedVehicle?.msrp) || 1,
          deductible: Number(formData.deductible) || 0,
          risk_score: 0,
          policy_terms: {
            agent: formData.agent ? Number(formData.agent) : null,
            ...(isAutoPolicy ? { rating: toRatingPayload(usCoverage, drivers, formData.type) } : {}),
            start_date: formData.startDate,
            end_date: formData.endDate,
            payment_frequency: formData.paymentFrequency,
            auto_renew: formData.autoRenew,
            coverage,
            vehicle: formData.vehicle ? Number(formData.vehicle) : null,
            property_address: formData.propertyAddress,
            property_type: formData.propertyType,
            property_year_built: Number(formData.propertyYearBuilt) || null,
            property_square_footage: Number(formData.propertySquareFootage) || null,
          },
        })
        setQuote(quoteResult)
        setFormData((current) => ({ ...current, premium: quoteResult.quoted_premium }))
        return
      }
      const payload = {
        ...(canAssignCustomer ? { customer: Number(formData.customer) } : { customer: user.id }),
        agent: formData.agent ? Number(formData.agent) : null,
        vehicle: formData.vehicle ? Number(formData.vehicle) : null,
        type: formData.type,
        status: formData.status,
        start_date: formData.startDate,
        end_date: formData.endDate,
        premium: Number(formData.premium),
        deductible: Number(formData.deductible),
        payment_frequency: formData.paymentFrequency,
        auto_renew: formData.autoRenew,
        coverage,
        property_address: formData.propertyAddress,
        property_type: formData.propertyType,
        property_year_built: Number(formData.propertyYearBuilt) || null,
        property_square_footage: Number(formData.propertySquareFootage) || null,
      }
      if (isEdit) await policyService.updatePolicy(id, payload)
      else await policyService.createPolicy(payload)
      navigate('/policies')
    } catch (err) {
      setError(formatApiError(err, 'Failed to save policy.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="page max-w-3xl">
      <div className="page-header">
        <div>
          <Link to="/policies" className="mb-2 inline-flex items-center gap-2 text-gray-500 hover:text-gray-700">
            <ArrowLeft className="h-4 w-4" /> Back to policies
          </Link>
          <h1 className="page-title">{isEdit ? 'Edit Policy' : 'Create Policy'}</h1>
          <p className="page-subtitle">The policy, customer, assigned agent, and covered vehicle are saved as linked records.</p>
        </div>
      </div>

      {error && <Alert className="mb-4">{error}</Alert>}

      <form onSubmit={handleSubmit} className="space-y-6">
        <section className="card">
          <div className="card-header"><h2 className="card-title">Choose a Policy Tier</h2></div>
          <div className="card-content space-y-4">
            <Select
              label="Policy tier"
              name="policyTierId"
              value={formData.policyTierId}
              onChange={handleChange}
              options={[
                ...policyTiers.map((tier) => ({
                  value: tier.id,
                  label: `${tier.id} · ${tier.name} · ${formatCurrency(tier.basePremium)}/yr (sample)`,
                })),
                { value: 'custom', label: 'Other / custom policy' },
              ]}
              placeholder="Select a policy tier"
              required={!isEdit}
            />
            {selectedTier && (
              <div className="rounded-lg border border-gray-200 bg-gray-50 p-4 text-sm">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div><span className="font-medium text-gray-500">Category</span><p>{selectedTier.category}</p></div>
                  <div><span className="font-medium text-gray-500">Sample annual premium</span><p>{formatCurrency(selectedTier.basePremium)} per year</p></div>
                  <div><span className="font-medium text-gray-500">Coverage sections</span><p>{selectedTier.coverageSections.join('; ') || 'None listed'}</p></div>
                  <div><span className="font-medium text-gray-500">Mandatory covers</span><p>{selectedTier.mandatoryCovers.join('; ') || 'None listed'}</p></div>
                  <div><span className="font-medium text-gray-500">Physical damage deductible</span><p>{selectedTier.deductible ? formatCurrency(selectedTier.deductible) : 'None'}</p></div>
                  <div><span className="font-medium text-gray-500">Available add-ons</span><p>{selectedTier.addons.join(', ') || 'None listed'}</p></div>
                </div>
              </div>
            )}
          </div>
        </section>

        <section className="card">
          <div className="card-header"><h2 className="card-title">Policy Details</h2></div>
          <div className="card-content grid grid-cols-1 gap-4 md:grid-cols-2">
            {canAssignCustomer && (
              <Select label="Customer" name="customer" value={formData.customer} onChange={handleChange} options={customerOptions} placeholder="Select customer" required />
            )}
            {canAssignCustomer && (
              <Select label="Assigned Agent (optional)" name="agent" value={formData.agent} onChange={handleChange} options={agentOptions} placeholder="No agent" allowEmpty />
            )}
            {isCustomPolicy && <Select label="Policy Type" name="type" value={formData.type} onChange={handleChange} options={[
              ...POLICY_TYPES,
            ]} />}
            {isEdit && <Select label="Status" name="status" value={formData.status} onChange={handleChange} options={[
              ...POLICY_STATUSES,
            ]} />}
            <Input label="Start Date" name="startDate" type="date" value={formData.startDate} onChange={handleChange} required />
            <Input label="End Date" name="endDate" type="date" value={formData.endDate} onChange={handleChange} required />
            <Input label={selectedTier ? 'Premium (set by the quote)' : 'Premium'} name="premium" type="number" min="0" step="0.01" value={formData.premium} onChange={handleChange} required />
            <Input label="Deductible" name="deductible" type="number" min="0" step="0.01" value={formData.deductible} onChange={handleChange} required />
            <Select label="Payment Frequency" name="paymentFrequency" value={formData.paymentFrequency} onChange={handleChange} options={[
              { value: 'annual', label: 'Annual' }, { value: 'semi_annual', label: 'Semi-Annual' },
              { value: 'quarterly', label: 'Quarterly' }, { value: 'monthly', label: 'Monthly' },
            ]} />
            <label className="flex items-center gap-2 text-sm text-gray-700">
              <input type="checkbox" name="autoRenew" checked={formData.autoRenew} onChange={handleChange} className="h-4 w-4" /> Auto renew
            </label>
          </div>
        </section>

        {!isEdit && quote && <section className="card border border-blue-200 bg-blue-50 p-5">
          <h2 className="card-title">Quote ready for review
            {quote.rating_breakdown?.tariff_source === 'INDICATIVE_DEMO_TARIFF' && (
              <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 align-middle text-xs font-semibold text-amber-800">Indicative / Demo Tariff</span>
            )}
          </h2>
          <div className="mt-3"><QuoteBreakdown application={quote} /></div>
          <p className="mt-2 text-xs text-amber-800">This estimate uses demonstration rating factors, not approved insurer pricing. Review it before issuing.</p>
        </section>}

        {isAutoPolicy ? (
          <section className="card">
            <div className="card-header"><h2 className="card-title">Covered Vehicle</h2></div>
            <div className="card-content">
              <Select label="Vehicle belonging to this customer" name="vehicle" value={formData.vehicle} onChange={handleChange} options={vehicleOptions} placeholder={selectedCustomer ? 'Select an unassigned vehicle' : 'Choose a customer first'} required />
              {selectedCustomer && vehicleOptions.length === 0 && (
                <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
                  <p>This customer has no unassigned vehicles. Add the vehicle first; a policy is not required to save it.</p>
                  <Link
                    className="mt-2 inline-flex font-semibold text-blue-800 underline hover:text-blue-950"
                    to={`/vehicles/new?customer=${encodeURIComponent(selectedCustomer)}&returnTo=policy`}
                  >
                    Add vehicle for this customer
                  </Link>
                </div>
              )}
            </div>
          </section>
        ) : ['homeowners', 'renters'].includes(formData.type) ? (
          <section className="card">
            <div className="card-header"><h2 className="card-title">Insured Property</h2></div>
            <div className="card-content grid grid-cols-1 gap-4 md:grid-cols-2">
              <Input label="Property Address" name="propertyAddress" value={formData.propertyAddress} onChange={handleChange} />
              <Input label="Property Type" name="propertyType" value={formData.propertyType} onChange={handleChange} placeholder="Single-family home, apartment…" />
              <Input label="Year Built" name="propertyYearBuilt" type="number" value={formData.propertyYearBuilt} onChange={handleChange} />
              <Input label="Square Footage" name="propertySquareFootage" type="number" value={formData.propertySquareFootage} onChange={handleChange} />
            </div>
          </section>
        ) : null}

        {isAutoPolicy && !isEdit && (
          <section className="card">
            <div className="card-header"><h2 className="card-title">Coverage, limits and drivers</h2></div>
            <div className="card-content">
              <UsCoverageFields
                policyType={formData.type}
                coverage={usCoverage}
                onCoverageChange={(next) => { setUsCoverage(next); setQuote(null) }}
                drivers={drivers}
                onDriversChange={(next) => { setDrivers(next); setQuote(null) }}
              />
            </div>
          </section>
        )}

        <div className="flex justify-end gap-3">
          <Button asChild variant="ghost"><Link to="/policies">Cancel</Link></Button>
          <Button type="submit" disabled={loading || (canAssignCustomer && !formData.customer) || (isAutoPolicy && vehicleOptions.length === 0)}>
            <Save className="mr-2 h-4 w-4" /> {loading ? 'Saving…' : isEdit ? 'Update policy' : quote ? 'Issue active policy' : 'Calculate quote'}
          </Button>
        </div>
      </form>
    </div>
  )
}

export default PolicyForm
