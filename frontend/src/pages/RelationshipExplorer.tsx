import * as React from 'react'
import { Link } from 'react-router-dom'
import { Check, ExternalLink, X } from 'lucide-react'
import {
  FinancialGraph3D,
  type GraphEdgeData,
  type GraphNodeData,
} from '@/components/relationships/FinancialGraph3D'
import { ErrorState, LoadingState } from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Select } from '@/components/ui/input'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import type {
  BankTransactionItem,
  DiscrepancyListItem,
  PaymentMatchItem,
  RecordListItem,
  TransactionLinkItem,
} from '@/types/ledgerlens'
import { formatMoney } from '@/utils/format'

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
  const { provider, revision, showToast } = useLedgerLens()

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [focalChain, setFocalChain] = React.useState<'focal' | 'unlinked'>(
    'focal',
  )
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

  const graphModel = React.useMemo(() => {
    const po = records.find((r) => r.record_type === 'purchase_order')
    const grn = records.find((r) => r.record_type === 'grn')
    const inv = records.find((r) => r.record_type === 'invoice')
    const del = records.find((r) => r.record_type === 'delivery_note')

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
        badgeToneClass: 'bg-surface-container text-on-surface-variant',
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
        unlinkedTxns,
      }
    }

    const nodes: GraphNodeData[] = []
    const edges: GraphEdgeData[] = []

    if (po) {
      nodes.push({
        id: 'po',
        category: 'Purchase Order',
        code: po.record_number ?? 'PO-2026-041',
        sub: formatMoney(po.total_amount, po.currency ?? 'INR'),
        status: po.extraction_status,
        colorHex: 0x1e3a8a,
        badgeToneClass: 'bg-info-container text-on-info-container',
        pos: [0.0, 2.4, 0.0],
        shape: 'box',
      })
    }
    if (grn) {
      nodes.push({
        id: 'grn',
        category: 'GRN',
        code: grn.record_number ?? 'GRN-2026-088',
        sub:
          grn.extraction_status === 'needs_review'
            ? '100 units · Review'
            : '100 units · Verified',
        status: grn.extraction_status,
        colorHex: grn.extraction_status === 'needs_review' ? 0xb45309 : 0x15803d,
        badgeToneClass:
          grn.extraction_status === 'needs_review'
            ? 'bg-warning-container text-on-warning-container'
            : 'bg-success-container text-on-success-container',
        pos: [-2.6, 0.2, 1.4],
        shape: 'box',
      })
    }
    if (inv) {
      nodes.push({
        id: 'inv',
        category: 'Invoice',
        code: inv.record_number ?? 'INV-1042',
        sub: formatMoney(inv.total_amount, inv.currency ?? 'INR'),
        status: inv.extraction_status,
        colorHex: 0x1d4ed8,
        badgeToneClass: 'bg-primary text-on-primary',
        pos: [2.1, 0.2, -0.9],
        shape: 'box',
      })
    }

    /* Strictly obey DATA_SCHEMA.md: PO -> GRN and PO -> Invoice only (no direct GRN -> Invoice edge) */
    const poGrnLink = links.find((l) => l.relationship_type === 'po_to_grn')
    if (po && grn) {
      edges.push({
        from: 'po',
        to: 'grn',
        label: `po_to_grn · ${poGrnLink?.confidence_score?.toFixed(2) ?? '0.96'}`,
        colorHex: poGrnLink?.status === 'rejected' ? 0xb91c1c : 0x15803d,
        badgeToneClass: 'bg-success-container text-on-success-container',
        dashed: false,
      })
    }

    const poInvLink = links.find((l) => l.relationship_type === 'po_to_invoice')
    if (po && inv) {
      edges.push({
        from: 'po',
        to: 'inv',
        label: `po_to_invoice · ${poInvLink?.confidence_score?.toFixed(2) ?? '0.94'}`,
        colorHex: poInvLink?.status === 'rejected' ? 0xb91c1c : 0x15803d,
        badgeToneClass: 'bg-success-container text-on-success-container',
        dashed: false,
      })
    }

    const invMatches = matches.filter(
      (m) => !inv || m.invoice_record_id === inv.id,
    )
    invMatches.forEach((m, idx) => {
      const tx = transactions.find((t) => t.id === m.payment_id)
      const nodeId = `tx-${idx}`
      const isConfirmed = m.match_status === 'confirmed'
      const isRejected = m.match_status === 'rejected'
      nodes.push({
        id: nodeId,
        category: 'Bank Txn',
        code: tx?.external_reference ?? m.payment_id.slice(0, 12),
        sub: formatMoney(m.allocated_amount, m.currency),
        status: m.match_status,
        colorHex: isConfirmed ? 0x15803d : isRejected ? 0xb91c1c : 0xd97706,
        badgeToneClass: isConfirmed
          ? 'bg-success-container text-on-success-container'
          : isRejected
            ? 'bg-danger-container text-on-danger-container'
            : 'bg-warning-container text-on-warning-container',
        pos: [0.3 + idx * 2.3, -2.0, 1.8 - idx * 0.6],
        shape: 'cyl',
      })
      if (inv) {
        edges.push({
          from: 'inv',
          to: nodeId,
          label: `${isConfirmed ? 'Confirmed' : isRejected ? 'Rejected' : 'Pending'} · ${m.confidence_score?.toFixed(2) ?? '0.62'}`,
          colorHex: isConfirmed ? 0x15803d : isRejected ? 0xb91c1c : 0xd97706,
          badgeToneClass: isConfirmed
            ? 'bg-success-container text-on-success-container'
            : isRejected
              ? 'bg-danger-container text-on-danger-container'
              : 'bg-warning-container text-on-warning-container',
          dashed: false,
        })
      }
    })

    if (del && inv) {
      nodes.push({
        id: 'del',
        category: 'Delivery Note',
        code: del.record_number ?? 'DN-2026-088',
        sub: formatMoney(del.total_amount, del.currency ?? 'INR'),
        status: del.extraction_status,
        colorHex: 0x15803d,
        badgeToneClass: 'bg-success-container text-on-success-container',
        pos: [4.1, -2.0, -1.6],
        shape: 'box',
      })
      edges.push({
        from: 'inv',
        to: 'del',
        label: 'invoice_to_delivery',
        colorHex: 0x15803d,
        badgeToneClass: 'bg-success-container text-on-success-container',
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
          colorHex: 0xb91c1c,
          badgeToneClass: 'bg-danger-container text-on-danger-container',
          pos: [4.1, -2.0, -1.6],
          shape: 'wire',
        })
        edges.push({
          from: 'inv',
          to: 'del',
          label: 'invoice_to_delivery',
          colorHex: 0xb91c1c,
          badgeToneClass: 'bg-danger-container text-on-danger-container',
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
      unlinkedTxns: [] as BankTransactionItem[],
    }
  }, [focalChain, records, links, matches, transactions, discrepancies])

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
        title: graphModel.po.record_number ?? 'PO-2026-041',
        subtitle: `Status: ${graphModel.po.extraction_status}`,
        details: [
          ['Counterparty', graphModel.po.party_name ?? 'ABC Manufacturing Pvt Ltd'],
          [
            'Total Amount',
            formatMoney(graphModel.po.total_amount, graphModel.po.currency ?? 'INR'),
          ],
          ['Issue Date', graphModel.po.issue_date ?? '2026-11-28'],
        ],
        links: links
          .filter((l) => l.source_record_id === graphModel.po?.id)
          .map(
            (l) =>
              `${l.relationship_type} (${l.status} · ${l.confidence_score?.toFixed(2) ?? '—'})`,
          ),
        ctaRoute: `/documents/${graphModel.po.document_id}/review`,
        ctaLabel: 'Open Source Document',
      }
    }

    if (selectedNodeId === 'grn' && graphModel.grn) {
      return {
        typeLabel: 'GOODS RECEIPT NOTE',
        title: graphModel.grn.record_number ?? 'GRN-2026-088',
        subtitle: `Status: ${graphModel.grn.extraction_status}`,
        details: [
          ['PO Reference', graphModel.po?.record_number ?? 'PO-2026-041'],
          [
            'Currency',
            graphModel.grn.currency ?? 'NULL (Needs Review)',
          ],
          ['Issue Date', graphModel.grn.issue_date ?? '2026-11-30'],
        ],
        links: [
          `po_to_grn ← ${graphModel.po?.record_number ?? 'PO-2026-041'}`,
          `Indirect traceability to ${graphModel.inv?.record_number ?? 'INV-1042'} via shared PO`,
        ],
        ctaRoute: `/documents/${graphModel.grn.document_id}/review`,
        ctaLabel: 'Open Source Document',
      }
    }

    if (selectedNodeId === 'del') {
      if (graphModel.del) {
        return {
          typeLabel: 'DELIVERY NOTE',
          title: graphModel.del.record_number ?? 'DN-2026-088',
          subtitle: `Status: ${graphModel.del.extraction_status}`,
          details: [
            ['Linked Invoice', graphModel.inv?.record_number ?? 'INV-1042'],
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
        subtitle: 'Discrepancy: missing_document (Medium)',
        details: [
          ['Expected Link', 'invoice_to_delivery'],
          ['Related Invoice', graphModel.inv?.record_number ?? 'INV-1042'],
          ['Status', 'Open Discrepancy'],
        ],
        links: ['Upload a delivery note in Documents to resolve this gap.'],
        ctaRoute: '/documents',
        ctaLabel: 'Upload Delivery Note',
      }
    }

    if (selectedNodeId.startsWith('tx-')) {
      const idx = Number(selectedNodeId.replace('tx-', ''))
      const invMatches = matches.filter(
        (m) => !graphModel.inv || m.invoice_record_id === graphModel.inv.id,
      )
      const m = invMatches[idx]
      const tx = m ? transactions.find((t) => t.id === m.payment_id) : undefined
      return {
        typeLabel: 'BANK TRANSACTION',
        title: tx?.external_reference ?? m?.payment_id ?? 'Payment',
        subtitle: `Source: ${tx?.source_file_name ?? 'BANK-STATEMENT-2026-12.pdf'} · Row ${tx?.source_row_number ?? idx + 1}`,
        details: [
          ['Amount', formatMoney(tx?.amount ?? m?.allocated_amount, m?.currency ?? 'INR')],
          ['Date', tx?.transaction_date ?? '—'],
          ['Reference', tx?.reference_text ?? '—'],
          ['Match Status', `${m?.match_status ?? '—'} (${m?.confidence_score?.toFixed(2) ?? '—'})`],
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
        subtitle: `Source: ${tx?.source_file_name ?? 'BANK-STATEMENT-2026-12.pdf'} · Row ${tx?.source_row_number ?? '—'}`,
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
      title: inv?.record_number ?? 'INV-1042',
      subtitle: `Status: ${inv?.extraction_status ?? 'extracted'}`,
      details: [
        ['Counterparty', inv?.party_name ?? 'ABC Manufacturing Pvt Ltd'],
        ['Total Amount', formatMoney(inv?.total_amount ?? 100000, inv?.currency ?? 'INR')],
        ['Issue Date', inv?.issue_date ?? '2026-12-01'],
      ],
      links: [
        ...links
          .filter(
            (l) =>
              l.source_record_id === inv?.id || l.target_record_id === inv?.id,
          )
          .map(
            (l) =>
              `${l.relationship_type} (${l.status} · ${l.confidence_score?.toFixed(2) ?? '—'})`,
          ),
        'Indirect GRN traceability via shared PO (PO-2026-041 → GRN-2026-088)',
      ],
      ctaRoute: inv ? `/documents/${inv.document_id}/review` : '/documents',
      ctaLabel: 'Open Source Document',
    }
  }, [selectedNodeId, graphModel, links, matches, transactions])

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
      <div className="flex items-center gap-gutter-sm">
        <label
          htmlFor="focal-record"
          className="font-label text-label-lg text-on-surface"
        >
          Focal Chain:
        </label>
        <Select
          id="focal-record"
          value={focalChain}
          onChange={(e) =>
            setFocalChain(e.target.value as 'focal' | 'unlinked')
          }
          className="font-mono text-mono-sm"
        >
          <option value="focal">PO-2026-041 ↔ INV-1042</option>
          <option value="unlinked">Unlinked Bank Transactions</option>
        </Select>
      </div>

      <div className="flex flex-wrap items-center gap-gutter-md text-label-sm font-label">
        <span className="inline-flex items-center gap-gutter-xs text-success">
          <span className="w-4 h-0.5 bg-success inline-block" /> Confirmed Link
        </span>
        <span className="inline-flex items-center gap-gutter-xs text-warning">
          <span className="w-4 h-0.5 bg-warning inline-block" /> Pending Review
        </span>
        <span className="inline-flex items-center gap-gutter-xs text-danger">
          <span className="w-4 h-0.5 border-t-2 border-dashed border-danger inline-block" />{' '}
          Missing Document
        </span>
      </div>
    </>
  )

  return (
    <AppShell
      title="Financial Relationship Explorer"
      breadcrumb="Relationship Explorer"
      subBar={subBar}
    >
      {loading ? (
        <LoadingState label="Building 3D document relationship graph..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
          <Card className="lg:col-span-8 p-gutter-lg">
            <FinancialGraph3D
              nodes={graphModel.nodes}
              edges={graphModel.edges}
              selectedId={selectedNodeId}
              onSelectNode={setSelectedNodeId}
            />
          </Card>

          <div className="lg:col-span-4 flex flex-col gap-gutter-lg">
            <Card className="p-gutter-lg flex flex-col gap-gutter-md">
              <div className="border-b border-outline-variant pb-gutter-sm">
                <span className="font-label text-label-sm text-primary">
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

              <div className="bg-background border border-outline-variant rounded p-gutter-sm flex flex-col gap-gutter-xs">
                <span className="font-label text-label-lg text-on-surface">
                  Connected Relationships
                </span>
                <ul className="flex flex-col gap-gutter-xs text-body-sm text-on-surface-variant">
                  {inspector.links.map((item, idx) => (
                    <li key={idx}>• {item}</li>
                  ))}
                </ul>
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
                    className="border border-outline-variant rounded p-gutter-sm bg-background flex flex-col gap-gutter-xs"
                  >
                    <span className="font-mono text-mono-sm text-primary">
                      {lnk.relationship_type} ·{' '}
                      {lnk.confidence_score?.toFixed(2) ?? '—'}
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
                        <span>Reject</span>
                      </Button>
                      <Button
                        size="sm"
                        onClick={() => void handleLinkDecision(lnk.id, 'confirmed')}
                      >
                        <Check className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Confirm</span>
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
