import * as React from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Flag,
  GitFork,
  ShieldCheck,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { getDocTypeTheme } from '@/components/common/MotionPrimitives'
import { StatusBadge } from '@/components/common/StatusBadge'
import { ErrorState, LoadingState } from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { useSceneTheme } from '@/hooks/useSceneTheme'
import { cn } from '@/lib/utils'
import type {
  BankStatementExtractedData,
  DeliveryNoteExtractedData,
  DocumentDetailResponse,
  DocumentExtractionResponse,
  DocumentListItem,
  ExtractedData,
  GRNExtractedData,
  InvoiceExtractedData,
  PaymentAdviceExtractedData,
  PurchaseOrderExtractedData,
  RecordDetailResponse,
  UnknownDocumentExtractedData,
} from '@/types/ledgerlens'
import { formatDateIso, formatMoney, humanizeDocumentType } from '@/utils/format'

interface FormFields {
  record_number: string
  purchase_order_reference: string
  buyer_name: string
  seller_name: string
  issue_date: string
  due_date: string
  currency: string
  total_amount: string
  delivery_terms: string
  tax_information: string
}

type FieldDef = {
  key: keyof FormFields
  label: string
  mono: boolean
}

const FIELDS_BY_RECORD_TYPE: Record<string, FieldDef[]> = {
  purchase_order: [
    { key: 'record_number', label: 'PO Number', mono: true },
    { key: 'issue_date', label: 'PO Date', mono: true },
    { key: 'buyer_name', label: 'Buyer', mono: false },
    { key: 'seller_name', label: 'Seller', mono: false },
    { key: 'currency', label: 'Currency', mono: true },
    { key: 'total_amount', label: 'Total Amount', mono: true },
    { key: 'tax_information', label: 'Tax Information', mono: false },
    { key: 'delivery_terms', label: 'Delivery Terms', mono: false },
  ],
  grn: [
    { key: 'record_number', label: 'GRN Number', mono: true },
    { key: 'purchase_order_reference', label: 'Associated PO Reference', mono: true },
    { key: 'seller_name', label: 'Supplier', mono: false },
    { key: 'buyer_name', label: 'Receiving Party', mono: false },
    { key: 'issue_date', label: 'Receipt Date', mono: true },
    { key: 'currency', label: 'Currency (if printed)', mono: true },
  ],
  delivery_note: [
    { key: 'record_number', label: 'Delivery Note Number', mono: true },
    { key: 'purchase_order_reference', label: 'PO Reference', mono: true },
    { key: 'seller_name', label: 'Supplier', mono: false },
    { key: 'buyer_name', label: 'Recipient', mono: false },
    { key: 'issue_date', label: 'Delivery Date', mono: true },
  ],
  invoice: [
    { key: 'record_number', label: 'Invoice Number', mono: true },
    { key: 'purchase_order_reference', label: 'PO Reference', mono: true },
    { key: 'buyer_name', label: 'Buyer', mono: false },
    { key: 'seller_name', label: 'Seller', mono: false },
    { key: 'issue_date', label: 'Invoice Date', mono: true },
    { key: 'due_date', label: 'Due Date', mono: true },
    { key: 'currency', label: 'Currency', mono: true },
    { key: 'total_amount', label: 'Total Amount', mono: true },
  ],
}

