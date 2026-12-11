import * as React from 'react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { EChartsCoreOption } from 'echarts/core'
import { EChartBox } from '@/components/charts/EChartBox'
import { EmptyState } from '@/components/common/StateMessage'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import type {
  BankTransactionItem,
  DashboardSummaryResponse,
  InvoiceReconciliationResponse,
  PaymentMatchItem,
  RecordListItem,
  TransactionLinkItem,
} from '@/types/ledgerlens'
import { formatMoney, fromCents, toCents } from '@/utils/format'

export function TransactionFlowSankey({
  records,
  links,
  matches,
  transactions,
}: {
  records: RecordListItem[]
  links: TransactionLinkItem[]
  matches: PaymentMatchItem[]
  transactions: BankTransactionItem[]
}) {
  const { settings } = useLedgerLens()
  const isDark =
    settings.themeMode === 'dark' ||
    (settings.themeMode === 'system' &&
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-color-scheme: dark)').matches)
  const sankeyData = React.useMemo(() => {
    const inrRecords = records.filter(
      (r) => (r.currency ?? '').trim().toUpperCase() === 'INR',
    )
    const recMap = new Map(inrRecords.map((r) => [r.id, r]))
    const invoices = inrRecords.filter((r) => r.record_type === 'invoice')
    const inrTxns = transactions.filter(
      (t) => (t.currency ?? '').trim().toUpperCase() === 'INR',
    )

    if (invoices.length === 0 && inrTxns.length === 0) {
      return null
    }

    const nodeColorMap: Record<string, string> = {
      'Purchase Orders (INR)': '#8B5CF6',
      'Invoices (INR)': '#22D3EE',
      'Bank Credits (INR)': '#3B82F6',
      'Confirmed Paid': '#10B981',
      'Pending Review': '#F59E0B',
      'Confirmed Outstanding': '#64748B',
      'Unmatched Credits': '#EF4444',
    }

    const rawLinks: Array<{ source: string; target: string; value: number }> = []

    // 1. PO -> Invoice real linked value
    const linkedInvoiceIds = new Set<string>()
    let poToInvCents = 0
    for (const l of links) {
      if (l.relationship_type === 'po_to_invoice' && l.status !== 'rejected') {
        const src = recMap.get(l.source_record_id)
        const tgt = recMap.get(l.target_record_id)
        if (src && tgt && tgt.total_amount && tgt.total_amount > 0) {
          poToInvCents += toCents(tgt.total_amount)
          linkedInvoiceIds.add(tgt.id)
        }
      }
    }
    if (poToInvCents > 0) {
      rawLinks.push({
        source: 'Purchase Orders (INR)',
        target: 'Invoices (INR)',
        value: fromCents(poToInvCents),
      })
    }

    // 2. Invoices -> Confirmed Paid / Pending Review / Outstanding
    let invTotalCents = 0
    for (const inv of invoices) {
      if (inv.total_amount && inv.total_amount > 0) {
        invTotalCents += toCents(inv.total_amount)
      }
    }

    const inrMatches = matches.filter(
      (m) => (m.currency ?? '').trim().toUpperCase() === 'INR',
    )
    let confirmedCents = 0
    let pendingCents = 0
    const matchedPayIds = new Set<string>()
    for (const m of inrMatches) {
      matchedPayIds.add(m.payment_id)
      if (m.match_status === 'confirmed') {
        confirmedCents += toCents(m.allocated_amount)
      } else if (m.match_status === 'pending_review') {
        pendingCents += toCents(m.allocated_amount)
      }
    }

    if (invTotalCents > 0) {
      const confAllocated = Math.min(invTotalCents, confirmedCents)
      const pendAllocated = Math.min(
        Math.max(0, invTotalCents - confAllocated),
        pendingCents,
      )
      const remainingCents = Math.max(
        0,
        invTotalCents - confAllocated - pendAllocated,
      )
      if (confAllocated > 0) {
        rawLinks.push({
          source: 'Invoices (INR)',
          target: 'Confirmed Paid',
          value: fromCents(confAllocated),
        })
      }
      if (pendAllocated > 0) {
        rawLinks.push({
          source: 'Invoices (INR)',
          target: 'Pending Review',
          value: fromCents(pendAllocated),
        })
      }
      if (remainingCents > 0) {
        rawLinks.push({
          source: 'Invoices (INR)',
          target: 'Confirmed Outstanding',
          value: fromCents(remainingCents),
        })
      }
    }

    // 3. Bank Credits (INR) -> Confirmed / Pending / Unmatched
    let bankConfCents = 0
    let bankPendCents = 0
    let bankUnmatchedCents = 0
    for (const tx of inrTxns) {
      const txMatches = inrMatches.filter((m) => m.payment_id === tx.id)
      const conf = txMatches
        .filter((m) => m.match_status === 'confirmed')
        .reduce((acc, m) => acc + toCents(m.allocated_amount), 0)
      const pend = txMatches
        .filter((m) => m.match_status === 'pending_review')
        .reduce((acc, m) => acc + toCents(m.allocated_amount), 0)
      const txCents = toCents(tx.amount)
      bankConfCents += Math.min(txCents, conf)
      bankPendCents += Math.min(Math.max(0, txCents - conf), pend)
      const unalloc = Math.max(0, txCents - conf - pend)
      bankUnmatchedCents += unalloc
    }

    if (bankConfCents > 0) {
      rawLinks.push({
        source: 'Bank Credits (INR)',
        target: 'Confirmed Paid',
        value: fromCents(bankConfCents),
      })
    }
    if (bankPendCents > 0) {
      rawLinks.push({
        source: 'Bank Credits (INR)',
        target: 'Pending Review',
        value: fromCents(bankPendCents),
      })
    }
    if (bankUnmatchedCents > 0) {
      rawLinks.push({
        source: 'Bank Credits (INR)',
        target: 'Unmatched Credits',
        value: fromCents(bankUnmatchedCents),
      })
    }

    if (rawLinks.length === 0) return null

    const nodeNames = new Set<string>()
    for (const l of rawLinks) {
      nodeNames.add(l.source)
      nodeNames.add(l.target)
    }

    const nodes = Array.from(nodeNames).map((name) => ({
      name,
      itemStyle: {
        color: nodeColorMap[name] ?? '#3B82F6',
        borderColor: 'rgba(255,255,255,0.18)',
        borderWidth: 1,
      },
    }))

    return { nodes, links: rawLinks }
  }, [records, links, matches, transactions])

  const option = React.useMemo<EChartsCoreOption>(() => {
    if (!sankeyData) return {}
    return {
      tooltip: {
        trigger: 'item',
        triggerOn: 'mousemove',
        backgroundColor: isDark ? 'rgba(10, 15, 30, 0.94)' : 'rgba(255, 255, 255, 0.96)',
        borderColor: isDark ? 'rgba(34, 211, 238, 0.35)' : 'rgba(15, 23, 42, 0.14)',
        borderWidth: 1,
        textStyle: {
          color: isDark ? '#f1f5f9' : '#0f172a',
          fontFamily: 'Inter Variable, Inter, sans-serif',
          fontSize: 12,
        },
        formatter: (params: unknown) => {
          const p = params as {
            dataType?: string
            name?: string
            value?: number
            data?: { source?: string; target?: string; value?: number }
          }
          const valColor = isDark ? '#22d3ee' : '#0284c7'
          const nodeColor = isDark ? '#93c5fd' : '#2563eb'
          if (p.dataType === 'edge' && p.data) {
            return `<div style="font-weight:600;margin-bottom:2px">${p.data.source} → ${p.data.target}</div><div style="font-family:monospace;color:${valColor}">${formatMoney(p.data.value ?? 0, 'INR')}</div>`
          }
          return `<div style="font-weight:600">${p.name ?? ''}</div><div style="font-family:monospace;color:${nodeColor}">${formatMoney(p.value ?? 0, 'INR')}</div>`
        },
      },
      series: [
        {
          type: 'sankey',
          layout: 'none',
          emphasis: { focus: 'adjacency' },
          nodeAlign: 'justify',
          nodeGap: 18,
          nodeWidth: 14,
          left: 8,
          right: 138,
          top: 14,
          bottom: 14,
          label: {
            color: isDark ? '#cbd5e1' : '#0f172a',
            fontFamily: 'Inter Variable, Inter, sans-serif',
            fontSize: 11,
            fontWeight: 500,
          },
          lineStyle: {
            color: 'gradient',
            curveness: 0.48,
            opacity: isDark ? 0.38 : 0.48,
          },
          data: sankeyData.nodes,
          links: sankeyData.links,
        },
      ],
    }
  }, [sankeyData, isDark])

  if (!sankeyData) {
    return (
      <EmptyState
        title="No INR transaction flow available"
        description="Upload and process INR POs, invoices, and bank statements to visualize end-to-end capital flow."
      />
    )
  }

  return (
    <EChartBox
      option={option}
      height={290}
      ariaLabel="INR financial transaction flow Sankey diagram"
    />
  )
}

