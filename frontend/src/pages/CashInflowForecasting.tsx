import * as React from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Calendar,
  CheckCircle2,
  History,
  Info,
  Play,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
  Users,
} from 'lucide-react'
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
import { Stat } from '@/components/ui/stat'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TableWrapper,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import { cn } from '@/lib/utils'
import type {
  ForecastCustomerSummary,
  ForecastEvaluation,
  ForecastGranularity,
  ForecastInvoiceContribution,
  ForecastMetadataResponse,
  ForecastRunDetailResponse,
  ForecastRunSummary,
  ForecastScenario,
} from '@/types/ledgerlens'
import { formatDateIso, formatMoney } from '@/utils/format'

export function CashInflowForecasting() {
  const { provider, revision, showToast } = useLedgerLens()
  const { setSceneMode } = useSceneTheme()

  React.useEffect(() => {
    setSceneMode('reports')
  }, [setSceneMode])

  const [snapshotDate, setSnapshotDate] = React.useState(
    () => new Date().toISOString().slice(0, 10),
  )
  const [horizonDays, setHorizonDays] = React.useState<number>(90)
  const [scenario, setScenario] = React.useState<ForecastScenario>('expected')
  const [currency, setCurrency] = React.useState<string>('INR')
  const [granularity, setGranularity] = React.useState<ForecastGranularity>('weekly')
  const [eligibleOnly, setEligibleOnly] = React.useState(false)
  const [activeTab, setActiveTab] = React.useState('invoices')

  const [loading, setLoading] = React.useState(true)
  const [generating, setGenerating] = React.useState(false)
  const [backtesting, setBacktesting] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)

  const [metadata, setMetadata] = React.useState<ForecastMetadataResponse | null>(
    null,
  )
  const [runDetail, setRunDetail] =
    React.useState<ForecastRunDetailResponse | null>(null)
  const [runsHistory, setRunsHistory] = React.useState<ForecastRunSummary[]>([])
  const [invoices, setInvoices] = React.useState<ForecastInvoiceContribution[]>(
    [],
  )
  const [customers, setCustomers] = React.useState<ForecastCustomerSummary[]>([])
  const [evaluations, setEvaluations] = React.useState<ForecastEvaluation[]>([])

  const loadRunDrilldowns = React.useCallback(
    async (runId: string, curr: string, onlyEligible: boolean) => {
      const [invRes, custRes] = await Promise.all([
        provider.listForecastInvoices(runId, {
          eligible_only: onlyEligible || undefined,
          currency: curr,
          limit: 100,
        }),
        provider.listForecastCustomers(runId, {
          currency: curr,
          limit: 100,
        }),
      ])
      setInvoices(invRes.items)
      setCustomers(custRes.items)
    },
    [provider],
  )

  const loadWorkspace = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [metaRes, runsRes, evalsRes] = await Promise.all([
        provider.getForecastMetadata({
          snapshot_as_of: snapshotDate,
          currency_filter: currency,
        }),
        provider.listForecastRuns({ limit: 20 }),
        provider.listForecastEvaluations({ currency, limit: 25 }),
      ])
      setMetadata(metaRes)
      setRunsHistory(runsRes.items)
      setEvaluations(evalsRes.items)

      const matchingExisting = runsRes.items.find(
        (r) =>
          r.scenario === scenario &&
          r.horizon_days === horizonDays &&
          r.currency_summaries.some((cs) => cs.currency === currency),
      )

      const detail = matchingExisting
        ? await provider.getForecastRun(matchingExisting.id)
        : await provider.createForecastRun({
            snapshot_as_of: snapshotDate,
            horizon_days: horizonDays,
            scenario,
            currency_filter: currency,
          })

      setRunDetail(detail)
      await loadRunDrilldowns(detail.run.id, currency, eligibleOnly)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Failed to load cash-inflow forecasting telemetry',
      )
    } finally {
      setLoading(false)
    }
  }, [
    provider,
    snapshotDate,
    currency,
    scenario,
    horizonDays,
    eligibleOnly,
    loadRunDrilldowns,
  ])

  React.useEffect(() => {
    void loadWorkspace()
  }, [loadWorkspace, revision])

  const handleGenerateForecast = async () => {
    setGenerating(true)
    setError(null)
    try {
      const detail = await provider.createForecastRun({
        snapshot_as_of: snapshotDate,
        horizon_days: horizonDays,
        scenario,
        currency_filter: currency,
      })
      setRunDetail(detail)
      const [runsRes] = await Promise.all([
        provider.listForecastRuns({ limit: 20 }),
        loadRunDrilldowns(detail.run.id, currency, eligibleOnly),
      ])
      setRunsHistory(runsRes.items)
      showToast(
        detail.idempotent_replay
          ? `Loaded existing ${scenario} (${horizonDays}d) ${currency} forecast run.`
          : `Generated ${scenario} (${horizonDays}d) cash-inflow forecast for ${currency}.`,
      )
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to generate forecast run',
      )
    } finally {
      setGenerating(false)
    }
  }

  const handleSelectHistoricalRun = async (runId: string) => {
    setGenerating(true)
    setError(null)
    try {
      const detail = await provider.getForecastRun(runId)
      setRunDetail(detail)
      const runCurr = detail.run.currency_summaries[0]?.currency ?? currency
      await loadRunDrilldowns(detail.run.id, runCurr, eligibleOnly)
      showToast(`Loaded forecast snapshot ${detail.run.snapshot_as_of} (${detail.run.scenario}).`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load run details')
    } finally {
      setGenerating(false)
    }
  }

  const handleRunBacktest = async () => {
    setBacktesting(true)
    setError(null)
    try {
      const res = await provider.runForecastBacktest({
        observation_cutoff: snapshotDate,
        horizons: [7, 14, 30, 60, 90],
        currency_filter: currency,
      })
      setEvaluations(res.items)
      setActiveTab('backtest')
      showToast(
        res.total > 0
          ? `Backtest evaluated ${res.total} historical horizon cutoff(s).`
          : 'Backtest recorded (insufficient historical cleared records in window).',
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Backtest execution failed')
    } finally {
      setBacktesting(false)
    }
  }

  const activeSummary = React.useMemo(() => {
    if (!runDetail) return null
    return (
      runDetail.run.currency_summaries.find((c) => c.currency === currency) ??
      runDetail.run.currency_summaries[0] ??
      null
    )
  }, [runDetail, currency])

  const displayCurrency = activeSummary?.currency ?? currency

  const chartSeries = React.useMemo(() => {
    if (!runDetail) return []
    const buckets =
      granularity === 'daily'
        ? runDetail.daily_buckets
        : granularity === 'weekly'
          ? runDetail.weekly_buckets
          : runDetail.monthly_buckets
    return buckets
      .filter((b) => b.currency === displayCurrency)
      .map((b) => ({
        label: b.bucket_label,
        range: `${b.bucket_start_date} -> ${b.bucket_end_date}`,
        expected: b.expected_inflow,
        cumulative: b.cumulative_expected_inflow,
        invoices: b.invoice_count,
      }))
  }, [runDetail, granularity, displayCurrency])

  const availableCurrencies = React.useMemo(() => {
    const list = new Set<string>(['INR', ...(metadata?.currencies_present ?? [])])
    return Array.from(list)
  }, [metadata])

  const subBar = (
    <div className="w-full flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-2.5">
        <div className="flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5 text-primary" aria-hidden="true" />
          <Input
            type="date"
            aria-label="Forecast valuation date"
            value={snapshotDate}
            onChange={(e) => setSnapshotDate(e.target.value)}
            className="w-auto py-1 text-xs font-mono"
          />
        </div>

        <div className="flex items-center gap-1 rounded-lg border border-outline-variant bg-surface-container-low/70 p-0.5">
          {(['conservative', 'expected', 'optimistic'] as ForecastScenario[]).map(
            (sc) => (
              <button
                key={sc}
                type="button"
                onClick={() => setScenario(sc)}
                className={cn(
                  'px-2.5 py-1 rounded-md font-label text-xs capitalize transition-colors cursor-pointer',
                  scenario === sc
                    ? 'bg-primary text-on-primary font-semibold'
                    : 'text-on-surface-variant hover:text-on-surface',
                )}
              >
                {sc}
              </button>
            ),
          )}
        </div>

        <Select
          aria-label="Forecast horizon"
          value={String(horizonDays)}
          onChange={(e) => setHorizonDays(Number(e.target.value))}
          className="py-1 text-xs font-mono"
        >
          <option value="30">Horizon: 30D</option>
          <option value="60">Horizon: 60D</option>
          <option value="90">Horizon: 90D</option>
          <option value="180">Horizon: 180D</option>
        </Select>

        <Select
          aria-label="Isolated forecast currency"
          value={currency}
          onChange={(e) => setCurrency(e.target.value)}
          className="py-1 text-xs font-mono"
        >
          {availableCurrencies.map((c) => (
            <option key={c} value={c}>
              Currency: {c} (Isolated)
            </option>
          ))}
        </Select>
      </div>

      <div className="flex items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={backtesting || loading}
          onClick={() => void handleRunBacktest()}
        >
          <RefreshCw
            className={cn('w-3.5 h-3.5', backtesting && 'animate-spin')}
            aria-hidden="true"
          />
          <span>{backtesting ? 'Backtesting...' : 'Run Backtest'}</span>
        </Button>
        <Button
          size="sm"
          disabled={generating || loading}
          onClick={() => void handleGenerateForecast()}
        >
          <Play className="w-3.5 h-3.5" aria-hidden="true" />
          <span>{generating ? 'Running...' : 'Generate Forecast'}</span>
        </Button>
      </div>
    </div>
  )

  return (
    <AppShell
      title="Cash-Inflow Forecasting"
      breadcrumb="Cash Forecasting"
      subBar={subBar}
    >
      {loading ? (
        <LoadingState label="Computing point-in-time receivables cash-inflow projections..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadWorkspace()} />
      ) : (
        <>
          {/* Calibration & Sufficiency Honesty Banner */}
          {runDetail && (
            <Card className="px-gutter-lg py-gutter-md flex flex-wrap items-center justify-between gap-3 border-cyan-400/25">
              <div className="flex items-center gap-3">
                {runDetail.run.uncertainty_calibrated ? (
                  <CheckCircle2
                    className="w-5 h-5 text-success shrink-0"
                    aria-hidden="true"
                  />
                ) : (
                  <Info
                    className="w-5 h-5 text-warning shrink-0"
                    aria-hidden="true"
                  />
                )}
                <div>
                  <p className="font-label text-sm text-on-surface">
                    {runDetail.run.model_name} ·{' '}
                    <span className="font-mono text-xs text-primary">
                      v{runDetail.run.model_version}
                    </span>
                  </p>
                  <p className="font-body text-xs text-on-surface-variant">
                    Single-currency isolation ({displayCurrency}) · Snapshot{' '}
                    <span className="font-mono">{runDetail.run.snapshot_as_of}</span>{' '}
                    · Cleared settlements observed:{' '}
                    <span className="font-mono">
                      {metadata?.observed_cleared_history_count ?? 0}
                    </span>
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Badge
                  tone={
                    runDetail.run.uncertainty_calibrated ? 'success' : 'warning'
                  }
                >
                  Sufficiency: {runDetail.run.data_sufficiency.replace(/_/g, ' ')}
                </Badge>
                <Badge tone="info" className="font-mono">
                  {runDetail.run.uncertainty_calibrated
                    ? 'Calibrated Intervals'
                    : 'Uncalibrated Prior Bounds'}
                </Badge>
              </div>
            </Card>
          )}

          {/* 5 Currency-Isolated Forecast KPIs */}
          <section
            aria-label="Forecast summary KPIs"
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-gutter-md"
          >
            <Stat
              label={`7D Expected (${displayCurrency})`}
              value={activeSummary?.expected_inflow_7d ?? 0}
              formatter={(v) => formatMoney(v, displayCurrency)}
              tone="primary"
              icon={<TrendingUp className="w-4 h-4 text-primary" aria-hidden="true" />}
              subtitle="Near-term 7-day inflow"
            />
            <Stat
              label={`30D Expected (${displayCurrency})`}
              value={activeSummary?.expected_inflow_30d ?? 0}
              formatter={(v) => formatMoney(v, displayCurrency)}
              tone="primary"
              icon={<BarChart3 className="w-4 h-4 text-electric" aria-hidden="true" />}
              subtitle="Monthly runway liquidity"
            />
            <Stat
              label={`${runDetail?.run.horizon_days ?? horizonDays}D Expected Inflow`}
              value={activeSummary?.expected_inflow_horizon ?? 0}
              formatter={(v) => formatMoney(v, displayCurrency)}
              tone="success"
              icon={<CheckCircle2 className="w-4 h-4 text-success" aria-hidden="true" />}
              subtitle={`Scenario: ${runDetail?.run.scenario ?? scenario}`}
            />
            <Stat
              label="Eligible Outstanding"
              value={activeSummary?.total_confirmed_outstanding ?? 0}
              formatter={(v) => formatMoney(v, displayCurrency)}
              tone="default"
              icon={<Activity className="w-4 h-4 text-primary" aria-hidden="true" />}
              subtitle={`${activeSummary?.eligible_invoice_count ?? 0} eligible · ${activeSummary?.excluded_invoice_count ?? 0} excluded`}
            />
            <Stat
              label="Implied Collection"
              value={Math.round(
                (activeSummary?.implied_horizon_collection_rate ?? 0) * 100,
              )}
              formatter={(v) => `${Math.round(v)}%`}
              tone="warning"
              icon={<ShieldAlert className="w-4 h-4 text-warning" aria-hidden="true" />}
              subtitle={
                activeSummary?.total_pending_review_amount
                  ? `Pending held: ${formatMoney(activeSummary.total_pending_review_amount, displayCurrency)}`
                  : 'Across eligible invoices'
              }
            />
          </section>

          {/* Cash-Inflow Projection Curve & Buckets */}
          <Card hairline className="p-gutter-lg flex flex-col gap-gutter-md">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-headline text-headline-md text-on-surface">
                  Expected Cash-Inflow Schedule ({displayCurrency})
                </h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Period inflow bars paired with cumulative projected collection across {horizonDays} days
                </p>
              </div>
              <div className="flex items-center gap-1 rounded-lg border border-outline-variant bg-surface-container-low/75 p-0.5">
                {(['daily', 'weekly', 'monthly'] as ForecastGranularity[]).map(
                  (g) => (
                    <button
                      key={g}
                      type="button"
                      onClick={() => setGranularity(g)}
                      className={cn(
                        'px-2.5 py-1 rounded-md font-label text-xs capitalize cursor-pointer transition-colors',
                        granularity === g
                          ? 'bg-primary text-on-primary font-semibold'
                          : 'text-on-surface-variant hover:text-on-surface',
                      )}
                    >
                      {g}
                    </button>
                  ),
                )}
              </div>
            </div>

            {chartSeries.length === 0 ? (
              <EmptyState
                title={`No forecast buckets available in ${displayCurrency}`}
                description="Generate a forecast run with eligible verified open invoices in this currency."
              />
            ) : (
              <div className="h-[290px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart
                    data={chartSeries}
                    margin={{ top: 10, right: 12, left: 6, bottom: 0 }}
                  >
                    <defs>
                      <linearGradient id="llForecastCum" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#3B82F6" stopOpacity={0.35} />
                        <stop offset="95%" stopColor="#3B82F6" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="rgba(148,163,184,0.14)"
                      vertical={false}
                    />
                    <XAxis
                      dataKey="label"
                      tick={{ fill: '#94a3b8', fontSize: 11, fontFamily: 'JetBrains Mono' }}
                      axisLine={{ stroke: 'rgba(148,163,184,0.2)' }}
                      tickLine={false}
                    />
                    <YAxis
                      tick={{ fill: '#94a3b8', fontSize: 11, fontFamily: 'JetBrains Mono' }}
                      axisLine={false}
                      tickLine={false}
                      tickFormatter={(v) =>
                        Number(v) >= 100000
                          ? `${(Number(v) / 100000).toFixed(1)}L`
                          : `${Math.round(Number(v) / 1000)}k`
                      }
                    />
                    <RechartsTooltip
                      contentStyle={{
                        backgroundColor: 'rgba(10, 15, 30, 0.94)',
                        borderColor: 'rgba(34, 211, 238, 0.35)',
                        borderRadius: '10px',
                        color: '#f1f5f9',
                        fontSize: '12px',
                      }}
                      formatter={(val, name) => [
                        formatMoney(Number(val ?? 0), displayCurrency),
                        name === 'expected'
                          ? 'Bucket Inflow'
                          : 'Cumulative Expected',
                      ]}
                    />
                    <Area
                      type="monotone"
                      dataKey="cumulative"
                      stroke="#3B82F6"
                      strokeWidth={2}
                      fill="url(#llForecastCum)"
                    />
                    <Bar
                      dataKey="expected"
                      fill="#22D3EE"
                      radius={[5, 5, 0, 0]}
                      maxBarSize={36}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            )}
          </Card>

          {/* Drill-down Tabs */}
          <Tabs value={activeTab} onValueChange={setActiveTab}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <TabsList>
                <TabsTrigger value="invoices">
                  Invoices ({invoices.length})
                </TabsTrigger>
                <TabsTrigger value="customers">
                  Customers ({customers.length})
                </TabsTrigger>
                <TabsTrigger value="backtest">
                  Backtest Evaluations ({evaluations.length})
                </TabsTrigger>
                <TabsTrigger value="methodology">
                  Assumptions &amp; Guards
                </TabsTrigger>
                <TabsTrigger value="runs">
                  Run History ({runsHistory.length})
                </TabsTrigger>
              </TabsList>

              {activeTab === 'invoices' ? (
                <label className="inline-flex items-center gap-2 text-xs font-label text-on-surface-variant cursor-pointer">
                  <input
                    type="checkbox"
                    checked={eligibleOnly}
                    onChange={(e) => setEligibleOnly(e.target.checked)}
                    className="accent-cyan-400"
                  />
                  <span>Eligible invoices only</span>
                </label>
              ) : null}
            </div>

            <TabsContent value="invoices">
              <Card className="overflow-hidden">
                {invoices.length === 0 ? (
                  <div className="p-gutter-lg">
                    <EmptyState
                      title="No invoice forecast snapshots found"
                      description="Adjust currency filter or uncheck Eligible only to view excluded records."
                    />
                  </div>
                ) : (
                  <TableWrapper label="Forecast invoice contributions">
                    <Table>
                      <TableHeader>
                        <tr>
                          <TableHead>Invoice</TableHead>
                          <TableHead>Customer</TableHead>
                          <TableHead>Due / Age</TableHead>
                          <TableHead className="text-right">Outstanding</TableHead>
                          <TableHead className="text-right">Expected Inflow</TableHead>
                          <TableHead className="text-right">Prob</TableHead>
                          <TableHead>Eligibility</TableHead>
                        </tr>
                      </TableHeader>
                      <TableBody>
                        {invoices.map((inv) => (
                          <TableRow key={inv.id}>
                            <TableCell className="font-mono text-mono-sm text-primary">
                              {inv.invoice_number ?? inv.invoice_record_id.slice(0, 10)}
                            </TableCell>
                            <TableCell className="font-body text-body-sm text-on-surface">
                              {inv.customer_name}
                            </TableCell>
                            <TableCell className="font-mono text-xs text-on-surface-variant whitespace-nowrap">
                              {formatDateIso(inv.due_date)}{' '}
                              {inv.days_past_due !== null && inv.days_past_due > 0
                                ? `(${inv.days_past_due}d overdue)`
                                : ''}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums whitespace-nowrap">
                              {formatMoney(
                                inv.confirmed_outstanding,
                                inv.currency ?? displayCurrency,
                              )}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs font-semibold text-success tabular-nums whitespace-nowrap">
                              {formatMoney(
                                inv.expected_collected_in_horizon,
                                inv.currency ?? displayCurrency,
                              )}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums">
                              {(inv.cumulative_probability_horizon * 100).toFixed(0)}%
                            </TableCell>
                            <TableCell>
                              {inv.is_eligible ? (
                                <Badge tone="success">
                                  Eligible · {inv.probability_source}
                                </Badge>
                              ) : (
                                <Badge tone="warning">
                                  Excluded: {inv.exclusion_reason ?? 'ineligible'}
                                </Badge>
                              )}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </TableWrapper>
                )}
              </Card>
            </TabsContent>

            <TabsContent value="customers">
              <Card className="overflow-hidden">
                {customers.length === 0 ? (
                  <div className="p-gutter-lg">
                    <EmptyState
                      title={`No eligible ${displayCurrency} customer projections`}
                      description="Customer aggregation appears for eligible invoices in the selected currency."
                    />
                  </div>
                ) : (
                  <TableWrapper label="Customer-level expected inflows">
                    <Table>
                      <TableHeader>
                        <tr>
                          <TableHead>Customer</TableHead>
                          <TableHead className="text-right">Eligible Invoices</TableHead>
                          <TableHead className="text-right">Confirmed Outstanding</TableHead>
                          <TableHead className="text-right">Expected Inflow</TableHead>
                          <TableHead className="text-right">Weighted Prob</TableHead>
                          <TableHead className="text-right">Prior Cleared</TableHead>
                        </tr>
                      </TableHeader>
                      <TableBody>
                        {customers.map((c) => (
                          <TableRow key={`${c.customer_name}-${c.currency}`}>
                            <TableCell className="font-label text-sm text-on-surface flex items-center gap-2">
                              <Users className="w-4 h-4 text-primary shrink-0" />
                              <span>{c.customer_name}</span>
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums">
                              {c.eligible_invoice_count}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums">
                              {formatMoney(c.total_confirmed_outstanding, c.currency)}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs font-semibold text-success tabular-nums">
                              {formatMoney(c.total_expected_inflow, c.currency)}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums">
                              {(c.weighted_collection_probability * 100).toFixed(1)}%
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums">
                              {c.max_customer_prior_cleared_count}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </TableWrapper>
                )}
              </Card>
            </TabsContent>

            <TabsContent value="backtest">
              <Card className="overflow-hidden">
                {evaluations.length === 0 ? (
                  <div className="p-gutter-lg">
                    <EmptyState
                      title="No backtest evaluations persisted yet"
                      description="Click Run Backtest above to evaluate point-in-time historical predictions against confirmed settlements."
                      action={
                        <Button
                          size="sm"
                          onClick={() => void handleRunBacktest()}
                        >
                          Run Backtest Now
                        </Button>
                      }
                    />
                  </div>
                ) : (
                  <TableWrapper label="Backtest evaluation metrics">
                    <Table>
                      <TableHeader>
                        <tr>
                          <TableHead>Cutoff</TableHead>
                          <TableHead>Horizon</TableHead>
                          <TableHead className="text-right">Forecast</TableHead>
                          <TableHead className="text-right">Actual</TableHead>
                          <TableHead className="text-right">WAPE</TableHead>
                          <TableHead className="text-right">Brier</TableHead>
                          <TableHead>Status</TableHead>
                        </tr>
                      </TableHeader>
                      <TableBody>
                        {evaluations.map((ev) => (
                          <TableRow key={ev.id}>
                            <TableCell className="font-mono text-xs">
                              {ev.cutoff_date}
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {ev.horizon_days}d ({ev.currency})
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums">
                              {formatMoney(ev.forecast_expected_amount, ev.currency)}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums">
                              {formatMoney(ev.actual_collected_amount, ev.currency)}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums">
                              {ev.wape !== null ? `${(ev.wape * 100).toFixed(1)}%` : '—'}
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums">
                              {ev.brier_score !== null ? ev.brier_score.toFixed(3) : '—'}
                            </TableCell>
                            <TableCell>
                              <Badge
                                tone={
                                  ev.evaluation_status === 'evaluated'
                                    ? 'success'
                                    : 'warning'
                                }
                              >
                                {ev.evaluation_status}
                              </Badge>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </TableWrapper>
                )}
              </Card>
            </TabsContent>

            <TabsContent value="methodology">
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
                <Card className="p-gutter-lg space-y-3">
                  <div className="flex items-center gap-2">
                    <ShieldAlert className="w-4 h-4 text-primary" />
                    <h3 className="font-headline text-headline-md text-on-surface">
                      Model Assumptions &amp; Integrity Guards
                    </h3>
                  </div>
                  <ul className="space-y-2 text-xs text-on-surface-variant">
                    {(runDetail?.run.assumptions ?? metadata?.assumptions ?? []).map(
                      (item, i) => (
                        <li
                          key={i}
                          className="flex items-start gap-2 rounded-lg border border-outline-variant bg-surface-container-low/65 p-2.5"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5 text-success shrink-0 mt-0.5" />
                          <span>{item}</span>
                        </li>
                      ),
                    )}
                  </ul>
                </Card>

                <Card className="p-gutter-lg space-y-3">
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 text-warning" />
                    <h3 className="font-headline text-headline-md text-on-surface">
                      Known Limitations &amp; Exclusions
                    </h3>
                  </div>
                  <ul className="space-y-2 text-xs text-on-surface-variant">
                    {(runDetail?.run.limitations ?? metadata?.limitations ?? []).map(
                      (item, i) => (
                        <li
                          key={i}
                          className="flex items-start gap-2 rounded-lg border border-warning/25 bg-warning-container/15 p-2.5"
                        >
                          <AlertTriangle className="w-3.5 h-3.5 text-warning shrink-0 mt-0.5" />
                          <span>{item}</span>
                        </li>
                      ),
                    )}
                  </ul>
                  {Object.keys(runDetail?.exclusion_counts ?? {}).length > 0 ? (
                    <div className="pt-2 border-t border-outline-variant flex flex-wrap gap-2">
                      {Object.entries(runDetail?.exclusion_counts ?? {}).map(
                        ([reason, count]) => (
                          <Badge key={reason} tone="neutral" className="font-mono">
                            {reason}: {count}
                          </Badge>
                        ),
                      )}
                    </div>
                  ) : null}
                  <div className="pt-2 flex justify-end">
                    <Link
                      to="/reconciliation"
                      className="text-xs font-label text-primary hover:underline"
                    >
                      Verify pending queue in Reconciliation →
                    </Link>
                  </div>
                </Card>
              </div>
            </TabsContent>

            <TabsContent value="runs">
              <Card className="overflow-hidden">
                {runsHistory.length === 0 ? (
                  <div className="p-gutter-lg">
                    <EmptyState
                      title="No persisted forecast runs"
                      description="Click Generate Forecast to persist a reproducible snapshot."
                    />
                  </div>
                ) : (
                  <TableWrapper label="Forecast run history">
                    <Table>
                      <TableHeader>
                        <tr>
                          <TableHead>Snapshot Date</TableHead>
                          <TableHead>Scenario</TableHead>
                          <TableHead>Horizon</TableHead>
                          <TableHead>Eligible / Excluded</TableHead>
                          <TableHead>Sufficiency</TableHead>
                          <TableHead className="text-right">Action</TableHead>
                        </tr>
                      </TableHeader>
                      <TableBody>
                        {runsHistory.map((r) => (
                          <TableRow key={r.id}>
                            <TableCell className="font-mono text-xs text-primary">
                              {r.snapshot_as_of}
                            </TableCell>
                            <TableCell className="capitalize text-xs font-label">
                              {r.scenario}
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {r.horizon_days} days
                            </TableCell>
                            <TableCell className="font-mono text-xs">
                              {r.eligible_invoice_count} / {r.excluded_invoice_count}
                            </TableCell>
                            <TableCell>
                              <Badge
                                tone={
                                  r.uncertainty_calibrated ? 'success' : 'warning'
                                }
                              >
                                {r.data_sufficiency}
                              </Badge>
                            </TableCell>
                            <TableCell className="text-right">
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={() => void handleSelectHistoricalRun(r.id)}
                              >
                                <History className="w-3.5 h-3.5" aria-hidden="true" />
                                <span>Inspect</span>
                              </Button>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </TableWrapper>
                )}
              </Card>
            </TabsContent>
          </Tabs>
        </>
      )}
    </AppShell>
  )
}
