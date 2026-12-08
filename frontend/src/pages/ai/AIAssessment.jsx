import { useState, useEffect, useCallback } from 'react'
import { useSearchParams, Link } from 'react-router-dom'
import {
  DollarSign,
  AlertTriangle,
  TrendingDown,
  Cpu,
  Sparkles,
  Info,
  RefreshCw,
  Play,
} from 'lucide-react'
import { clsx } from 'clsx'
import { assessmentService, claimService } from '../../services'
import { formatApiError } from '../../services/api'
import { fraudRiskLevel, INCIDENT_TYPES, labelFor } from '../../constants/domain'
import { Card, CardHeader, CardContent } from '../../components/ui/Card'
import { Button } from '../../components/ui/Button'
import { Badge } from '../../components/ui/Badge'
import { ChartCard, BarChart, DoughnutChart } from '../../components/charts/ChartComponents'
import { formatCurrency, formatDate } from '../../utils/helpers'
import { Alert } from '../../components/ui/Alert'
import { LoadingState } from '../../components/ui/LoadingSpinner'
import { CHART_COLORS } from '../../components/charts/chartColors'
import { ScoreExplanation } from '../../components/ai/ScoreExplanation'
import { VehicleDamageSummary } from '../../components/claims/VehicleDamage'

const PRIORITY_LABELS = {
  low: 'Low',
  medium: 'Medium',
  high: 'High',
  critical: 'Critical',
}

const normalizeFactors = (factors) => {
  if (!Array.isArray(factors)) return []
  return factors.map((f) => {
    if (typeof f === 'string') {
      return { factor: f, description: '', weight: 0, impact: 'neutral' }
    }
    if (f && typeof f === 'object') {
      return {
        factor: f.factor || f.name || f.title || 'Contributing factor',
        description: f.description || '',
        weight: Number(f.weight || f.importance || 0),
        impact: f.impact || 'neutral',
      }
    }
    return { factor: String(f), description: '', weight: 0, impact: 'neutral' }
  })
}


const RISK_BADGE = {
  high: { variant: 'danger', label: 'High Risk', bar: 'bg-red-500' },
  medium: { variant: 'warning', label: 'Moderate Risk', bar: 'bg-amber-500' },
  low: { variant: 'success', label: 'Low Risk', bar: 'bg-emerald-500' },
}

