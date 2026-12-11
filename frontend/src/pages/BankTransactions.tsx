import * as React from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  ArrowLeftRight,
  CheckCircle2,
  Clock,
  HelpCircle,
  Landmark,
  Search,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Stat } from '@/components/ui/stat'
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
  const { t } = useTranslation()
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

  const reportingCurrency = 'INR'

  const metrics = React.useMemo(() => {
    let totalCents = 0
    let confirmedCents = 0
    let pendingCents = 0
    let unmatchedCents = 0
    let confirmedCount = 0
    let pendingCount = 0
    let unmatchedCount = 0
    let inrCount = 0
    let nonInrCount = 0

    for (const tx of transactions) {
      const txCurrency = (tx.currency ?? '').trim().toUpperCase()
      if (txCurrency !== reportingCurrency) {
        nonInrCount++
        continue
      }
      inrCount++
      const c = toCents(tx.amount)
      totalCents += c
      const legs = (matchesByPaymentId.get(tx.id) ?? []).filter(
        (m) =>
          (m.currency ?? txCurrency).trim().toUpperCase() === reportingCurrency,
      )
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
      inrCount,
      nonInrCount,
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

  const dailyInrCredits = React.useMemo(() => {
    const byDate = new Map<string, number>()
    for (const tx of transactions) {
      if (
        (tx.currency ?? '').trim().toUpperCase() !== reportingCurrency ||
        !tx.transaction_date
      ) {
        continue
      }
      const d = tx.transaction_date.slice(0, 10)
      byDate.set(d, (byDate.get(d) ?? 0) + toCents(tx.amount))
    }
    return Array.from(byDate.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([date, cents]) => ({ date, amount: fromCents(cents) }))
  }, [transactions])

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
    <AppShell title={t('transactions.title')} breadcrumb={t('transactions.breadcrumb')}>
      {loading ? (
        <LoadingState label={t('loading.transactions')} />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : (
        <>
          {/* Summary Metrics */}
          <section
            aria-label={t('transactions.title')}
            className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md"
          >
            <Stat
              label={t('transactions.creditsInr')}
              value={metrics.total}
              formatter={(v) => formatMoney(v, reportingCurrency)}
              tone="primary"
              icon={<Landmark className="w-4 h-4 text-primary" aria-hidden="true" />}
              subtitle={`${metrics.inrCount} INR · ${transactions[0]?.source_file_name ?? 'Statement'}`}
            />
            <Stat
              label={t('transactions.confirmedAllocated')}
              value={metrics.confirmed}
              formatter={(v) => formatMoney(v, reportingCurrency)}
              tone="success"
              icon={<CheckCircle2 className="w-4 h-4 text-success" aria-hidden="true" />}
              subtitle={`${metrics.confirmedCount} ${t('status.confirmed')}`}
            />
            <Stat
              label={t('transactions.pendingReview')}
              value={metrics.pending}
              formatter={(v) => formatMoney(v, reportingCurrency)}
              tone="warning"
              icon={<Clock className="w-4 h-4 text-warning" aria-hidden="true" />}
              subtitle={`${metrics.pendingCount} ${t('status.pending_review')}`}
            />
            <Stat
              label={t('transactions.unmatchedCredits')}
              value={metrics.unmatched}
              formatter={(v) => formatMoney(v, reportingCurrency)}
              tone="danger"
              icon={<HelpCircle className="w-4 h-4 text-danger" aria-hidden="true" />}
              subtitle={`${metrics.unmatchedCount} ${t('status.unmatched')}`}
            />
          </section>

          {/* Daily INR Bank Credits Bar Chart */}
          <Card className="p-gutter-lg flex flex-col gap-gutter-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="type-section-heading text-on-surface">
                  {t('transactions.dailyChartTitle')}
                </h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  {t('transactions.dailyChartSub')}
                </p>
              </div>
              <span className="font-mono text-xs text-primary">
                {dailyInrCredits.length} {t('dashboard.dateCol')}
              </span>
            </div>
            {dailyInrCredits.length === 0 ? (
              <EmptyState
                title={t('common.noData')}
                description={t('empty.noActivityDesc')}
              />
            ) : (
              <div className="h-[190px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={dailyInrCredits}
                    margin={{ top: 8, right: 8, left: 4, bottom: 0 }}
                  >
                    <CartesianGrid
                      strokeDasharray="3 3"
                      stroke="var(--ll-border)"
                      vertical={false}
                    />
                    <XAxis
                      dataKey="date"
                      tick={{ fill: 'var(--ll-text-muted)', fontSize: 11, fontFamily: 'JetBrains Mono' }}
                      axisLine={{ stroke: 'var(--ll-border)' }}
                      tickLine={false}
                    />
                    <YAxis
                      tick={{ fill: 'var(--ll-text-muted)', fontSize: 11, fontFamily: 'JetBrains Mono' }}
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
                        backgroundColor: 'var(--ll-surface-elevated)',
                        borderColor: 'var(--ll-border-hover)',
                        borderRadius: '10px',
                        color: 'var(--ll-text)',
                        fontSize: '12px',
                      }}
                      formatter={(val) => [
                        formatMoney(Number(val ?? 0), 'INR'),
                        t('dashboard.creditsLegend'),
                      ]}
                    />
                    <Bar
                      dataKey="amount"
                      fill="var(--ll-chart-1)"
                      radius={[6, 6, 0, 0]}
                      maxBarSize={48}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </Card>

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
                  placeholder={`${t('common.search')}...`}
                  aria-label={t('common.search')}
                  className="pl-9"
                />
              </div>
              <Select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label={t('transactions.statusCol')}
              >
                <option value="all">{t('common.all')}</option>
                <option value="confirmed">{t('status.confirmed')}</option>
                <option value="pending_review">{t('status.pending_review')}</option>
                <option value="rejected">{t('status.rejected')}</option>
                <option value="unmatched">{t('status.unmatched')}</option>
              </Select>
            </div>
            <Link to="/reconciliation">
              <Button size="sm">
                <ArrowLeftRight className="w-4 h-4" aria-hidden="true" />
                <span>{t('nav.reconciliation')}</span>
              </Button>
            </Link>
          </Card>

          {/* Table + Evidence Inspector */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
            <Card className="lg:col-span-8 overflow-hidden">
              <div className="px-gutter-lg py-gutter-md border-b border-outline-variant flex items-center justify-between">
                <div>
                  <h2 className="type-section-heading text-on-surface">
                    {t('transactions.rowsTitle')}
                  </h2>
                </div>
                <span className="font-mono text-mono-sm text-on-surface-variant">
                  {filteredTxns.length} / {transactions.length}
                </span>
              </div>

              {filteredTxns.length === 0 ? (
                <div className="p-gutter-lg">
                  <EmptyState
                    title={t('empty.noActivity')}
                    description={t('empty.noActivityDesc')}
                  />
                </div>
              ) : (
                <TableWrapper label={t('transactions.rowsTitle')}>
                  <Table className="[&_th]:px-2.5 [&_td]:px-2.5 [&_td]:py-2.5">
                    <TableHeader>
                      <tr>
                        <TableHead>{t('transactions.utrCol')}</TableHead>
                        <TableHead>{t('transactions.dateCol')}</TableHead>
                        <TableHead>{t('transactions.counterpartyCol')}</TableHead>
                        <TableHead className="text-right">{t('transactions.amountCol')}</TableHead>
                        <TableHead>{t('transactions.statusCol')}</TableHead>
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
                            <TableCell className="max-w-[140px]">
                              <p className="font-mono text-mono-sm text-primary font-medium truncate">
                                {tx.external_reference ?? tx.id.slice(0, 12)}
                              </p>
                              <p className="font-mono text-xs text-on-surface-variant truncate">
                                {tx.reference_text ?? '—'}
                              </p>
                            </TableCell>
                            <TableCell className="font-mono text-xs tabular-nums whitespace-nowrap">
                              {formatDateIso(tx.transaction_date)}
                            </TableCell>
                            <TableCell className="max-w-[145px]">
                              <p className="font-label text-xs text-on-surface truncate">
                                {tx.sender_name ?? '—'}
                              </p>
                              <p className="font-body text-xs text-on-surface-variant truncate">
                                → {tx.receiver_name ?? '—'}
                              </p>
                            </TableCell>
                            <TableCell className="text-right font-mono text-xs tabular-nums whitespace-nowrap">
                              {formatMoney(tx.amount, tx.currency, {
                                sign: 'plus',
                              })}
                            </TableCell>
                            <TableCell className="whitespace-nowrap">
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
                      <span className="text-on-surface-variant">{t('transactions.eventRole')}</span>
                      <span className="font-label text-on-surface">
                        <StatusBadge status={selectedTx.event_role ?? 'bank_settlement'} />
                      </span>
                    </div>
                    <div className="flex justify-between py-gutter-xs border-b border-outline-variant">
                      <span className="text-on-surface-variant">{t('transactions.direction')}</span>
                      <span className="font-label text-on-surface">
                        {selectedTx.direction} ({selectedTx.payment_method ?? 'unknown'})
                      </span>
                    </div>
                    <div className="flex justify-between py-gutter-xs border-b border-outline-variant">
                      <span className="text-on-surface-variant">{t('transactions.amountUnallocated')}</span>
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
                        {t('transactions.txDate')}
                      </span>
                      <span className="font-mono text-on-surface">
                        {formatDateIso(selectedTx.transaction_date)}
                      </span>
                    </div>
                    <div className="flex justify-between py-gutter-xs border-b border-outline-variant">
                      <span className="text-on-surface-variant">
                        {t('transactions.confidence')}
                      </span>
                      <span className="font-mono text-on-surface">
                        {selectedMatches.length > 1
                          ? `${selectedMatches.length}`
                          : selectedMatch?.confidence_score !== null &&
                              selectedMatch?.confidence_score !== undefined
                            ? `${selectedMatch.confidence_score.toFixed(4)}`
                            : selectedMatch
                              ? t(`status.${selectedMatch.match_status}`, {
                                  defaultValue: selectedMatch.match_status,
                                })
                              : t('status.unmatched')}
                      </span>
                    </div>
                  </div>

                  <div className="bg-surface-container-low/70 border border-outline-variant rounded-lg p-gutter-sm flex flex-col gap-gutter-xs">
                    <span className="font-label text-label-sm text-on-surface">
                      {t('transactions.narration')}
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
                    <Button className="w-full">{t('transactions.reviewAllocation')}</Button>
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
