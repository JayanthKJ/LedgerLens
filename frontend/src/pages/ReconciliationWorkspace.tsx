import * as React from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Play,
  X,
} from 'lucide-react'
import { StatusBadge } from '@/components/common/StatusBadge'
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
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
import { cn } from '@/lib/utils'
import type {
  BankTransactionItem,
  DiscrepancyListItem,
  InvoiceReconciliationResponse,
  PaymentMatchItem,
  RecordListItem,
} from '@/types/ledgerlens'
import { formatDateIso, formatMoney } from '@/utils/format'

type QueueFilter =
  | 'all'
  | 'confirmed'
  | 'pending_review'
  | 'unmatched'
  | 'discrepancy'

interface QueueRow {
  id: string
  payment: BankTransactionItem
  match: PaymentMatchItem | null
  invoice: RecordListItem | null
  state: 'confirmed' | 'pending_review' | 'unmatched' | 'discrepancy'
  discrepancy: DiscrepancyListItem | null
}

export function ReconciliationWorkspace() {
  const { provider, settings, revision, refreshBadges, showToast } =
    useLedgerLens()

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [actionError, setActionError] = React.useState<string | null>(null)
  const [running, setRunning] = React.useState(false)
  const [deciding, setDeciding] = React.useState(false)

  const [filter, setFilter] = React.useState<QueueFilter>('all')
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
    const matchByPay = new Map(matches.map((m) => [m.payment_id, m]))
    const discByPay = new Map(
      discrepancies
        .filter((d) => d.related_payment_id && d.status === 'open')
        .map((d) => [d.related_payment_id as string, d]),
    )

    return transactions.map((tx) => {
      const match = matchByPay.get(tx.id) ?? null
      const invoice = match ? (recMap.get(match.invoice_record_id) ?? null) : null
      const disc = discByPay.get(tx.id) ?? null

      let state: QueueRow['state'] = 'unmatched'
      if (match?.match_status === 'confirmed') state = 'confirmed'
      else if (match?.match_status === 'pending_review') state = 'pending_review'
      else if (disc && disc.discrepancy_type !== 'unmatched_payment')
        state = 'discrepancy'
      else if (match?.match_status === 'rejected') state = 'discrepancy'

      return {
        id: tx.id,
        payment: tx,
        match,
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
      records.find((r) => r.record_type === 'invoice')?.id
    if (!invId) {
      setInvoiceRecon(null)
      return
    }
    let cancelled = false
    provider
      .getInvoiceReconciliation(invId)
      .then((res) => {
        if (!cancelled) setInvoiceRecon(res)
      })
      .catch(() => {
        if (!cancelled) setInvoiceRecon(null)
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

  const handleDecision = async (decision: 'approved' | 'rejected') => {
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
          : await provider.rejectMatch(selectedRow.match.id, payload)
      setNotes('')
      showToast(
        decision === 'approved'
          ? `Approved ${selectedRow.payment.external_reference ?? 'payment'}. Confirmed outstanding is now ${formatMoney(res.updated_confirmed_outstanding, res.currency)}.`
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
    { key: 'all', label: `All (${counts.all})` },
    { key: 'confirmed', label: `Matched (${counts.confirmed})` },
    { key: 'pending_review', label: `Pending Review (${counts.pending_review})` },
    { key: 'unmatched', label: `Unmatched (${counts.unmatched})` },
    { key: 'discrepancy', label: `Discrepancy (${counts.discrepancy})` },
  ]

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
            onClick={() => setFilter(btn.key)}
            className={cn(
              'px-gutter-sm py-gutter-xs rounded font-label text-label-lg cursor-pointer transition-colors duration-state-change',
              filter === btn.key
                ? 'bg-primary text-on-primary'
                : 'border border-outline-variant bg-surface text-on-surface hover:bg-surface-container-low',
            )}
          >
            {btn.label}
          </button>
        ))}
      </div>

      <Button disabled={running} onClick={() => void handleRunReconciliation()}>
        <Play className="w-4 h-4" aria-hidden="true" />
        <span>{running ? 'Running...' : 'Run Reconciliation'}</span>
      </Button>
    </>
  )

  return (
    <AppShell
      title="Payment Reconciliation Workspace"
      breadcrumb="Reconciliation"
      subBar={subBar}
    >
      {loading ? (
        <LoadingState label="Loading payment matches and invoice balances..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
          {/* Left: Bank Statement Transactions Queue */}
          <Card className="lg:col-span-7 overflow-hidden">
            <div className="px-gutter-md py-gutter-sm border-b border-outline-variant flex items-center justify-between">
              <h2 className="font-title text-title-md text-on-surface">
                Bank Statement Transactions
              </h2>
              <span className="font-mono text-mono-sm text-on-surface-variant">
                {transactions[0]?.source_file_name ?? 'BANK-STATEMENT-2026-12.pdf'}
              </span>
            </div>

            {filteredRows.length === 0 ? (
              <div className="p-gutter-lg">
                <EmptyState
                  title="No transactions match this filter"
                  description="Select All or run reconciliation after uploading a bank statement."
                />
              </div>
            ) : (
              <TableWrapper label="Reconciliation queue table">
                <Table>
                  <TableHeader>
                    <tr>
                      <TableHead>Payment Ref / Date</TableHead>
                      <TableHead>Invoice Ref</TableHead>
                      <TableHead className="text-right">Payment (INR)</TableHead>
                      <TableHead>Status</TableHead>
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
                            isSel && 'bg-info-container/25 hover:bg-info-container/35',
                          )}
                        >
                          <TableCell>
                            <div className="flex flex-col">
                              <span className="font-mono text-mono-md text-primary">
                                {row.payment.external_reference ?? row.id.slice(0, 10)}
                              </span>
                              <span className="font-body text-body-sm text-on-surface-variant tabular-nums">
                                {formatDateIso(row.payment.transaction_date)} ·{' '}
                                {row.payment.reference_text ?? 'No reference'}
                              </span>
                            </div>
                          </TableCell>
                          <TableCell>
                            {row.invoice ? (
                              <div className="flex flex-col">
                                <span className="font-mono text-mono-md text-on-surface">
                                  {row.invoice.record_number}
                                </span>
                                {row.match?.confidence_score !== null &&
                                row.match?.confidence_score !== undefined ? (
                                  <span className="font-body text-body-sm text-on-surface-variant">
                                    Score ({row.match.confidence_score.toFixed(2)})
                                  </span>
                                ) : null}
                              </div>
                            ) : (
                              <span className="font-body text-body-sm text-on-surface-variant">
                                No candidate
                              </span>
                            )}
                          </TableCell>
                          <TableCell className="text-right tabular-nums">
                            <span className="font-mono text-mono-md text-on-surface">
                              {formatMoney(
                                row.payment.amount,
                                row.payment.currency,
                                { includeCurrency: false },
                              )}
                            </span>
                          </TableCell>
                          <TableCell>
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

          {/* Right: Detailed Transaction Review Panel */}
          <Card className="lg:col-span-5 p-gutter-lg flex flex-col gap-gutter-md">
            {selectedRow ? (
              <>
                <div className="flex items-start justify-between gap-gutter-sm border-b border-outline-variant pb-gutter-sm">
                  <div>
                    <span className="font-label text-label-sm text-on-surface-variant">
                      SELECTED TRANSACTION
                    </span>
                    <h2 className="font-mono text-headline-md text-on-surface">
                      {selectedRow.payment.external_reference ?? selectedRow.id}
                    </h2>
                    <p className="font-body text-body-sm text-on-surface-variant">
                      Row {selectedRow.payment.source_row_number ?? '—'} ·{' '}
                      {selectedRow.payment.source_file_name ??
                        'BANK-STATEMENT-2026-12.pdf'}{' '}
                      · {selectedRow.payment.direction}
                    </p>
                  </div>
                  <StatusBadge
                    status={selectedRow.match?.match_status ?? 'unmatched'}
                  />
                </div>

                {invoiceRecon ? (
                  <div className="bg-background border border-outline-variant rounded p-gutter-md flex flex-col gap-gutter-sm">
                    <div className="flex items-center justify-between">
                      <span className="font-label text-label-lg text-on-surface">
                        {selectedRow.invoice ? 'Candidate Invoice: ' : 'Focal Invoice: '}
                        <span className="font-mono text-primary">
                          {invoiceRecon.invoice_number}
                        </span>
                      </span>
                      {selectedRow.invoice ? (
                        <Link
                          to={`/documents/${selectedRow.invoice.document_id}/review`}
                          className="text-primary hover:underline font-label text-label-sm"
                        >
                          Inspect Invoice
                        </Link>
                      ) : null}
                    </div>
                    <div className="grid grid-cols-2 gap-gutter-sm pt-gutter-xs border-t border-outline-variant">
                      <div>
                        <p className="font-body text-body-sm text-on-surface-variant">
                          Invoice Total
                        </p>
                        <p className="font-mono text-mono-md text-on-surface tabular-nums">
                          {formatMoney(
                            invoiceRecon.invoice_amount,
                            invoiceRecon.currency,
                          )}
                        </p>
                      </div>
                      <div>
                        <p className="font-body text-body-sm text-on-surface-variant">
                          {selectedRow.match
                            ? 'Allocation Amount'
                            : 'Payment Amount'}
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
                        <p className="font-body text-body-sm text-on-surface-variant">
                          Confirmed Paid
                        </p>
                        <p className="font-mono text-mono-md text-success tabular-nums">
                          {formatMoney(
                            invoiceRecon.confirmed_paid,
                            invoiceRecon.currency,
                          )}
                        </p>
                      </div>
                      <div>
                        <p className="font-body text-body-sm text-on-surface-variant">
                          Confirmed Outstanding
                        </p>
                        <p className="font-mono text-mono-md text-on-surface font-semibold tabular-nums">
                          {formatMoney(
                            invoiceRecon.confirmed_outstanding,
                            invoiceRecon.currency,
                          )}
                        </p>
                      </div>
                    </div>
                    <p className="font-body text-body-sm text-on-surface-variant pt-gutter-xs border-t border-outline-variant tabular-nums">
                      Informational: Projected outstanding if pending approved ={' '}
                      <strong>
                        {formatMoney(
                          invoiceRecon.projected_outstanding_if_pending_approved,
                          invoiceRecon.currency,
                        )}
                      </strong>
                    </p>
                  </div>
                ) : null}

                {/* Evidence Reasons */}
                <div className="flex flex-col gap-gutter-xs">
                  <h3 className="font-title text-title-md text-on-surface">
                    Matching Evidence
                    {selectedRow.match?.confidence_score !== null &&
                    selectedRow.match?.confidence_score !== undefined
                      ? ` (Confidence: ${selectedRow.match.confidence_score.toFixed(2)})`
                      : ''}
                  </h3>
                  {selectedRow.match && selectedRow.match.match_reasons.length > 0 ? (
                    <ul className="flex flex-col gap-gutter-xs">
                      {selectedRow.match.match_reasons.map((reason, idx) => {
                        const isWarn =
                          reason.toLowerCase().includes('blocked') ||
                          reason.toLowerCase().includes('no invoice identifier')
                        return (
                          <li
                            key={idx}
                            className={cn(
                              'flex items-start gap-gutter-xs text-body-sm rounded-sm',
                              isWarn
                                ? 'text-on-warning-container bg-warning-container/40 p-gutter-xs'
                                : 'text-on-surface',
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
                      <strong>{selectedRow.payment.sender_name ?? 'Unknown'}</strong>{' '}
                      ({selectedRow.payment.reference_text ?? 'no narration'}).
                    </p>
                  )}
                </div>

                {actionError ? (
                  <div
                    role="alert"
                    className="rounded border border-danger/40 bg-danger-container/40 text-on-danger-container p-gutter-sm font-body text-body-sm"
                  >
                    {actionError}
                  </div>
                ) : null}

                {/* Human Verification Actions */}
                {selectedRow.match?.match_status === 'pending_review' ? (
                  <div className="flex flex-col gap-gutter-sm pt-gutter-sm border-t border-outline-variant">
                    <label className="flex flex-col gap-gutter-xs">
                      <span className="font-label text-label-lg text-on-surface">
                        Verification Notes
                      </span>
                      <Textarea
                        rows={2}
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        placeholder="Record reason for approving or rejecting this allocation..."
                      />
                    </label>

                    <div className="flex items-center justify-end gap-gutter-sm">
                      <Button
                        variant="danger"
                        disabled={deciding}
                        onClick={() => void handleDecision('rejected')}
                      >
                        <X className="w-4 h-4" aria-hidden="true" />
                        <span>Reject Match</span>
                      </Button>
                      <Button
                        disabled={deciding}
                        onClick={() => void handleDecision('approved')}
                      >
                        <Check className="w-4 h-4" aria-hidden="true" />
                        <span>Approve Match</span>
                      </Button>
                    </div>
                  </div>
                ) : null}
              </>
            ) : (
              <EmptyState
                title="No transaction selected"
                description="Select a bank statement row on the left to inspect allocation evidence."
              />
            )}
          </Card>
        </div>
      )}
    </AppShell>
  )
}
