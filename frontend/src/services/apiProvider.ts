import type {
  ApiErrorEnvelope,
  AuditTrailEntry,
  BankTransactionItem,
  DashboardSummaryResponse,
  DiscrepancyDetailResponse,
  DiscrepancyListResponse,
  DocumentDetailResponse,
  DocumentExtractionResponse,
  DocumentListResponse,
  DocumentProcessResponse,
  DocumentType,
  DocumentUploadResponse,
  FieldCorrectionRequest,
  HealthResponse,
  InvoiceReconciliationResponse,
  LinkReviewRequest,
  LinkSuggestionsResponse,
  NotificationItem,
  PaymentMatchListResponse,
  ReconciliationRunRequest,
  ReconciliationRunResponse,
  RecordDetailResponse,
  RecordListResponse,
  TransactionLinkItem,
  TransactionTimelineResponse,
  VerificationActionRequest,
  VerificationActionResponse,
} from '@/types/ledgerlens'
import type { LedgerLensDataProvider } from './dataProvider'

const DEFAULT_BASE_URL = 'http://localhost:8000/api/v1'

function getBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined
  return (configured && configured.trim() ? configured : DEFAULT_BASE_URL).replace(
    /\/+$/,
    '',
  )
}

async function extractApiErrorMessage(
  res: Response,
  fallback: string,
): Promise<string> {
  try {
    const errBody = (await res.json()) as Partial<ApiErrorEnvelope>
    if (errBody?.error?.message) {
      return `${errBody.error.code}: ${errBody.error.message}`
    }
  } catch {
    // ignore non-JSON errors
  }
  return fallback
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const url = `${getBaseUrl()}${path}`
  const res = await fetch(url, init)
  if (!res.ok) {
    throw new Error(
      await extractApiErrorMessage(res, `Request failed (${res.status})`),
    )
  }
  return (await res.json()) as T
}

function toQueryString(
  params?: Record<string, string | number | undefined | null>,
): string {
  if (!params) return ''
  const sp = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '' && v !== 'all') {
      sp.set(k, String(v))
    }
  }
  const str = sp.toString()
  return str ? `?${str}` : ''
}

