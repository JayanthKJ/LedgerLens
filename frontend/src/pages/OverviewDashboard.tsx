import * as React from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  FolderCheck,
  Landmark,
  Receipt,
  ShoppingCart,
  PackageCheck,
  Wallet,
} from 'lucide-react'
import { StatusBadge } from '@/components/common/StatusBadge'
import { ErrorState, LoadingState } from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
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
import type {
  BankTransactionItem,
  DashboardSummaryResponse,
  DocumentListItem,
  InvoiceReconciliationResponse,
  PaymentMatchItem,
  RecordListItem,
} from '@/types/ledgerlens'
import { formatDateIso, formatMoney, toCents } from '@/utils/format'

export function OverviewDashboard() {
  const { provider, revision, globalSearch } = useLedgerLens()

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
  const [focalInvoice, setFocalInvoice] =
    React.useState<InvoiceReconciliationResponse | null>(null)

  const loadData = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [sumRes, docsRes, recsRes, matchRes, txnsRes] = await Promise.all([
        provider.getDashboardSummary(),
        provider.listDocuments({ limit: 50 }),
        provider.listRecords({ limit: 50 }),
        provider.listPaymentMatches({ limit: 50 }),
        provider.listBankTransactions(),
      ])
      setSummary(sumRes)
      setDocuments(docsRes.documents)
      setRecords(recsRes.records)
      setMatches(matchRes.matches)
      setTransactions(txnsRes)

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
      return { confirmedPct: 0, pendingPct: 0, unallocated: 0 }
    }
    const total = toCents(focalInvoice.invoice_amount)
    const conf = toCents(focalInvoice.confirmed_paid)
    const pend = toCents(focalInvoice.pending_payment)
    const unalloc = Math.max(0, total - conf - pend)
    return {
      confirmedPct: Math.round((conf / total) * 100),
      pendingPct: Math.round((pend / total) * 100),
      unallocated: unalloc / 100,
    }
  }, [focalInvoice])

  const docIcon = (docType: string) => {
    switch (docType) {
      case 'bank_statement':
        return <Landmark className="w-4 h-4 text-success mt-0.5 shrink-0" />
      case 'invoice':
        return <Receipt className="w-4 h-4 text-primary mt-0.5 shrink-0" />
      case 'grn':
        return <PackageCheck className="w-4 h-4 text-warning mt-0.5 shrink-0" />
      case 'purchase_order':
        return <ShoppingCart className="w-4 h-4 text-success mt-0.5 shrink-0" />
      default:
        return <FileText className="w-4 h-4 text-on-surface-variant mt-0.5 shrink-0" />
    }
  }

  return (
    <AppShell title="Overview Dashboard" breadcrumb="Overview">
      {loading ? (
        <LoadingState label="Loading receivables dashboard..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : summary ? (
        <>
          {/* 5 KPI Summary Cards */}
          <section
            aria-label="Financial and document summary"
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-gutter-md"
          >
            <Card className="p-gutter-md flex flex-col justify-between gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-lg text-on-surface-variant">
                  Documents Processed
                </span>
                <FolderCheck className="w-4 h-4 text-primary" aria-hidden="true" />
              </div>
              <div>
                <p className="font-headline text-headline-lg text-on-surface tabular-nums">
                  {documents.length}
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  PO, GRN, Invoice &amp; Bank Stmt
                </p>
              </div>
            </Card>

            <Card className="p-gutter-md flex flex-col justify-between gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-lg text-on-surface-variant">
                  Awaiting Review
                </span>
                <ClipboardCheck
                  className="w-4 h-4 text-warning"
                  aria-hidden="true"
                />
              </div>
              <div>
                <p className="font-headline text-headline-lg text-on-surface tabular-nums">
                  {awaitingReviewCount}
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  {needsReviewRecords.length} extraction · {pendingMatches.length}{' '}
                  payment match
                </p>
              </div>
            </Card>

            <Card className="p-gutter-md flex flex-col justify-between gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-lg text-on-surface-variant">
                  Confirmed Paid
                </span>
                <CheckCircle2
                  className="w-4 h-4 text-success"
                  aria-hidden="true"
                />
              </div>
              <div>
                <p className="font-headline text-headline-lg text-success tabular-nums">
                  {formatMoney(summary.total_confirmed_paid, summary.currency)}
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  {matches.filter((m) => m.match_status === 'confirmed').length}{' '}
                  confirmed allocation(s)
                </p>
              </div>
            </Card>

            <Card className="p-gutter-md flex flex-col justify-between gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-lg text-on-surface-variant">
                  Confirmed Outstanding
                </span>
                <Wallet
                  className="w-4 h-4 text-on-surface-variant"
                  aria-hidden="true"
                />
              </div>
              <div>
                <p className="font-headline text-headline-lg text-on-surface tabular-nums">
                  {formatMoney(
                    summary.total_confirmed_outstanding,
                    summary.currency,
                  )}
                </p>
                <p className="font-body text-body-sm text-on-surface-variant tabular-nums">
                  {focalInvoice
                    ? `Projected if approved: ${formatMoney(focalInvoice.projected_outstanding_if_pending_approved, focalInvoice.currency)}`
                    : 'Deterministic balance'}
                </p>
              </div>
            </Card>

            <Card className="p-gutter-md flex flex-col justify-between gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-xs">
                <span className="font-label text-label-lg text-on-surface-variant">
                  Open Discrepancies
                </span>
                <AlertTriangle
                  className="w-4 h-4 text-danger"
                  aria-hidden="true"
                />
              </div>
              <div>
                <p className="font-headline text-headline-lg text-danger tabular-nums">
                  {summary.open_discrepancies}
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Flagged for verification
                </p>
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
                      Pending Actions Requiring Attention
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
                          className="border border-outline-variant rounded p-gutter-md flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md bg-background"
                        >
                          <div className="flex flex-col gap-gutter-xs">
                            <div className="flex items-center gap-gutter-sm flex-wrap">
                              <span className="font-mono text-mono-md text-primary">
                                {tx?.external_reference ?? m.payment_id.slice(0, 12)}
                              </span>
                              <StatusBadge
                                status="pending_review"
                                labelOverride={`Pending Review · ${m.confidence_score?.toFixed(2) ?? '—'}`}
                              />
                            </div>
                            <p className="font-body text-body-md text-on-surface">
                              Proposed allocation of{' '}
                              <strong className="tabular-nums">
                                {formatMoney(m.allocated_amount, m.currency)}
                              </strong>{' '}
                              from {tx?.sender_name ?? 'Payer'} to{' '}
                              <span className="font-mono text-mono-sm">
                                {inv?.record_number ?? 'Invoice'}
                              </span>
                              .
                            </p>
                            <p className="font-body text-body-sm text-on-surface-variant">
                              Reason: {m.match_reasons[m.match_reasons.length - 1] ?? 'Requires human review.'}
                            </p>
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
                        className="border border-outline-variant rounded p-gutter-md flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md bg-background"
                      >
                        <div className="flex flex-col gap-gutter-xs">
                          <div className="flex items-center gap-gutter-sm flex-wrap">
                            <span className="font-mono text-mono-md text-primary">
                              {rec.record_number ?? rec.id.slice(0, 12)}
                            </span>
                            <StatusBadge status="needs_review" />
                          </div>
                          <p className="font-body text-body-md text-on-surface">
                            {rec.record_type.toUpperCase()} extracted for{' '}
                            {rec.party_name ?? 'party'} requires field confirmation.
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
                    Recent Reconciliation Activity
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

            {/* Right Column */}
            <div className="flex flex-col gap-gutter-lg">
              {/* Focal Invoice Breakdown */}
              <Card className="p-gutter-lg flex flex-col gap-gutter-md">
                <div className="flex items-center justify-between">
                  <h2 className="font-headline text-headline-md text-on-surface">
                    Receivables Breakdown
                  </h2>
                  <span className="font-mono text-mono-sm text-primary">
                    {focalInvoice?.invoice_number ?? 'INV-1042'}
                  </span>
                </div>
                {focalInvoice ? (
                  <div className="flex flex-col gap-gutter-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-body text-body-sm text-on-surface-variant">
                        Total Invoiced
                      </span>
                      <span className="font-mono text-mono-md text-on-surface tabular-nums">
                        {formatMoney(
                          focalInvoice.invoice_amount,
                          focalInvoice.currency,
                        )}
                      </span>
                    </div>
                    <div
                      className="w-full h-3 rounded-full bg-surface-container-high overflow-hidden flex"
                      role="img"
                      aria-label={`${breakdown.confirmedPct}% confirmed paid, ${breakdown.pendingPct}% pending review`}
                    >
                      <div
                        className="h-full bg-success transition-all duration-surface-enter"
                        style={{ width: `${breakdown.confirmedPct}%` }}
                      />
                      <div
                        className="h-full bg-warning transition-all duration-surface-enter"
                        style={{ width: `${breakdown.pendingPct}%` }}
                      />
                    </div>
                    <div className="grid grid-cols-3 gap-gutter-xs pt-gutter-xs">
                      <div className="flex flex-col">
                        <span className="font-label text-label-sm text-success">
                          Confirmed ({breakdown.confirmedPct}%)
                        </span>
                        <span className="font-mono text-mono-sm text-on-surface tabular-nums">
                          {formatMoney(
                            focalInvoice.confirmed_paid,
                            focalInvoice.currency,
                            { includeCurrency: false },
                          )}
                        </span>
                      </div>
                      <div className="flex flex-col">
                        <span className="font-label text-label-sm text-warning">
                          Pending ({breakdown.pendingPct}%)
                        </span>
                        <span className="font-mono text-mono-sm text-on-surface tabular-nums">
                          {formatMoney(
                            focalInvoice.pending_payment,
                            focalInvoice.currency,
                            { includeCurrency: false },
                          )}
                        </span>
                      </div>
                      <div className="flex flex-col text-right">
                        <span className="font-label text-label-sm text-on-surface-variant">
                          Unallocated
                        </span>
                        <span className="font-mono text-mono-sm text-on-surface tabular-nums">
                          {formatMoney(
                            breakdown.unallocated,
                            focalInvoice.currency,
                            { includeCurrency: false },
                          )}
                        </span>
                      </div>
                    </div>
                  </div>
                ) : null}
                <div className="pt-gutter-sm border-t border-outline-variant flex items-center justify-between">
                  <span className="font-body text-body-sm text-on-surface-variant">
                    Related records
                  </span>
                  <Link
                    to="/relationships"
                    className="inline-flex items-center gap-gutter-xs text-primary hover:underline font-label text-label-lg"
                  >
                    <span>View Graph (PO, GRN)</span>
                    <ArrowRight className="w-4 h-4" aria-hidden="true" />
                  </Link>
                </div>
              </Card>

              {/* Recent Document Activity */}
              <Card className="p-gutter-lg flex flex-col gap-gutter-md">
                <div className="flex items-center justify-between">
                  <h2 className="font-headline text-headline-md text-on-surface">
                    Recent Document Activity
                  </h2>
                  <Link
                    to="/documents"
                    className="text-primary hover:underline font-label text-label-lg"
                  >
                    All Docs
                  </Link>
                </div>
                <ol className="flex flex-col gap-gutter-md">
                  {documents.slice(0, 5).map((doc) => (
                    <li key={doc.id} className="flex items-start gap-gutter-sm">
                      {docIcon(doc.document_type)}
                      <div className="flex flex-col min-w-0">
                        <Link
                          to={`/documents/${doc.id}/review`}
                          className="font-label text-label-lg text-on-surface hover:text-primary truncate"
                        >
                          {doc.file_name}
                        </Link>
                        <span className="font-body text-body-sm text-on-surface-variant">
                          {doc.extraction_status === 'needs_review'
                            ? 'Needs field review'
                            : doc.processing_status}{' '}
                          · {formatDateIso(doc.uploaded_at)}
                        </span>
                      </div>
                    </li>
                  ))}
                </ol>
              </Card>
            </div>
          </div>
        </>
      ) : null}
    </AppShell>
  )
}