export function SettlementDonutChart({
  focalInvoice,
  summary,
}: {
  focalInvoice: InvoiceReconciliationResponse | null
  summary: DashboardSummaryResponse
}) {
  const data = React.useMemo(() => {
    const total = focalInvoice
      ? toCents(focalInvoice.invoice_amount)
      : toCents(summary.total_invoiced)
    const confirmed = focalInvoice
      ? toCents(focalInvoice.confirmed_paid)
      : toCents(summary.total_confirmed_paid)
    const pending = focalInvoice
      ? toCents(focalInvoice.pending_payment)
      : toCents(summary.pending_review_amount)
    const unallocated = Math.max(0, total - confirmed - pending)

    if (total <= 0) return []
    return [
      {
        name: 'Confirmed Paid',
        value: fromCents(confirmed),
        color: '#10B981',
      },
      {
        name: 'Pending Review',
        value: fromCents(pending),
        color: '#F59E0B',
      },
      {
        name: 'Unallocated Balance',
        value: fromCents(unallocated),
        color: '#3B82F6',
      },
    ].filter((d) => d.value > 0)
  }, [focalInvoice, summary])

  if (data.length === 0) {
    return (
      <EmptyState
        title="No INR invoice settlement data"
        description="Process an INR invoice to view confirmed paid vs. pending vs. outstanding distribution."
      />
    )
  }

  const totalAmount = focalInvoice
    ? focalInvoice.invoice_amount
    : summary.total_invoiced
  const confirmedAmount = focalInvoice
    ? focalInvoice.confirmed_paid
    : summary.total_confirmed_paid
  const confirmedPct =
    totalAmount > 0 ? Math.round((confirmedAmount / totalAmount) * 100) : 0

  return (
    <div className="relative h-[220px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie
            data={data}
            dataKey="value"
            nameKey="name"
            cx="50%"
            cy="50%"
            innerRadius={62}
            outerRadius={86}
            paddingAngle={3}
            stroke="var(--ll-surface)"
            strokeWidth={2}
          >
            {data.map((entry) => (
              <Cell key={entry.name} fill={entry.color} />
            ))}
          </Pie>
          <RechartsTooltip
            contentStyle={{
              backgroundColor: 'var(--ll-surface)',
              borderColor: 'var(--ll-outline-variant)',
              borderRadius: '10px',
              color: 'var(--ll-on-surface)',
              fontSize: '12px',
            }}
            formatter={(val) => formatMoney(Number(val ?? 0), 'INR')}
          />
        </PieChart>
      </ResponsiveContainer>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="font-mono text-2xl font-bold text-on-surface tabular-nums">
          {confirmedPct}%
        </span>
        <span className="font-label text-[10px] uppercase tracking-wider text-success">
          Confirmed
        </span>
      </div>
    </div>
  )
}

