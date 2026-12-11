import * as React from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowLeftRight,
  CheckCircle2,
  Clock,
  HelpCircle,
  Landmark,
  Search,
} from 'lucide-react'
import {
  AnimatedCounter,
  TiltCard3D,
} from '@/components/common/MotionPrimitives'
import { StatusBadge } from '@/components/common/StatusBadge'
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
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
import type { BankTransactionItem, PaymentMatchItem } from '@/types/ledgerlens'
import { formatDateIso, formatMoney, fromCents, toCents } from '@/utils/format'

export function BankTransactions() {
  const { provider, revision, globalSearch } = useLedgerLens()
  const { setSceneMode } = useSceneTheme()

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [transactions, setTransactions] = React.useState<BankTransactionItem[]>(
    [],
  )
  const [matches, setMatches] = React.useState<PaymentMatchItem[]>([])
  const [selectedTxId, setSelectedTxId] = React.useState<string | null>(null)
  const [searchQuery, setSearchQuery] = React.useState('')
  const [statusFilter, setStatusFilter] = React.useState('all')

  const loadData = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [txns, matchRes] = await Promise.all([
        provider.listBankTransactions(),
        provider.listPaymentMatches({ limit: 100 }),
      ])
      setTransactions(txns)
      setMatches(matchRes.matches)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to load bank transactions',
      )
    } finally {
      setLoading(false)
    }
  }, [provider])

  React.useEffect(() => {
    void loadData()
  }, [loadData, revision])

  React.useEffect(() => {
    setSceneMode(
      statusFilter === 'pending_review' ? 'verification' : 'reconciliation',
    )
  }, [setSceneMode, statusFilter])

  const matchesByPaymentId = React.useMemo(() => {
    const grouped = new Map<string, PaymentMatchItem[]>()
    for (const m of matches) {
      const list = grouped.get(m.payment_id) ?? []
      list.push(m)
      grouped.set(m.payment_id, list)
    }
    return grouped
  }, [matches])

  const primaryMatchForTx = React.useCallback(
    (txId: string): PaymentMatchItem | null => {
      const list = matchesByPaymentId.get(txId) ?? []
      return (
        list.find((m) => m.match_status === 'pending_review') ??
        list.find((m) => m.match_status === 'confirmed') ??
        list[0] ??
        null
      )
    },
    [matchesByPaymentId],
  )

  const defaultCurrency = transactions[0]?.currency ?? 'INR'

  const metrics = React.useMemo(() => {
    let totalCents = 0
    let confirmedCents = 0
    let pendingCents = 0
    let unmatchedCents = 0
    let confirmedCount = 0
    let pendingCount = 0
    let unmatchedCount = 0

    for (const tx of transactions) {
      const c = toCents(tx.amount)
      totalCents += c
      const legs = matchesByPaymentId.get(tx.id) ?? []
      const txConfirmed = legs
        .filter((m) => m.match_status === 'confirmed')
        .reduce((acc, m) => acc + toCents(m.allocated_amount), 0)
      const txPending = legs
        .filter((m) => m.match_status === 'pending_review')
        .reduce((acc, m) => acc + toCents(m.allocated_amount), 0)

      if (txConfirmed > 0) {
        confirmedCents += txConfirmed
        confirmedCount++
      }
      if (txPending > 0) {
        pendingCents += txPending
        pendingCount++
      }
      if (txConfirmed === 0 && txPending === 0) {
        unmatchedCents += c
        unmatchedCount++
      }
    }

    return {
      total: fromCents(totalCents),
      confirmed: fromCents(confirmedCents),
      pending: fromCents(pendingCents),
      unmatched: fromCents(unmatchedCents),
      confirmedCount,
      pendingCount,
      unmatchedCount,
    }
  }, [transactions, matchesByPaymentId])

  const query = (searchQuery || globalSearch).trim().toLowerCase()

  const filteredTxns = React.useMemo(() => {
    return transactions.filter((tx) => {
      const legs = matchesByPaymentId.get(tx.id) ?? []
      const st = primaryMatchForTx(tx.id)?.match_status ?? 'unmatched'
      const matchStatus =
        statusFilter === 'all' ||
        (statusFilter === 'unmatched'
          ? legs.length === 0 || legs.every((m) => m.match_status === 'reversed' || m.match_status === 'unmatched')
          : legs.some((m) => m.match_status === statusFilter) || st === statusFilter)
      const matchQ =
        !query ||
        (tx.external_reference ?? '').toLowerCase().includes(query) ||
        (tx.sender_name ?? '').toLowerCase().includes(query) ||
        (tx.reference_text ?? '').toLowerCase().includes(query)
      return matchStatus && matchQ
    })
  }, [transactions, matchesByPaymentId, primaryMatchForTx, statusFilter, query])

  React.useEffect(() => {
    if (transactions.length === 0) return
    if (!selectedTxId || !transactions.some((t) => t.id === selectedTxId)) {
      const pendingTx = transactions.find((t) =>
        (matchesByPaymentId.get(t.id) ?? []).some((m) => m.match_status === 'pending_review'),
      )
      setSelectedTxId((pendingTx ?? transactions[0]).id)
    }
  }, [transactions, selectedTxId, matchesByPaymentId])

  const selectedTx = React.useMemo(
    () => transactions.find((t) => t.id === selectedTxId) ?? null,
    [transactions, selectedTxId],
  )
  const selectedMatches = React.useMemo(
    () => (selectedTx ? (matchesByPaymentId.get(selectedTx.id) ?? []) : []),
    [selectedTx, matchesByPaymentId],
  )
  const selectedMatch = selectedTx ? primaryMatchForTx(selectedTx.id) : null

  return (
    <AppShell title="Bank Transactions Ledger" breadcrumb="Transactions">
      {loading ? (
        <LoadingState label="Loading extracted bank statement rows..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : (
        <>
          {/* Summary Metrics */}
          <section
            aria-label="Transaction summary"
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md"
          >
            <TiltCard3D
              glowColor="rgba(34, 211, 238, 0.16)"
              className="p-gutter-md flex flex-col justify-between gap-gutter-xs"
            >
              <div className="flex items-center justify-between">
                <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
                  Statement Credits
                </span>
                <Landmark className="w-4 h-4 text-primary" aria-hidden="true" />
              </div>
              <p className="font-headline font-bold text-headline-lg text-on-surface">
                <AnimatedCounter
                  value={metrics.total}
                  formatter={(v) => formatMoney(v, defaultCurrency)}
                />
              </p>
              <span className="font-body text-body-sm text-on-surface-variant">
                {transactions.length} rows ·{' '}
                {transactions[0]?.source_file_name ?? 'Statement'}
              </span>
            </TiltCard3D>

            <TiltCard3D
              glowColor="rgba(16, 185, 129, 0.2)"
              className="p-gutter-md flex flex-col justify-between gap-gutter-xs border-success/25"
            >
              <div className="flex items-center justify-between">
                <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
                  Confirmed Allocated
                </span>
                <CheckCircle2
                  className="w-4 h-4 text-success"
                  aria-hidden="true"
                />
              </div>
              <p className="font-headline font-bold text-headline-lg text-success">
                <AnimatedCounter
                  value={metrics.confirmed}
                  formatter={(v) => formatMoney(v, defaultCurrency)}
                />
              </p>
              <span className="font-body text-body-sm text-on-surface-variant">
                {metrics.confirmedCount} confirmed transaction(s)
              </span>
            </TiltCard3D>

            <TiltCard3D
              glowColor="rgba(245, 158, 11, 0.18)"
              className="p-gutter-md flex flex-col justify-between gap-gutter-xs"
            >
              <div className="flex items-center justify-between">
                <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
                  Pending Review
                </span>
                <Clock className="w-4 h-4 text-warning" aria-hidden="true" />
              </div>
              <p className="font-headline font-bold text-headline-lg text-warning">
                <AnimatedCounter
                  value={metrics.pending}
                  formatter={(v) => formatMoney(v, defaultCurrency)}
                />
              </p>
              <span className="font-body text-body-sm text-on-surface-variant">
                {metrics.pendingCount} candidate(s) awaiting verification
              </span>
            </TiltCard3D>

            <TiltCard3D
              glowColor="rgba(239, 68, 68, 0.18)"
              className="p-gutter-md flex flex-col justify-between gap-gutter-xs"
            >
              <div className="flex items-center justify-between">
                <span className="font-label text-label-sm uppercase tracking-wider text-on-surface-variant">
                  Unmatched Credits
                </span>
                <HelpCircle
                  className="w-4 h-4 text-danger"
                  aria-hidden="true"
                />
              </div>
              <p className="font-headline font-bold text-headline-lg text-danger">
                <AnimatedCounter
                  value={metrics.unmatched}
                  formatter={(v) => formatMoney(v, defaultCurrency)}
                />
              </p>
              <span className="font-body text-body-sm text-on-surface-variant">
                {metrics.unmatchedCount} transaction(s) without invoice match
              </span>
            </TiltCard3D>
          </section>

          {/* Filter & Action Toolbar */}
          <Card className="p-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
            <div className="flex flex-wrap items-center gap-gutter-sm">
              <div className="relative w-64">
                <Search
                  className="w-4 h-4 text-on-surface-variant absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
                  aria-hidden="true"
                />
                <Input
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter by UTR, sender, or narration..."
                  aria-label="Filter transactions"
                  className="pl-9"
                />
              </div>
              <Select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter by match status"
              >
                <option value="all">All Match Statuses</option>
                <option value="confirmed">Confirmed</option>
                <option value="pending_review">Pending Review</option>
                <option value="rejected">Rejected</option>
                <option value="unmatched">Unmatched</option>
              </Select>
            </div>
            <Link to="/reconciliation">
              <Button size="sm">
                <ArrowLeftRight className="w-4 h-4" aria-hidden="true" />
                <span>Open Reconciliation</span>
              </Button>
            </Link>
          </Card>

          {/* Table + Evidence Inspector */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
            <Card className="lg:col-span-8 overflow-hidden">
              <div className="px-gutter-lg py-gutter-md border-b border-outline-variant flex items-center justify-between">
                <div>
                  <h2 className="font-title text-title-md text-on-surface">
                    Extracted Statement Rows
                  </h2>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    Click any row to inspect raw narration, source row locator,
                    and allocation status.
                  </p>
                </div>
                <span className="font-mono text-mono-sm text-on-surface-variant">
                  {filteredTxns.length} / {transactions.length} shown
                </span>
              </div>

              {filteredTxns.length === 0 ? (
                <div className="p-gutter-lg">
                  <EmptyState
                    title="No matching bank transactions"
                    description="Adjust your search or status filter."
                  />
                </div>
              ) : (
                <TableWrapper label="Extracted bank statement rows">
                  <Table>
                    <TableHeader>
                      <tr>
                        <TableHead>UTR / Reference</TableHead>
                        <TableHead>Date</TableHead>
                        <TableHead>Sender → Receiver</TableHead>
                        <TableHead className="text-right">
                          Amount ({defaultCurrency})
                        </TableHead>
                        <TableHead>Match Status</TableHead>
                      </tr>
                    </TableHeader>
                    <TableBody>
                      {filteredTxns.map((tx) => {
                        const m = primaryMatchForTx(tx.id)
                        const st = m?.match_status ?? 'unmatched'
                        const isSel = tx.id === selectedTx?.id
                        return (
                          <TableRow
                            key={tx.id}
                            aria-selected={isSel}
                            onClick={() => setSelectedTxId(tx.id)}
                            className={cn(
                              'cursor-pointer',
                              isSel && 'bg-primary/10',
                            )}
                          >
                            <TableCell>
                              <p className="font-mono text-mono-sm text-primary font-medium">
                                {tx.external_reference ?? tx.id.slice(0, 12)}
                              </p>
                              <p className="font-mono text-mono-sm text-on-surface-variant">
                                {tx.reference_text ?? '—'}
                              </p>
                            </TableCell>
                            <TableCell className="font-mono text-mono-sm tabular-nums whitespace-nowrap">
                              {formatDateIso(tx.transaction_date)}
                            </TableCell>
                            <TableCell>
                              <p className="font-label text-label-lg text-on-surface">
                                {tx.sender_name ?? '—'}
                              </p>
                              <p className="font-body text-body-sm text-on-surface-variant">
                                → {tx.receiver_name ?? '—'}
                              </p>
                            </TableCell>
                            <TableCell className="text-right font-mono text-mono-sm tabular-nums whitespace-nowrap">
                              {formatMoney(tx.amount, tx.currency, {
                                includeCurrency: false,
                                sign: 'plus',
                              })}
                            </TableCell>
                            <TableCell>
                              <StatusBadge status={st} />
                            </TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                </TableWrapper>
              )}
            </Card>

            <Card className="lg:col-span-4 p-gutter-lg flex flex-col gap-gutter-md">
              {selectedTx ? (
                <>
                  <div className="border-b border-outline-variant pb-gutter-sm">
                    <span className="font-mono text-[11px] uppercase tracking-wider text-primary">
                      BANK TRANSACTION EVIDENCE
                    </span>
                    <h2 className="font-mono text-headline-md text-on-surface">
                      {selectedTx.external_reference ?? selectedTx.id}
                    </h2>
                    <p className="font-body text-body-sm text-on-surface-variant">
                      Source:{' '}
                      {selectedTx.source_file_name ?? 'Bank Statement'} · Row{' '}
                      {selectedTx.source_row_number ?? '—'}
                    </p>
                  </div>

                  <div className="flex flex-col gap-gutter-xs text-body-sm">
                    <div className="flex justify-between py-gutter-xs border-b border-outline-variant">
                      <span className="text-on-surface-variant">Event Role</span>
                      <span className="font-label text-on-surface">
                        <StatusBadge status={selectedTx.event_role ?? 'bank_settlement'} />
                      </span>
                    </div>
                    <div className="flex justify-between py-gutter-xs border-b border-outline-variant">
                      <span className="text-on-surface-variant">Direction</span>
                      <span className="font-label text-on-surface">
                        {selectedTx.direction} ({selectedTx.payment_method ?? 'unknown'})
                      </span>
                    </div>
                    <div className="flex justify-between py-gutter-xs border-b border-outline-variant">
                      <span className="text-on-surface-variant">Amount / Unallocated</span>
                      <span className="font-mono text-on-surface tabular-nums">
                        {formatMoney(selectedTx.amount, selectedTx.currency)} /{' '}
                        {formatMoney(
                          selectedTx.unallocated_amount ??
                            (selectedMatch?.match_status === 'confirmed'
                              ? Math.max(0, selectedTx.amount - selectedMatch.allocated_amount)
                              : selectedTx.amount),
                          selectedTx.currency,
                        )}
                      </span>
                    </div>
                    <div className="flex justify-between py-gutter-xs border-b border-outline-variant">
                      <span className="text-on-surface-variant">
                        Transaction Date
                      </span>
                      <span className="font-mono text-on-surface">
                        {formatDateIso(selectedTx.transaction_date)}
                      </span>
                    </div>
                    <div className="flex justify-between py-gutter-xs border-b border-outline-variant">
                      <span className="text-on-surface-variant">
                        Match Confidence
                      </span>
                      <span className="font-mono text-on-surface">
                        {selectedMatches.length > 1
                          ? `${selectedMatches.length} split allocations`
                          : selectedMatch?.confidence_score !== null &&
                              selectedMatch?.confidence_score !== undefined
                            ? `${selectedMatch.confidence_score.toFixed(4)} (${selectedMatch.match_status})`
                            : selectedMatch
                              ? selectedMatch.match_status
                              : 'Unmatched'}
                      </span>
                    </div>
                  </div>

                  <div className="bg-surface-container-low/70 border border-outline-variant rounded-lg p-gutter-sm flex flex-col gap-gutter-xs">
                    <span className="font-label text-label-sm text-on-surface">
                      Raw Statement Narration
                    </span>
                    <p className="font-mono text-mono-sm text-on-surface-variant">
                      {selectedTx.reference_text ?? '—'} /{' '}
                      {selectedTx.sender_name ?? '—'}
                    </p>
                  </div>

                  {selectedTx.evidence_links && selectedTx.evidence_links.length > 0 ? (
                    <div className="bg-background border border-outline-variant rounded p-gutter-sm flex flex-col gap-gutter-xs">
                      <span className="font-label text-label-sm text-on-surface">
                        Supporting Evidence ({selectedTx.evidence_links.length})
                      </span>
                      <ul className="flex flex-col gap-1 text-body-sm text-on-surface-variant">
                        {selectedTx.evidence_links.map((ev) => (
                          <li key={ev.id} className="font-mono text-mono-sm truncate">
                            [{ev.evidence_type}] {ev.file_name ?? ev.supporting_document_id}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  <Link to="/reconciliation">
                    <Button className="w-full">Review Allocation</Button>
                  </Link>
                </>
              ) : null}
            </Card>
          </div>
        </>
      )}
    </AppShell>
  )
}
