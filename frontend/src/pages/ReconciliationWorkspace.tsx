import * as React from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  Landmark,
  Play,
  Receipt,
  ShieldCheck,
  X,
} from 'lucide-react'
import { AnimatedCounter } from '@/components/common/MotionPrimitives'
import { StatusBadge } from '@/components/common/StatusBadge'
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Textarea } from '@/components/ui/input'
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
  DiscrepancyListItem,
  InvoiceHistoryResponse,
  InvoiceReconciliationResponse,
  PaymentMatchItem,
  RecordListItem,
} from '@/types/ledgerlens'
import { formatDateIso, formatMoney, toCents } from '@/utils/format'

type QueueFilter =
  | 'all'
  | 'confirmed'
  | 'pending_review'
  | 'rejected'
  | 'unmatched'
  | 'discrepancy'

interface QueueRow {
  id: string
  payment: BankTransactionItem
  match: PaymentMatchItem | null
  allMatches: PaymentMatchItem[]
  invoice: RecordListItem | null
  state: 'confirmed' | 'pending_review' | 'rejected' | 'unmatched' | 'discrepancy'
  discrepancy: DiscrepancyListItem | null
}

export function ReconciliationWorkspace() {
  const { t } = useTranslation()
  const { provider, settings, revision, refreshBadges, showToast } =
    useLedgerLens()
  const { setSceneMode } = useSceneTheme()
  const [searchParams, setSearchParams] = useSearchParams()
  const prefersReduced = useReducedMotion()

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [actionError, setActionError] = React.useState<string | null>(null)
  const [running, setRunning] = React.useState(false)
  const [deciding, setDeciding] = React.useState(false)

  const initialFilter = (searchParams.get('filter') as QueueFilter | null) ?? 'all'
  const [filter, setFilter] = React.useState<QueueFilter>(initialFilter)

  React.useEffect(() => {
    const paramFilter = (searchParams.get('filter') as QueueFilter | null) ?? 'all'
    setFilter(paramFilter)
  }, [searchParams])

  React.useEffect(() => {
    if (filter === 'pending_review') {
      setSceneMode('verification')
    } else if (filter === 'discrepancy') {
      setSceneMode('discrepancies')
    } else {
      setSceneMode('reconciliation')
    }
  }, [filter, setSceneMode])
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [notes, setNotes] = React.useState('')

  const [transactions, setTransactions] = React.useState<BankTransactionItem[]>(
    [],
  )
  const [matches, setMatches] = React.useState<PaymentMatchItem[]>([])
  const [records, setRecords] = React.useState<RecordListItem[]>([])
  const [discrepancies, setDiscrepancies] = React.useState<
    DiscrepancyListItem[]
  >([])
  const [invoiceRecon, setInvoiceRecon] =
    React.useState<InvoiceReconciliationResponse | null>(null)
  const [invoiceHistory, setInvoiceHistory] =
    React.useState<InvoiceHistoryResponse | null>(null)

  const loadData = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [txns, matchRes, recsRes, discRes] = await Promise.all([
        provider.listBankTransactions(),
        provider.listPaymentMatches({ limit: 100 }),
        provider.listRecords({ limit: 100 }),
        provider.listDiscrepancies({ limit: 100 }),
      ])
      setTransactions(txns)
      setMatches(matchRes.matches)
      setRecords(recsRes.records)
      setDiscrepancies(discRes.discrepancies)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Failed to load reconciliation workspace',
      )
    } finally {
      setLoading(false)
    }
  }, [provider])

  React.useEffect(() => {
    void loadData()
  }, [loadData, revision])

  const queueRows = React.useMemo<QueueRow[]>(() => {
    const recMap = new Map(records.map((r) => [r.id, r]))
    const matchesByPay = new Map<string, PaymentMatchItem[]>()
    for (const m of matches) {
      const list = matchesByPay.get(m.payment_id) ?? []
      list.push(m)
      matchesByPay.set(m.payment_id, list)
    }
    const discByPay = new Map(
      discrepancies
        .filter((d) => d.related_payment_id && d.status === 'open')
        .map((d) => [d.related_payment_id as string, d]),
    )

    return transactions.map((tx) => {
      const payMatches = matchesByPay.get(tx.id) ?? []
      const match =
        payMatches.find((m) => m.match_status === 'pending_review') ??
        payMatches.find((m) => m.match_status === 'confirmed') ??
        payMatches[0] ??
        null
      const invoice = match ? (recMap.get(match.invoice_record_id) ?? null) : null
      const disc = discByPay.get(tx.id) ?? null

      let state: QueueRow['state'] = 'unmatched'
      if (match?.match_status === 'confirmed') state = 'confirmed'
      else if (match?.match_status === 'pending_review') state = 'pending_review'
      else if (match?.match_status === 'rejected') state = 'rejected'
      else if (disc && disc.discrepancy_type !== 'unmatched_payment')
        state = 'discrepancy'

      return {
        id: tx.id,
        payment: tx,
        match,
        allMatches: payMatches,
        invoice,
        state,
        discrepancy: disc,
      }
    })
  }, [transactions, matches, records, discrepancies])

  React.useEffect(() => {
    if (queueRows.length === 0) return
    if (!selectedId || !queueRows.some((r) => r.id === selectedId)) {
      const pending = queueRows.find((r) => r.state === 'pending_review')
      setSelectedId((pending ?? queueRows[0]).id)
    }
  }, [queueRows, selectedId])

  const selectedRow = React.useMemo(
    () => queueRows.find((r) => r.id === selectedId) ?? null,
    [queueRows, selectedId],
  )

  React.useEffect(() => {
    const invId =
      selectedRow?.invoice?.id ??
      records.find(
        (r) =>
          r.record_type === 'invoice' &&
          (r.currency ?? '').trim().toUpperCase() === 'INR',
      )?.id ??
      records.find((r) => r.record_type === 'invoice')?.id
    if (!invId) {
      setInvoiceRecon(null)
      setInvoiceHistory(null)
      return
    }
    let cancelled = false
    Promise.all([
      provider.getInvoiceReconciliation(invId),
      provider.getInvoiceHistory(invId).catch(() => null),
    ])
      .then(([res, hist]) => {
        if (!cancelled) {
          setInvoiceRecon(res)
          setInvoiceHistory(hist)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setInvoiceRecon(null)
          setInvoiceHistory(null)
        }
      })
    return () => {
      cancelled = true
    }
  }, [provider, selectedRow, records, revision])

  const counts = React.useMemo(() => {
    return {
      all: queueRows.length,
      confirmed: queueRows.filter((r) => r.state === 'confirmed').length,
      pending_review: queueRows.filter((r) => r.state === 'pending_review')
        .length,
      rejected: queueRows.filter((r) => r.state === 'rejected').length,
      unmatched: queueRows.filter((r) => r.state === 'unmatched').length,
      discrepancy: queueRows.filter(
        (r) => r.state === 'discrepancy' || r.discrepancy !== null,
      ).length,
    }
  }, [queueRows])

  const filteredRows = React.useMemo(() => {
    if (filter === 'all') return queueRows
    if (filter === 'discrepancy') {
      return queueRows.filter(
        (r) => r.state === 'discrepancy' || r.discrepancy !== null,
      )
    }
    return queueRows.filter((r) => r.state === filter)
  }, [queueRows, filter])

  const handleRunReconciliation = async () => {
    setRunning(true)
    setActionError(null)
    try {
      const res = await provider.runReconciliation({})
      showToast(
        `Reconciliation completed: ${res.matches_created} created, ${res.matches_updated} updated, ${res.unmatched_payments} unmatched.`,
      )
      await Promise.all([loadData(), refreshBadges()])
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : 'Reconciliation run failed',
      )
    } finally {
      setRunning(false)
    }
  }

  const handleDecision = async (decision: 'approved' | 'rejected' | 'reversed') => {
    if (!selectedRow?.match) return
    setDeciding(true)
    setActionError(null)
    try {
      const payload = {
        notes: notes.trim() || undefined,
        reviewer_name: settings.reviewerLabel.split('(')[0].trim(),
      }
      const res =
        decision === 'approved'
          ? await provider.approveMatch(selectedRow.match.id, payload)
          : decision === 'reversed'
            ? await provider.reverseMatch(selectedRow.match.id, payload)
            : await provider.rejectMatch(selectedRow.match.id, payload)
      setNotes('')
      showToast(
        decision === 'approved'
          ? `Approved ${selectedRow.payment.external_reference ?? 'payment'}. Confirmed outstanding is now ${formatMoney(res.updated_confirmed_outstanding, res.currency)}.`
          : decision === 'reversed'
            ? `Reversed allocation for ${selectedRow.payment.external_reference ?? 'payment'}. Confirmed outstanding restored to ${formatMoney(res.updated_confirmed_outstanding, res.currency)}.`
            : `Rejected candidate match. Confirmed outstanding remains ${formatMoney(res.updated_confirmed_outstanding, res.currency)}.`,
      )
      await Promise.all([loadData(), refreshBadges()])
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : 'Verification action failed',
      )
    } finally {
      setDeciding(false)
    }
  }

  const filterButtons: { key: QueueFilter; label: string }[] = [
    { key: 'all', label: `${t('common.all')} (${counts.all})` },
    { key: 'confirmed', label: `${t('status.confirmed')} (${counts.confirmed})` },
    { key: 'pending_review', label: `${t('status.pending_review')} (${counts.pending_review})` },
    { key: 'rejected', label: `${t('status.rejected')} (${counts.rejected})` },
    { key: 'unmatched', label: `${t('status.unmatched')} (${counts.unmatched})` },
    { key: 'discrepancy', label: `${t('status.discrepancy')} (${counts.discrepancy})` },
  ]

  const invoiceProgress = React.useMemo(() => {
    if (!invoiceRecon || invoiceRecon.invoice_amount <= 0) {
      return { confirmedPct: 0, pendingPct: 0 }
    }
    const total = toCents(invoiceRecon.invoice_amount)
    return {
      confirmedPct: Math.min(
        100,
        Math.round((toCents(invoiceRecon.confirmed_paid) / total) * 100),
      ),
      pendingPct: Math.min(
        100,
        Math.round((toCents(invoiceRecon.pending_payment) / total) * 100),
      ),
    }
  }, [invoiceRecon])

  const relatedSplitMatches = React.useMemo(() => {
    if (!invoiceRecon) return []
    return matches.filter(
      (m) => m.invoice_record_id === invoiceRecon.invoice_record_id,
    )
  }, [matches, invoiceRecon])

  const subBar = (
    <>
      <div
        className="flex flex-wrap items-center gap-gutter-sm"
        role="tablist"
        aria-label="Filter transactions by status"
      >
        {filterButtons.map((btn) => (
          <button
            key={btn.key}
            type="button"
            role="tab"
            aria-selected={filter === btn.key}
            onClick={() => {
              setFilter(btn.key)
              if (btn.key === 'all') {
                setSearchParams({})
              } else {
                setSearchParams({ filter: btn.key })
              }
            }}
            className={cn(
              'px-gutter-sm py-gutter-xs rounded-md font-label text-label-lg cursor-pointer transition-all duration-state-change',
              filter === btn.key
                ? 'bg-primary text-on-primary shadow-[0_0_16px_-4px_rgba(34,211,238,0.6)]'
                : 'border border-outline-variant bg-surface/60 text-on-surface hover:border-primary/40',
            )}
          >
            {btn.label}
          </button>
        ))}
      </div>

      <Button disabled={running} onClick={() => void handleRunReconciliation()}>
        <Play className="w-4 h-4" aria-hidden="true" />
        <span>{running ? t('reconciliation.runningBtn') : t('reconciliation.runBtn')}</span>
      </Button>
    </>
  )

  const linkStrokeColor =
    selectedRow?.state === 'confirmed'
      ? '#10b981'
      : selectedRow?.state === 'pending_review'
        ? '#f59e0b'
        : selectedRow?.state === 'rejected' || selectedRow?.state === 'discrepancy'
          ? '#ef4444'
          : '#64748b'

  return (
    <AppShell
      title={t('reconciliation.title')}
      breadcrumb={t('reconciliation.breadcrumb')}
      subBar={subBar}
    >
      {loading ? (
        <LoadingState label={t('loading.reconciliation')} />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
          {/* Left: Bank Statement Transactions Queue */}
          <Card className="lg:col-span-7 overflow-hidden">
            <div className="px-gutter-md py-gutter-sm border-b border-outline-variant flex items-center justify-between">
              <h2 className="type-card-title text-on-surface">
                {t('reconciliation.queueTitle')}
              </h2>
              <span className="font-mono text-mono-sm text-on-surface-variant">
                {transactions[0]?.source_file_name ?? '—'}
              </span>
            </div>

            {filteredRows.length === 0 ? (
              <div className="p-gutter-lg">
                <EmptyState
                  title={t('empty.noActivity')}
                  description={t('empty.noActivityDesc')}
                />
              </div>
            ) : (
              <TableWrapper label={t('reconciliation.queueTitle')}>
                <Table className="[&_th]:px-2.5 [&_td]:px-2.5 [&_td]:py-2.5">
                  <TableHeader>
                    <tr>
                      <TableHead>{t('reconciliation.paymentRefCol')}</TableHead>
                      <TableHead>{t('reconciliation.invoiceRefCol')}</TableHead>
                      <TableHead className="text-right">{t('reconciliation.amountCol')}</TableHead>
                      <TableHead>{t('reconciliation.statusCol')}</TableHead>
                    </tr>
                  </TableHeader>
                  <TableBody>
                    {filteredRows.map((row) => {
                      const isSel = row.id === selectedRow?.id
                      return (
                        <TableRow
                          key={row.id}
                          aria-selected={isSel}
                          onClick={() => setSelectedId(row.id)}
                          className={cn(
                            'cursor-pointer',
                            isSel && 'bg-primary/10',
                          )}
                        >
                          <TableCell className="max-w-[155px]">
                            <div className="flex flex-col">
                              <span className="font-mono text-mono-sm text-primary truncate">
                                {row.payment.external_reference ??
                                  row.id.slice(0, 10)}
                              </span>
                              <span className="font-body text-xs text-on-surface-variant tabular-nums truncate">
                                {formatDateIso(row.payment.transaction_date)} ·{' '}
                                {row.payment.reference_text ?? 'No reference'}
                              </span>
                            </div>
                          </TableCell>
                          <TableCell>
                            {row.invoice ? (
                              <div className="flex flex-col">
                                <span className="font-mono text-mono-sm text-on-surface">
                                  {row.invoice.record_number}
                                </span>
                                {row.match?.confidence_score !== null &&
                                row.match?.confidence_score !== undefined ? (
                                  <span className="font-mono text-[11px] text-primary">
                                    Conf {row.match.confidence_score.toFixed(2)}
                                  </span>
                                ) : null}
                              </div>
                            ) : (
                              <span className="font-body text-xs text-on-surface-variant whitespace-nowrap">
                                No candidate
                              </span>
                            )}
                          </TableCell>
                          <TableCell className="text-right tabular-nums whitespace-nowrap">
                            <span className="font-mono text-mono-sm text-on-surface">
                              {formatMoney(
                                row.payment.amount,
                                row.payment.currency,
                              )}
                            </span>
                          </TableCell>
                          <TableCell className="whitespace-nowrap">
                            <StatusBadge
                              status={
                                row.match?.match_status ??
                                (row.discrepancy ? 'discrepancy' : 'unmatched')
                              }
                            />
                          </TableCell>
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              </TableWrapper>
            )}
          </Card>

          {/* Right: Animated Link & Human Verification Panel */}
          <Card className="lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md">
            {selectedRow ? (
              <>
                <div className="flex items-start justify-between gap-gutter-sm border-b border-outline-variant pb-gutter-sm">
                  <div>
                    <span className="font-mono text-[11px] uppercase tracking-wider text-primary">
                      {t('reconciliation.gateLabel')}
                    </span>
                    <h2 className="font-mono text-headline-md text-on-surface">
                      {selectedRow.payment.external_reference ?? selectedRow.id}
                    </h2>
                    <p className="font-body text-body-sm text-on-surface-variant">
                      Row {selectedRow.payment.source_row_number ?? '—'} ·{' '}
                      {selectedRow.payment.source_file_name ?? 'Bank Statement'}{' '}
                      · {selectedRow.payment.direction}
                    </p>
                  </div>
                  <StatusBadge
                    status={selectedRow.match?.match_status ?? 'unmatched'}
                  />
                </div>

                {/* Animated Invoice-to-Bank-Transaction Link Visualizer */}
                <div className="rounded-xl border border-outline-variant bg-surface-container-lowest/80 p-4">
                  <div className="grid grid-cols-1 sm:grid-cols-11 gap-3 items-center">
                    {/* Bank Transaction Node */}
                    <div className="sm:col-span-4 rounded-lg border border-emerald-500/35 bg-emerald-500/10 p-3">
                      <div className="flex items-center gap-1.5 text-emerald-700 dark:text-emerald-400 font-mono text-[11px]">
                        <Landmark className="w-3.5 h-3.5" />
                        <span>BANK TXN</span>
                      </div>
                      <p className="font-mono text-sm text-on-surface mt-1 truncate">
                        {selectedRow.payment.external_reference ??
                          selectedRow.payment.id.slice(0, 10)}
                      </p>
                      <p className="font-mono text-xs text-emerald-700 dark:text-emerald-300 mt-0.5 tabular-nums">
                        {formatMoney(
                          selectedRow.payment.amount,
                          selectedRow.payment.currency,
                        )}
                      </p>
                    </div>

                    {/* Animated Connector Beam */}
                    <div className="sm:col-span-3 flex flex-col items-center justify-center gap-1">
                      <svg
                        viewBox="0 0 120 28"
                        className="w-full h-7 overflow-visible"
                        aria-hidden="true"
                      >
                        <line
                          x1="4"
                          y1="14"
                          x2="112"
                          y2="14"
                          stroke={linkStrokeColor}
                          strokeWidth="2.5"
                          strokeDasharray={
                            selectedRow.match ? '6 4' : '2 6'
                          }
                          strokeOpacity="0.85"
                        />
                        {!prefersReduced && selectedRow.match ? (
                          <motion.circle
                            r="4"
                            cy="14"
                            fill={linkStrokeColor}
                            animate={{ cx: [8, 112] }}
                            transition={{
                              duration: 1.5,
                              repeat: Infinity,
                              ease: 'linear',
                            }}
                          />
                        ) : null}
                      </svg>
                      {selectedRow.match?.confidence_score !== null &&
                      selectedRow.match?.confidence_score !== undefined ? (
                        <Badge tone="info" className="font-mono text-[10px]">
                          Conf: {selectedRow.match.confidence_score.toFixed(2)}
                        </Badge>
                      ) : (
                        <span className="font-mono text-[10px] text-on-surface-variant">
                          {selectedRow.match ? 'Linked' : 'Unmatched'}
                        </span>
                      )}
                    </div>

                    {/* Invoice Node */}
                    <div className="sm:col-span-4 rounded-lg border border-blue-500/35 dark:border-cyan-400/30 bg-blue-500/10 dark:bg-cyan-500/10 p-3">
                      <div className="flex items-center gap-1.5 text-blue-700 dark:text-cyan-400 font-mono text-[11px]">
                        <Receipt className="w-3.5 h-3.5" />
                        <span>INVOICE</span>
                      </div>
                      <p className="font-mono text-sm text-on-surface mt-1 truncate">
                        {selectedRow.invoice?.record_number ??
                          invoiceRecon?.invoice_number ??
                          '—'}
                      </p>
                      <p className="font-mono text-xs text-blue-700 dark:text-cyan-300 mt-0.5 tabular-nums">
                        {selectedRow.match
                          ? formatMoney(selectedRow.match.allocated_amount, selectedRow.match.currency)
                          : t('status.unmatched')}
                      </p>
                    </div>
                  </div>
                </div>

                {/* Partial / Split Payment Allocation Breakdown */}
                {invoiceRecon ? (
                  <div className="rounded-xl border border-outline-variant bg-surface-container-low/70 p-gutter-md flex flex-col gap-gutter-sm">
                    <div className="flex items-center justify-between gap-gutter-xs">
                      <span className="font-label text-label-lg text-on-surface">
                        {t('reconciliation.focalInvoice')}:{' '}
                        <span className="font-mono text-primary">
                          {invoiceRecon.invoice_number}
                        </span>
                      </span>
                      <div className="flex items-center gap-gutter-xs">
                        {invoiceRecon.invoice_status ? (
                          <StatusBadge status={invoiceRecon.invoice_status} />
                        ) : null}
                        {selectedRow.invoice ? (
                          <Link
                            to={`/documents/${selectedRow.invoice.document_id}/review`}
                            className="text-primary hover:underline font-label text-label-sm inline-flex items-center gap-1"
                          >
                            <span>{t('common.inspect')}</span>
                            <ArrowRight className="w-3.5 h-3.5" />
                          </Link>
                        ) : null}
                      </div>
                    </div>

                    {/* Stacked Partial/Split Allocation Bar */}
                    <div className="space-y-1.5">
                      <div className="w-full h-3 rounded-full bg-surface-container-high overflow-hidden flex">
                        <motion.div
                          initial={prefersReduced ? false : { width: 0 }}
                          animate={{ width: `${invoiceProgress.confirmedPct}%` }}
                          transition={{ duration: 0.5 }}
                          className="h-full bg-emerald-400"
                        />
                        <motion.div
                          initial={prefersReduced ? false : { width: 0 }}
                          animate={{ width: `${invoiceProgress.pendingPct}%` }}
                          transition={{ duration: 0.5, delay: 0.1 }}
                          className="h-full bg-amber-400"
                        />
                      </div>
                      <div className="flex items-center justify-between text-[11px] font-mono text-on-surface-variant">
                        <span className="text-success">
                          {invoiceProgress.confirmedPct}% Confirmed
                        </span>
                        <span className="text-warning">
                          {invoiceProgress.pendingPct}% Pending
                        </span>
                        <span>
                          {relatedSplitMatches.length} split allocation(s)
                        </span>
                      </div>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-gutter-sm pt-gutter-xs border-t border-outline-variant">
                      <div>
                        <p className="font-body text-xs text-on-surface-variant">
                          {t('reconciliation.invoiceTotal')}
                        </p>
                        <p className="font-mono text-mono-md text-on-surface tabular-nums">
                          {formatMoney(
                            invoiceRecon.invoice_amount,
                            invoiceRecon.currency,
                          )}
                        </p>
                      </div>
                      <div>
                        <p className="font-body text-xs text-on-surface-variant">
                          {t('reconciliation.allocationCol')}
                        </p>
                        <p className="font-mono text-mono-md text-warning tabular-nums">
                          {formatMoney(
                            selectedRow.match?.allocated_amount ??
                              selectedRow.payment.amount,
                            selectedRow.payment.currency,
                          )}
                        </p>
                      </div>
                      <div>
                        <p className="font-body text-xs text-on-surface-variant">
                          {t('reconciliation.confirmedPaid')}
                        </p>
                        <p className="font-mono text-mono-md text-success tabular-nums">
                          <AnimatedCounter
                            value={invoiceRecon.confirmed_paid}
                            formatter={(v) =>
                              formatMoney(v, invoiceRecon.currency)
                            }
                          />
                        </p>
                      </div>
                      <div>
                        <p className="font-body text-xs text-on-surface-variant">
                          {t('reconciliation.outstanding')}
                        </p>
                        <p className="font-mono text-mono-md text-on-surface font-semibold tabular-nums">
                          <AnimatedCounter
                            value={invoiceRecon.confirmed_outstanding}
                            formatter={(v) =>
                              formatMoney(v, invoiceRecon.currency)
                            }
                          />
                        </p>
                      </div>
                    </div>

                    <p className="font-body text-xs text-on-surface-variant pt-gutter-xs border-t border-outline-variant tabular-nums">
                      {t('reconciliation.projectedOutstanding')}{' '}
                      <strong className="text-on-surface">
                        {formatMoney(
                          invoiceRecon.projected_outstanding_if_pending_approved,
                          invoiceRecon.currency,
                        )}
                      </strong>
                    </p>
                    {invoiceHistory &&
                    (invoiceHistory.allocations.length > 0 ||
                      invoiceHistory.adjustments.length > 0) ? (
                      <div className="pt-gutter-xs border-t border-outline-variant flex flex-col gap-1 text-body-sm">
                        <span className="font-label text-label-sm text-on-surface-variant">
                          Invoice Payment & Adjustment History ({invoiceHistory.allocations.length}{' '}
                          allocations, {invoiceHistory.adjustments.length} adjustments)
                        </span>
                        {invoiceHistory.adjustments.map((adj) => (
                          <span key={adj.id} className="font-mono text-mono-sm text-on-surface-variant">
                            {adj.effective_date} · {adj.adjustment_type}: {adj.currency}{' '}
                            {adj.adjustment_amount.toFixed(2)} ({adj.verification_status})
                          </span>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {/* Evidence Reasons (only shown from API match_reasons) */}
                <div className="flex flex-col gap-gutter-xs">
                  <h3 className="font-title text-title-md text-on-surface">
                    {t('reconciliation.matchingEvidence')}
                    {selectedRow.match?.confidence_score !== null &&
                    selectedRow.match?.confidence_score !== undefined
                      ? ` · ${selectedRow.match.confidence_score.toFixed(2)}`
                      : ''}
                  </h3>
                  {selectedRow.match &&
                  selectedRow.match.match_reasons.length > 0 ? (
                    <ul className="flex flex-col gap-gutter-xs">
                      {selectedRow.match.match_reasons.map((reason, idx) => {
                        const isWarn =
                          reason.toLowerCase().includes('blocked') ||
                          reason.toLowerCase().includes('no invoice identifier')
                        return (
                          <li
                            key={idx}
                            className={cn(
                              'flex items-start gap-gutter-xs text-body-sm rounded-md p-2 border',
                              isWarn
                                ? 'text-on-warning-container bg-warning-container/30 border-warning/30'
                                : 'text-on-surface bg-surface-container-low/50 border-outline-variant',
                            )}
                          >
                            {isWarn ? (
                              <AlertTriangle
                                className="w-4 h-4 text-warning shrink-0 mt-0.5"
                                aria-hidden="true"
                              />
                            ) : (
                              <CheckCircle2
                                className="w-4 h-4 text-success shrink-0 mt-0.5"
                                aria-hidden="true"
                              />
                            )}
                            <span>{reason}</span>
                          </li>
                        )
                      })}
                    </ul>
                  ) : (
                    <p className="font-body text-body-sm text-on-surface-variant">
                      No matching invoice candidate found for sender{' '}
                      <strong>
                        {selectedRow.payment.sender_name ?? 'Unknown'}
                      </strong>{' '}
                      ({selectedRow.payment.reference_text ?? 'no narration'}).
                    </p>
                  )}
                </div>

                {actionError ? (
                  <div
                    role="alert"
                    className="rounded-md border border-danger/40 bg-danger-container/40 text-on-danger-container p-gutter-sm font-body text-body-sm"
                  >
                    {actionError}
                  </div>
                ) : null}

                {/* Human Verification & Reversal Actions */}
                {selectedRow.match?.match_status === 'pending_review' ? (
                  <div className="flex flex-col gap-gutter-sm pt-gutter-sm border-t border-outline-variant">
                    <div className="flex items-center gap-2 text-xs text-amber-700 dark:text-amber-300 font-mono">
                      <ShieldCheck className="w-4 h-4 shrink-0" />
                      <span>
                        {t('reconciliation.gateLabel')}
                      </span>
                    </div>
                    <label className="flex flex-col gap-gutter-xs">
                      <span className="font-label text-label-lg text-on-surface">
                        {t('reconciliation.notesLabel')}
                      </span>
                      <Textarea
                        rows={2}
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        placeholder={t('reconciliation.notesPlaceholder')}
                      />
                    </label>

                    <div className="flex items-center justify-end gap-gutter-sm">
                      <Button
                        variant="danger"
                        disabled={deciding}
                        onClick={() => void handleDecision('rejected')}
                      >
                        <X className="w-4 h-4" aria-hidden="true" />
                        <span>{t('reconciliation.rejectMatch')}</span>
                      </Button>
                      <Button
                        variant="emerald"
                        disabled={deciding}
                        onClick={() => void handleDecision('approved')}
                      >
                        <Check className="w-4 h-4" aria-hidden="true" />
                        <span>{t('reconciliation.approveMatch')}</span>
                      </Button>
                    </div>
                  </div>
                ) : selectedRow.match?.match_status === 'confirmed' ? (
                  <div className="flex flex-col gap-gutter-sm pt-gutter-sm border-t border-outline-variant">
                    <label className="flex flex-col gap-gutter-xs">
                      <span className="font-label text-label-lg text-on-surface">
                        {t('reconciliation.reversalLabel')}
                      </span>
                      <Textarea
                        rows={2}
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        placeholder={t('reconciliation.notesPlaceholder')}
                      />
                    </label>
                    <div className="flex items-center justify-end">
                      <Button
                        variant="danger"
                        disabled={deciding}
                        onClick={() => void handleDecision('reversed')}
                      >
                        <X className="w-4 h-4" aria-hidden="true" />
                        <span>{t('reconciliation.reverseAllocation')}</span>
                      </Button>
                    </div>
                  </div>
                ) : null}
              </>
            ) : (
              <EmptyState
                title={t('common.noData')}
                description={t('empty.noActivityDesc')}
              />
            )}
          </Card>
        </div>
      )}
    </AppShell>
  )
}
