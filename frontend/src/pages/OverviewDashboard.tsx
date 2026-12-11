import * as React from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { motion, useReducedMotion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import {
  AlertTriangle,
  ArrowRight,
  Calendar,
  CheckCircle2,
  ClipboardCheck,
  ExternalLink,
  FileText,
  Filter,
  FolderCheck,
  Landmark,
  PackageCheck,
  Receipt,
  RotateCcw,
  ShoppingCart,
  Sparkles,
  Wallet,
  X,
} from 'lucide-react'
import {
  ReceivablesTrendChart,
  SettlementDonutChart,
  TransactionFlowSankey,
} from '@/components/charts/DashboardCharts'
import { getDocTypeTheme } from '@/components/common/MotionPrimitives'
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from '@/components/common/StateMessage'
import { StatusBadge } from '@/components/common/StatusBadge'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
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
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import { cn } from '@/lib/utils'
import { type DatePreset, type SmartStatusFilter, useUiStore } from '@/stores/uiStore'
import type { DiscrepancyDetailResponse } from '@/types/ledgerlens'
import {
  formatDateIso,
  formatMoney,
  humanizeDocumentType,
  toCents,
} from '@/utils/format'

export function OverviewDashboard() {
  const { t } = useTranslation()
  const { provider, revision, globalSearch } = useLedgerLens()
  const { setSceneMode } = useSceneTheme()
  const prefersReduced = useReducedMotion()

  const datePreset = useUiStore((s) => s.datePreset)
  const dateFrom = useUiStore((s) => s.dateFrom)
  const dateTo = useUiStore((s) => s.dateTo)
  const statusFilter = useUiStore((s) => s.statusFilter)
  const setDatePreset = useUiStore((s) => s.setDatePreset)
  const setDateRange = useUiStore((s) => s.setDateRange)
  const setStatusFilter = useUiStore((s) => s.setStatusFilter)
  const resetFilters = useUiStore((s) => s.resetFilters)

  const [selectedDiscrepancy, setSelectedDiscrepancy] =
    React.useState<DiscrepancyDetailResponse | null>(null)
  const [loadingDiscrepancy, setLoadingDiscrepancy] = React.useState(false)
  const [discrepancyModalOpen, setDiscrepancyModalOpen] = React.useState(false)

  React.useEffect(() => {
    setSceneMode(discrepancyModalOpen ? 'discrepancies' : 'overview')
  }, [setSceneMode, discrepancyModalOpen])

  const {
    data,
    isLoading,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ['overview-dashboard', provider.mode, revision],
    queryFn: async () => {
      const [sumRes, docsRes, recsRes, linksRes, matchRes, txnsRes, discRes] =
        await Promise.all([
          provider.getDashboardSummary('INR'),
          provider.listDocuments({ limit: 50 }),
          provider.listRecords({ limit: 50 }),
          provider.listLinkSuggestions(),
          provider.listPaymentMatches({ limit: 50 }),
          provider.listBankTransactions(),
          provider.listDiscrepancies({ status: 'open', limit: 20 }),
        ])

      const firstInvoice =
        recsRes.records.find(
          (r) =>
            r.record_type === 'invoice' &&
            (r.currency ?? '').trim().toUpperCase() === 'INR',
        ) ?? recsRes.records.find((r) => r.record_type === 'invoice')

      const focalInvoice = firstInvoice
        ? await provider.getInvoiceReconciliation(firstInvoice.id)
        : null

      return {
        summary: sumRes,
        documents: docsRes.documents,
        records: recsRes.records,
        links: linksRes.links,
        matches: matchRes.matches,
        transactions: txnsRes,
        discrepancies: discRes.discrepancies,
        focalInvoice,
      }
    },
  })

  const openDiscrepancyDetail = async (id: string) => {
    setDiscrepancyModalOpen(true)
    setLoadingDiscrepancy(true)
    setSelectedDiscrepancy(null)
    try {
      const detail = await provider.getDiscrepancy(id)
      setSelectedDiscrepancy(detail)
    } catch {
      setSelectedDiscrepancy(null)
    } finally {
      setLoadingDiscrepancy(false)
    }
  }

  const summary = data?.summary
  const documents = data?.documents ?? []
  const records = data?.records ?? []
  const links = data?.links ?? []
  const matches = data?.matches ?? []
  const transactions = data?.transactions ?? []
  const discrepancies = data?.discrepancies ?? []
  const focalInvoice = data?.focalInvoice ?? null

  const withinDateRange = React.useCallback(
    (isoDate: string | null | undefined) => {
      if (!dateFrom && !dateTo) return true
      if (!isoDate) return false
      const d = isoDate.slice(0, 10)
      if (dateFrom && d < dateFrom) return false
      if (dateTo && d > dateTo) return false
      return true
    },
    [dateFrom, dateTo],
  )

  const filteredRecords = React.useMemo(
    () => records.filter((r) => withinDateRange(r.issue_date)),
    [records, withinDateRange],
  )
  const filteredTransactions = React.useMemo(
    () => transactions.filter((t) => withinDateRange(t.transaction_date)),
    [transactions, withinDateRange],
  )

  const txMap = React.useMemo(
    () => new Map(transactions.map((t) => [t.id, t])),
    [transactions],
  )
  const recMap = React.useMemo(
    () => new Map(records.map((r) => [r.id, r])),
    [records],
  )

  const pendingMatches = React.useMemo(
    () => matches.filter((m) => m.match_status === 'pending_review'),
    [matches],
  )
  const needsReviewRecords = React.useMemo(
    () => records.filter((r) => r.extraction_status === 'needs_review'),
    [records],
  )
  const awaitingReviewCount = pendingMatches.length + needsReviewRecords.length

  const activityRows = React.useMemo(() => {
    const q = globalSearch.trim().toLowerCase()
    const matchedPaymentIds = new Set(matches.map((m) => m.payment_id))
    const rows = [
      ...matches.map((m) => {
        const tx = txMap.get(m.payment_id)
        const inv = recMap.get(m.invoice_record_id)
        return {
          id: m.id,
          paymentRef: tx?.external_reference ?? m.payment_id.slice(0, 12),
          invoiceNo: inv?.record_number ?? '—',
          date: tx?.transaction_date ?? null,
          amount: m.allocated_amount,
          currency: m.currency,
          status: m.match_status,
        }
      }),
      ...transactions
        .filter((t) => !matchedPaymentIds.has(t.id))
        .map((t) => ({
          id: t.id,
          paymentRef: t.external_reference ?? t.id.slice(0, 12),
          invoiceNo: '—',
          date: t.transaction_date ?? null,
          amount: t.amount,
          currency: t.currency,
          status: 'unmatched',
        })),
    ]

    return rows.filter((r) => {
      if (!withinDateRange(r.date)) return false
      if (statusFilter === 'confirmed' && r.status !== 'confirmed') return false
      if (statusFilter === 'pending_review' && r.status !== 'pending_review') {
        return false
      }
      if (!q) return true
      return (
        r.paymentRef.toLowerCase().includes(q) ||
        r.invoiceNo.toLowerCase().includes(q) ||
        r.status.toLowerCase().includes(q)
      )
    })
  }, [matches, transactions, txMap, recMap, globalSearch, withinDateRange, statusFilter])

  const breakdown = React.useMemo(() => {
    if (!focalInvoice || focalInvoice.invoice_amount <= 0) {
      return { confirmedPct: 0, pendingPct: 0, unallocPct: 0, unallocated: 0 }
    }
    const total = toCents(focalInvoice.invoice_amount)
    const conf = toCents(focalInvoice.confirmed_paid)
    const pend = toCents(focalInvoice.pending_payment)
    const unalloc = Math.max(0, total - conf - pend)
    const confirmedPct = Math.round((conf / total) * 100)
    const pendingPct = Math.round((pend / total) * 100)
    return {
      confirmedPct,
      pendingPct,
      unallocPct: Math.max(0, 100 - confirmedPct - pendingPct),
      unallocated: unalloc / 100,
    }
  }, [focalInvoice])

  const matchDistribution = React.useMemo(() => {
    const matchedPayIds = new Set(matches.map((m) => m.payment_id))
    const confirmed = matches.filter((m) => m.match_status === 'confirmed').length
    const pending = matches.filter((m) => m.match_status === 'pending_review').length
    const rejected = matches.filter((m) => m.match_status === 'rejected').length
    const unmatched = transactions.filter((t) => !matchedPayIds.has(t.id)).length
    const total = Math.max(1, confirmed + pending + rejected + unmatched)
    return [
      { label: 'Confirmed', count: confirmed, pct: Math.round((confirmed / total) * 100), color: 'bg-emerald-400', text: 'text-emerald-400' },
      { label: 'Pending Review', count: pending, pct: Math.round((pending / total) * 100), color: 'bg-amber-400', text: 'text-amber-400' },
      { label: 'Unmatched', count: unmatched, pct: Math.round((unmatched / total) * 100), color: 'bg-slate-400', text: 'text-slate-300' },
      { label: 'Rejected', count: rejected, pct: Math.round((rejected / total) * 100), color: 'bg-red-400', text: 'text-red-400' },
    ]
  }, [matches, transactions])

  // Deterministic insights computed STRICTLY from real workspace telemetry
  const realInsights = React.useMemo(() => {
    if (!summary) return []
    const items: Array<{
      title: string
      detail: string
      tone: 'success' | 'warning' | 'danger' | 'info'
      route: string
      cta: string
    }> = []

    if (summary.total_invoiced > 0) {
      const pct = Math.round(
        (summary.total_confirmed_paid / summary.total_invoiced) * 100,
      )
      items.push({
        title: `${pct}% of INR receivables confirmed`,
        detail: `${formatMoney(summary.total_confirmed_paid, 'INR')} settled out of ${formatMoney(summary.total_invoiced, 'INR')} total INR invoiced.`,
        tone: pct >= 80 ? 'success' : 'info',
        route: '/reconciliation',
        cta: 'Open Reconciliation',
      })
    }

    if (pendingMatches.length > 0 && focalInvoice) {
      items.push({
        title: `${pendingMatches.length} payment allocation(s) awaiting approval`,
        detail: `Approving pending matches would reduce ${focalInvoice.invoice_number ?? 'focal invoice'} outstanding to ${formatMoney(focalInvoice.projected_outstanding_if_pending_approved, focalInvoice.currency)}.`,
        tone: 'warning',
        route: '/reconciliation?filter=pending_review',
        cta: 'Review Pending Queue',
      })
    }

    const nullCurrencyCount = needsReviewRecords.filter(
      (r) => r.currency === null,
    ).length
    if (nullCurrencyCount > 0) {
      items.push({
        title: `${nullCurrencyCount} record(s) blocked by Null-Currency Guard`,
        detail:
          'Source records with missing currency stay in Needs Review and cannot enter reconciliation until verified.',
        tone: 'danger',
        route: `/documents/${needsReviewRecords[0].document_id}/review`,
        cta: 'Inspect Extraction',
      })
    }

    const nonInrBuckets = (summary.currency_breakdown ?? []).filter(
      (b) => b.currency !== 'INR' && b.total_invoiced > 0,
    )
    if (nonInrBuckets.length > 0) {
      items.push({
        title: 'Non-INR documents isolated from INR totals',
        detail: `${nonInrBuckets.map((b) => `${b.currency} ${b.total_invoiced.toLocaleString('en-US', { minimumFractionDigits: 2 })}`).join(', ')} tracked separately without mixing FX rates.`,
        tone: 'info',
        route: '/documents',
        cta: 'View All Documents',
      })
    }

    return items
  }, [summary, pendingMatches.length, focalInvoice, needsReviewRecords])

  const docIcon = (docType: string) => {
    switch (docType) {
      case 'bank_statement':
        return <Landmark className="w-4 h-4 text-emerald-400 mt-0.5 shrink-0" />
      case 'invoice':
        return <Receipt className="w-4 h-4 text-cyan-400 mt-0.5 shrink-0" />
      case 'grn':
        return <PackageCheck className="w-4 h-4 text-amber-400 mt-0.5 shrink-0" />
      case 'purchase_order':
        return <ShoppingCart className="w-4 h-4 text-indigo-400 mt-0.5 shrink-0" />
      default:
        return <FileText className="w-4 h-4 text-on-surface-variant mt-0.5 shrink-0" />
    }
  }

  const subBar = (
    <div className="w-full flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-wider text-on-surface-variant mr-1">
          <Calendar className="w-3.5 h-3.5 text-primary" aria-hidden="true" />
          <span>{t('dashboard.range')}:</span>
        </span>
        {(
          [
            ['all', t('dashboard.allTime')],
            ['7d', t('dashboard.d7')],
            ['30d', t('dashboard.d30')],
            ['custom', t('dashboard.custom')],
          ] as Array<[DatePreset, string]>
        ).map(([preset, label]) => (
          <button
            key={preset}
            type="button"
            onClick={() => setDatePreset(preset)}
            className={cn(
              'px-2.5 py-1 rounded-lg font-label text-xs transition-all cursor-pointer border',
              datePreset === preset
                ? 'bg-primary/15 text-primary border-primary/40'
                : 'border-outline-variant bg-surface-container-low/60 text-on-surface-variant hover:text-on-surface',
            )}
          >
            {label}
          </button>
        ))}

        {datePreset === 'custom' ? (
          <div className="flex items-center gap-1.5">
            <Input
              type="date"
              aria-label={t('dashboard.from')}
              value={dateFrom}
              onChange={(e) => setDateRange(e.target.value, dateTo)}
              className="w-auto py-1 text-xs font-mono"
            />
            <span className="text-xs text-on-surface-variant">{t('dashboard.to')}</span>
            <Input
              type="date"
              aria-label={t('dashboard.to')}
              value={dateTo}
              onChange={(e) => setDateRange(dateFrom, e.target.value)}
              className="w-auto py-1 text-xs font-mono"
            />
          </div>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Filter className="w-3.5 h-3.5 text-on-surface-variant" aria-hidden="true" />
        <Select
          aria-label={t('dashboard.matchStatusCol')}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as SmartStatusFilter)}
          className="py-1 text-xs font-label"
        >
          <option value="all">{t('dashboard.allStates')}</option>
          <option value="confirmed">{t('dashboard.confirmedOnly')}</option>
          <option value="pending_review">{t('dashboard.pendingOnly')}</option>
        </Select>
        {datePreset !== 'all' || statusFilter !== 'all' ? (
          <Button variant="ghost" size="sm" onClick={resetFilters}>
            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{t('common.reset')}</span>
          </Button>
        ) : null}
      </div>
    </div>
  )

  return (
    <AppShell
      title={t('dashboard.title')}
      breadcrumb={t('dashboard.breadcrumb')}
      subBar={subBar}
    >
      {isLoading ? (
        <LoadingState label={t('loading.dashboard')} />
      ) : isError ? (
        <ErrorState
          message={
            error instanceof Error ? error.message : t('errors.generic')
          }
          onRetry={() => void refetch()}
        />
      ) : summary ? (
        <>
          {/* 5 Animated KPI Stat Cards */}
          <section
            aria-label={t('dashboard.title')}
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-gutter-md"
          >
            <Stat
              label={t('dashboard.docsProcessed')}
              value={documents.length}
              tone="primary"
              icon={<FolderCheck className="w-4 h-4 text-primary" aria-hidden="true" />}
              subtitle={t('dashboard.docsSub')}
            />
            <Stat
              label={t('dashboard.awaitingReview')}
              value={awaitingReviewCount}
              tone="warning"
              icon={<ClipboardCheck className="w-4 h-4 text-warning" aria-hidden="true" />}
              subtitle={t('dashboard.awaitingSub', {
                extraction: needsReviewRecords.length,
                match: pendingMatches.length,
              })}
            />
            <Stat
              label={t('dashboard.confirmedPaidInr')}
              value={summary.total_confirmed_paid}
              formatter={(v) => formatMoney(v, summary.currency)}
              tone="success"
              icon={<CheckCircle2 className="w-4 h-4 text-success" aria-hidden="true" />}
              subtitle={t('dashboard.allocationsCount', {
                count: matches.filter((m) => m.match_status === 'confirmed').length,
              })}
            />
            <Stat
              label={t('dashboard.confirmedOutstanding')}
              value={summary.total_confirmed_outstanding}
              formatter={(v) => formatMoney(v, summary.currency)}
              tone="default"
              icon={<Wallet className="w-4 h-4 text-electric" aria-hidden="true" />}
              subtitle={
                summary.total_overpayment && summary.total_overpayment > 0
                  ? t('dashboard.overpaymentCredit', {
                      amount: formatMoney(summary.total_overpayment, summary.currency),
                    })
                  : focalInvoice
                    ? t('dashboard.projected', {
                        amount: formatMoney(
                          focalInvoice.projected_outstanding_if_pending_approved,
                          focalInvoice.currency,
                        ),
                      })
                    : t('dashboard.deterministicBalance')
              }
            />
            <Stat
              label={t('dashboard.openDiscrepancies')}
              value={summary.open_discrepancies}
              tone={summary.open_discrepancies > 0 ? 'danger' : 'success'}
              icon={<AlertTriangle className="w-4 h-4 text-danger" aria-hidden="true" />}
              subtitle={t('dashboard.flaggedReview')}
            />
          </section>

          {/* Row 1: Transaction Flow Sankey + Settlement Donut */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
            <Card hairline className="lg:col-span-7 p-gutter-lg flex flex-col justify-between gap-gutter-md">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="type-section-heading text-on-surface">
                    {t('dashboard.sankeyTitle')}
                  </h2>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    {t('dashboard.sankeySub')}
                  </p>
                </div>
                <Badge tone="primary" className="font-mono">
                  {t('dashboard.echartsBadge')}
                </Badge>
              </div>

              <TransactionFlowSankey
                records={filteredRecords}
                links={links}
                matches={matches}
                transactions={filteredTransactions}
              />

              <div className="pt-gutter-sm border-t border-outline-variant flex items-center justify-between">
                <span className="font-body text-body-sm text-on-surface-variant">
                  {t('dashboard.lineageLabel')}
                </span>
                <Link
                  to="/relationships"
                  className="inline-flex items-center gap-gutter-xs text-primary hover:underline font-label text-label-lg"
                >
                  <span>{t('dashboard.inspectGraph')}</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </Link>
              </div>
            </Card>

            <Card hairline className="lg:col-span-5 p-gutter-lg flex flex-col justify-between gap-gutter-md">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="type-section-heading text-on-surface">
                    {t('dashboard.settlementTitle')}
                  </h2>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    {t('dashboard.settlementSub')}
                  </p>
                </div>
                <Badge tone="primary" className="font-mono">
                  {focalInvoice?.invoice_number ?? summary.currency ?? 'INR'}
                </Badge>
              </div>

              <SettlementDonutChart focalInvoice={focalInvoice} summary={summary} />

              {focalInvoice ? (
                <div className="space-y-2 text-body-sm border-t border-outline-variant pt-3">
                  <div className="flex items-center justify-between">
                    <span className="text-on-surface-variant">{t('dashboard.totalInvoiced')}</span>
                    <span className="font-mono font-semibold text-on-surface tabular-nums">
                      {formatMoney(focalInvoice.invoice_amount, focalInvoice.currency)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-success">
                      {t('dashboard.confirmedPaidLabel', { pct: breakdown.confirmedPct })}
                    </span>
                    <span className="font-mono text-on-surface tabular-nums">
                      {formatMoney(focalInvoice.confirmed_paid, focalInvoice.currency)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-warning">
                      {t('dashboard.pendingReviewLabel', { pct: breakdown.pendingPct })}
                    </span>
                    <span className="font-mono text-on-surface tabular-nums">
                      {formatMoney(focalInvoice.pending_payment, focalInvoice.currency)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-on-surface-variant">
                      {t('dashboard.unallocatedLabel', { pct: breakdown.unallocPct })}
                    </span>
                    <span className="font-mono text-on-surface tabular-nums">
                      {formatMoney(breakdown.unallocated, focalInvoice.currency)}
                    </span>
                  </div>
                </div>
              ) : null}
            </Card>
          </section>

          {/* Row 2: Invoiced vs Bank Credits Trend + Real-Data Insights & Queue Distribution */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
            <Card className="lg:col-span-7 p-gutter-lg flex flex-col justify-between gap-gutter-md">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="type-section-heading text-on-surface">
                    {t('dashboard.trendTitle')}
                  </h2>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    {t('dashboard.trendSub')}
                  </p>
                </div>
                <div className="flex items-center gap-3 text-xs font-mono">
                  <span className="inline-flex items-center gap-1.5 text-electric">
                    <span className="w-2.5 h-2.5 rounded-full bg-blue-500" />
                    {t('dashboard.invoicedLegend')}
                  </span>
                  <span className="inline-flex items-center gap-1.5 text-success">
                    <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" />
                    {t('dashboard.creditsLegend')}
                  </span>
                </div>
              </div>

              <ReceivablesTrendChart
                records={filteredRecords}
                transactions={filteredTransactions}
              />
            </Card>

            <Card className="lg:col-span-5 p-gutter-lg flex flex-col justify-between gap-gutter-md">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-primary" aria-hidden="true" />
                  <h2 className="type-section-heading text-on-surface">
                    {t('dashboard.insightsTitle')}
                  </h2>
                </div>
                <Badge tone="info">{t('dashboard.realDataOnly')}</Badge>
              </div>

              {realInsights.length === 0 ? (
                <EmptyState
                  title={t('empty.noInsights')}
                  description={t('empty.noInsightsDesc')}
                />
              ) : (
                <div className="flex flex-col gap-2.5">
                  {realInsights.map((ins) => (
                    <Link
                      key={ins.title}
                      to={ins.route}
                      className="rounded-xl border border-outline-variant bg-surface-container-low/65 hover:border-primary/45 p-3 transition-colors flex flex-col gap-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-label text-xs font-semibold text-on-surface">
                          {ins.title}
                        </span>
                        <Badge tone={ins.tone}>{ins.cta}</Badge>
                      </div>
                      <p className="font-body text-xs text-on-surface-variant leading-relaxed">
                        {ins.detail}
                      </p>
                    </Link>
                  ))}
                </div>
              )}

              {/* Compact Queue Distribution */}
              <div className="pt-3 border-t border-outline-variant space-y-2.5">
                <p className="font-mono text-[11px] uppercase tracking-wider text-on-surface-variant">
                  {t('dashboard.queueStatus', { count: transactions.length })}
                </p>
                {matchDistribution.map((bar) => (
                  <div key={bar.label} className="flex items-center gap-2.5 text-xs">
                    <span className={cn('w-28 font-label truncate', bar.text)}>
                      {bar.label}
                    </span>
                    <div className="flex-1 h-2 rounded-full bg-surface-container-high overflow-hidden">
                      <motion.div
                        initial={prefersReduced ? false : { width: 0 }}
                        animate={{ width: `${bar.pct}%` }}
                        transition={{ duration: 0.55, ease: 'easeOut' }}
                        className={cn('h-full rounded-full', bar.color)}
                      />
                    </div>
                    <span className="font-mono text-on-surface-variant tabular-nums w-14 text-right">
                      {bar.count} ({bar.pct}%)
                    </span>
                  </div>
                ))}
              </div>
            </Card>
          </section>

          {/* Main Two-Column Workspace */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-gutter-lg items-start">
            {/* Left 2 Columns */}
            <div className="lg:col-span-2 flex flex-col gap-gutter-lg">
              {/* Pending Actions Requiring Attention */}
              <Card className="p-gutter-lg flex flex-col gap-gutter-md">
                <div className="flex items-center justify-between gap-gutter-sm">
                  <div>
                    <h2 className="type-section-heading text-on-surface">
                      {t('dashboard.pendingQueueTitle')}
                    </h2>
                    <p className="font-body text-body-sm text-on-surface-variant">
                      {t('dashboard.pendingQueueSub')}
                    </p>
                  </div>
                  <Badge tone={awaitingReviewCount > 0 ? 'warning' : 'success'}>
                    {t('dashboard.actionableCount', { count: awaitingReviewCount })}
                  </Badge>
                </div>

                {awaitingReviewCount === 0 ? (
                  <p className="font-body text-body-sm text-on-surface-variant py-gutter-sm">
                    {t('dashboard.queueClear')}
                  </p>
                ) : (
                  <div className="flex flex-col gap-gutter-sm">
                    {pendingMatches.map((m) => {
                      const tx = txMap.get(m.payment_id)
                      const inv = recMap.get(m.invoice_record_id)
                      return (
                        <div
                          key={m.id}
                          className="border border-amber-400/25 rounded-xl p-gutter-md flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md bg-surface-container-low/60"
                        >
                          <div className="flex flex-col gap-gutter-xs">
                            <div className="flex items-center gap-gutter-sm flex-wrap">
                              <span className="font-mono text-mono-md text-primary">
                                {tx?.external_reference ?? m.payment_id.slice(0, 12)}
                              </span>
                              <StatusBadge
                                status="pending_review"
                                labelOverride={
                                  m.confidence_score !== null &&
                                  m.confidence_score !== undefined
                                    ? `Pending Review · ${m.confidence_score.toFixed(2)}`
                                    : 'Pending Review'
                                }
                              />
                            </div>
                            <p className="font-body text-body-md text-on-surface">
                              Proposed allocation of{' '}
                              <strong className="tabular-nums">
                                {formatMoney(m.allocated_amount, m.currency)}
                              </strong>{' '}
                              from {tx?.sender_name ?? 'Payer'} to{' '}
                              <span className="font-mono text-mono-sm text-primary">
                                {inv?.record_number ?? 'Invoice'}
                              </span>
                              .
                            </p>
                            {m.match_reasons.length > 0 ? (
                              <p className="font-body text-body-sm text-on-surface-variant">
                                Reason: {m.match_reasons[m.match_reasons.length - 1]}
                              </p>
                            ) : null}
                          </div>
                          <Link to="/reconciliation" className="shrink-0">
                            <Button>{t('dashboard.reviewMatch')}</Button>
                          </Link>
                        </div>
                      )
                    })}

                    {needsReviewRecords.map((rec) => (
                      <div
                        key={rec.id}
                        className="border border-amber-400/25 rounded-xl p-gutter-md flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md bg-surface-container-low/60"
                      >
                        <div className="flex flex-col gap-gutter-xs">
                          <div className="flex items-center gap-gutter-sm flex-wrap">
                            <span className="font-mono text-mono-md text-primary">
                              {rec.record_number ?? rec.id.slice(0, 12)}
                            </span>
                            <StatusBadge status="needs_review" />
                          </div>
                          <p className="font-body text-body-md text-on-surface">
                            {humanizeDocumentType(rec.record_type)} extracted for{' '}
                            {rec.party_name ?? 'counterparty'} requires field confirmation.
                          </p>
                          <p className="font-body text-body-sm text-on-surface-variant">
                            {rec.currency === null
                              ? 'Currency field is null on source record; verify before reconciliation.'
                              : 'Verify extracted values against source file.'}
                          </p>
                        </div>
                        <Link
                          to={`/documents/${rec.document_id}/review`}
                          className="shrink-0"
                        >
                          <Button variant="outline">{t('dashboard.inspectExtraction')}</Button>
                        </Link>
                      </div>
                    ))}
                  </div>
                )}
              </Card>

              {/* Recent Reconciliation Activity Table */}
              <Card className="overflow-hidden">
                <div className="px-gutter-lg py-gutter-md border-b border-outline-variant flex items-center justify-between gap-gutter-sm">
                  <h2 className="type-section-heading text-on-surface">
                    {t('dashboard.recentActivityTitle')}
                  </h2>
                  <Link
                    to="/reconciliation"
                    className="text-primary hover:underline font-label text-label-lg"
                  >
                    {t('dashboard.openWorkspace')}
                  </Link>
                </div>
                {activityRows.length === 0 ? (
                  <div className="p-gutter-lg">
                    <EmptyState
                      title={t('empty.noActivity')}
                      description={t('empty.noActivityDesc')}
                    />
                  </div>
                ) : (
                  <TableWrapper label={t('dashboard.recentActivityTitle')}>
                    <Table>
                      <TableHeader>
                        <tr>
                          <TableHead>{t('dashboard.paymentRef')}</TableHead>
                          <TableHead>{t('dashboard.invoiceCol')}</TableHead>
                          <TableHead>{t('dashboard.dateCol')}</TableHead>
                          <TableHead className="text-right">{t('dashboard.allocatedCol')}</TableHead>
                          <TableHead>{t('dashboard.matchStatusCol')}</TableHead>
                        </tr>
                      </TableHeader>
                      <TableBody>
                        {activityRows.map((row) => (
                          <TableRow key={row.id}>
                            <TableCell>
                              <span className="font-mono text-mono-md text-primary">
                                {row.paymentRef}
                              </span>
                            </TableCell>
                            <TableCell>
                              <span className="font-mono text-mono-md text-on-surface">
                                {row.invoiceNo}
                              </span>
                            </TableCell>
                            <TableCell className="tabular-nums">
                              <span className="font-body text-body-sm text-on-surface-variant">
                                {formatDateIso(row.date)}
                              </span>
                            </TableCell>
                            <TableCell className="text-right tabular-nums whitespace-nowrap">
                              <span className="font-mono text-mono-md text-on-surface">
                                {formatMoney(row.amount, row.currency)}
                              </span>
                            </TableCell>
                            <TableCell>
                              <StatusBadge status={row.status} />
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </TableWrapper>
                )}
              </Card>
            </div>

            {/* Right Column: Discrepancy Alerts + Recent Documents */}
            <div className="flex flex-col gap-gutter-lg">
              {/* Open Discrepancy Alerts */}
              <Card
                className={cn(
                  'p-gutter-lg flex flex-col gap-gutter-md',
                  discrepancies.length > 0 && 'border-danger/35',
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 text-danger" aria-hidden="true" />
                    <h2 className="type-section-heading text-on-surface">
                      {t('dashboard.discrepancyAlertsTitle')}
                    </h2>
                  </div>
                  <Badge tone={discrepancies.length > 0 ? 'danger' : 'success'}>
                    {t('dashboard.openCount', { count: discrepancies.length })}
                  </Badge>
                </div>

                {discrepancies.length === 0 ? (
                  <p className="font-body text-body-sm text-on-surface-variant">
                    {t('dashboard.noDiscrepancies')}
                  </p>
                ) : (
                  <div className="flex flex-col gap-2.5">
                    {discrepancies.slice(0, 4).map((d) => (
                      <button
                        key={d.id}
                        type="button"
                        onClick={() => void openDiscrepancyDetail(d.id)}
                        className="text-left rounded-xl border border-danger/30 bg-danger-container/25 hover:bg-danger-container/40 p-3 transition-colors cursor-pointer flex flex-col gap-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-xs text-danger uppercase">
                            {d.discrepancy_type.replace(/_/g, ' ')}
                          </span>
                          <Badge tone={d.severity === 'high' ? 'danger' : 'warning'}>
                            {d.severity}
                          </Badge>
                        </div>
                        <p className="font-body text-xs text-on-surface line-clamp-2">
                          {d.description}
                        </p>
                      </button>
                    ))}
                  </div>
                )}

                <div className="pt-2 border-t border-outline-variant flex justify-end">
                  <Link
                    to="/reports?view=discrepancies"
                    className="text-primary hover:underline font-label text-label-sm"
                  >
                    {t('dashboard.viewAllReports')}
                  </Link>
                </div>
              </Card>

              {/* Recent Document Activity */}
              <Card className="p-gutter-lg flex flex-col gap-gutter-md">
                <div className="flex items-center justify-between">
                  <h2 className="type-section-heading text-on-surface">
                    {t('dashboard.recentDocsTitle')}
                  </h2>
                  <Link
                    to="/documents"
                    className="text-primary hover:underline font-label text-label-lg"
                  >
                    {t('dashboard.allDocs')}
                  </Link>
                </div>
                {documents.length === 0 ? (
                  <p className="font-body text-body-sm text-on-surface-variant">
                    {t('dashboard.noDocsYet')}
                  </p>
                ) : (
                  <ol className="flex flex-col gap-gutter-md">
                    {documents.slice(0, 5).map((doc) => {
                      const theme = getDocTypeTheme(doc.document_type)
                      return (
                        <li
                          key={doc.id}
                          className="flex items-start justify-between gap-gutter-sm"
                        >
                          <div className="flex items-start gap-gutter-sm min-w-0">
                            {docIcon(doc.document_type)}
                            <div className="flex flex-col min-w-0">
                              <Link
                                to={`/documents/${doc.id}/review`}
                                className="font-label text-label-lg text-on-surface hover:text-primary truncate"
                              >
                                {doc.file_name}
                              </Link>
                              <span className="font-body text-body-sm text-on-surface-variant">
                                <span className={theme.accentText}>{theme.label}</span>
                                {' · '}
                                {formatDateIso(doc.uploaded_at)}
                              </span>
                            </div>
                          </div>
                          <StatusBadge
                            status={doc.extraction_status ?? doc.processing_status}
                            className="shrink-0"
                          />
                        </li>
                      )
                    })}
                  </ol>
                )}
              </Card>
            </div>
          </div>
        </>
      ) : null}

      {/* Discrepancy Detail Modal */}
      <Dialog
        open={discrepancyModalOpen}
        onClose={() => setDiscrepancyModalOpen(false)}
        labelledBy="disc-detail-title"
      >
        <div className="px-gutter-lg py-gutter-md bg-surface-container-low/90 border-b border-outline-variant flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-5 h-5 text-danger" aria-hidden="true" />
            <h2
              id="disc-detail-title"
              className="type-section-heading text-on-surface"
            >
              {t('dialogs.discrepancyDetailTitle')}
            </h2>
          </div>
          <Button
            variant="outline"
            size="icon"
            aria-label={t('common.close')}
            onClick={() => setDiscrepancyModalOpen(false)}
          >
            <X className="w-4 h-4" />
          </Button>
        </div>

        <div className="p-gutter-lg bg-background/85 space-y-4">
          {loadingDiscrepancy ? (
            <LoadingState compact label="Loading discrepancy evidence..." />
          ) : selectedDiscrepancy ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="danger" className="font-mono uppercase">
                  {selectedDiscrepancy.discrepancy_type}
                </Badge>
                <Badge
                  tone={selectedDiscrepancy.severity === 'high' ? 'danger' : 'warning'}
                >
                  Severity: {selectedDiscrepancy.severity}
                </Badge>
                <StatusBadge status={selectedDiscrepancy.status} />
              </div>

              <p className="font-body text-body-md text-on-surface">
                {selectedDiscrepancy.description}
              </p>

              {selectedDiscrepancy.related_record ? (
                <div className="rounded-lg border border-outline-variant bg-surface-container-low/70 p-3 text-sm space-y-1">
                  <p className="font-label text-label-sm text-primary">
                    RELATED RECORD
                  </p>
                  <p className="font-mono text-on-surface">
                    {selectedDiscrepancy.related_record.record_number ??
                      selectedDiscrepancy.related_record.id}
                  </p>
                </div>
              ) : null}

              {selectedDiscrepancy.related_payment ? (
                <div className="rounded-lg border border-outline-variant bg-surface-container-low/70 p-3 text-sm space-y-1">
                  <p className="font-label text-label-sm text-primary">
                    RELATED BANK PAYMENT
                  </p>
                  <p className="font-mono text-on-surface">
                    {selectedDiscrepancy.related_payment.external_reference ??
                      selectedDiscrepancy.related_payment.id}{' '}
                    ·{' '}
                    {formatMoney(
                      selectedDiscrepancy.related_payment.amount,
                      selectedDiscrepancy.related_payment.currency,
                    )}
                  </p>
                </div>
              ) : null}

              <div className="flex justify-end gap-2 pt-2">
                <Link
                  to={
                    selectedDiscrepancy.discrepancy_type === 'missing_document'
                      ? '/relationships'
                      : '/reconciliation'
                  }
                  onClick={() => setDiscrepancyModalOpen(false)}
                >
                  <Button>
                    <span>{t('common.inspect')}</span>
                    <ExternalLink className="w-4 h-4" />
                  </Button>
                </Link>
              </div>
            </>
          ) : (
            <p className="font-body text-body-sm text-on-surface-variant">
              Could not load discrepancy details.
            </p>
          )}
        </div>
      </Dialog>
    </AppShell>
  )
}
