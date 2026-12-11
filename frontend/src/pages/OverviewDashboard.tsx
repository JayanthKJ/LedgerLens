import * as React from 'react'
import { Link } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  ExternalLink,
  FileText,
  FolderCheck,
  Landmark,
  PackageCheck,
  Receipt,
  ShoppingCart,
  Wallet,
  X,
} from 'lucide-react'
import {
  AnimatedCounter,
  TiltCard3D,
  getDocTypeTheme,
} from '@/components/common/MotionPrimitives'
import { StatusBadge } from '@/components/common/StatusBadge'
import { ErrorState, LoadingState } from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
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
import type {
  BankTransactionItem,
  DashboardSummaryResponse,
  DiscrepancyDetailResponse,
  DiscrepancyListItem,
  DocumentListItem,
  InvoiceReconciliationResponse,
  PaymentMatchItem,
  RecordListItem,
} from '@/types/ledgerlens'
import {
  formatDateIso,
  formatMoney,
  humanizeDocumentType,
  toCents,
} from '@/utils/format'

export function OverviewDashboard() {
  const { provider, revision, globalSearch } = useLedgerLens()
  const { setSceneMode } = useSceneTheme()
  const prefersReduced = useReducedMotion()

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [summary, setSummary] = React.useState<DashboardSummaryResponse | null>(
    null,
  )
  const [documents, setDocuments] = React.useState<DocumentListItem[]>([])
  const [records, setRecords] = React.useState<RecordListItem[]>([])
  const [matches, setMatches] = React.useState<PaymentMatchItem[]>([])
  const [transactions, setTransactions] = React.useState<BankTransactionItem[]>(
    [],
  )
  const [discrepancies, setDiscrepancies] = React.useState<
    DiscrepancyListItem[]
  >([])
  const [focalInvoice, setFocalInvoice] =
    React.useState<InvoiceReconciliationResponse | null>(null)

  const [selectedDiscrepancy, setSelectedDiscrepancy] =
    React.useState<DiscrepancyDetailResponse | null>(null)
  const [loadingDiscrepancy, setLoadingDiscrepancy] = React.useState(false)
  const [discrepancyModalOpen, setDiscrepancyModalOpen] = React.useState(false)

  const loadData = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [sumRes, docsRes, recsRes, matchRes, txnsRes, discRes] =
        await Promise.all([
          provider.getDashboardSummary(),
          provider.listDocuments({ limit: 50 }),
          provider.listRecords({ limit: 50 }),
          provider.listPaymentMatches({ limit: 50 }),
          provider.listBankTransactions(),
          provider.listDiscrepancies({ status: 'open', limit: 20 }),
        ])
      setSummary(sumRes)
      setDocuments(docsRes.documents)
      setRecords(recsRes.records)
      setMatches(matchRes.matches)
      setTransactions(txnsRes)
      setDiscrepancies(discRes.discrepancies)

      const firstInvoice = recsRes.records.find(
        (r) => r.record_type === 'invoice',
      )
      if (firstInvoice) {
        const invRecon = await provider.getInvoiceReconciliation(
          firstInvoice.id,
        )
        setFocalInvoice(invRecon)
      } else {
        setFocalInvoice(null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load dashboard')
    } finally {
      setLoading(false)
    }
  }, [provider])

  React.useEffect(() => {
    void loadData()
  }, [loadData, revision])

  React.useEffect(() => {
    setSceneMode(discrepancyModalOpen ? 'discrepancies' : 'overview')
  }, [setSceneMode, discrepancyModalOpen])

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
          date: tx?.transaction_date ?? '—',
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
          date: t.transaction_date ?? '—',
          amount: t.amount,
          currency: t.currency,
          status: 'unmatched',
        })),
    ]
    if (!q) return rows
    return rows.filter(
      (r) =>
        r.paymentRef.toLowerCase().includes(q) ||
        r.invoiceNo.toLowerCase().includes(q) ||
        r.status.toLowerCase().includes(q),
    )
  }, [matches, transactions, txMap, recMap, globalSearch])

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

  // Donut SVG geometry (r=44, circumference ≈ 276.46)
  const radius = 44
  const circumference = 2 * Math.PI * radius
  const confDash = (breakdown.confirmedPct / 100) * circumference
  const pendDash = (breakdown.pendingPct / 100) * circumference

  return (
    <AppShell title="Overview Dashboard" breadcrumb="Overview">
      {loading ? (
        <LoadingState label="Loading receivables telemetry..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : summary ? (
        <>
          {/* 5 Animated KPI Summary Cards */}
          <section
            aria-label="Financial and document summary"
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-gutter-md"
          >
            <TiltCard3D glowColor="rgba(34, 211, 238, 0.16)" className="p-gutter-md flex flex-col justify-between gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
                  Documents Processed
                </span>
                <FolderCheck className="w-4 h-4 text-primary" aria-hidden="true" />
              </div>
              <div>
                <p className="font-headline font-bold text-headline-lg text-on-surface">
                  <AnimatedCounter value={documents.length} />
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  PO, GRN, Invoice &amp; Bank Stmt
                </p>
              </div>
            </TiltCard3D>

            <TiltCard3D glowColor="rgba(245, 158, 11, 0.18)" className="p-gutter-md flex flex-col justify-between gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
                  Awaiting Review
                </span>
                <ClipboardCheck className="w-4 h-4 text-warning" aria-hidden="true" />
              </div>
              <div>
                <p className="font-headline font-bold text-headline-lg text-warning">
                  <AnimatedCounter value={awaitingReviewCount} />
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  {needsReviewRecords.length} extraction · {pendingMatches.length} match
                </p>
              </div>
            </TiltCard3D>

            <TiltCard3D glowColor="rgba(16, 185, 129, 0.2)" className="p-gutter-md flex flex-col justify-between gap-gutter-sm border-success/25">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
                  Confirmed Paid
                </span>
                <CheckCircle2 className="w-4 h-4 text-success" aria-hidden="true" />
              </div>
              <div>
                <p className="font-headline font-bold text-headline-lg text-success">
                  <AnimatedCounter
                    value={summary.total_confirmed_paid}
                    formatter={(v) => formatMoney(v, summary.currency)}
                  />
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  {matches.filter((m) => m.match_status === 'confirmed').length} confirmed allocation(s)
                </p>
              </div>
            </TiltCard3D>

            <TiltCard3D glowColor="rgba(34, 211, 238, 0.16)" className="p-gutter-md flex flex-col justify-between gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
                  Confirmed Outstanding
                </span>
                <Wallet className="w-4 h-4 text-primary" aria-hidden="true" />
              </div>
              <div>
                <p className="font-headline font-bold text-headline-lg text-on-surface">
                  <AnimatedCounter
                    value={summary.total_confirmed_outstanding}
                    formatter={(v) => formatMoney(v, summary.currency)}
                  />
                </p>
                <p className="font-body text-body-sm text-on-surface-variant tabular-nums">
                  {summary.total_overpayment && summary.total_overpayment > 0
                    ? `Overpayment credit: ${formatMoney(summary.total_overpayment, summary.currency)}`
                    : focalInvoice
                      ? `Projected: ${formatMoney(focalInvoice.projected_outstanding_if_pending_approved, focalInvoice.currency)}`
                      : 'Deterministic balance'}
                </p>
              </div>
            </TiltCard3D>

            <TiltCard3D
              glowColor="rgba(239, 68, 68, 0.2)"
              className={cn(
                'p-gutter-md flex flex-col justify-between gap-gutter-sm',
                summary.open_discrepancies > 0 && 'border-danger/35',
              )}
            >
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
                  Open Discrepancies
                </span>
                <AlertTriangle className="w-4 h-4 text-danger" aria-hidden="true" />
              </div>
              <div>
                <p className="font-headline font-bold text-headline-lg text-danger">
                  <AnimatedCounter value={summary.open_discrepancies} />
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Flagged for verification
                </p>
              </div>
            </TiltCard3D>
          </section>

          {/* Animated Telemetry Charts Row */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
            {/* Receivables Donut & Breakdown Chart */}
            <Card className="lg:col-span-7 p-gutter-lg flex flex-col justify-between gap-gutter-md">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-headline text-headline-md text-on-surface">
                    Receivables Settlement Telemetry
                  </h2>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    Confirmed paid vs. pending review vs. unallocated balance
                  </p>
                </div>
                <Badge tone="primary" className="font-mono">
                  {focalInvoice?.invoice_number ?? summary.currency ?? 'INR'}
                </Badge>
              </div>

              {focalInvoice ? (
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-6 items-center">
                  <div className="sm:col-span-5 flex items-center justify-center">
                    <div className="relative w-36 h-36">
                      <svg viewBox="0 0 112 112" className="w-full h-full -rotate-90">
                        <circle
                          cx="56"
                          cy="56"
                          r={radius}
                          fill="none"
                          stroke="rgba(148,163,184,0.16)"
                          strokeWidth="12"
                        />
                        <motion.circle
                          cx="56"
                          cy="56"
                          r={radius}
                          fill="none"
                          stroke="#10b981"
                          strokeWidth="12"
                          strokeLinecap="round"
                          initial={prefersReduced ? false : { strokeDasharray: `0 ${circumference}` }}
                          animate={{ strokeDasharray: `${confDash} ${circumference}` }}
                          transition={{ duration: 0.7, ease: 'easeOut' }}
                        />
                        <motion.circle
                          cx="56"
                          cy="56"
                          r={radius}
                          fill="none"
                          stroke="#f59e0b"
                          strokeWidth="12"
                          strokeDashoffset={-confDash}
                          initial={prefersReduced ? false : { strokeDasharray: `0 ${circumference}` }}
                          animate={{ strokeDasharray: `${pendDash} ${circumference}` }}
                          transition={{ duration: 0.7, delay: 0.12, ease: 'easeOut' }}
                        />
                      </svg>
                      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
                        <span className="font-mono text-xl font-bold text-on-surface tabular-nums">
                          {breakdown.confirmedPct}%
                        </span>
                        <span className="font-label text-[10px] uppercase tracking-wider text-success">
                          Reconciled
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="sm:col-span-7 flex flex-col gap-3">
                    <div className="flex items-center justify-between text-body-sm border-b border-outline-variant pb-2">
                      <span className="text-on-surface-variant">Total Invoiced</span>
                      <span className="font-mono font-semibold text-on-surface tabular-nums">
                        {formatMoney(focalInvoice.invoice_amount, focalInvoice.currency)}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-body-sm">
                      <span className="inline-flex items-center gap-2 text-success">
                        <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
                        Confirmed Paid ({breakdown.confirmedPct}%)
                      </span>
                      <span className="font-mono text-on-surface tabular-nums">
                        {formatMoney(focalInvoice.confirmed_paid, focalInvoice.currency)}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-body-sm">
                      <span className="inline-flex items-center gap-2 text-warning">
                        <span className="w-2.5 h-2.5 rounded-full bg-amber-400" />
                        Pending Review ({breakdown.pendingPct}%)
                      </span>
                      <span className="font-mono text-on-surface tabular-nums">
                        {formatMoney(focalInvoice.pending_payment, focalInvoice.currency)}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-body-sm">
                      <span className="inline-flex items-center gap-2 text-on-surface-variant">
                        <span className="w-2.5 h-2.5 rounded-full bg-slate-500" />
                        Unallocated ({breakdown.unallocPct}%)
                      </span>
                      <span className="font-mono text-on-surface tabular-nums">
                        {formatMoney(breakdown.unallocated, focalInvoice.currency)}
                      </span>
                    </div>
                  </div>
                </div>
              ) : (
                <p className="font-body text-body-sm text-on-surface-variant">
                  Upload and process an invoice to inspect settlement breakdown.
                </p>
              )}

              <div className="pt-gutter-sm border-t border-outline-variant flex items-center justify-between">
                <span className="font-body text-body-sm text-on-surface-variant">
                  Traceability Graph
                </span>
                <Link
                  to="/relationships"
                  className="inline-flex items-center gap-gutter-xs text-primary hover:underline font-label text-label-lg"
                >
                  <span>Inspect 3D Evidence Graph</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </Link>
              </div>
            </Card>

            {/* Match Status Distribution Chart */}
            <Card className="lg:col-span-5 p-gutter-lg flex flex-col justify-between gap-gutter-md">
              <div>
                <h2 className="font-headline text-headline-md text-on-surface">
                  Reconciliation Queue Distribution
                </h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Live allocation state across {transactions.length} bank statement row(s)
                </p>
              </div>

              <div className="flex flex-col gap-3.5">
                {matchDistribution.map((bar) => (
                  <div key={bar.label} className="flex flex-col gap-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className={cn('font-label font-medium', bar.text)}>
                        {bar.label}
                      </span>
                      <span className="font-mono text-on-surface-variant tabular-nums">
                        {bar.count} ({bar.pct}%)
                      </span>
                    </div>
                    <div className="h-2.5 w-full rounded-full bg-surface-container-high overflow-hidden">
                      <motion.div
                        initial={prefersReduced ? false : { width: 0 }}
                        animate={{ width: `${bar.pct}%` }}
                        transition={{ duration: 0.6, ease: 'easeOut' }}
                        className={cn('h-full rounded-full', bar.color)}
                      />
                    </div>
                  </div>
                ))}
              </div>

              <div className="pt-gutter-sm border-t border-outline-variant flex items-center justify-between">
                <span className="font-body text-body-sm text-on-surface-variant">
                  Human Verification Gate
                </span>
                <Link
                  to="/reconciliation"
                  className="inline-flex items-center gap-gutter-xs text-primary hover:underline font-label text-label-lg"
                >
                  <span>Open Reconciliation</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </Link>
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
                    <h2 className="font-headline text-headline-md text-on-surface">
                      Pending Verification Queue
                    </h2>
                    <p className="font-body text-body-sm text-on-surface-variant">
                      Uncertain AI extractions and ambiguous payment allocations do
                      not affect confirmed balances until verified.
                    </p>
                  </div>
                  <Badge tone={awaitingReviewCount > 0 ? 'warning' : 'success'}>
                    {awaitingReviewCount} Actionable
                  </Badge>
                </div>

                {awaitingReviewCount === 0 ? (
                  <p className="font-body text-body-sm text-on-surface-variant py-gutter-sm">
                    All extractions and payment match candidates have been reviewed.
                  </p>
                ) : (
                  <div className="flex flex-col gap-gutter-sm">
                    {pendingMatches.map((m) => {
                      const tx = txMap.get(m.payment_id)
                      const inv = recMap.get(m.invoice_record_id)
                      return (
                        <div
                          key={m.id}
                          className="border border-amber-400/25 rounded-lg p-gutter-md flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md bg-surface-container-low/60"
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
                            <Button>Review Match</Button>
                          </Link>
                        </div>
                      )
                    })}

                    {needsReviewRecords.map((rec) => (
                      <div
                        key={rec.id}
                        className="border border-amber-400/25 rounded-lg p-gutter-md flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md bg-surface-container-low/60"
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
                          <Button variant="outline">Inspect Extraction</Button>
                        </Link>
                      </div>
                    ))}
                  </div>
                )}
              </Card>

              {/* Recent Reconciliation Activity Table */}
              <Card className="overflow-hidden">
                <div className="px-gutter-lg py-gutter-md border-b border-outline-variant flex items-center justify-between gap-gutter-sm">
                  <h2 className="font-headline text-headline-md text-on-surface">
                    Recent Transactions &amp; Match Ledger
                  </h2>
                  <Link
                    to="/reconciliation"
                    className="text-primary hover:underline font-label text-label-lg"
                  >
                    Open Workspace
                  </Link>
                </div>
                <TableWrapper label="Recent reconciliation activity">
                  <Table>
                    <TableHeader>
                      <tr>
                        <TableHead>Payment Ref</TableHead>
                        <TableHead>Invoice</TableHead>
                        <TableHead>Date</TableHead>
                        <TableHead className="text-right">
                          Allocated ({summary.currency ?? 'INR'})
                        </TableHead>
                        <TableHead>Match Status</TableHead>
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
                          <TableCell className="text-right tabular-nums">
                            <span className="font-mono text-mono-md text-on-surface">
                              {formatMoney(row.amount, row.currency, {
                                includeCurrency: false,
                              })}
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
                    <h2 className="font-headline text-headline-md text-on-surface">
                      Discrepancy Alerts
                    </h2>
                  </div>
                  <Badge tone={discrepancies.length > 0 ? 'danger' : 'success'}>
                    {discrepancies.length} Open
                  </Badge>
                </div>

                {discrepancies.length === 0 ? (
                  <p className="font-body text-body-sm text-on-surface-variant">
                    No open discrepancies detected.
                  </p>
                ) : (
                  <div className="flex flex-col gap-2.5">
                    {discrepancies.slice(0, 4).map((d) => (
                      <button
                        key={d.id}
                        type="button"
                        onClick={() => void openDiscrepancyDetail(d.id)}
                        className="text-left rounded-lg border border-danger/30 bg-danger-container/25 hover:bg-danger-container/40 p-3 transition-colors cursor-pointer flex flex-col gap-1"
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
                    to="/reports"
                    className="text-primary hover:underline font-label text-label-sm"
                  >
                    View all in Reports →
                  </Link>
                </div>
              </Card>

              {/* Recent Document Activity */}
              <Card className="p-gutter-lg flex flex-col gap-gutter-md">
                <div className="flex items-center justify-between">
                  <h2 className="font-headline text-headline-md text-on-surface">
                    Recent Documents
                  </h2>
                  <Link
                    to="/documents"
                    className="text-primary hover:underline font-label text-label-lg"
                  >
                    All Docs
                  </Link>
                </div>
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
              className="font-headline text-headline-md text-on-surface"
            >
              Discrepancy Evidence Detail
            </h2>
          </div>
          <Button
            variant="outline"
            size="icon"
            aria-label="Close discrepancy modal"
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
                    <span>Inspect in Workspace</span>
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