export function ExtractionReview() {
  const { documentId } = useParams<{ documentId: string }>()
  const navigate = useNavigate()
  const { provider, settings, revision, refreshBadges, showToast } =
    useLedgerLens()
  const { setSceneMode } = useSceneTheme()

  React.useEffect(() => {
    setSceneMode('documents')
  }, [setSceneMode])

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [allDocs, setAllDocs] = React.useState<DocumentListItem[]>([])
  const [doc, setDoc] = React.useState<DocumentDetailResponse | null>(null)
  const [extraction, setExtraction] =
    React.useState<DocumentExtractionResponse | null>(null)
  const [record, setRecord] = React.useState<RecordDetailResponse | null>(null)

  const [zoomPct, setZoomPct] = React.useState(100)
  const [previewFailed, setPreviewFailed] = React.useState(false)
  const [isEditing, setIsEditing] = React.useState(false)
  const [saving, setSaving] = React.useState(false)
  const [form, setForm] = React.useState<FormFields>({
    record_number: '',
    purchase_order_reference: '',
    buyer_name: '',
    seller_name: '',
    issue_date: '',
    due_date: '',
    currency: '',
    total_amount: '',
    delivery_terms: '',
    tax_information: '',
  })

  const loadData = React.useCallback(
    async (silent = false) => {
      if (!silent) {
        setLoading(true)
        setError(null)
      }
      try {
        const docsRes = await provider.listDocuments({ limit: 100 })
        setAllDocs(docsRes.documents)

        const targetId = documentId ?? docsRes.documents[0]?.id
        if (!targetId) {
          setDoc(null)
          return
        }

        const docRes = await provider.getDocument(targetId)
        setDoc(docRes)

        if (
          docRes.processing_status === 'uploaded' ||
          docRes.processing_status === 'queued' ||
          docRes.processing_status === 'processing'
        ) {
          setExtraction(null)
          setRecord(null)
          return
        }

        const extRes = await provider.getExtraction(targetId)
        setExtraction(extRes)

        let recDetail: RecordDetailResponse | null = null
        if (docRes.record_ids.length > 0) {
          recDetail = await provider.getRecord(docRes.record_ids[0])
        }
        setRecord(recDetail)

        const src = recDetail ?? extRes.extracted_fields
        const poRef =
          (recDetail?.extraction_data?.purchase_order_reference as string) ??
          (extRes.extracted_fields?.extraction_data?.purchase_order_reference as
            | string
            | undefined) ??
          ''

        setForm({
          record_number: src?.record_number ?? '',
          purchase_order_reference: poRef,
          buyer_name: src?.buyer_name ?? '',
          seller_name: src?.seller_name ?? '',
          issue_date: src?.issue_date ?? '',
          due_date: src?.due_date ?? '',
          currency: src?.currency ?? '',
          total_amount:
            src?.total_amount !== null && src?.total_amount !== undefined
              ? src.total_amount.toFixed(2)
              : '',
          delivery_terms:
            (recDetail?.extraction_data?.delivery_terms as string | undefined) ?? '',
          tax_information:
            (recDetail?.extraction_data?.tax_information as string | undefined) ??
            (recDetail?.extraction_data?.tax_details as string | undefined) ??
            '',
        })
        setIsEditing(false)
      } catch (err) {
        if (!silent) {
          setError(
            err instanceof Error ? err.message : 'Failed to load extraction review',
          )
        }
      } finally {
        if (!silent) {
          setLoading(false)
        }
      }
    },
    [provider, documentId],
  )

  React.useEffect(() => {
    setPreviewFailed(false)
  }, [documentId, doc?.id])

  React.useEffect(() => {
    void loadData()
  }, [loadData, revision])

  const isDocInFlight =
    provider.mode === 'api' &&
    doc !== null &&
    (doc.processing_status === 'uploaded' ||
      doc.processing_status === 'queued' ||
      doc.processing_status === 'processing')

  React.useEffect(() => {
    if (!isDocInFlight) return
    const timer = window.setInterval(() => {
      void loadData(true)
    }, 1500)
    return () => window.clearInterval(timer)
  }, [isDocInFlight, loadData])

  const handleRetryProcessing = async () => {
    if (!doc) return
    setSaving(true)
    setError(null)
    try {
      await provider.processDocument(doc.id)
      showToast(`Queued ${doc.file_name} for processing...`)
      await loadData(true)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to trigger document processing',
      )
    } finally {
      setSaving(false)
    }
  }

  const submitUpdate = async (
    nextStatus?: 'verified' | 'needs_review',
    toastText?: string,
  ) => {
    if (!record) return
    setSaving(true)
    try {
      const corrections: Record<string, unknown> = {
        record_number: form.record_number || null,
        buyer_name: form.buyer_name || null,
        seller_name: form.seller_name || null,
        issue_date: form.issue_date || null,
        due_date: form.due_date || null,
        currency: form.currency.trim() ? form.currency.trim().toUpperCase() : null,
        total_amount: form.total_amount.trim()
          ? Number(form.total_amount)
          : null,
        purchase_order_reference: form.purchase_order_reference || null,
      }
      if (record.record_type === 'purchase_order') {
        corrections.delivery_terms = form.delivery_terms || null
        corrections.tax_information = form.tax_information || null
      }
      if (nextStatus) {
        corrections.extraction_status = nextStatus
      }
      await provider.correctRecordFields(record.id, {
        corrections,
        reviewer_name: settings.reviewerLabel.split('(')[0].trim(),
        notes: nextStatus
          ? `Status updated to ${nextStatus} via Extraction Review.`
          : 'Human field corrections saved.',
      })
      setIsEditing(false)
      showToast(toastText ?? 'Corrections saved and original evidence preserved.')
      await Promise.all([loadData(), refreshBadges()])
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save changes')
    } finally {
      setSaving(false)
    }
  }

  const correctedSet = new Set(
    (record?.extraction_data?.corrected_fields as string[] | undefined) ?? [],
  )
  const confidenceScores =
    (record?.extraction_data?.confidence_scores as
      | Record<string, number>
      | undefined) ?? {}
  const allEvidence =
    record?.field_evidence?.length
      ? record.field_evidence
      : (extraction?.field_evidence ?? [])
  const evidenceByField = new Map(allEvidence.map((ev) => [ev.field, ev]))

  const fileUrl = doc ? provider.getDocumentFileUrl(doc.id) : null
  const currentStatus =
    record?.extraction_status ?? extraction?.extraction_status ?? 'extracted'
  const typedData: ExtractedData | null = extraction?.extracted_data ?? null
  const activeSchemaType =
    typedData?.schema_type ??
    (doc?.document_type === 'payment_receipt'
      ? 'payment_advice'
      : doc?.document_type === 'other'
        ? 'unknown'
        : doc?.document_type ?? 'unknown')

  const isFinancialRecord =
    activeSchemaType === 'purchase_order' ||
    activeSchemaType === 'grn' ||
    activeSchemaType === 'invoice' ||
    activeSchemaType === 'delivery_note'
  const docTheme = getDocTypeTheme(doc?.document_type ?? 'other')

  const renderFieldOriginBadge = (fieldKey: string, value: string) => {
    if (!value.trim()) {
      return <Badge tone="warning">Missing / Null</Badge>
    }
    if (correctedSet.has(fieldKey)) {
      return <Badge tone="success">User-Corrected</Badge>
    }
    const score = confidenceScores[fieldKey]
    return (
      <Badge tone="info">
        AI{score !== undefined ? ` · ${score.toFixed(2)}` : ''}
      </Badge>
    )
  }

  const validationErrors = extraction?.validation_errors ?? []
  const candidateTypes = extraction?.candidate_types ?? []
  const clsEvidence = extraction?.classification_evidence ?? []
  const clsConfidence = extraction?.classification_confidence
  const requiresReview = extraction?.requires_review ?? currentStatus === 'needs_review'

  const renderKeyValueGrid = (
    items: Array<{ label: string; value: string | null | undefined; mono?: boolean }>,
  ) => (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
      {items.map((item) => (
        <div
          key={item.label}
          className="flex flex-col gap-gutter-xs p-gutter-sm rounded border border-outline-variant bg-background"
        >
          <span className="font-label text-label-sm text-on-surface-variant">
            {item.label}
          </span>
          <span
            className={cn(
              'text-body-sm text-on-surface',
              item.mono && 'font-mono text-mono-md tabular-nums',
              !item.value && 'text-warning',
            )}
          >
            {item.value || 'NULL'}
          </span>
        </div>
      ))}
    </div>
  )

  const renderMockLeftPreview = () => {
    if (!doc) return null

    if (activeSchemaType === 'bank_statement') {
      const bs = typedData as BankStatementExtractedData | null
      const rows = bs?.transactions ?? []
      return (
        <div
          style={{ transform: `scale(${zoomPct / 100})` }}
          className="w-full max-w-lg bg-surface border border-outline-variant rounded-sm p-gutter-lg shadow-sm flex flex-col gap-gutter-md origin-top transition-transform duration-state-change self-start"
        >
          <div className="flex items-start justify-between border-b border-outline-variant pb-gutter-sm">
            <div>
              <p className="font-headline text-headline-md text-on-surface">
                {bs?.bank_name || 'Bank Statement'}
              </p>
              <p className="font-mono text-mono-sm text-on-surface-variant">
                Account: {bs?.account_identification || 'XXXX-XXXX'}
              </p>
            </div>
            <div className="text-right">
              <p className="font-title text-title-md text-primary uppercase">
                Bank Statement
              </p>
              <p className="font-mono text-mono-sm text-on-surface-variant">
                {bs?.statement_period || doc.file_name}
              </p>
            </div>
          </div>
          <table className="w-full text-left border-collapse border border-outline-variant">
            <thead>
              <tr className="bg-surface-container-low border-b border-outline-variant">
                <th className="px-gutter-sm py-gutter-xs font-label text-label-sm">Date</th>
                <th className="px-gutter-sm py-gutter-xs font-label text-label-sm">Description</th>
                <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-right">Amount</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i} className="border-b border-outline-variant/60">
                  <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm">
                    {r.transaction_date ?? '—'}
                  </td>
                  <td className="px-gutter-sm py-gutter-xs font-body text-body-sm">
                    {r.description ?? r.transaction_reference ?? '—'}
                  </td>
                  <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">
                    {r.credit_amount
                      ? `+${r.credit_amount}`
                      : r.debit_amount
                        ? `-${r.debit_amount}`
                        : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    }

    if (activeSchemaType === 'payment_advice') {
      const pa = typedData as PaymentAdviceExtractedData | null
      return (
        <div
          style={{ transform: `scale(${zoomPct / 100})` }}
          className="w-full max-w-lg bg-surface border border-outline-variant rounded-sm p-gutter-lg shadow-sm flex flex-col gap-gutter-md origin-top transition-transform duration-state-change self-start"
        >
          <div className="border-b border-outline-variant pb-gutter-sm flex justify-between">
            <div>
              <p className="font-headline text-headline-md text-on-surface">
                Payment Advice
              </p>
              <p className="font-mono text-mono-sm text-on-surface-variant">
                UTR: {pa?.utr_reference || pa?.transaction_reference || '—'}
              </p>
            </div>
            <p className="font-mono text-mono-md text-primary">
              {pa?.amount ? formatMoney(pa.amount, pa.currency || 'INR') : '—'}
            </p>
          </div>
          <p className="font-body text-body-sm text-on-surface">
            Sender: {pa?.sender || '—'} → Receiver: {pa?.receiver || '—'}
          </p>
          <p className="font-mono text-mono-sm text-on-surface-variant">
            {pa?.payment_description || pa?.remittance_details || doc.file_name}
          </p>
        </div>
      )
    }

    if (activeSchemaType === 'unknown') {
      const unk = typedData as UnknownDocumentExtractedData | null
      return (
        <div
          style={{ transform: `scale(${zoomPct / 100})` }}
          className="w-full max-w-lg bg-surface border border-outline-variant rounded-sm p-gutter-lg shadow-sm flex flex-col gap-gutter-md origin-top transition-transform duration-state-change self-start"
        >
          <p className="font-title text-title-md text-warning uppercase">
            Unclassified / Review Required
          </p>
          <p className="font-body text-body-sm text-on-surface">
            {doc.file_name}
          </p>
          <p className="font-body text-body-sm text-on-surface-variant">
            {unk?.reason || 'Document did not match a supported financial document schema.'}
          </p>
        </div>
      )
    }

    const lineItems =
      record?.line_items ?? extraction?.extracted_fields?.line_items ?? []

    return (
      <div
        style={{ transform: `scale(${zoomPct / 100})` }}
        className="w-full max-w-lg bg-surface border border-outline-variant rounded-sm p-gutter-lg shadow-sm flex flex-col gap-gutter-md origin-top transition-transform duration-state-change self-start"
      >
        <div className="flex items-start justify-between border-b border-outline-variant pb-gutter-md">
          <div>
            <p className="font-headline text-headline-md text-on-surface">
              {form.seller_name || 'XYZ Components Pvt Ltd'}
            </p>
            <p className="font-mono text-mono-sm text-on-surface-variant">
              Synthetic Demo Document
            </p>
          </div>
          <div className="text-right">
            <p className="font-title text-title-md text-primary uppercase">
              {humanizeDocumentType(doc.document_type)}
            </p>
            <p className="font-mono text-mono-md text-on-surface px-gutter-xs rounded-sm bg-info-container/50">
              {form.record_number || doc.file_name}
            </p>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-gutter-md text-body-sm">
          <div>
            <p className="font-label text-label-sm text-on-surface-variant">
              {activeSchemaType === 'delivery_note' ? 'RECIPIENT' : 'BUYER / RECEIVING PARTY'}
            </p>
            <p className="font-label text-label-lg text-on-surface">
              {form.buyer_name || '—'}
            </p>
          </div>
          <div className="text-right flex flex-col gap-gutter-xs">
            <p className="font-body text-body-sm text-on-surface-variant">
              Date:{' '}
              <span className="font-mono text-mono-sm text-on-surface">
                {form.issue_date || '—'}
              </span>
            </p>
            {form.due_date && activeSchemaType === 'invoice' ? (
              <p className="font-body text-body-sm text-on-surface-variant">
                Due Date:{' '}
                <span className="font-mono text-mono-sm text-on-surface">
                  {form.due_date}
                </span>
              </p>
            ) : null}
            {form.purchase_order_reference ? (
              <p className="font-body text-body-sm text-on-surface-variant">
                PO Ref:{' '}
                <span className="font-mono text-mono-sm text-primary">
                  {form.purchase_order_reference}
                </span>
              </p>
            ) : null}
          </div>
        </div>

        <table className="w-full text-left border-collapse border border-outline-variant">
          <thead>
            <tr className="bg-surface-container-low border-b border-outline-variant">
              <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant">
                Description
              </th>
              <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">
                Qty
              </th>
              {(activeSchemaType === 'invoice' || activeSchemaType === 'purchase_order') ? (
                <>
                  <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">
                    Unit
                  </th>
                  <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">
                    Total
                  </th>
                </>
              ) : null}
            </tr>
          </thead>
          <tbody>
            {lineItems.map((li, idx) => (
              <tr key={idx}>
                <td className="px-gutter-sm py-gutter-sm font-body text-body-sm text-on-surface">
                  {li.description}
                </td>
                <td className="px-gutter-sm py-gutter-sm font-mono text-mono-sm text-right tabular-nums">
                  {li.quantity}
                </td>
                {(activeSchemaType === 'invoice' || activeSchemaType === 'purchase_order') ? (
                  <>
                    <td className="px-gutter-sm py-gutter-sm font-mono text-mono-sm text-right tabular-nums">
                      {formatMoney(li.unit_price, form.currency || 'INR', {
                        includeCurrency: false,
                      })}
                    </td>
                    <td className="px-gutter-sm py-gutter-sm font-mono text-mono-sm text-right tabular-nums">
                      {formatMoney(li.line_total, form.currency || 'INR', {
                        includeCurrency: false,
                      })}
                    </td>
                  </>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>

        {(activeSchemaType === 'invoice' || activeSchemaType === 'purchase_order') ? (
          <div className="flex justify-end border-t border-outline-variant pt-gutter-sm">
            <div className="text-right">
              <span className="font-label text-label-lg text-on-surface-variant mr-gutter-sm">
                Total Amount:
              </span>
              <span className="font-mono text-mono-md text-on-surface font-semibold tabular-nums">
                {form.currency && form.total_amount
                  ? formatMoney(form.total_amount, form.currency)
                  : 'Currency omitted on source'}
              </span>
            </div>
          </div>
        ) : null}
      </div>
    )
  }

  const renderTypedDetails = () => {
    if (!doc) return null

    if (activeSchemaType === 'bank_statement') {
      const bs = typedData as BankStatementExtractedData | null
      const rows = bs?.transactions ?? []
      return (
        <>
          {renderKeyValueGrid([
            { label: 'Bank Name', value: bs?.bank_name },
            { label: 'Account Identification (Masked)', value: bs?.account_identification, mono: true },
            { label: 'Account Holder', value: bs?.account_holder },
            { label: 'Statement Period', value: bs?.statement_period, mono: true },
            { label: 'Currency', value: bs?.currency, mono: true },
            {
              label: 'Opening Balance',
              value: bs?.opening_balance !== null && bs?.opening_balance !== undefined
                ? formatMoney(bs.opening_balance, bs.currency || 'INR')
                : null,
              mono: true,
            },
            {
              label: 'Closing Balance',
              value: bs?.closing_balance !== null && bs?.closing_balance !== undefined
                ? formatMoney(bs.closing_balance, bs.currency || 'INR')
                : null,
              mono: true,
            },
          ])}

          <div className="flex flex-col gap-gutter-xs pt-gutter-sm">
            <div className="flex items-center justify-between">
              <h3 className="font-title text-title-md text-on-surface">
                Extracted Statement Transactions ({rows.length || extraction?.bank_transactions.length || 0})
              </h3>
              <Link to="/transactions">
                <Button variant="outline" size="sm">Open Transactions Ledger</Button>
              </Link>
            </div>
            <div className="border border-outline-variant rounded overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-surface-container-low border-b border-outline-variant">
                    <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant">#</th>
                    <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant">Date</th>
                    <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant">UTR / Ref</th>
                    <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant">Description</th>
                    <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">Debit</th>
                    <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">Credit</th>
                    <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">Balance</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.length > 0
                    ? rows.map((row, idx) => (
                        <tr key={idx} className="border-b border-outline-variant/60">
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm">
                            {row.row_number ?? idx + 1}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm whitespace-nowrap">
                            {formatDateIso(row.transaction_date)}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-primary">
                            {row.transaction_reference ?? '—'}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-body text-body-sm">
                            {row.description ?? '—'}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">
                            {row.debit_amount ? formatMoney(row.debit_amount, row.currency || bs?.currency || 'INR') : '—'}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">
                            {row.credit_amount ? formatMoney(row.credit_amount, row.currency || bs?.currency || 'INR') : '—'}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">
                            {row.balance !== null && row.balance !== undefined
                              ? formatMoney(row.balance, row.currency || bs?.currency || 'INR')
                              : '—'}
                          </td>
                        </tr>
                      ))
                    : (extraction?.bank_transactions ?? []).map((tx, idx) => (
                        <tr key={idx} className="border-b border-outline-variant/60">
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm">
                            {tx.source_row_number ?? idx + 1}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm whitespace-nowrap">
                            {formatDateIso(tx.transaction_date)}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-primary">
                            {tx.external_reference ?? '—'}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-body text-body-sm">
                            {tx.reference_text ?? '—'}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">
                            {tx.direction === 'debit' ? formatMoney(tx.amount, tx.currency) : '—'}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">
                            {tx.direction === 'credit' ? formatMoney(tx.amount, tx.currency) : '—'}
                          </td>
                          <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">—</td>
                        </tr>
                      ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )
    }

    if (activeSchemaType === 'payment_advice') {
      const pa = typedData as PaymentAdviceExtractedData | null
      return renderKeyValueGrid([
        { label: 'Transaction Reference', value: pa?.transaction_reference, mono: true },
        { label: 'UTR Reference', value: pa?.utr_reference, mono: true },
        { label: 'Transaction Date', value: pa?.transaction_date, mono: true },
        { label: 'Direction', value: pa?.direction },
        { label: 'Sender', value: pa?.sender },
        { label: 'Receiver', value: pa?.receiver },
        { label: 'Currency', value: pa?.currency, mono: true },
        {
          label: 'Amount',
          value: pa?.amount !== null && pa?.amount !== undefined
            ? formatMoney(pa.amount, pa.currency || 'INR')
            : null,
          mono: true,
        },
        { label: 'Payment Description', value: pa?.payment_description },
        { label: 'Remittance Details', value: pa?.remittance_details },
      ])
    }

    if (activeSchemaType === 'unknown') {
      const unk = typedData as UnknownDocumentExtractedData | null
      return (
        <div className="rounded border border-warning/40 bg-warning-container/20 p-gutter-md flex flex-col gap-gutter-sm">
          <h3 className="font-title text-title-md text-on-surface">
            Human Classification &amp; Review Required
          </h3>
          <p className="font-body text-body-sm text-on-surface-variant">
            {unk?.reason ||
              'This document is unknown, unsupported, or ambiguous. Automated financial extraction was withheld to prevent misinterpretation as an invoice.'}
          </p>
          {unk?.detected_summary ? (
            <p className="font-mono text-mono-sm text-on-surface">
              Detected heading/signal: &ldquo;{unk.detected_summary}&rdquo;
            </p>
          ) : null}
        </div>
      )
    }

    // Financial record types: purchase_order, grn, invoice, delivery_note
    const fieldDefs = FIELDS_BY_RECORD_TYPE[activeSchemaType] ?? FIELDS_BY_RECORD_TYPE.invoice

    return (
      <>
        <div className="flex flex-wrap items-center gap-gutter-md bg-background px-gutter-md py-gutter-xs rounded border border-outline-variant">
          <span className="inline-flex items-center gap-gutter-xs font-label text-label-sm text-on-info-container">
            <span className="w-2 h-2 rounded-full bg-info" /> AI-Extracted
          </span>
          <span className="inline-flex items-center gap-gutter-xs font-label text-label-sm text-on-success-container">
            <span className="w-2 h-2 rounded-full bg-success" /> User-Corrected
          </span>
          <span className="inline-flex items-center gap-gutter-xs font-label text-label-sm text-on-warning-container">
            <span className="w-2 h-2 rounded-full bg-warning" /> Missing / Null
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
          {fieldDefs.map(({ key, label, mono }) => {
            const ev = evidenceByField.get(key) ?? (key === 'record_number' ? evidenceByField.get(`${activeSchemaType === 'purchase_order' ? 'po' : activeSchemaType}_number`) : undefined)
            const val = form[key]
            return (
              <label key={key} className="flex flex-col gap-gutter-xs">
                <div className="flex items-center justify-between gap-gutter-xs">
                  <span className="font-label text-label-lg text-on-surface">
                    {label}
                  </span>
                  {renderFieldOriginBadge(key, val)}
                </div>
                <Input
                  value={val}
                  readOnly={!isEditing}
                  placeholder={val ? undefined : 'NULL (Enter value)'}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, [key]: e.target.value }))
                  }
                  className={cn(
                    mono && 'font-mono text-mono-md tabular-nums',
                    isEditing ? 'bg-surface border-primary' : 'bg-background',
                    !val && 'border-warning/60',
                  )}
                />
                {ev ? (
                  <span className="font-body text-body-sm text-on-surface-variant">
                    Evidence: Page {ev.page ?? 1} — &ldquo;{ev.text}&rdquo;
                  </span>
                ) : null}
              </label>
            )
          })}
        </div>

        {renderTypedLineItemsTable()}
      </>
    )
  }

  const renderTypedLineItemsTable = () => {
    if (activeSchemaType === 'grn') {
      const grnData = typedData as GRNExtractedData | null
      const items = grnData?.line_items ?? []
      return (
        <div className="flex flex-col gap-gutter-xs pt-gutter-sm">
          <h3 className="font-title text-title-md text-on-surface">
            GRN Received Items ({items.length})
          </h3>
          <div className="border border-outline-variant rounded overflow-hidden">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-surface-container-low border-b border-outline-variant">
                  <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant">Description</th>
                  <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">Received</th>
                  <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">Accepted</th>
                  <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">Rejected</th>
                </tr>
              </thead>
              <tbody>
                {items.map((li, idx) => (
                  <tr key={idx}>
                    <td className="px-gutter-sm py-gutter-xs font-body text-body-sm">{li.description}</td>
                    <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">{li.received_quantity ?? '—'}</td>
                    <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">{li.accepted_quantity ?? '—'}</td>
                    <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">{li.rejected_quantity ?? '0'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )
    }

    if (activeSchemaType === 'delivery_note') {
      const dnData = typedData as DeliveryNoteExtractedData | null
      const items = dnData?.line_items ?? []
      return (
        <div className="flex flex-col gap-gutter-xs pt-gutter-sm">
          <h3 className="font-title text-title-md text-on-surface">
            Delivered Line Items ({items.length})
          </h3>
          <div className="border border-outline-variant rounded overflow-hidden">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-surface-container-low border-b border-outline-variant">
                  <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant">Description</th>
                  <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">Delivered Qty</th>
                  <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">Unit</th>
                </tr>
              </thead>
              <tbody>
                {items.map((li, idx) => (
                  <tr key={idx}>
                    <td className="px-gutter-sm py-gutter-xs font-body text-body-sm">{li.description}</td>
                    <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">{li.delivered_quantity ?? '—'}</td>
                    <td className="px-gutter-sm py-gutter-xs font-body text-body-sm text-right">{li.unit ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )
    }

    const poOrInvItems =
      activeSchemaType === 'purchase_order'
        ? (typedData as PurchaseOrderExtractedData | null)?.line_items.map((li) => ({
            description: li.description,
            quantity: li.ordered_quantity ?? '',
            unit_price: li.unit_price ?? 0,
            line_total: li.line_total ?? 0,
          })) ?? []
        : activeSchemaType === 'invoice'
          ? (typedData as InvoiceExtractedData | null)?.line_items.map((li) => ({
              description: li.description,
              quantity: li.quantity ?? '',
              unit_price: li.unit_price ?? 0,
              line_total: li.line_total ?? 0,
            })) ?? []
          : record?.line_items ?? extraction?.extracted_fields?.line_items ?? []

    return (
      <div className="flex flex-col gap-gutter-xs pt-gutter-sm">
        <h3 className="font-title text-title-md text-on-surface">
          Extracted Line Items ({poOrInvItems.length})
        </h3>
        <div className="border border-outline-variant rounded overflow-hidden">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-surface-container-low border-b border-outline-variant">
                <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant">
                  Description
                </th>
                <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">
                  {activeSchemaType === 'purchase_order' ? 'Ordered Qty' : 'Qty'}
                </th>
                <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">
                  Unit Price
                </th>
                <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">
                  Line Total
                </th>
              </tr>
            </thead>
            <tbody>
              {poOrInvItems.map((li, idx) => (
                <tr key={idx}>
                  <td className="px-gutter-sm py-gutter-xs font-body text-body-sm">
                    {li.description}
                  </td>
                  <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">
                    {li.quantity}
                  </td>
                  <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">
                    {formatMoney(li.unit_price, form.currency || 'INR', {
                      includeCurrency: false,
                    })}
                  </td>
                  <td className="px-gutter-sm py-gutter-xs font-mono text-mono-sm text-right tabular-nums">
                    {formatMoney(li.line_total, form.currency || 'INR', {
                      includeCurrency: false,
                    })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    )
  }

  const pipelineStages = [
    { label: 'Uploaded', done: true },
    {
      label: 'OCR & Layout',
      done: doc?.processing_status === 'processed',
      active: doc?.processing_status === 'processing',
    },
    {
      label: 'AI Extraction',
      done: Boolean(record || extraction?.extracted_fields),
    },
    {
      label: 'Validation',
      done: currentStatus === 'verified',
      warn: currentStatus === 'needs_review',
    },
  ]

  const subBar = (
    <>
      <div className="flex items-center gap-gutter-sm flex-wrap">
        <Link
          to="/documents"
          className="inline-flex items-center gap-gutter-xs text-on-surface-variant hover:text-primary font-label text-label-lg"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          <span>All Documents</span>
        </Link>
        <span className="text-outline-variant">|</span>
        <label
          htmlFor="doc-switcher"
          className="font-label text-label-lg text-on-surface-variant"
        >
          Document:
        </label>
        <Select
          id="doc-switcher"
          value={doc?.id ?? ''}
          onChange={(e) => navigate(`/documents/${e.target.value}/review`)}
          className="font-mono text-mono-sm"
        >
          {allDocs.map((d) => (
            <option key={d.id} value={d.id}>
              {d.file_name} ({humanizeDocumentType(d.document_type)})
            </option>
          ))}
        </Select>
      </div>

      <div className="flex items-center gap-gutter-sm">
        <span
          className={cn(
            'px-2.5 py-0.5 rounded-full border font-mono text-xs',
            docTheme.bgTint,
            docTheme.borderClass,
            docTheme.accentText,
          )}
        >
          {docTheme.label}
        </span>
        <StatusBadge status={currentStatus} />
        <Link to="/relationships">
          <Button variant="outline" size="sm">
            <GitFork className="w-4 h-4" aria-hidden="true" />
            <span>View Graph</span>
          </Button>
        </Link>
      </div>
    </>
  )

  const requiresCurrencyForApproval =
    activeSchemaType === 'invoice' || activeSchemaType === 'purchase_order'

  return (
    <AppShell
      title="Document Intelligence & Extraction Review"
      breadcrumb={doc?.file_name ?? 'Extraction Review'}
      subBar={subBar}
    >
      {loading ? (
        <LoadingState label="Loading document preview and extracted fields..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadData()} />
      ) : !doc ? (
        <ErrorState message="No reviewable document found." />
      ) : (
        <>
          {/* OCR / AI Pipeline Status Bar */}
          <Card className="p-gutter-md flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-wrap items-center gap-3">
              {pipelineStages.map((st, idx) => (
                <div key={st.label} className="flex items-center gap-2">
                  <span
                    className={cn(
                      'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border font-mono text-xs',
                      st.warn
                        ? 'bg-warning-container text-on-warning-container border-warning/30'
                        : st.done
                          ? 'bg-success-container text-on-success-container border-success/30'
                          : st.active
                            ? 'bg-info-container text-on-info-container border-info/30'
                            : 'bg-surface-container text-on-surface-variant border-outline-variant',
                    )}
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{st.label}</span>
                  </span>
                  {idx < pipelineStages.length - 1 ? (
                    <span className="text-outline-variant font-mono text-xs">
                      →
                    </span>
                  ) : null}
                </div>
              ))}
            </div>
            <span className="font-mono text-xs text-on-surface-variant">
              Processing: {doc.processing_status} · Extraction: {currentStatus}
            </span>
          </Card>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
            {/* Left Panel: Original Uploaded Document Preview */}
            <Card className="lg:col-span-6 overflow-hidden flex flex-col">
              <div className="px-gutter-md py-gutter-sm bg-surface-container-low/90 border-b border-outline-variant flex items-center justify-between gap-gutter-sm">
                <div className="flex items-center gap-gutter-xs">
                  <Button
                    variant="outline"
                    size="icon"
                    disabled
                    aria-label="Previous page"
                  >
                    <ChevronLeft className="w-4 h-4" aria-hidden="true" />
                  </Button>
                  <span className="font-body text-body-sm text-on-surface px-gutter-xs tabular-nums">
                    Page 1 of 1
                  </span>
                  <Button
                    variant="outline"
                    size="icon"
                    disabled
                    aria-label="Next page"
                  >
                    <ChevronRight className="w-4 h-4" aria-hidden="true" />
                  </Button>
                </div>
                <div className="flex items-center gap-gutter-xs">
                  <Button
                    variant="outline"
                    size="icon"
                    aria-label="Zoom out"
                    onClick={() => setZoomPct((z) => Math.max(75, z - 10))}
                  >
                    <ZoomOut className="w-4 h-4" aria-hidden="true" />
                  </Button>
                  <span className="font-mono text-mono-sm text-on-surface px-gutter-xs tabular-nums">
                    {zoomPct}%
                  </span>
                  <Button
                    variant="outline"
                    size="icon"
                    aria-label="Zoom in"
                    onClick={() => setZoomPct((z) => Math.min(140, z + 10))}
                  >
                    <ZoomIn className="w-4 h-4" aria-hidden="true" />
                  </Button>
                </div>
              </div>

              <div className="p-gutter-lg bg-surface-container-lowest/80 flex justify-center overflow-auto min-h-[540px]">
                {fileUrl && !previewFailed ? (
                  doc.mime_type.startsWith('image/') ? (
                    <img
                      src={fileUrl}
                      alt={doc.file_name}
                      onError={() => setPreviewFailed(true)}
                      style={{ transform: `scale(${zoomPct / 100})` }}
                      className="w-full max-w-lg max-h-[680px] object-contain origin-top rounded-sm border border-outline-variant bg-surface transition-transform duration-state-change self-start"
                    />
                  ) : (
                    <iframe
                      src={fileUrl}
                      title={doc.file_name}
                      className="w-full h-[540px] rounded-sm border border-outline-variant bg-surface"
                    />
                  )
                ) : (
                  <div className="w-full flex flex-col items-center gap-gutter-md">
                    {previewFailed ? (
                      <div className="w-full max-w-lg rounded-lg border border-outline-variant bg-surface-container-low/90 px-4 py-2.5 text-xs text-on-surface-variant flex items-center justify-between gap-2">
                        <span>Source image preview unavailable — showing structured extracted view.</span>
                        {fileUrl ? (
                          <a
                            href={fileUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="text-primary hover:underline font-mono shrink-0"
                          >
                            Open raw file
                          </a>
                        ) : null}
                      </div>
                    ) : null}
                    {renderMockLeftPreview()}
                  </div>
                )}
              </div>
            </Card>

            {/* Right Panel: Classification & Type-Specific Extracted Data */}
            <Card className="lg:col-span-6 p-gutter-lg flex flex-col gap-gutter-md">
              <div className="flex items-center justify-between gap-gutter-sm border-b border-outline-variant pb-gutter-sm">
                <div>
                  <div className="flex items-center gap-gutter-sm flex-wrap">
                    <h2 className="font-headline text-headline-md text-on-surface">
                      {humanizeDocumentType(doc.document_type)} Extraction
                    </h2>
                    <Badge tone={doc.document_type === 'other' ? 'warning' : 'info'}>
                      {humanizeDocumentType(doc.document_type)}
                      {clsConfidence !== null && clsConfidence !== undefined
                        ? ` · ${(clsConfidence * 100).toFixed(0)}% conf`
                        : ''}
                    </Badge>
                  </div>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    Schema: <span className="font-mono">{activeSchemaType}</span> · Verify extracted fields against source evidence.
                  </p>
                </div>
                {isFinancialRecord && record ? (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setIsEditing((v) => !v)}
                  >
                    {isEditing ? (
                      <>
                        <X className="w-4 h-4" aria-hidden="true" />
                        <span>Cancel Edit</span>
                      </>
                    ) : (
                      <>
                        <Edit3 className="w-4 h-4" aria-hidden="true" />
                        <span>Edit Fields</span>
                      </>
                    )}
                  </Button>
                ) : null}
              </div>

              {/* Classification Evidence & Candidate Types */}
              {(clsEvidence.length > 0 || candidateTypes.length > 1) ? (
                <div className="rounded border border-outline-variant bg-background p-gutter-sm flex flex-col gap-gutter-xs">
                  {clsEvidence.length > 0 ? (
                    <p className="font-body text-body-sm text-on-surface-variant">
                      <span className="font-label text-on-surface">Classification Evidence:</span>{' '}
                      {clsEvidence.join(' · ')}
                    </p>
                  ) : null}
                  {candidateTypes.length > 1 ? (
                    <p className="font-mono text-mono-sm text-on-surface-variant">
                      Candidates:{' '}
                      {candidateTypes
                        .map((c) => `${humanizeDocumentType(c.document_type)} (${(c.confidence * 100).toFixed(0)}%)`)
                        .join(', ')}
                    </p>
                  ) : null}
                </div>
              ) : null}

              {/* Validation Errors & Review Flag */}
              {(requiresReview || validationErrors.length > 0) ? (
                <div
                  role="alert"
                  className="rounded border border-warning/50 bg-warning-container/25 px-gutter-md py-gutter-sm flex flex-col gap-gutter-xs"
                >
                  <div className="flex items-center gap-gutter-xs font-label text-label-lg text-on-surface">
                    <AlertTriangle className="w-4 h-4 text-warning" aria-hidden="true" />
                    <span>Human Review Required</span>
                  </div>
                  {validationErrors.length > 0 ? (
                    <ul className="list-disc pl-5 font-body text-body-sm text-on-surface-variant">
                      {validationErrors.map((errMsg, idx) => (
                        <li key={idx}>{errMsg}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ) : null}

              {/* Type-Specific Extracted Content */}
              {isDocInFlight ? (
                <LoadingState label="Processing document with OCR, classification, and Gemini extraction..." />
              ) : doc.processing_status === 'failed' ? (
                <div className="rounded border border-danger/40 bg-danger-container/30 p-gutter-md flex flex-col gap-gutter-sm">
                  <p className="font-title text-title-md text-on-surface">
                    Document Processing Failed
                  </p>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    {doc.error_message || 'Extraction did not complete.'}
                  </p>
                  <div>
                    <Button
                      size="sm"
                      disabled={saving}
                      onClick={() => void handleRetryProcessing()}
                    >
                      {saving ? 'Queuing...' : 'Retry Processing'}
                    </Button>
                  </div>
                </div>
              ) : (
                renderTypedDetails()
              )}

              {/* Source Evidence List */}
              {allEvidence.length > 0 ? (
                <div className="flex flex-col gap-gutter-xs pt-gutter-xs">
                  <h3 className="font-label text-label-lg text-on-surface">
                    Source Evidence References ({allEvidence.length})
                  </h3>
                  <div className="flex flex-col gap-gutter-xs max-h-40 overflow-y-auto">
                    {allEvidence.map((ev, idx) => (
                      <div
                        key={idx}
                        className="text-body-sm font-mono bg-background border border-outline-variant rounded px-gutter-sm py-gutter-xs text-on-surface-variant"
                      >
                        <span className="text-primary">{ev.field}</span> (Page {ev.page ?? 1}
                        {ev.row ? `, Row ${ev.row}` : ''}): &ldquo;{ev.text}&rdquo;
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              {/* Footer Actions for editable financial records */}
              {isFinancialRecord && record ? (
                <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-md border-t border-outline-variant">
                  <Button
                    variant="outline"
                    disabled={saving}
                    onClick={() =>
                      void submitUpdate(
                        'needs_review',
                        'Record flagged as Needs Review.',
                      )
                    }
                  >
                    <Flag className="w-4 h-4 text-warning" aria-hidden="true" />
                    <span>Mark for Review</span>
                  </Button>

                  <div className="flex items-center gap-gutter-sm">
                    {isEditing ? (
                      <Button
                        variant="secondary"
                        disabled={saving}
                        onClick={() =>
                          void submitUpdate(
                            undefined,
                            'Field corrections saved with original extraction preserved.',
                          )
                        }
                      >
                        Save Corrections
                      </Button>
                    ) : null}
                    <Button
                      variant="emerald"
                      disabled={saving || (requiresCurrencyForApproval && !form.currency.trim())}
                      title={
                        requiresCurrencyForApproval && !form.currency.trim()
                          ? 'Confirm currency before approving as reconciliation-ready'
                          : undefined
                      }
                      onClick={() =>
                        void submitUpdate(
                          'verified',
                          `${form.record_number || doc.file_name} marked Verified · Reconciliation Ready.`,
                        )
                      }
                    >
                      <ShieldCheck className="w-4 h-4" aria-hidden="true" />
                      <span>Approve Extraction</span>
                    </Button>
                  </div>
                </div>
              ) : null}
            </Card>
          </div>
        </>
      )}
    </AppShell>
  )
}