export function AIAssessment() {
  const [searchParams, setSearchParams] = useSearchParams()
  const claimParam = searchParams.get('claim') || ''

  const [claims, setClaims] = useState([])
  const [assessments, setAssessments] = useState([])
  const [selectedClaimId, setSelectedClaimId] = useState(claimParam)
  const [assessment, setAssessment] = useState(null)
  const [claim, setClaim] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [analyzing, setAnalyzing] = useState(false)

  const loadData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [claimsRes, assessmentsRes] = await Promise.all([
        claimService.getClaims(),
        assessmentService.getAssessments(),
      ])
      const claimItems = Array.isArray(claimsRes) ? claimsRes : claimsRes.results || []
      const assessmentItems = Array.isArray(assessmentsRes)
        ? assessmentsRes
        : assessmentsRes.results || []
      setClaims(claimItems)
      setAssessments(assessmentItems)
      if (!selectedClaimId && claimItems.length) {
        setSelectedClaimId(String(claimItems[0].id))
      }
    } catch (err) {
      setError(formatApiError(err, 'Failed to load assessments. Please try again.'))
    } finally {
      setLoading(false)
    }
  }, [selectedClaimId])

  useEffect(() => {
    loadData()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    const id = String(selectedClaimId || '')
    const known = claims.find((c) => String(c.id) === id)
    setClaim(known || null)
    setAssessment(assessments.find((a) => String(a.claim) === id) || null)
    if (!id || loading) return undefined

    // The lists hold only the first page; a claim linked from elsewhere is fetched on its own.
    let cancelled = false
    const fetchMissing = async () => {
      try {
        if (!known) {
          const fetched = await claimService.getClaim(id)
          if (!cancelled) setClaims((prev) => (prev.some((c) => String(c.id) === id) ? prev : [fetched, ...prev]))
        }
        if (!assessments.some((a) => String(a.claim) === id)) {
          const res = await assessmentService.getAssessments({ claim: id })
          const items = Array.isArray(res) ? res : res.results || []
          if (!cancelled && items.length) setAssessments((prev) => [...items, ...prev.filter((a) => String(a.claim) !== id)])
        }
      } catch {
        // Not found or not visible to this user: the page keeps its empty state.
      }
    }
    fetchMissing()
    return () => { cancelled = true }
  }, [selectedClaimId, claims, assessments, loading])

  const handleSelectClaim = (id) => {
    setError(null)
    setSelectedClaimId(id)
    setSearchParams({ claim: id })
  }

  const triggerReAnalysis = async () => {
    if (!selectedClaimId) return
    setAnalyzing(true)
    // A new run replaces the outcome of the last one, so an old error must not linger.
    setError(null)
    try {
      await assessmentService.assessClaim({ claim_id: Number(selectedClaimId) })
      const assessmentsRes = await assessmentService.getAssessments()
      setAssessments(Array.isArray(assessmentsRes) ? assessmentsRes : assessmentsRes.results || [])
    } catch (err) {
      setError(formatApiError(err, 'Failed to run AI assessment.'))
    } finally {
      setAnalyzing(false)
    }
  }

  const predictedRepairCost = Number(assessment?.predicted_repair_cost) || 0
  const fraudRiskScore = Number(assessment?.fraud_risk_score) || 0
  // Which fraud model scored the claim (stored since fraud model v2); older assessments lack it.
  const fraudModel = assessment?.explanation?.fraud_model
  const rulesVersion = assessment?.triage_heuristic_version || fraudModel?.rules_version
  const fraudRisk = RISK_BADGE[fraudRiskLevel(fraudRiskScore)]
  const totalLossProbability = Number(assessment?.total_loss_probability) || 0
  // Cut-off chosen when the model was trained (older API responses fall back to 50%).
  const totalLossThreshold = Number(assessment?.total_loss_threshold) || 50
  const claimAmount = Number(claim?.claim_amount) || 0
  const costBreakdown = assessment?.cost_breakdown || {}
  const damageLines = costBreakdown.method === 'reported_vehicle_damage' ? costBreakdown.line_items : null
  const parts = Number(costBreakdown.parts || costBreakdown.parts_total || 0)
  const labor = Number(costBreakdown.labour || costBreakdown.labor || costBreakdown.labor_total || 0)
  const paint = Number(costBreakdown.paint || costBreakdown.paint_total || 0)
  const other = Number(costBreakdown.other || costBreakdown.other_total || 0)
  const factors = normalizeFactors(assessment?.contributing_factors)
  const hasCostSplit = parts + labor + paint + other > 0

  const costData = {
    labels: ['Parts', 'Labor', 'Paint', 'Other'],
    datasets: [
      {
        data: [parts, labor, paint, other],
        backgroundColor: [CHART_COLORS.navy, CHART_COLORS.blue, CHART_COLORS.green, CHART_COLORS.slate],
        borderWidth: 0,
      },
    ],
  }

  const comparisonData = {
    labels: ['Customer Estimate', damageLines ? 'Reported Damage Estimate' : 'AI Predicted Cost'],
    datasets: [
      {
        label: 'Amount (USD)',
        data: [claimAmount, predictedRepairCost],
        backgroundColor: [CHART_COLORS.slate, CHART_COLORS.navy],
        borderRadius: 6,
      },
    ],
  }

  const costVariance =
    claimAmount > 0 && predictedRepairCost > 0
      ? Math.abs(Math.round(((predictedRepairCost - claimAmount) / claimAmount) * 100))
      : 0

  return (
    <div className="page max-w-7xl mx-auto space-y-6">
      {/* Header */}
      <div className="page-header flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="page-title">Claim Assessment</h1>
          <p className="page-subtitle">
            Estimated repair cost, triage priority and recommended next step for a claim
          </p>
        </div>

        {/* Claim Selector & Action */}
        <div className="flex items-center gap-3 flex-wrap">
          <select
            value={selectedClaimId}
            onChange={(e) => handleSelectClaim(e.target.value)}
            className="input-field text-sm font-semibold py-2 px-3 border border-gray-300 rounded-lg bg-white"
            aria-label="Select Claim to Analyze"
          >
            {claims.map((c) => (
              <option key={c.id} value={c.id}>
                {c.claim_number} - {c.customer_name || c.customer_email} ({labelFor(INCIDENT_TYPES, c.incident_type)})
              </option>
            ))}
          </select>

          <Button variant="primary" onClick={triggerReAnalysis} disabled={analyzing || !selectedClaimId}>
            <RefreshCw className={clsx('w-4 h-4 mr-2', analyzing && 'animate-spin')} />
            {analyzing ? 'Running inference…' : 'Re-run inference'}
          </Button>
        </div>
      </div>

      {error && (
        <Alert>{error}</Alert>
      )}

      {loading && (
        <LoadingState label="Loading AI assessments…" />
      )}

      {!loading && !assessment && selectedClaimId && (
        <div className="bg-gradient-to-r from-blue-50 via-indigo-50 to-blue-50 border border-blue-200 rounded-xl p-6 flex items-start gap-3.5 shadow-sm">
          <Info className="w-5 h-5 text-blue-600 flex-shrink-0 mt-0.5" />
          <div className="text-sm text-blue-900">
            <strong className="font-semibold block mb-1">No AI Assessment on Record</strong>
            This claim has not been processed by the inference engine yet. Run inference to generate
            cost prediction, fraud scoring, and triage recommendation.
            <div className="mt-3">
              <Button variant="primary" size="sm" onClick={triggerReAnalysis} disabled={analyzing}>
                <Play className="w-3.5 h-3.5 mr-1" />
                Run AI assessment
              </Button>
            </div>
          </div>
        </div>
      )}

      {assessment && (
        <>
          {/* Primary 4 AI KPI Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {/* 1. Predicted Repair Cost */}
            <Card className="border-t-4 border-t-primary shadow-sm">
              <CardContent className="p-6">
                <div className="flex items-center justify-between text-gray-500 mb-2">
                  <span className="text-xs font-bold uppercase tracking-wider">{damageLines ? 'Reported Damage Estimate' : 'Predicted Repair Cost'}</span>
                  <DollarSign className="w-4 h-4 text-primary" />
                </div>
                <div className="text-3xl font-extrabold text-gray-900">
                  {formatCurrency(predictedRepairCost)}
                </div>
                <div className="mt-2 flex items-center text-xs text-gray-600">
                  <span className="text-emerald-600 font-semibold mr-1">
                    {predictedRepairCost < claimAmount ? '↓' : '↑'} {costVariance}%
                  </span>
                  <span>vs customer filed amount</span>
                </div>
              </CardContent>
            </Card>

            {/* 2. Fraud Risk Score */}
            <Card className="border-t-4 border-t-amber-500 shadow-sm">
              <CardContent className="p-6">
                <div className="flex items-center justify-between text-gray-500 mb-2">
                  <span className="text-xs font-bold uppercase tracking-wider" title="Ranks claims for human review. It does not confirm fraud.">Triage Priority Score</span>
                  <AlertTriangle className="w-4 h-4 text-amber-500" />
                </div>
                <div className="flex items-baseline gap-2">
                  <span className="text-3xl font-extrabold text-gray-900">
                    {Math.round(fraudRiskScore)}<span className="text-sm font-medium text-gray-400">/100</span>
                  </span>
                  <Badge variant={fraudRisk.variant}>
                    {fraudRisk.label}
                  </Badge>
                </div>
                <div className="w-full bg-gray-200 rounded-full h-2 mt-3 overflow-hidden">
                  <div
                    className={clsx(
                      'h-2 rounded-full transition-all duration-500',
                      fraudRisk.bar
                    )}
                    style={{ width: `${Math.min(fraudRiskScore, 100)}%` }}
                  />
                </div>
                <div className="mt-2 text-xs text-gray-600">
                  {fraudModel?.label || 'Fraud model not recorded: re-run inference'}
                  {rulesVersion ? ` + red-flag rules ${rulesVersion}` : ''}
                </div>
              </CardContent>
            </Card>

            {/* 3. Total Loss Probability */}
            <Card className="border-t-4 border-t-purple-600 shadow-sm">
              <CardContent className="p-6">
                <div className="flex items-center justify-between text-gray-500 mb-2">
                  <span className="text-xs font-bold uppercase tracking-wider">Total Loss Probability</span>
                  <TrendingDown className="w-4 h-4 text-purple-600" />
                </div>
                <div className="flex items-baseline gap-2">
                  <span className="text-3xl font-extrabold text-gray-900">
                    {Math.round(totalLossProbability)}%
                  </span>
                  <span className="text-xs text-gray-500">
                    {totalLossProbability >= totalLossThreshold ? 'Likely total loss' : 'Repairable'}
                  </span>
                </div>
                <div className="w-full bg-gray-200 rounded-full h-2 mt-3 overflow-hidden">
                  <div
                    className="bg-purple-600 h-2 rounded-full transition-all duration-500"
                    style={{ width: `${Math.min(totalLossProbability, 100)}%` }}
                  />
                </div>
              </CardContent>
            </Card>

            {/* 4. Claim Priority */}
            <Card className="border-t-4 border-t-blue-600 shadow-sm">
              <CardContent className="p-6">
                <div className="flex items-center justify-between text-gray-500 mb-2">
                  <span className="text-xs font-bold uppercase tracking-wider">Triage Priority</span>
                  <Cpu className="w-4 h-4 text-blue-600" />
                </div>
                <div className="text-3xl font-extrabold text-gray-900">
                  {PRIORITY_LABELS[assessment.claim_priority] || assessment.claim_priority || 'Not set'}
                </div>
                <div className="mt-2 text-xs text-gray-500 flex items-center justify-between">
                  <span>Model Confidence:</span>
                  <strong className="text-gray-800">{assessment.confidence == null ? 'Not calibrated' : `${Math.round(Number(assessment.confidence))}%`}</strong>
                </div>
              </CardContent>
            </Card>
          </div>

          <ScoreExplanation explanation={assessment.explanation} />

          {/* AI Recommendation Spotlight Card */}
          <div className="bg-white border-2 border-primary/20 rounded-2xl p-6 shadow-sm">
            <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
              <div className="flex items-start gap-4">
                <div className="w-12 h-12 rounded-xl bg-primary text-white flex items-center justify-center flex-shrink-0 shadow-md">
                  <Sparkles className="w-6 h-6" />
                </div>
                <div>
                  <span className="text-xs font-bold uppercase tracking-wider text-primary">
                    AI Recommendation & Action Plan
                  </span>
                  <h3 className="text-xl font-bold text-gray-900 mt-0.5">
                    {assessment.ai_recommendation || 'No recommendation recorded.'}
                  </h3>
                  <p className="text-sm text-gray-600 mt-1">
                    Model version:{' '}
                    <span className="font-mono text-gray-800">{assessment.model_version || 'N/A'}</span>
                    {' • '}
                    {assessment.assessed_at ? `Evaluated ${formatDate(assessment.assessed_at)}` : 'Pending evaluation'}
                    {assessment.reviewed_by_name ? ` • Reviewed by ${assessment.reviewed_by_name}` : ''}
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-3">
                <Button asChild variant="secondary"><Link to="/fraud">Fraud alerts</Link></Button>
              </div>
            </div>
          </div>

          {/* Charts Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Cost Comparison */}
            <div className="lg:col-span-2">
              <ChartCard
                title={damageLines ? 'Claim Amount vs Reported Damage Estimate' : 'Claim Estimate vs AI Prediction'}
                subtitle="Side-by-side cost reconciliation against customer filed amount"
              >
                <BarChart data={comparisonData} height={280} />
              </ChartCard>
            </div>

            {/* Cost Breakdown Doughnut */}
            <div>
              {damageLines ? (
                <VehicleDamageSummary
                  damage={Object.fromEntries(damageLines.map(({ part, severity }) => [part, severity]))}
                  estimate={{ total: predictedRepairCost, line_items: damageLines }}
                />
              ) : (
                <ChartCard
                  title="Predicted Cost Composition"
                  subtitle={hasCostSplit ? 'Parts and shop labor in the estimate' : 'Only a total cost is available for this claim'}
                >
                  {hasCostSplit
                    ? <DoughnutChart data={costData} height={280} />
                    : <p className="text-sm text-gray-500 p-6">The model predicts a total repair cost only. A cost breakdown is not available.</p>}
                </ChartCard>
              )}
            </div>
          </div>

          {/* Detailed Factors Table & Diagnostics */}
          <Card>
            <CardHeader
              title="Inference Contributing Factors"
              subtitle="Red flags from claim and policy history, and the fraud model's main reasons for this score"
            />
            <CardContent className="p-6">
              <div className="space-y-3">
                {factors.length > 0 ? (
                  factors.map((f, idx) => (
                    <div
                      key={idx}
                      className="flex flex-col sm:flex-row sm:items-center justify-between p-3.5 rounded-xl border border-gray-200 bg-gray-50/50 hover:bg-gray-50 transition gap-2"
                    >
                      <div className="flex items-start gap-3">
                        <div
                          className={clsx(
                            'w-7 h-7 rounded-full flex items-center justify-center flex-shrink-0 text-xs font-bold mt-0.5',
                            f.impact === 'positive'
                              ? 'bg-emerald-100 text-emerald-700'
                              : f.impact === 'negative'
                                ? 'bg-red-100 text-red-700'
                                : 'bg-gray-200 text-gray-700'
                          )}
                        >
                          {f.impact === 'positive' ? '✓' : f.impact === 'negative' ? '!' : '•'}
                        </div>
                        <div>
                          <h5 className="font-semibold text-gray-900 text-sm">{f.factor}</h5>
                          <p className="text-xs text-gray-600 mt-0.5">
                            {f.description || 'Feature contribution calculated from claim telemetry and claim history.'}
                          </p>
                        </div>
                      </div>

                      <div className="flex items-center gap-3 justify-end flex-shrink-0">
                        <span className="text-xs font-mono font-medium text-gray-600">
                          Weight: {(f.weight * 100).toFixed(0)}%
                        </span>
                        <Badge
                          variant={
                            f.impact === 'positive' ? 'success' : f.impact === 'negative' ? 'danger' : 'neutral'
                          }
                        >
                          {String(f.impact).toUpperCase()}
                        </Badge>
                      </div>
                    </div>
                  ))
                ) : (
                  <p className="text-sm text-gray-400">No contributing factors recorded for this assessment.</p>
                )}
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

export default AIAssessment
