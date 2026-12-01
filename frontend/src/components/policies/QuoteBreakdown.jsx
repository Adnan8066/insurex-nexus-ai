import { formatCurrency } from '../../utils/helpers'

const money = (amount) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(Number(amount))

// Premium lines and key facts from a quote's rating_breakdown (US rating engine).
export function QuoteBreakdown({ application }) {
  const breakdown = application.rating_breakdown || {}
  const lines = breakdown.lines || []
  const term = breakdown.term_months || 12
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm text-gray-500">Quoted premium for the {term}-month term</p>
        {breakdown.tariff_source === 'INDICATIVE_DEMO_TARIFF' && (
          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">Indicative / Demo Tariff</span>
        )}
      </div>
      <p className="text-3xl font-bold text-gray-900">{money(application.quoted_premium)}</p>
      <dl className="divide-y divide-gray-200 text-sm">
        {lines.map((line) => (
          <div key={line.label} className="flex justify-between gap-4 py-2">
            <dt className="text-gray-600">{line.label}</dt>
            <dd className="font-medium text-gray-900">{money(line.amount)}</dd>
          </div>
        ))}
      </dl>
      <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
        {breakdown.state_name && <div><dt className="text-gray-500">Policy state</dt><dd className="font-medium">{breakdown.state_name}</dd></div>}
        {breakdown.coverage_limit_label && (
          <div><dt className="text-gray-500">{breakdown.coverage_limit_label}</dt><dd className="font-medium">{formatCurrency(Number(application.coverage_limit))}</dd></div>
        )}
        <div><dt className="text-gray-500">Deductible</dt><dd className="font-medium">{formatCurrency(Number(application.deductible))}</dd></div>
        {breakdown.credit && (
          <div><dt className="text-gray-500">Credit-based rating</dt><dd className="font-medium">{breakdown.credit.used ? `Tier ${breakdown.credit.tier}` : breakdown.credit.reason}</dd></div>
        )}
      </dl>
      {(breakdown.referrals || []).map((referral) => (
        <p key={referral} className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">{referral}</p>
      ))}
      <p className="text-xs text-gray-500">
        Estimate from demonstration rating tables, not filed rates. The final premium is confirmed when the policy is issued.
      </p>
    </div>
  )
}

export default QuoteBreakdown
