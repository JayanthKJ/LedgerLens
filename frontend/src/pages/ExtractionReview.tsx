import * as React from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft,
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
import { StatusBadge } from '@/components/common/StatusBadge'
import { ErrorState, LoadingState } from '@/components/common/StateMessage'
import { AppShell } from '@/components/layout/AppShell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input, Select } from '@/components/ui/input'
import { useLedgerLens } from '@/hooks/useLedgerLens'
import { cn } from '@/lib/utils'
import type {
  DocumentDetailResponse,
  DocumentExtractionResponse,
  DocumentListItem,
  RecordDetailResponse,
} from '@/types/ledgerlens'
import { formatMoney, humanizeDocumentType } from '@/utils/format'

interface FormFields {
  record_number: string
  purchase_order_reference: string
  buyer_name: string
  seller_name: string
  issue_date: string
  due_date: string
  currency: string
  total_amount: string
}

export function ExtractionReview() {
  const { documentId } = useParams<{ documentId: string }>()
  const navigate = useNavigate()
  const { provider, settings, revision, refreshBadges, showToast } =
    useLedgerLens()

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [allDocs, setAllDocs] = React.useState<DocumentListItem[]>([])
  const [doc, setDoc] = React.useState<DocumentDetailResponse | null>(null)
  const [extraction, setExtraction] =
    React.useState<DocumentExtractionResponse | null>(null)
  const [record, setRecord] = React.useState<RecordDetailResponse | null>(null)

  const [zoomPct, setZoomPct] = React.useState(100)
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
  })

  const loadData = React.useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const docsRes = await provider.listDocuments({ limit: 100 })
      const reviewable = docsRes.documents.filter(
        (d) => d.document_type !== 'bank_statement',
      )
      setAllDocs(reviewable)

      const targetId = documentId ?? reviewable[0]?.id ?? docsRes.documents[0]?.id
      if (!targetId) {
        setDoc(null)
        return
      }

      const [docRes, extRes] = await Promise.all([
        provider.getDocument(targetId),
        provider.getExtraction(targetId),
      ])
      setDoc(docRes)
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
      })
      setIsEditing(false)
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Failed to load extraction review',
      )
    } finally {
      setLoading(false)
    }
  }, [provider, documentId])

  React.useEffect(() => {
    void loadData()
  }, [loadData, revision])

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
  const evidenceByField = new Map(
    (record?.field_evidence ?? extraction?.field_evidence ?? []).map((ev) => [
      ev.field,
      ev,
    ]),
  )

  const fileUrl = doc ? provider.getDocumentFileUrl(doc.id) : null
  const currentStatus =
    record?.extraction_status ?? extraction?.extraction_status ?? 'extracted'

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

  const lineItems =
    record?.line_items ?? extraction?.extracted_fields?.line_items ?? []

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
        <StatusBadge status={currentStatus} />
        <Link to="/relationships">
          <Button variant="outline" size="sm">
            <GitFork className="w-4 h-4" aria-hidden="true" />
            <span>View Relationships</span>
          </Button>
        </Link>
      </div>
    </>
  )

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
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
          {/* Left Panel: Original Uploaded Document Preview */}
          <Card className="lg:col-span-6 overflow-hidden flex flex-col">
            <div className="px-gutter-md py-gutter-sm bg-surface-container-low border-b border-outline-variant flex items-center justify-between gap-gutter-sm">
              <div className="flex items-center gap-gutter-xs">
                <Button variant="outline" size="icon" disabled aria-label="Previous page">
                  <ChevronLeft className="w-4 h-4" aria-hidden="true" />
                </Button>
                <span className="font-body text-body-sm text-on-surface px-gutter-xs tabular-nums">
                  Page 1 of 1
                </span>
                <Button variant="outline" size="icon" disabled aria-label="Next page">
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
                  onClick={() => setZoomPct((z) => Math.min(130, z + 10))}
                >
                  <ZoomIn className="w-4 h-4" aria-hidden="true" />
                </Button>
              </div>
            </div>

            <div className="p-gutter-lg bg-surface-container flex justify-center overflow-auto min-h-[540px]">
              {fileUrl ? (
                doc.mime_type.startsWith('image/') ? (
                  <img
                    src={fileUrl}
                    alt={doc.file_name}
                    style={{ transform: `scale(${zoomPct / 100})` }}
                    className="max-w-full origin-top rounded-sm border border-outline-variant bg-surface transition-transform duration-state-change"
                  />
                ) : (
                  <iframe
                    src={fileUrl}
                    title={doc.file_name}
                    className="w-full h-[540px] rounded-sm border border-outline-variant bg-surface"
                  />
                )
              ) : (
                <div
                  style={{ transform: `scale(${zoomPct / 100})` }}
                  className="w-full max-w-lg bg-surface border border-outline-variant rounded-sm p-gutter-lg shadow-sm flex flex-col gap-gutter-md origin-top transition-transform duration-state-change self-start"
                >
                  <div className="flex items-start justify-between border-b border-outline-variant pb-gutter-md">
                    <div>
                      <p className="font-headline text-headline-md text-on-surface">
                        {form.seller_name || 'XYZ Components Pvt Ltd'}
                      </p>
                      <p className="font-body text-body-sm text-on-surface-variant">
                        Demo Industrial Estate, Mysuru, Karnataka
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
                        BUYER / RECEIVING PARTY
                      </p>
                      <p className="font-label text-label-lg text-on-surface">
                        {form.buyer_name || 'ABC Manufacturing Pvt Ltd'}
                      </p>
                    </div>
                    <div className="text-right flex flex-col gap-gutter-xs">
                      <p className="font-body text-body-sm text-on-surface-variant">
                        Issue Date:{' '}
                        <span className="font-mono text-mono-sm text-on-surface">
                          {form.issue_date || '—'}
                        </span>
                      </p>
                      {form.due_date ? (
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
                        <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">
                          Unit
                        </th>
                        <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">
                          Total
                        </th>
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
                        </tr>
                      ))}
                    </tbody>
                  </table>

                  <div className="flex justify-end border-t border-outline-variant pt-gutter-sm">
                    <div className="text-right">
                      <span className="font-label text-label-lg text-on-surface-variant mr-gutter-sm">
                        Grand Total:
                      </span>
                      <span className="font-mono text-mono-md text-on-surface font-semibold tabular-nums">
                        {form.currency
                          ? formatMoney(form.total_amount || 0, form.currency)
                          : 'Currency omitted on source'}
                      </span>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </Card>

          {/* Right Panel: Extracted Financial Fields */}
          <Card className="lg:col-span-6 p-gutter-lg flex flex-col gap-gutter-md">
            <div className="flex items-center justify-between gap-gutter-sm border-b border-outline-variant pb-gutter-sm">
              <div>
                <h2 className="font-headline text-headline-md text-on-surface">
                  Extracted Financial Fields
                </h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Verify AI-extracted values against source evidence before
                  reconciliation.
                </p>
              </div>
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
            </div>

            {/* Origin Legend */}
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

            {/* Structured Fields */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
              {(
                [
                  ['record_number', 'Record Number', true],
                  ['purchase_order_reference', 'PO Reference', true],
                  ['buyer_name', 'Buyer Name', false],
                  ['seller_name', 'Seller Name', false],
                  ['issue_date', 'Issue Date', true],
                  ['due_date', 'Due Date', true],
                  ['currency', 'Currency', true],
                  ['total_amount', 'Total Amount', true],
                ] as const
              ).map(([key, label, mono]) => {
                const ev = evidenceByField.get(key)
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

            {/* Extracted Line Items */}
            <div className="flex flex-col gap-gutter-xs pt-gutter-sm">
              <h3 className="font-title text-title-md text-on-surface">
                Extracted Line Items ({lineItems.length})
              </h3>
              <div className="border border-outline-variant rounded overflow-hidden">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="bg-surface-container-low border-b border-outline-variant">
                      <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant">
                        Description
                      </th>
                      <th className="px-gutter-sm py-gutter-xs font-label text-label-sm text-on-surface-variant text-right">
                        Qty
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
                    {lineItems.map((li, idx) => (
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

            {/* Footer Actions */}
            <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-md border-t border-outline-variant">
              <Button
                variant="outline"
                disabled={saving || !record}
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
                    disabled={saving || !record}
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
                  disabled={saving || !record || !form.currency.trim()}
                  title={
                    !form.currency.trim()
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
          </Card>
        </div>
      )}
    </AppShell>
  )
}
