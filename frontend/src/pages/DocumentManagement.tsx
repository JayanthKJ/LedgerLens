import * as React from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  CloudUpload,
  Eye,
  FileText,
  Landmark,
  LayoutGrid,
  List,
  PackageCheck,
  Receipt,
  ShoppingCart,
  Upload,
  X,
} from 'lucide-react'
import { Stat } from '@/components/ui/stat'
import {
  TiltCard3D,
  getDocTypeTheme,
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
import { Dialog } from '@/components/ui/dialog'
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
import type {
  DocumentListItem,
  DocumentType,
  RecordListItem,
} from '@/types/ledgerlens'
import {
  formatBytes,
  formatDateIso,
  formatMoney,
  formatShortSha,
  humanizeDocumentType,
} from '@/utils/format'

export function DocumentManagement() {
  const { t } = useTranslation()
  const { provider, revision, refreshBadges, showToast, globalSearch } =
    useLedgerLens()
  const { setSceneMode } = useSceneTheme()

  React.useEffect(() => {
    setSceneMode('documents')
  }, [setSceneMode])

  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState<string | null>(null)
  const [uploadError, setUploadError] = React.useState<string | null>(null)
  const [uploading, setUploading] = React.useState(false)
  const [uploadProgress, setUploadProgress] = React.useState(0)
  const [pipelineStage, setPipelineStage] = React.useState<string | null>(null)
  const [dragActive, setDragActive] = React.useState(false)

  const [documents, setDocuments] = React.useState<DocumentListItem[]>([])
  const [records, setRecords] = React.useState<RecordListItem[]>([])

  const [activeTab, setActiveTab] = React.useState<'uploaded' | 'records'>(
    'uploaded',
  )
  const [viewMode, setViewMode] = React.useState<'cards' | 'table'>('cards')
  const [categoryHint, setCategoryHint] =
    React.useState<DocumentType | 'auto'>('auto')
  const [searchQuery, setSearchQuery] = React.useState('')
  const [typeFilter, setTypeFilter] = React.useState('all')
  const [statusFilter, setStatusFilter] = React.useState('all')
  const [retryingId, setRetryingId] = React.useState<string | null>(null)

  const [previewDoc, setPreviewDoc] = React.useState<DocumentListItem | null>(
    null,
  )

  const fileInputRef = React.useRef<HTMLInputElement>(null)
  const prevStatusesRef = React.useRef<Record<string, string>>({})

  const loadData = React.useCallback(
    async (silent = false) => {
      if (!silent) {
        setLoading(true)
        setError(null)
      }
      try {
        const [docsRes, recsRes] = await Promise.all([
          provider.listDocuments({ limit: 100 }),
          provider.listRecords({ limit: 100 }),
        ])
        const prevMap = prevStatusesRef.current
        const nextMap: Record<string, string> = {}
        let newlyCompleted = false
        for (const d of docsRes.documents) {
          nextMap[d.id] = d.processing_status
          const prev = prevMap[d.id]
          if (
            prev &&
            (prev === 'uploaded' || prev === 'queued' || prev === 'processing') &&
            (d.processing_status === 'processed' || d.processing_status === 'failed')
          ) {
            newlyCompleted = true
            showToast(
              d.processing_status === 'processed'
                ? `Processed ${d.file_name} (${humanizeDocumentType(d.document_type)}).`
                : `Processing failed for ${d.file_name}.`,
            )
          }
        }
        prevStatusesRef.current = nextMap
        setDocuments(docsRes.documents)
        setRecords(recsRes.records)
        if (newlyCompleted) {
          void refreshBadges()
        }
      } catch (err) {
        if (!silent) {
          setError(
            err instanceof Error ? err.message : 'Failed to load documents',
          )
        }
      } finally {
        if (!silent) {
          setLoading(false)
        }
      }
    },
    [provider, refreshBadges, showToast],
  )

  React.useEffect(() => {
    void loadData()
  }, [loadData, revision])

  const hasInFlightDocs = React.useMemo(
    () =>
      provider.mode === 'api' &&
      documents.some(
        (d) =>
          d.processing_status === 'uploaded' ||
          d.processing_status === 'queued' ||
          d.processing_status === 'processing',
      ),
    [provider.mode, documents],
  )

  React.useEffect(() => {
    if (!hasInFlightDocs) return
    const timer = window.setInterval(() => {
      void loadData(true)
    }, 1500)
    return () => window.clearInterval(timer)
  }, [hasInFlightDocs, loadData])

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    const file = files[0]
    setUploadError(null)
    setUploading(true)
    setUploadProgress(0)
    setPipelineStage('Uploading file bytes...')
    try {
      const res = await provider.uploadDocument(
        file,
        categoryHint === 'auto' ? undefined : categoryHint,
        (pct) => {
          setUploadProgress(pct)
        },
      )
      if (provider.mode === 'api') {
        setPipelineStage('Queuing OCR & AI extraction...')
        await provider.processDocument(res.document_id)
        showToast(`Uploaded ${res.file_name} — processing with OCR & Gemini...`)
      } else {
        setPipelineStage('Extraction complete')
        showToast(`Uploaded ${res.file_name} (${humanizeDocumentType(res.document_type)}).`)
      }
      await Promise.all([loadData(true), refreshBadges()])
    } catch (err) {
      setUploadError(
        err instanceof Error ? err.message : 'Document upload failed',
      )
    } finally {
      setUploading(false)
      setPipelineStage(null)
      setUploadProgress(0)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const handleRetryProcess = async (docId: string, fileName: string) => {
    setUploadError(null)
    setRetryingId(docId)
    try {
      await provider.processDocument(docId)
      showToast(`Queued ${fileName} for processing...`)
      await loadData(true)
    } catch (err) {
      setUploadError(
        err instanceof Error ? err.message : 'Failed to trigger processing',
      )
    } finally {
      setRetryingId(null)
    }
  }

  const recordByDocId = React.useMemo(
    () => new Map(records.map((r) => [r.document_id, r])),
    [records],
  )

  const combinedQuery = (searchQuery || globalSearch).trim().toLowerCase()

  const filteredDocs = React.useMemo(() => {
    return documents.filter((doc) => {
      const rec = recordByDocId.get(doc.id)
      const extStatus =
        rec?.extraction_status ?? doc.extraction_status ?? doc.processing_status
      const matchQ =
        !combinedQuery ||
        doc.file_name.toLowerCase().includes(combinedQuery) ||
        (doc.record_number ?? rec?.record_number ?? '')
          .toLowerCase()
          .includes(combinedQuery)
      const matchType =
        typeFilter === 'all' || doc.document_type === typeFilter
      const matchStatus =
        statusFilter === 'all' ||
        extStatus === statusFilter ||
        doc.processing_status === statusFilter
      return matchQ && matchType && matchStatus
    })
  }, [documents, recordByDocId, combinedQuery, typeFilter, statusFilter])

  const filteredRecords = React.useMemo(() => {
    return records.filter((rec) => {
      const matchQ =
        !combinedQuery ||
        (rec.record_number ?? '').toLowerCase().includes(combinedQuery) ||
        (rec.party_name ?? '').toLowerCase().includes(combinedQuery)
      const matchType =
        typeFilter === 'all' || rec.record_type === typeFilter
      const matchStatus =
        statusFilter === 'all' || rec.extraction_status === statusFilter
      return matchQ && matchType && matchStatus
    })
  }, [records, combinedQuery, typeFilter, statusFilter])

  const renderDocIcon = (docType: string) => {
    const theme = getDocTypeTheme(docType)
    switch (docType) {
      case 'bank_statement':
      case 'payment_receipt':
        return <Landmark className={cn('w-5 h-5', theme.accentText)} />
      case 'invoice':
        return <Receipt className={cn('w-5 h-5', theme.accentText)} />
      case 'grn':
        return <PackageCheck className={cn('w-5 h-5', theme.accentText)} />
      case 'purchase_order':
        return <ShoppingCart className={cn('w-5 h-5', theme.accentText)} />
      default:
        return <FileText className={cn('w-5 h-5', theme.accentText)} />
    }
  }

  const previewUrl = previewDoc ? provider.getDocumentFileUrl(previewDoc.id) : null

  return (
      <AppShell title={t('documents.title')} breadcrumb={t('documents.breadcrumb')}>
        {/* Upload Workspace */}
        <Card className="p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md">
            <div>
                <h2 className="type-section-heading text-on-surface">
                  {t('documents.uploadTitle')}
                </h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  {t('documents.uploadSub')}
                </p>
            </div>
            <div className="flex items-center gap-gutter-sm">
              <label
                htmlFor="doc-type-select"
                className="font-label text-label-lg text-on-surface"
              >
                {t('documents.categoryHint')}:
              </label>
              <Select
                id="doc-type-select"
                value={categoryHint}
                onChange={(e) => setCategoryHint(e.target.value as DocumentType | 'auto')}
              >
                <option value="auto">{t('documents.autoDetect')}</option>
                <option value="purchase_order">Purchase Order (PO)</option>
                <option value="grn">Goods Receipt Note (GRN)</option>
                <option value="invoice">Invoice</option>
                <option value="delivery_note">Delivery Note</option>
                <option value="bank_statement">Bank Statement</option>
                <option value="payment_receipt">Payment Advice / Receipt</option>
                <option value="credit_note">Credit Note</option>
                <option value="debit_note">Debit Note</option>
              </Select>
            </div>
          </div>

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
            className="sr-only"
            aria-label="Choose financial document file"
            onChange={(e) => void handleFiles(e.target.files)}
          />

          <div
            onDragOver={(e) => {
              e.preventDefault()
              setDragActive(true)
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDragActive(false)
              void handleFiles(e.dataTransfer.files)
            }}
            className={cn(
              'border-2 border-dashed rounded-xl bg-surface-container-lowest/70 p-gutter-xl flex flex-col items-center justify-center text-center gap-gutter-sm transition-all duration-state-change',
              dragActive
                ? 'border-primary bg-primary/10 glow-cyan'
                : 'border-outline-variant hover:border-primary/60',
            )}
          >
            <div className="w-12 h-12 rounded-full bg-primary/15 border border-primary/30 text-primary flex items-center justify-center">
              <CloudUpload className="w-6 h-6" aria-hidden="true" />
            </div>
            <p className="font-title text-title-md text-on-surface">
              {t('documents.uploadTitle')}
            </p>
            <p className="font-body text-body-sm text-on-surface-variant">
              {t('documents.uploadSub')}
            </p>

            {uploading ? (
              <div className="w-full max-w-md space-y-2 pt-2">
                <div className="flex items-center justify-between font-mono text-xs text-primary">
                  <span>{pipelineStage ?? t('documents.uploading', { pct: uploadProgress })}</span>
                  <span>{uploadProgress}%</span>
                </div>
                <div className="h-2 w-full rounded-full bg-surface-container-high overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-blue-500 to-emerald-500 transition-all duration-200"
                    style={{ width: `${Math.max(8, uploadProgress)}%` }}
                  />
                </div>
              </div>
            ) : (
              <div className="pt-gutter-xs">
                <Button
                  disabled={uploading}
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Upload className="w-4 h-4" aria-hidden="true" />
                  <span>{t('documents.chooseFile')}</span>
                </Button>
              </div>
            )}
          </div>

          {/* Distinct Color Legend per Document Type */}
          <div className="flex flex-wrap items-center gap-3 text-xs pt-1">
            {(
              [
                'purchase_order',
                'invoice',
                'grn',
                'bank_statement',
                'delivery_note',
              ] as const
            ).map((t) => {
              const theme = getDocTypeTheme(t)
              return (
                <span
                  key={t}
                  className={cn(
                    'inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border',
                    theme.bgTint,
                    theme.borderClass,
                    theme.accentText,
                  )}
                >
                  <span className={cn('w-1.5 h-1.5 rounded-full', theme.dotColor)} />
                  {theme.label}
                </span>
              )
            })}
          </div>

          {uploadError ? (
            <div
              role="alert"
              className="rounded-md border border-danger/40 bg-danger-container/40 text-on-danger-container px-gutter-md py-gutter-sm font-body text-body-sm"
            >
              {uploadError}
            </div>
          ) : null}
        </Card>

        {loading ? (
        <LoadingState label={t('loading.documents')} />
        ) : error ? (
          <ErrorState message={error} onRetry={() => void loadData()} />
        ) : (
          <>
            <section
              aria-label={t('documents.title')}
              className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md"
            >
              <Stat
                label={t('documents.totalDocs')}
                value={documents.length}
                tone="primary"
                icon={<FileText className="w-4 h-4 text-primary" aria-hidden="true" />}
                subtitle={`${records.length}`}
              />
              <Stat
                label={t('documents.processed')}
                value={documents.filter((d) => d.processing_status === 'processed').length}
                tone="success"
                icon={<CheckCircle2 className="w-4 h-4 text-success" aria-hidden="true" />}
                subtitle={t('status.processed')}
              />
              <Stat
                label={t('documents.needsReview')}
                value={records.filter((r) => r.extraction_status === 'needs_review').length}
                tone="warning"
                icon={<Clock className="w-4 h-4 text-warning" aria-hidden="true" />}
                subtitle={t('status.needs_review')}
              />
              <Stat
                label={t('documents.failedRetryable')}
                value={documents.filter((d) => d.processing_status === 'failed').length}
                tone={
                  documents.some((d) => d.processing_status === 'failed')
                    ? 'danger'
                    : 'default'
                }
                icon={<AlertTriangle className="w-4 h-4 text-danger" aria-hidden="true" />}
                subtitle={t('common.retry')}
              />
            </section>

            <Card className="overflow-hidden flex flex-col">
              {/* Tabs + Filters */}
              <div className="px-gutter-lg pt-gutter-md border-b border-outline-variant flex flex-col xl:flex-row xl:items-center justify-between gap-gutter-md">
                <div
                  className="flex items-center gap-gutter-lg"
                  role="tablist"
                  aria-label={t('documents.breadcrumb')}
                >
                  <button
                    type="button"
                    role="tab"
                    id="tab-uploaded"
                    aria-selected={activeTab === 'uploaded'}
                    onClick={() => setActiveTab('uploaded')}
                    className={cn(
                      'pb-gutter-sm border-b-2 font-label text-label-lg cursor-pointer transition-colors duration-state-change',
                      activeTab === 'uploaded'
                        ? 'border-primary text-primary'
                        : 'border-transparent text-on-surface-variant hover:text-on-surface',
                    )}
                  >
                    {t('documents.tabUploaded', { count: documents.length })}
                  </button>
                  <button
                    type="button"
                    role="tab"
                    id="tab-records"
                    aria-selected={activeTab === 'records'}
                    onClick={() => setActiveTab('records')}
                    className={cn(
                      'pb-gutter-sm border-b-2 font-label text-label-lg cursor-pointer transition-colors duration-state-change',
                      activeTab === 'records'
                        ? 'border-primary text-primary'
                        : 'border-transparent text-on-surface-variant hover:text-on-surface',
                    )}
                  >
                    {t('documents.tabRecords', { count: records.length })}
                  </button>
                </div>

                <div className="flex flex-wrap items-center gap-gutter-sm pb-gutter-sm">
                  <Input
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder={t('documents.filterSearch')}
                    aria-label={t('documents.filterSearch')}
                    className="w-52"
                  />
                  <Select
                    value={typeFilter}
                    onChange={(e) => setTypeFilter(e.target.value)}
                    aria-label={t('documents.typeCol')}
                  >
                    <option value="all">{t('documents.allTypes')}</option>
                    <option value="purchase_order">Purchase Order</option>
                    <option value="invoice">Invoice</option>
                    <option value="grn">GRN</option>
                    <option value="delivery_note">Delivery Note</option>
                    <option value="bank_statement">Bank Statement</option>
                    <option value="payment_receipt">Payment Advice</option>
                    <option value="other">Unknown / Other</option>
                  </Select>
                  <Select
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    aria-label={t('documents.statusCol')}
                  >
                    <option value="all">{t('documents.allStatuses')}</option>
                    <option value="verified">{t('status.verified')}</option>
                    <option value="extracted">{t('status.extracted')}</option>
                    <option value="needs_review">{t('status.needs_review')}</option>
                    <option value="processing">Processing</option>
                    <option value="failed">{t('status.failed')}</option>
                  </Select>

                  {activeTab === 'uploaded' ? (
                    <div
                      className="inline-flex rounded-md border border-outline-variant p-0.5 bg-surface-container-low"
                      role="group"
                      aria-label="Document layout view"
                    >
                      <button
                        type="button"
                        onClick={() => setViewMode('cards')}
                        aria-label="3D card grid view"
                        className={cn(
                          'p-1.5 rounded cursor-pointer transition-colors',
                          viewMode === 'cards'
                            ? 'bg-primary text-on-primary'
                            : 'text-on-surface-variant hover:text-on-surface',
                        )}
                      >
                        <LayoutGrid className="w-4 h-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setViewMode('table')}
                        aria-label="Table view"
                        className={cn(
                          'p-1.5 rounded cursor-pointer transition-colors',
                          viewMode === 'table'
                            ? 'bg-primary text-on-primary'
                            : 'text-on-surface-variant hover:text-on-surface',
                        )}
                      >
                        <List className="w-4 h-4" />
                      </button>
                    </div>
                  ) : null}
                </div>
              </div>

              {/* Tab Panel 1: Uploaded Documents */}
              <div
                role="tabpanel"
                aria-labelledby="tab-uploaded"
                hidden={activeTab !== 'uploaded'}
              >
                {filteredDocs.length === 0 ? (
                  <div className="p-gutter-lg">
                    <EmptyState
                      title={t('empty.noActivity')}
                      description={t('empty.noActivityDesc')}
                    />
                  </div>
                ) : viewMode === 'cards' ? (
                  <div className="p-gutter-lg grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-gutter-md">
                    {filteredDocs.map((doc) => {
                      const rec = recordByDocId.get(doc.id)
                      const recNo = rec?.record_number ?? doc.record_number ?? null
                      const extStatus =
                        rec?.extraction_status ??
                        doc.extraction_status ??
                        doc.processing_status
                      const theme = getDocTypeTheme(doc.document_type)
                      return (
                        <TiltCard3D
                          key={doc.id}
                          glowColor={theme.glowRgba}
                          className={cn(
                            'p-gutter-md flex flex-col justify-between gap-gutter-md border',
                            theme.borderClass,
                          )}
                        >
                          <div className="flex flex-col gap-3">
                            <div className="flex items-start justify-between gap-2">
                              <div className="flex items-center gap-2.5 min-w-0">
                                <div
                                  className={cn(
                                    'w-10 h-10 rounded-lg border flex items-center justify-center shrink-0',
                                    theme.bgTint,
                                    theme.borderClass,
                                  )}
                                >
                                  {renderDocIcon(doc.document_type)}
                                </div>
                                <div className="min-w-0">
                                  <span
                                    className={cn(
                                      'font-mono text-[11px] uppercase tracking-wider',
                                      theme.accentText,
                                    )}
                                  >
                                    {theme.label}
                                  </span>
                                  <p className="font-label text-label-lg text-on-surface truncate">
                                    {doc.file_name}
                                  </p>
                                </div>
                              </div>
                              <StatusBadge status={doc.processing_status} />
                            </div>

                            <div className="grid grid-cols-2 gap-2 text-xs rounded-lg bg-surface-container-lowest/70 border border-outline-variant p-2.5">
                              <div>
                                <span className="text-on-surface-variant block">
                                  Record Ref
                                </span>
                                <span className="font-mono text-primary font-medium">
                                  {recNo ??
                                    (doc.transaction_count
                                      ? `${doc.transaction_count} txns`
                                      : 'Statement')}
                                </span>
                              </div>
                              <div className="text-right">
                                <span className="text-on-surface-variant block">
                                  Uploaded
                                </span>
                                <span className="font-mono text-on-surface tabular-nums">
                                  {formatDateIso(doc.uploaded_at)}
                                </span>
                              </div>
                              {doc.sha256_checksum ? (
                                <div className="col-span-2 pt-1 border-t border-outline-variant/60 flex items-center justify-between font-mono text-[11px] text-on-surface-variant">
                                  <span>{formatShortSha(doc.sha256_checksum)}</span>
                                  {doc.file_size_bytes ? (
                                    <span>{formatBytes(doc.file_size_bytes)}</span>
                                  ) : null}
                                </div>
                              ) : null}
                            </div>
                          </div>

                          <div className="flex items-center justify-between gap-2 pt-2 border-t border-outline-variant">
                            <StatusBadge status={extStatus} />
                            <div className="flex items-center gap-1.5">
                              <Button
                                variant="outline"
                                size="sm"
                                aria-label={`Preview ${doc.file_name}`}
                                onClick={() => setPreviewDoc(doc)}
                              >
                                <Eye className="w-3.5 h-3.5" />
                              </Button>
                              {doc.document_type === 'bank_statement' ? (
                                <Link to="/reconciliation">
                                  <Button variant="outline" size="sm">
                                    {t('nav.reconciliation')}
                                  </Button>
                                </Link>
                              ) : extStatus === 'needs_review' ? (
                                <Link to={`/documents/${doc.id}/review`}>
                                  <Button size="sm">{t('documents.reviewDoc')}</Button>
                                </Link>
                              ) : (
                                <Link to={`/documents/${doc.id}/review`}>
                                  <Button variant="outline" size="sm">
                                    {extStatus === 'verified' ? t('common.inspect') : t('documents.reviewDoc')}
                                  </Button>
                                </Link>
                              )}
                            </div>
                          </div>
                        </TiltCard3D>
                      )
                    })}
                  </div>
                ) : (
                  <TableWrapper label="Uploaded documents table">
                    <Table>
                      <TableHeader>
                        <tr>
                          <TableHead>{t('documents.fileCol')}</TableHead>
                          <TableHead>{t('documents.typeCol')}</TableHead>
                          <TableHead>{t('extraction.recordNo')}</TableHead>
                          <TableHead>{t('documents.uploadedCol')}</TableHead>
                          <TableHead>{t('documents.statusCol')}</TableHead>
                          <TableHead>{t('status.extracted')}</TableHead>
                          <TableHead className="text-right">{t('documents.actionsCol')}</TableHead>
                        </tr>
                      </TableHeader>
                      <TableBody>
                        {filteredDocs.map((doc) => {
                          const rec = recordByDocId.get(doc.id)
                          const recNo =
                            rec?.record_number ?? doc.record_number ?? null
                          const extStatus =
                            rec?.extraction_status ??
                            doc.extraction_status ??
                            (doc.processing_status === 'failed'
                              ? 'failed'
                              : doc.processing_status === 'processed'
                                ? 'extracted'
                                : doc.processing_status)
                          const isInFlight =
                            doc.processing_status === 'uploaded' ||
                            doc.processing_status === 'queued' ||
                            doc.processing_status === 'processing'
                          const theme = getDocTypeTheme(doc.document_type)
                          return (
                            <TableRow key={doc.id}>
                              <TableCell>
                                <div className="flex flex-col">
                                  <span className="font-label text-label-lg text-on-surface">
                                    {doc.file_name}
                                  </span>
                                  <span className="font-mono text-mono-sm text-on-surface-variant">
                                    {formatShortSha(doc.sha256_checksum)}
                                    {doc.file_size_bytes
                                      ? ` · ${formatBytes(doc.file_size_bytes)}`
                                      : ''}
                                  </span>
                                </div>
                              </TableCell>
                              <TableCell>
                                <span
                                  className={cn(
                                    'inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full border text-xs font-label',
                                    theme.bgTint,
                                    theme.borderClass,
                                    theme.accentText,
                                  )}
                                >
                                  {humanizeDocumentType(doc.document_type)}
                                </span>
                              </TableCell>
                              <TableCell>
                                {recNo ? (
                                  <span className="font-mono text-mono-md text-primary">
                                    {recNo}
                                  </span>
                                ) : (
                                  <span className="font-mono text-mono-sm text-on-surface-variant">
                                    {doc.document_type === 'bank_statement' ||
                                      doc.document_type === 'payment_receipt'
                                      ? doc.transaction_count
                                        ? `${doc.transaction_count} txns extracted`
                                        : 'Banking'
                                      : 'Unclassified'}
                                  </span>
                                )}
                              </TableCell>
                              <TableCell className="tabular-nums">
                                <span className="font-body text-body-sm text-on-surface-variant">
                                  {formatDateIso(doc.uploaded_at)}
                                </span>
                              </TableCell>
                              <TableCell>
                                <StatusBadge status={doc.processing_status} />
                              </TableCell>
                              <TableCell>
                                <StatusBadge status={extStatus} />
                              </TableCell>
                              <TableCell className="text-right">
                                {doc.processing_status === 'failed' ||
                                  doc.processing_status === 'uploaded' ? (
                                  <Button
                                    size="sm"
                                    variant={
                                      doc.processing_status === 'failed'
                                        ? 'primary'
                                        : 'outline'
                                    }
                                    disabled={retryingId === doc.id}
                                    onClick={() =>
                                      void handleRetryProcess(doc.id, doc.file_name)
                                    }
                                  >
                                    {retryingId === doc.id
                                        ? t('common.loading')
                                        : doc.processing_status === 'failed'
                                    ? t('documents.retryProcess')
                                    : t('common.inspect')}
                                  </Button>
                                ) : isInFlight ? (
                                  <span className="font-body text-body-sm text-on-surface-variant">
                                    {t('common.loading')}
                                  </span>
                                ) : doc.document_type === 'bank_statement' ||
                                  doc.document_type === 'payment_receipt' ? (
                                  <Link to={`/documents/${doc.id}/review`}>
                                    <Button variant="outline" size="sm">
                                      {t('common.inspect')}
                                    </Button>
                                  </Link>
                                ) : extStatus === 'needs_review' ? (
                                  <Link to={`/documents/${doc.id}/review`}>
                                    <Button size="sm">{t('documents.reviewDoc')}</Button>
                                  </Link>
                                ) : (
                                  <Link to={`/documents/${doc.id}/review`}>
                                    <Button variant="outline" size="sm">
                                      {extStatus === 'verified' ? t('common.inspect') : t('documents.reviewDoc')}
                                    </Button>
                                  </Link>
                                )}
                              </TableCell>
                            </TableRow>
                          )
                        })}
                      </TableBody>
                    </Table>
                  </TableWrapper>
                )}
              </div>

              {/* Tab Panel 2: Extracted Financial Records */}
              <div
                role="tabpanel"
                aria-labelledby="tab-records"
                hidden={activeTab !== 'records'}
              >
                {filteredRecords.length === 0 ? (
                  <div className="p-gutter-lg">
                    <EmptyState
                      title="No extracted financial records"
                      description="Upload and process a Purchase Order, GRN, or Invoice to populate normalized records."
                    />
                  </div>
                ) : (
                  <TableWrapper label="Extracted financial records table">
                    <Table>
                      <TableHeader>
                        <tr>
                          <TableHead>{t('extraction.recordNo')}</TableHead>
                          <TableHead>{t('documents.typeCol')}</TableHead>
                          <TableHead>{t('extraction.counterparty')}</TableHead>
                          <TableHead className="text-right">{t('extraction.totalAmount')}</TableHead>
                          <TableHead>{t('documents.statusCol')}</TableHead>
                        </tr>
                      </TableHeader>
                      <TableBody>
                        {filteredRecords.map((rec) => {
                          const theme = getDocTypeTheme(rec.record_type)
                          return (
                            <TableRow key={rec.id}>
                              <TableCell>
                                <Link
                                  to={`/documents/${rec.document_id}/review`}
                                  className="font-mono text-mono-md text-primary hover:underline"
                                >
                                  {rec.record_number ?? rec.id.slice(0, 8)}
                                </Link>
                              </TableCell>
                              <TableCell>
                                <span
                                  className={cn(
                                    'inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full border text-xs font-label',
                                    theme.bgTint,
                                    theme.borderClass,
                                    theme.accentText,
                                  )}
                                >
                                  {humanizeDocumentType(rec.record_type)}
                                </span>
                              </TableCell>
                              <TableCell>
                                <span className="font-body text-body-sm text-on-surface">
                                  {rec.party_name ?? '—'}
                                </span>
                              </TableCell>
                              <TableCell className="text-right tabular-nums">
                                {rec.currency === null ? (
                                  <span className="font-mono text-mono-sm text-warning">
                                    Currency NULL
                                  </span>
                                ) : (
                                  <span className="font-mono text-mono-md text-on-surface">
                                    {formatMoney(rec.total_amount, rec.currency)}
                                  </span>
                                )}
                              </TableCell>
                              <TableCell>
                                <StatusBadge status={rec.extraction_status} />
                              </TableCell>
                            </TableRow>
                          )
                        })}
                      </TableBody>
                    </Table>
                  </TableWrapper>
                )}
              </div>
            </Card>
          </>
        )}

        {/* Quick Preview Modal */}
        <Dialog
          open={Boolean(previewDoc)}
          onClose={() => setPreviewDoc(null)}
          labelledBy="doc-preview-title"
          className="max-w-3xl"
        >
          {previewDoc ? (
            <>
              <div className="px-gutter-lg py-gutter-md bg-surface-container-low/90 border-b border-outline-variant flex items-center justify-between gap-2">
                <div>
                  <h2
                    id="doc-preview-title"
                    className="font-headline text-headline-md text-on-surface"
                  >
                    {previewDoc.file_name}
                  </h2>
                  <p className="font-mono text-xs text-on-surface-variant">
                    {humanizeDocumentType(previewDoc.document_type)} ·{' '}
                    {previewDoc.processing_status}
                  </p>
                </div>
                <Button
                  variant="outline"
                  size="icon"
                  aria-label="Close preview"
                  onClick={() => setPreviewDoc(null)}
                >
                  <X className="w-4 h-4" />
                </Button>
              </div>
              <div className="p-gutter-lg bg-background/90 space-y-4">
                {previewUrl ? (
                  <iframe
                    src={previewUrl}
                    title={previewDoc.file_name}
                    className="w-full h-[460px] rounded border border-outline-variant bg-surface"
                  />
                ) : (
                  <div className="rounded-lg border border-outline-variant bg-surface-container-low/70 p-6 text-center space-y-2">
                    <p className="font-body text-body-md text-on-surface">
                      Structured preview available in Extraction Review for mock
                      documents.
                    </p>
                    <p className="font-mono text-xs text-on-surface-variant">
                      Switch to Live API mode in Settings to render original
                      uploaded PDF/PNG bytes from `/api/v1/documents/{'{id}'}/file`.
                    </p>
                  </div>
                )}
                <div className="flex justify-end gap-2">
                  <Link
                    to={
                      previewDoc.document_type === 'bank_statement'
                        ? '/transactions'
                        : `/documents/${previewDoc.id}/review`
                    }
                    onClick={() => setPreviewDoc(null)}
                  >
                    <Button>{t('common.inspect')}</Button>
                  </Link>
                </div>
              </div>
            </>
          ) : null}
        </Dialog>
      </AppShell>
      )
}
