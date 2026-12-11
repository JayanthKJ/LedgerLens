import * as React from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Check, ExternalLink, X } from 'lucide-react'
import type {
  GraphEdgeData,
  GraphNodeData,
} from '@/components/relationships/FinancialGraph3D'
import { ErrorState, LoadingState } from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Select } from '@/components/ui/input'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import type {
  BankTransactionItem,
  DiscrepancyListItem,
  PaymentMatchItem,
  RecordListItem,
  TransactionLinkItem,
} from '@/types/ledgerlens'
import { formatMoney } from '@/utils/format'

const FinancialGraph3D = React.lazy(() =>
  import('@/components/relationships/FinancialGraph3D').then((m) => ({
    default: m.FinancialGraph3D,
  })),
)

interface InspectorInfo {
  typeLabel: string
  title: string
  subtitle: string
  details: [string, string][]
  links: string[]
  ctaRoute: string
  ctaLabel: string
}

export function RelationshipExplorer() {
  const { t } = useTranslation()
  const { provider, revision, showToast } = useLedgerLens()
  const { setSceneMode } = useSceneTheme()

  React.useEffect(() => {
    setSceneMode('graph')
  }, [setSceneMode])

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [focalChain, setFocalChain] = React.useState<'focal' | 'unlinked'>(
    'focal',
  )
  const [selectedInvoiceId, setSelectedInvoiceId] = React.useState<string>('')
  const [selectedNodeId, setSelectedNodeId] = React.useState<string>('inv')

  const [records, setRecords] = React.useState<RecordListItem[]>([])
  const [links, setLinks] = React.useState<TransactionLinkItem[]>([])
  const [matches, setMatches] = React.useState<PaymentMatchItem[]>([])
  const [transactions, setTransactions] = React.useState<BankTransactionItem[]>(
    [],
  )
  const [discrepancies, setDiscrepancies] = React.useState<
    DiscrepancyListItem[]
  >([])

  const loadData = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [recsRes, linksRes, matchRes, txns, discRes] = await Promise.all([
        provider.listRecords({ limit: 100 }),
        provider.listLinkSuggestions(),
        provider.listPaymentMatches({ limit: 100 }),
        provider.listBankTransactions(),
        provider.listDiscrepancies({ limit: 100 }),
      ])
      setRecords(recsRes.records)
      setLinks(linksRes.links)
      setMatches(matchRes.matches)
      setTransactions(txns)
      setDiscrepancies(discRes.discrepancies)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Failed to load financial relationships',
      )
    } finally {
      setLoading(false)
    }
  }, [provider])

  React.useEffect(() => {
    void loadData()
  }, [loadData, revision])

  const invoiceRecords = React.useMemo(
    () => records.filter((r) => r.record_type === 'invoice'),
    [records],
  )

  const graphModel = React.useMemo(() => {
    const inv =
      invoiceRecords.find((r) => r.id === selectedInvoiceId) ??
      invoiceRecords.find(
        (r) => (r.currency ?? '').trim().toUpperCase() === 'INR',
      ) ??
      invoiceRecords[0]
    const linkedPoLink = inv
      ? links.find(
          (l) =>
            l.relationship_type === 'po_to_invoice' &&
            l.target_record_id === inv.id,
        )
      : undefined
    const po =
      (linkedPoLink
        ? records.find((r) => r.id === linkedPoLink.source_record_id)
        : undefined) ??
      records.find(
        (r) =>
          r.record_type === 'purchase_order' &&
          (!inv || (r.currency ?? '').toUpperCase() === (inv.currency ?? '').toUpperCase()),
      ) ??
      records.find((r) => r.record_type === 'purchase_order')
    const linkedGrnLink = po
      ? links.find(
          (l) =>
            l.relationship_type === 'po_to_grn' &&
            l.source_record_id === po.id,
        )
      : undefined
    const grn =
      (linkedGrnLink
        ? records.find((r) => r.id === linkedGrnLink.target_record_id)
        : undefined) ?? records.find((r) => r.record_type === 'grn')
    const linkedDelLink = inv
      ? links.find(
          (l) =>
            l.relationship_type === 'invoice_to_delivery' &&
            l.source_record_id === inv.id,
        )
      : undefined
    const del =
      (linkedDelLink
        ? records.find((r) => r.id === linkedDelLink.target_record_id)
        : undefined) ?? records.find((r) => r.record_type === 'delivery_note')

    if (focalChain === 'unlinked') {
      const matchedIds = new Set(matches.map((m) => m.payment_id))
      const unlinkedTxns = transactions.filter((t) => !matchedIds.has(t.id))
      const nodes: GraphNodeData[] = unlinkedTxns.map((tx, idx) => ({
        id: `unlinked-${tx.id}`,
        category: 'Unmatched Txn',
        code: tx.external_reference ?? tx.id.slice(0, 12),
        sub: formatMoney(tx.amount, tx.currency),
        status: 'Unmatched',
        colorHex: 0x64748b,
        badgeToneClass:
          'bg-surface-container text-on-surface-variant border-outline-variant',
        pos: [idx * 2.8 - 1.0, 0.2, 0.0],
        shape: 'cyl',
      }))
      return {
        nodes,
        edges: [] as GraphEdgeData[],
        po,
        grn,
        inv,
        del,
        invMatches: [] as PaymentMatchItem[],
        unlinkedTxns,
      }
    }

    const nodes: GraphNodeData[] = []
    const edges: GraphEdgeData[] = []

    if (po) {
      nodes.push({
        id: 'po',
        category: 'Purchase Order',
        code: po.record_number ?? po.id.slice(0, 10),
        sub: formatMoney(po.total_amount, po.currency ?? 'INR'),
        status: po.extraction_status,
        colorHex: 0x6366f1,
        badgeToneClass: 'bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border-indigo-500/35',
        pos: [0.0, 2.7, 0.0],
        shape: 'box',
      })
    }

    if (grn) {
      nodes.push({
        id: 'grn',
        category: 'GRN',
        code: grn.record_number ?? grn.id.slice(0, 10),
        sub: grn.extraction_status,
        status: grn.extraction_status,
        colorHex: grn.extraction_status === 'needs_review' ? 0xf59e0b : 0x10b981,
        badgeToneClass:
          grn.extraction_status === 'needs_review'
            ? 'bg-warning-container text-on-warning-container border-warning/35'
            : 'bg-success-container text-on-success-container border-success/35',
        pos: [-3.0, 0.5, 1.3],
        shape: 'box',
      })
    }

    if (inv) {
      nodes.push({
        id: 'inv',
        category: 'Invoice',
        code: inv.record_number ?? inv.id.slice(0, 10),
        sub: formatMoney(inv.total_amount, inv.currency ?? 'INR'),
        status: inv.extraction_status,
        colorHex: 0x22d3ee,
        badgeToneClass: 'bg-sky-500/15 dark:bg-cyan-500/15 text-blue-700 dark:text-cyan-300 border-blue-500/35 dark:border-cyan-400/35',
        pos: [2.2, 0.5, -0.8],
        shape: 'box',
      })
    }

    /* Strictly obey DATA_SCHEMA.md: PO -> GRN and PO -> Invoice only (no direct GRN -> Invoice edge) */
    const poGrnLink = links.find((l) => l.relationship_type === 'po_to_grn')
    if (po && grn && poGrnLink) {
      const scoreTxt =
        poGrnLink.confidence_score !== null &&
        poGrnLink.confidence_score !== undefined
          ? ` · ${poGrnLink.confidence_score.toFixed(2)}`
          : ''
      edges.push({
        from: 'po',
        to: 'grn',
        label: `po_to_grn${scoreTxt}`,
        colorHex: poGrnLink.status === 'rejected' ? 0xef4444 : 0x10b981,
        badgeToneClass:
          poGrnLink.status === 'rejected'
            ? 'bg-danger-container text-on-danger-container border-danger/35'
            : 'bg-success-container text-on-success-container border-success/35',
        dashed: false,
      })
    }

    const poInvLink = links.find((l) => l.relationship_type === 'po_to_invoice')
    if (po && inv && poInvLink) {
      const scoreTxt =
        poInvLink.confidence_score !== null &&
        poInvLink.confidence_score !== undefined
          ? ` · ${poInvLink.confidence_score.toFixed(2)}`
          : ''
      edges.push({
        from: 'po',
        to: 'inv',
        label: `po_to_invoice${scoreTxt}`,
        colorHex: poInvLink.status === 'rejected' ? 0xef4444 : 0x10b981,
        badgeToneClass:
          poInvLink.status === 'rejected'
            ? 'bg-danger-container text-on-danger-container border-danger/35'
            : 'bg-success-container text-on-success-container border-success/35',
        dashed: false,
      })
    }

    const invMatches = matches.filter(
      (m) => !inv || m.invoice_record_id === inv.id,
    )

    invMatches.forEach((m, idx) => {
      const tx = transactions.find((t) => t.id === m.payment_id)
      const isConfirmed = m.match_status === 'confirmed'
      const isRejected = m.match_status === 'rejected'
      const matchColor = isConfirmed
        ? 0x10b981
        : isRejected
          ? 0xef4444
          : 0xf59e0b
      const matchBadge = isConfirmed
        ? 'bg-success-container text-on-success-container border-success/35'
        : isRejected
          ? 'bg-danger-container text-on-danger-container border-danger/35'
          : 'bg-warning-container text-on-warning-container border-warning/35'

      const matchNodeId = `match-${idx}`
      const txNodeId = `tx-${idx}`
      const verNodeId = `ver-${idx}`

      const baseX = -0.3 + idx * 2.7
      const baseZ = 1.6 - idx * 0.7

      // Match Node (octahedron)
      nodes.push({
        id: matchNodeId,
        category: 'Match',
        code:
          m.confidence_score !== null && m.confidence_score !== undefined
            ? `Score ${m.confidence_score.toFixed(2)}`
            : 'Allocation',
        sub: formatMoney(m.allocated_amount, m.currency),
        status: m.match_status,
        colorHex: matchColor,
        badgeToneClass: matchBadge,
        pos: [baseX, -1.2, baseZ],
        shape: 'oct',
      })

      // Bank Txn Node (cylinder)
      nodes.push({
        id: txNodeId,
        category: 'Bank Txn',
        code: tx?.external_reference ?? m.payment_id.slice(0, 10),
        sub: formatMoney(tx?.amount ?? m.allocated_amount, m.currency),
        status: m.match_status,
        colorHex: matchColor,
        badgeToneClass: matchBadge,
        pos: [baseX - 1.1, -2.9, baseZ + 0.5],
        shape: 'cyl',
      })

      // Verification Gate Node (sphere)
      nodes.push({
        id: verNodeId,
        category: 'Verification',
        code: isConfirmed
          ? 'Approved'
          : isRejected
            ? 'Rejected'
            : 'Awaiting Human',
        sub: isConfirmed ? 'Confirmed Ledger' : 'Human Gate',
        status: m.match_status,
        colorHex: isConfirmed ? 0x10b981 : isRejected ? 0xef4444 : 0x38bdf8,
        badgeToneClass: isConfirmed
          ? 'bg-success-container text-on-success-container border-success/35'
          : isRejected
            ? 'bg-danger-container text-on-danger-container border-danger/35'
            : 'bg-info-container text-on-info-container border-info/35',
        pos: [baseX + 1.1, -2.9, baseZ - 0.5],
        shape: 'sphere',
      })

      if (inv) {
        edges.push({
          from: 'inv',
          to: matchNodeId,
          label: `Alloc ${formatMoney(m.allocated_amount, m.currency)}`,
          colorHex: matchColor,
          badgeToneClass: matchBadge,
          dashed: false,
        })
      }

      edges.push({
        from: matchNodeId,
        to: txNodeId,
        label: tx?.external_reference ?? 'Payment',
        colorHex: matchColor,
        badgeToneClass: matchBadge,
        dashed: false,
      })

      edges.push({
        from: matchNodeId,
        to: verNodeId,
        label: m.match_status,
        colorHex: isConfirmed ? 0x10b981 : isRejected ? 0xef4444 : 0x38bdf8,
        badgeToneClass: matchBadge,
        dashed: m.match_status === 'pending_review',
      })
    })

    if (del && inv) {
      nodes.push({
        id: 'del',
        category: 'Delivery Note',
        code: del.record_number ?? del.id.slice(0, 10),
        sub: formatMoney(del.total_amount, del.currency ?? 'INR'),
        status: del.extraction_status,
        colorHex: 0xa78bfa,
        badgeToneClass: 'bg-violet-500/15 text-violet-300 border-violet-400/35',
        pos: [4.5, -1.2, -1.6],
        shape: 'box',
      })
      edges.push({
        from: 'inv',
        to: 'del',
        label: 'invoice_to_delivery',
        colorHex: 0x10b981,
        badgeToneClass:
          'bg-success-container text-on-success-container border-success/35',
        dashed: false,
      })
    } else if (inv) {
      const missingDisc = discrepancies.find(
        (d) => d.discrepancy_type === 'missing_document' && d.status === 'open',
      )
      if (missingDisc) {
        nodes.push({
          id: 'del',
          category: 'Missing',
          code: 'Delivery Note',
          sub: 'Not uploaded',
          status: 'Missing',
          colorHex: 0xef4444,
          badgeToneClass:
            'bg-danger-container text-on-danger-container border-danger/35',
          pos: [4.5, -1.2, -1.6],
          shape: 'wire',
        })
        edges.push({
          from: 'inv',
          to: 'del',
          label: 'missing_document',
          colorHex: 0xef4444,
          badgeToneClass:
            'bg-danger-container text-on-danger-container border-danger/35',
          dashed: true,
        })
      }
    }

    return {
      nodes,
      edges,
      po,
      grn,
      inv,
      del,
      invMatches,
      unlinkedTxns: [] as BankTransactionItem[],
    }
  }, [focalChain, selectedInvoiceId, invoiceRecords, records, links, matches, transactions, discrepancies])

  React.useEffect(() => {
    if (
      graphModel.nodes.length > 0 &&
      !graphModel.nodes.some((n) => n.id === selectedNodeId)
    ) {
      setSelectedNodeId(graphModel.nodes[0].id)
    }
  }, [graphModel.nodes, selectedNodeId])

  const inspector: InspectorInfo = React.useMemo(() => {
    if (selectedNodeId === 'po' && graphModel.po) {
      return {
        typeLabel: 'PURCHASE ORDER',
        title: graphModel.po.record_number ?? graphModel.po.id,
        subtitle: `Status: ${graphModel.po.extraction_status}`,
        details: [
          ['Counterparty', graphModel.po.party_name ?? '—'],
          [
            'Total Amount',
            formatMoney(
              graphModel.po.total_amount,
              graphModel.po.currency ?? 'INR',
            ),
          ],
          ['Issue Date', graphModel.po.issue_date ?? '—'],
        ],
        links: links
          .filter((l) => l.source_record_id === graphModel.po?.id)
          .map(
            (l) =>
              `${l.relationship_type} (${l.status}${l.confidence_score !== null && l.confidence_score !== undefined ? ` · ${l.confidence_score.toFixed(2)}` : ''})`,
          ),
        ctaRoute: `/documents/${graphModel.po.document_id}/review`,
        ctaLabel: 'Open Source Document',
      }
    }

    if (selectedNodeId === 'grn' && graphModel.grn) {
      return {
        typeLabel: 'GOODS RECEIPT NOTE',
        title: graphModel.grn.record_number ?? graphModel.grn.id,
        subtitle: `Status: ${graphModel.grn.extraction_status}`,
        details: [
          ['PO Reference', graphModel.po?.record_number ?? '—'],
          ['Currency', graphModel.grn.currency ?? 'NULL (Needs Review)'],
          ['Issue Date', graphModel.grn.issue_date ?? '—'],
        ],
        links: links
          .filter((l) => l.target_record_id === graphModel.grn?.id)
          .map((l) => `${l.relationship_type} (${l.status})`),
        ctaRoute: `/documents/${graphModel.grn.document_id}/review`,
        ctaLabel: 'Open Source Document',
      }
    }

    if (selectedNodeId === 'del') {
      if (graphModel.del) {
        return {
          typeLabel: 'DELIVERY NOTE',
          title: graphModel.del.record_number ?? graphModel.del.id,
          subtitle: `Status: ${graphModel.del.extraction_status}`,
          details: [
            ['Linked Invoice', graphModel.inv?.record_number ?? '—'],
            ['Issue Date', graphModel.del.issue_date ?? '—'],
          ],
          links: ['invoice_to_delivery edge linked'],
          ctaRoute: `/documents/${graphModel.del.document_id}/review`,
          ctaLabel: 'Open Delivery Note',
        }
      }
      return {
        typeLabel: 'MISSING DOCUMENT',
        title: 'Delivery Note',
        subtitle: 'Open Discrepancy: missing_document',
        details: [
          ['Expected Link', 'invoice_to_delivery'],
          ['Related Invoice', graphModel.inv?.record_number ?? '—'],
          ['Status', 'Open Discrepancy'],
        ],
        links: ['Upload a delivery note in Documents to resolve this gap.'],
        ctaRoute: '/documents',
        ctaLabel: 'Upload Delivery Note',
      }
    }

    if (selectedNodeId.startsWith('match-')) {
      const idx = Number(selectedNodeId.replace('match-', ''))
      const m = graphModel.invMatches[idx]
      return {
        typeLabel: 'PAYMENT MATCH NODE',
        title: m ? `Match ${m.id.slice(0, 8)}` : 'Match',
        subtitle: `Status: ${m?.match_status ?? '—'}`,
        details: [
          [
            'Allocated Amount',
            formatMoney(m?.allocated_amount, m?.currency ?? 'INR'),
          ],
          [
            'Confidence Score',
            m?.confidence_score !== null && m?.confidence_score !== undefined
              ? m.confidence_score.toFixed(2)
              : 'Not scored',
          ],
          ['Invoice', graphModel.inv?.record_number ?? '—'],
        ],
        links: m?.match_reasons ?? [],
        ctaRoute: '/reconciliation',
        ctaLabel: 'Review in Reconciliation',
      }
    }

    if (selectedNodeId.startsWith('ver-')) {
      const idx = Number(selectedNodeId.replace('ver-', ''))
      const m = graphModel.invMatches[idx]
      return {
        typeLabel: 'HUMAN VERIFICATION GATE',
        title:
          m?.match_status === 'confirmed'
            ? 'Verified & Confirmed'
            : m?.match_status === 'rejected'
              ? 'Rejected by Reviewer'
              : 'Pending Human Verification',
        subtitle: `Match ID: ${m?.id.slice(0, 8) ?? '—'}`,
        details: [
          ['Verification State', m?.match_status ?? '—'],
          [
            'Impact on Balance',
            m?.match_status === 'confirmed'
              ? 'Applied to Confirmed Paid'
              : 'Excluded until approved',
          ],
        ],
        links: m?.match_reasons ?? [],
        ctaRoute: '/reconciliation',
        ctaLabel: 'Open Verification Queue',
      }
    }

    if (selectedNodeId.startsWith('tx-')) {
      const idx = Number(selectedNodeId.replace('tx-', ''))
      const m = graphModel.invMatches[idx]
      const tx = m ? transactions.find((t) => t.id === m.payment_id) : undefined
      return {
        typeLabel: 'BANK TRANSACTION',
        title: tx?.external_reference ?? m?.payment_id ?? 'Payment',
        subtitle: `Source: ${tx?.source_file_name ?? 'Bank Statement'} · Row ${tx?.source_row_number ?? idx + 1}`,
        details: [
          [
            'Amount',
            formatMoney(
              tx?.amount ?? m?.allocated_amount,
              m?.currency ?? 'INR',
            ),
          ],
          ['Date', tx?.transaction_date ?? '—'],
          ['Reference', tx?.reference_text ?? '—'],
          ['Match Status', m?.match_status ?? '—'],
        ],
        links: m?.match_reasons ?? [],
        ctaRoute: '/reconciliation',
        ctaLabel: 'Open Reconciliation Workspace',
      }
    }

    if (selectedNodeId.startsWith('unlinked-')) {
      const payId = selectedNodeId.replace('unlinked-', '')
      const tx = transactions.find((t) => t.id === payId)
      return {
        typeLabel: 'UNMATCHED BANK TRANSACTION',
        title: tx?.external_reference ?? payId,
        subtitle: `Source: ${tx?.source_file_name ?? 'Bank Statement'} · Row ${tx?.source_row_number ?? '—'}`,
        details: [
          ['Sender', tx?.sender_name ?? '—'],
          ['Amount', formatMoney(tx?.amount, tx?.currency ?? 'INR')],
          ['Reference', tx?.reference_text ?? '—'],
        ],
        links: ['No candidate invoice matched.'],
        ctaRoute: '/transactions',
        ctaLabel: 'Inspect Bank Ledger',
      }
    }

    const inv = graphModel.inv
    return {
      typeLabel: 'INVOICE RECORD',
      title: inv?.record_number ?? 'Invoice',
      subtitle: `Status: ${inv?.extraction_status ?? '—'}`,
      details: [
        ['Counterparty', inv?.party_name ?? '—'],
        ['Total Amount', formatMoney(inv?.total_amount, inv?.currency ?? 'INR')],
        ['Issue Date', inv?.issue_date ?? '—'],
      ],
      links: links
        .filter(
          (l) => l.source_record_id === inv?.id || l.target_record_id === inv?.id,
        )
        .map(
          (l) =>
            `${l.relationship_type} (${l.status}${l.confidence_score !== null && l.confidence_score !== undefined ? ` · ${l.confidence_score.toFixed(2)}` : ''})`,
        ),
      ctaRoute: inv ? `/documents/${inv.document_id}/review` : '/documents',
      ctaLabel: 'Open Source Document',
    }
  }, [selectedNodeId, graphModel, links, transactions])

  const suggestedLinks = links.filter(
    (l) => l.status === 'suggested' || l.status === 'pending_review',
  )

  const handleLinkDecision = async (
    linkId: string,
    status: 'confirmed' | 'rejected',
  ) => {
    try {
      await provider.reviewLink(linkId, {
        status,
        notes: `Reviewed in Relationship Explorer (${status}).`,
      })
      showToast(`Record link ${status}.`)
      await loadData()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update link')
    }
  }

  const subBar = (
    <>
      <div className="flex flex-wrap items-center gap-gutter-sm">
        <label
          htmlFor="focal-record"
          className="font-label text-label-lg text-on-surface"
        >
          {t('relationships.focalChain')}:
        </label>
        <Select
          id="focal-record"
          value={focalChain}
          onChange={(e) =>
            setFocalChain(e.target.value as 'focal' | 'unlinked')
          }
          className="font-mono text-mono-sm"
        >
          <option value="focal">
            {graphModel.po?.record_number ?? 'PO'} ↔{' '}
            {graphModel.inv?.record_number ?? 'Invoice'}
          </option>
          <option value="unlinked">{t('relationships.unlinkedView')}</option>
        </Select>
        {focalChain === 'focal' && invoiceRecords.length > 1 ? (
          <Select
            aria-label={t('relationships.selectInvoice')}
            value={graphModel.inv?.id ?? ''}
            onChange={(e) => setSelectedInvoiceId(e.target.value)}
            className="font-mono text-mono-sm"
          >
            {invoiceRecords.map((r) => (
              <option key={r.id} value={r.id}>
                {r.record_number ?? r.id.slice(0, 8)} ({r.currency ?? 'NULL'})
              </option>
            ))}
          </Select>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center gap-gutter-md text-label-sm font-label">
        <span className="inline-flex items-center gap-gutter-xs text-success">
          <span className="w-4 h-0.5 bg-success inline-block" /> {t('status.confirmed')}
        </span>
        <span className="inline-flex items-center gap-gutter-xs text-warning">
          <span className="w-4 h-0.5 bg-warning inline-block" /> {t('status.pending_review')}
        </span>
        <span className="inline-flex items-center gap-gutter-xs text-danger">
          <span className="w-4 h-0.5 border-t-2 border-dashed border-danger inline-block" />{' '}
          {t('status.missing')}
        </span>
      </div>
    </>
  )

  return (
    <AppShell
      title={t('relationships.title')}
      breadcrumb={t('relationships.breadcrumb')}
      subBar={subBar}
    >
      {loading ? (
        <LoadingState label={t('common.loading')} />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
          <Card className="lg:col-span-8 p-gutter-lg">
            <React.Suspense
              fallback={<LoadingState compact label="Initializing 3D WebGL graph..." />}
            >
              <FinancialGraph3D
                nodes={graphModel.nodes}
                edges={graphModel.edges}
                selectedId={selectedNodeId}
                onSelectNode={setSelectedNodeId}
              />
            </React.Suspense>
          </Card>

          <div className="lg:col-span-4 flex flex-col gap-gutter-lg">
            <Card className="p-gutter-lg flex flex-col gap-gutter-md">
              <div className="border-b border-outline-variant pb-gutter-sm">
                <span className="font-mono text-[11px] uppercase tracking-wider text-primary">
                  {inspector.typeLabel}
                </span>
                <h2 className="font-mono text-headline-md text-on-surface">
                  {inspector.title}
                </h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  {inspector.subtitle}
                </p>
              </div>

              <div className="flex flex-col gap-gutter-sm text-body-sm">
                {inspector.details.map(([k, v]) => (
                  <div
                    key={k}
                    className="flex justify-between py-gutter-xs border-b border-outline-variant gap-gutter-sm"
                  >
                    <span className="text-on-surface-variant">{k}</span>
                    <span className="font-label text-on-surface text-right tabular-nums">
                      {v}
                    </span>
                  </div>
                ))}
              </div>

              <div className="bg-surface-container-low/70 border border-outline-variant rounded-lg p-gutter-sm flex flex-col gap-gutter-xs">
                <span className="font-label text-label-lg text-on-surface">
                  Connected Evidence
                </span>
                {inspector.links.length > 0 ? (
                  <ul className="flex flex-col gap-gutter-xs text-body-sm text-on-surface-variant">
                    {inspector.links.map((item, idx) => (
                      <li key={idx}>• {item}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="font-body text-xs text-on-surface-variant">
                    No link records attached to this node yet.
                  </p>
                )}
              </div>

              <Link to={inspector.ctaRoute}>
                <Button className="w-full">
                  <ExternalLink className="w-4 h-4" aria-hidden="true" />
                  <span>{inspector.ctaLabel}</span>
                </Button>
              </Link>
            </Card>

            {suggestedLinks.length > 0 ? (
              <Card className="p-gutter-lg flex flex-col gap-gutter-sm">
                <h3 className="font-title text-title-md text-on-surface">
                  Suggested Record Links ({suggestedLinks.length})
                </h3>
                {suggestedLinks.map((lnk) => (
                  <div
                    key={lnk.id}
                    className="border border-outline-variant rounded-lg p-gutter-sm bg-surface-container-low/70 flex flex-col gap-gutter-xs"
                  >
                    <span className="font-mono text-mono-sm text-primary">
                      {lnk.relationship_type}
                      {lnk.confidence_score !== null &&
                      lnk.confidence_score !== undefined
                        ? ` · ${lnk.confidence_score.toFixed(2)}`
                        : ''}
                    </span>
                    <p className="font-body text-body-sm text-on-surface-variant">
                      {lnk.match_reasons.join('; ')}
                    </p>
                    <div className="flex justify-end gap-gutter-xs pt-gutter-xs">
                      <Button
                        size="sm"
                        variant="danger"
                        onClick={() => void handleLinkDecision(lnk.id, 'rejected')}
                      >
                        <X className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>{t('common.reject')}</span>
                      </Button>
                      <Button
                        size="sm"
                        variant="emerald"
                        onClick={() => void handleLinkDecision(lnk.id, 'confirmed')}
                      >
                        <Check className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>{t('common.approve')}</span>
                      </Button>
                    </div>
                  </div>
                ))}
              </Card>
            ) : null}
          </div>
        </div>
      )}
    </AppShell>
  )
}