export const apiProvider: LedgerLensDataProvider = {
  mode: 'api',

  async getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>('/health')
  },

  async getDashboardSummary(
    currency?: string,
  ): Promise<DashboardSummaryResponse> {
    return requestJson<DashboardSummaryResponse>(
      `/dashboard/summary${toQueryString({ currency })}`,
    )
  },

  async listDocuments(filters): Promise<DocumentListResponse> {
    return requestJson<DocumentListResponse>(
      `/documents${toQueryString(filters)}`,
    )
  },

  async uploadDocument(
    file: File,
    documentType?: DocumentType | string,
  ): Promise<DocumentUploadResponse> {
    const form = new FormData()
    form.append('file', file)
    if (documentType) {
      form.append('document_type', documentType)
    }
    return requestJson<DocumentUploadResponse>('/documents/upload', {
      method: 'POST',
      body: form,
    })
  },

  async processDocument(documentId: string): Promise<DocumentProcessResponse> {
    return requestJson<DocumentProcessResponse>(
      `/documents/${documentId}/process`,
      { method: 'POST' },
    )
  },

  async getDocument(documentId: string): Promise<DocumentDetailResponse> {
    return requestJson<DocumentDetailResponse>(`/documents/${documentId}`)
  },

  getDocumentFileUrl(documentId: string): string {
    return `${getBaseUrl()}/documents/${documentId}/file`
  },

  async getExtraction(documentId: string): Promise<DocumentExtractionResponse> {
    return requestJson<DocumentExtractionResponse>(
      `/documents/${documentId}/extraction`,
    )
  },

  async listRecords(filters): Promise<RecordListResponse> {
    return requestJson<RecordListResponse>(`/records${toQueryString(filters)}`)
  },

  async getRecord(recordId: string): Promise<RecordDetailResponse> {
    return requestJson<RecordDetailResponse>(`/records/${recordId}`)
  },

  async correctRecordFields(
    recordId: string,
    payload: FieldCorrectionRequest,
  ): Promise<RecordDetailResponse> {
    return requestJson<RecordDetailResponse>(`/records/${recordId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },

  async listLinkSuggestions(filters): Promise<LinkSuggestionsResponse> {
    return requestJson<LinkSuggestionsResponse>(
      `/links/suggestions${toQueryString(filters)}`,
    )
  },

  async reviewLink(
    linkId: string,
    payload: LinkReviewRequest,
  ): Promise<TransactionLinkItem> {
    return requestJson<TransactionLinkItem>(`/links/${linkId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },

  async runReconciliation(
    payload?: ReconciliationRunRequest,
  ): Promise<ReconciliationRunResponse> {
    return requestJson<ReconciliationRunResponse>('/reconciliation/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload ?? {}),
    })
  },

  async listPaymentMatches(filters): Promise<PaymentMatchListResponse> {
    return requestJson<PaymentMatchListResponse>(
      `/reconciliation/matches${toQueryString(filters)}`,
    )
  },

  async getInvoiceReconciliation(
    invoiceRecordId: string,
  ): Promise<InvoiceReconciliationResponse> {
    return requestJson<InvoiceReconciliationResponse>(
      `/reconciliation/invoices/${invoiceRecordId}`,
    )
  },

  async approveMatch(
    matchId: string,
    payload?: VerificationActionRequest,
  ): Promise<VerificationActionResponse> {
    return requestJson<VerificationActionResponse>(
      `/verification/${matchId}/approve`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload ?? {}),
      },
    )
  },

  async rejectMatch(
    matchId: string,
    payload?: VerificationActionRequest,
  ): Promise<VerificationActionResponse> {
    return requestJson<VerificationActionResponse>(
      `/verification/${matchId}/reject`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload ?? {}),
      },
    )
  },

  async listDiscrepancies(filters): Promise<DiscrepancyListResponse> {
    return requestJson<DiscrepancyListResponse>(
      `/discrepancies${toQueryString(filters)}`,
    )
  },

  async getDiscrepancy(
    discrepancyId: string,
  ): Promise<DiscrepancyDetailResponse> {
    return requestJson<DiscrepancyDetailResponse>(
      `/discrepancies/${discrepancyId}`,
    )
  },

  async getTransactionTimeline(
    invoiceRecordId: string,
  ): Promise<TransactionTimelineResponse> {
    return requestJson<TransactionTimelineResponse>(
      `/transactions/${invoiceRecordId}/timeline`,
    )
  },

  async downloadInvoiceReport(invoiceRecordId: string): Promise<void> {
    const res = await fetch(
      `${getBaseUrl()}/reports/invoices/${invoiceRecordId}/pdf`,
    )
    if (!res.ok) {
      throw new Error(
        await extractApiErrorMessage(
          res,
          `Failed to download PDF report (${res.status})`,
        ),
      )
    }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `LedgerLens-Invoice-Report-${invoiceRecordId}.pdf`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  },

  async listBankTransactions(): Promise<BankTransactionItem[]> {
    const docsRes = await apiProvider.listDocuments({ limit: 100 })
    const stmtDocs = docsRes.documents.filter(
      (d) =>
        (d.document_type === 'bank_statement' ||
          d.document_type === 'payment_receipt') &&
        d.processing_status === 'processed',
    )
    const extractions = await Promise.all(
      stmtDocs.map(async (doc) => {
        try {
          const ext = await apiProvider.getExtraction(doc.id)
          // Backend NormalizedBankTransaction serializes `payment_id` (and leaves
          // duplicate/unreadable unpersisted rows with `payment_id: null`).
          return ext.bank_transactions
            .map((t): BankTransactionItem | null => {
              const raw = t as unknown as BankTransactionItem & {
                payment_id?: string | null
                amount?: number | string | null
              }
              const resolvedId = raw.id ?? raw.payment_id
              if (!resolvedId) return null
              return {
                ...raw,
                id: resolvedId,
                amount: Number(raw.amount ?? 0),
                source_file_name: doc.file_name,
              }
            })
            .filter((t): t is BankTransactionItem => t !== null)
        } catch {
          return [] as BankTransactionItem[]
        }
      }),
    )
    return extractions.flat()
  },

  async getAuditTrail(): Promise<AuditTrailEntry[]> {
    const [recordsRes, docsRes] = await Promise.all([
      apiProvider.listRecords({ record_type: 'invoice', limit: 20 }),
      apiProvider.listDocuments({ limit: 50 }),
    ])
    const docMap = new Map(docsRes.documents.map((d) => [d.id, d.file_name]))
    const timelines = await Promise.all(
      recordsRes.records.map((inv) =>
        apiProvider.getTransactionTimeline(inv.id).catch(() => null),
      ),
    )
    const entries: AuditTrailEntry[] = []
    for (const tl of timelines) {
      if (!tl) continue
      tl.events.forEach((ev, idx) => {
        entries.push({
          id: `${tl.invoice_record_id}-${idx}`,
          timestamp: ev.event_date,
          event: ev.description,
          actor: 'LedgerLens Backend',
          source_reference: ev.source_document_id
            ? docMap.get(ev.source_document_id) ?? ev.source_document_id
            : tl.invoice_number ?? 'Record',
          document_id: ev.source_document_id,
        })
      })
    }
    return entries
  },

  async getNotifications(): Promise<NotificationItem[]> {
    const [matchesRes, recordsRes, discrepanciesRes] = await Promise.all([
      apiProvider.listPaymentMatches({ status: 'pending_review', limit: 20 }),
      apiProvider.listRecords({ limit: 50 }),
      apiProvider.listDiscrepancies({ status: 'open', limit: 20 }),
    ])
    const items: NotificationItem[] = []
    for (const m of matchesRes.matches) {
      items.push({
        id: `match-${m.id}`,
        title: 'Payment Match Pending Review',
        reference: m.payment_id.slice(0, 8),
        badgeTone: 'warning',
        message: `Proposed allocation of ${m.currency} ${m.allocated_amount.toFixed(2)} awaiting verification.`,
        timestamp: 'Active queue',
        read: false,
        route: '/reconciliation',
      })
    }
    for (const r of recordsRes.records.filter(
      (rec) => rec.extraction_status === 'needs_review',
    )) {
      items.push({
        id: `rec-${r.id}`,
        title: 'Extraction Needs Review',
        reference: r.record_number ?? r.id.slice(0, 8),
        badgeTone: 'danger',
        message: `Record ${r.record_number ?? r.record_type} requires field confirmation before reconciliation.`,
        timestamp: r.issue_date ?? 'Pending',
        read: false,
        route: `/documents/${r.document_id}/review`,
      })
    }
    for (const d of discrepanciesRes.discrepancies) {
      items.push({
        id: `disc-${d.id}`,
        title: `Open Discrepancy (${d.discrepancy_type})`,
        reference: d.severity.toUpperCase(),
        badgeTone: d.severity === 'high' ? 'danger' : 'warning',
        message: d.description,
        timestamp: 'Open',
        read: false,
        route: '/reports',
      })
    }
    return items
  },

  async markAllNotificationsRead(): Promise<void> {
    // Derived from live backend state in API mode
  },

  async resetDemoData(): Promise<void> {
    // No destructive reset endpoint in API contract; callers re-fetch live data.
  },
}