export function ReceivablesTrendChart({
  records,
  transactions,
}: {
  records: RecordListItem[]
  transactions: BankTransactionItem[]
}) {
  const series = React.useMemo(() => {
    const byDate = new Map<
      string,
      { date: string; invoicedCents: number; receiptsCents: number }
    >()

    for (const r of records) {
      if (
        r.record_type !== 'invoice' ||
        (r.currency ?? '').trim().toUpperCase() !== 'INR' ||
        !r.issue_date ||
        r.total_amount === null
      ) {
        continue
      }
      const d = r.issue_date.slice(0, 10)
      const entry = byDate.get(d) ?? {
        date: d,
        invoicedCents: 0,
        receiptsCents: 0,
      }
      entry.invoicedCents += toCents(r.total_amount)
      byDate.set(d, entry)
    }

    for (const tx of transactions) {
      if (
        (tx.currency ?? '').trim().toUpperCase() !== 'INR' ||
        !tx.transaction_date
      ) {
        continue
      }
      const d = tx.transaction_date.slice(0, 10)
      const entry = byDate.get(d) ?? {
        date: d,
        invoicedCents: 0,
        receiptsCents: 0,
      }
      entry.receiptsCents += toCents(tx.amount)
      byDate.set(d, entry)
    }

    return Array.from(byDate.values())
      .sort((a, b) => a.date.localeCompare(b.date))
      .map((row) => ({
        date: row.date,
        invoiced: fromCents(row.invoicedCents),
        receipts: fromCents(row.receiptsCents),
      }))
  }, [records, transactions])

  if (series.length === 0) {
    return (
      <EmptyState
        title="No dated INR cashflow events"
        description="Dated INR invoices and bank statement credits will plot chronologically here."
      />
    )
  }

  return (
    <div className="h-[250px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={series} margin={{ top: 10, right: 12, left: 6, bottom: 0 }}>
          <defs>
            <linearGradient id="llInvoicedFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#3B82F6" stopOpacity={0.35} />
              <stop offset="95%" stopColor="#3B82F6" stopOpacity={0.02} />
            </linearGradient>
            <linearGradient id="llReceiptFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#10B981" stopOpacity={0.35} />
              <stop offset="95%" stopColor="#10B981" stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid
            strokeDasharray="3 3"
            stroke="var(--ll-chart-grid)"
            vertical={false}
          />
          <XAxis
            dataKey="date"
            tick={{ fill: 'var(--ll-chart-text)', fontSize: 11, fontFamily: 'JetBrains Mono' }}
            axisLine={{ stroke: 'var(--ll-chart-grid)' }}
            tickLine={false}
          />
          <YAxis
            tick={{ fill: 'var(--ll-chart-text)', fontSize: 11, fontFamily: 'JetBrains Mono' }}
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
              backgroundColor: 'var(--ll-surface)',
              borderColor: 'var(--ll-outline-variant)',
              borderRadius: '10px',
              color: 'var(--ll-on-surface)',
              fontSize: '12px',
            }}
            formatter={(val, name) => [
              formatMoney(Number(val ?? 0), 'INR'),
              name === 'invoiced' ? 'Invoiced (INR)' : 'Bank Credits (INR)',
            ]}
          />
          <Area
            type="monotone"
            dataKey="invoiced"
            stroke="#3B82F6"
            strokeWidth={2}
            fill="url(#llInvoicedFill)"
          />
          <Area
            type="monotone"
            dataKey="receipts"
            stroke="#10B981"
            strokeWidth={2}
            fill="url(#llReceiptFill)"
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}
