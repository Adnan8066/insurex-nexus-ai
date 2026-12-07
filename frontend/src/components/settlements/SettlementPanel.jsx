import { useEffect, useState } from 'react'
import { settlementService } from '../../services'
import { formatApiError } from '../../services/api'
import { Card, CardHeader, CardContent } from '../ui/Card'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'
import { formatRelativeTime } from '../../utils/helpers'

const STATUS_STYLE = {
  calculated: 'bg-amber-50 text-amber-800 border-amber-200',
  under_review: 'bg-amber-50 text-amber-800 border-amber-200',
  approved: 'bg-blue-50 text-blue-800 border-blue-200',
  paid: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  rejected: 'bg-red-50 text-red-800 border-red-200',
}
const STATUS_LABEL = {
  calculated: 'Waiting for approval', under_review: 'Under review', approved: 'Approved',
  paid: 'Paid', rejected: 'Rejected',
}
const EDITABLE = ['calculated', 'under_review']

const money = (value) => (value == null || value === '' ? '-'
  : `$${Number(value).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`)

// The claim's settlement: how the payout was calculated, its timeline and, for staff, approve / reject.
// Renders nothing when the claim has no settlement.
export function SettlementPanel({ claimId, canApprove = false }) {
  const [state, setState] = useState({ loading: true, error: null, settlement: null })
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState(null)

  useEffect(() => {
    let active = true
    settlementService.getByClaim(claimId)
      .then((settlement) => { if (active) setState({ loading: false, error: null, settlement }) })
      .catch((err) => {
        if (active) setState({ loading: false, error: formatApiError(err, 'Could not load the settlement.'), settlement: null })
      })
    return () => { active = false }
  }, [claimId])

  const act = async (action) => {
    setBusy(true)
    setActionError(null)
    try {
      const { settlement } = state
      const updated = action === 'approve'
        ? await settlementService.approve(settlement.id, { approved_amount: settlement.approved_amount })
        : await settlementService.reject(settlement.id, 'Rejected from the claim page.')
      setState((prev) => ({ ...prev, settlement: updated }))
    } catch (err) {
      setActionError(formatApiError(err, `Could not ${action} the settlement.`))
    } finally {
      setBusy(false)
    }
  }

  if (state.loading || (!state.settlement && !state.error)) return null
  const { settlement } = state
  if (!settlement) return <Card className="mb-6"><CardContent className="p-6"><Alert>{state.error}</Alert></CardContent></Card>

  const calc = settlement.payout_calculation || {}
  const rows = [
    ['Repair estimate', money(calc.gross_repair_cost ?? settlement.estimated_amount)],
    ...(calc.actual_cash_value ? [['Vehicle actual cash value', money(calc.actual_cash_value)]] : []),
    ...(calc.total_loss ? [['Treated as', 'Total loss (pays actual cash value)']] : []),
    ['Coverage', calc.coverage || '-'],
    ['Deductible', `- ${money(settlement.deductible)}`],
  ]

  return (
    <Card className="mb-6">
      <CardHeader
        title="Settlement"
        subtitle={`${settlement.settlement_number} • calculated by the system, approved by a second person`}
      />
      <CardContent className="p-6 space-y-5">
        <div className="flex flex-wrap items-center gap-3">
          <span className={`rounded-full border px-3 py-1 text-xs font-semibold ${STATUS_STYLE[settlement.status] || 'bg-gray-50 text-gray-700 border-gray-200'}`}>
            {STATUS_LABEL[settlement.status] || settlement.status}
          </span>
          <span className="text-2xl font-bold text-gray-900">{money(settlement.approved_amount)}</span>
          <span className="text-sm text-gray-500">payout</span>
        </div>

        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
          {rows.map(([label, value]) => (
            <div key={label} className="flex justify-between border-b border-gray-100 py-1.5 text-sm">
              <dt className="text-gray-500">{label}</dt>
              <dd className="font-medium text-gray-900">{value}</dd>
            </div>
          ))}
        </dl>
        {Array.isArray(calc.notes) && calc.notes.length > 0 && (
          <ul className="list-disc pl-5 text-sm text-gray-600">
            {calc.notes.map((note) => <li key={note}>{note}</li>)}
          </ul>
        )}

        {canApprove && EDITABLE.includes(settlement.status) && (
          <div className="rounded-xl border border-gray-200 bg-gray-50 p-4">
            <p className="mb-3 text-sm text-gray-600">
              The person who prepared a settlement cannot approve it, and large amounts need an administrator.
            </p>
            {actionError && <Alert className="mb-3">{actionError}</Alert>}
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => act('approve')} loading={busy}>Approve {money(settlement.approved_amount)}</Button>
              <Button variant="secondary" onClick={() => act('reject')} disabled={busy}>Reject</Button>
            </div>
          </div>
        )}

        {Array.isArray(settlement.timeline) && settlement.timeline.length > 0 && (
          <div>
            <h4 className="mb-2 text-xs font-bold uppercase tracking-wider text-gray-500">Settlement timeline</h4>
            <ol className="space-y-2">
              {settlement.timeline.map((entry) => (
                <li key={entry.id} className="text-sm">
                  <span className="font-semibold text-gray-900">{entry.title}</span>
                  <span className="text-gray-600"> - {entry.description}</span>
                  <span className="block text-xs text-gray-500">
                    {entry.user_name ? `${entry.user_name} • ` : ''}{entry.timestamp ? formatRelativeTime(entry.timestamp) : ''}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

export default SettlementPanel
