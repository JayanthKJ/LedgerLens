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
  ForecastBacktestRequest,
  ForecastCustomerListResponse,
  ForecastEvaluationListResponse,
  ForecastInvoiceListResponse,
  ForecastMetadataResponse,
  ForecastRunCreateRequest,
  ForecastRunDetailResponse,
  ForecastRunListResponse,
  HealthResponse,
  InvoiceHistoryResponse,
  InvoiceReconciliationResponse,
  LinkReviewRequest,
  LinkSuggestionsResponse,
  NotificationItem,
  PaymentEventListResponse,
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
const LOOPBACK_HOSTS = new Set(['localhost', '127.0.0.1', '::1', '[::1]'])

function getBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined
  const raw = (configured && configured.trim() ? configured : DEFAULT_BASE_URL).replace(
    /\/+$/,
    '',
  )

  if (typeof window === 'undefined') {
    return raw
  }

  const pageHost = window.location.hostname
  if (!pageHost || LOOPBACK_HOSTS.has(pageHost.toLowerCase())) {
    return raw
  }

  try {
    const parsed = new URL(raw)
    if (LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase())) {
      return parsed.pathname.replace(/\/+$/, '') || '/api/v1'
    }
  } catch {
    // Keep relative or non-standard URLs untouched
  }

  return raw
}

async function requestJson<T>(
  path: string,
  init?: RequestInit,
): Promise<T> {
  const url = `${getBaseUrl()}${path}`
  const res = await fetch(url, init)
  if (!res.ok) {
    let message = `Request failed (${res.status})`
    try {
      const errBody = (await res.json()) as Partial<ApiErrorEnvelope>
      if (errBody?.error?.message) {
        message = `${errBody.error.code}: ${errBody.error.message}`
      }
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(message)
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
    onProgress?: (pct: number) => void,
  ): Promise<DocumentUploadResponse> {
    const form = new FormData()
    form.append('file', file)
    if (documentType) {
      form.append('document_type', documentType)
    }
    if (!onProgress) {
      return requestJson<DocumentUploadResponse>('/documents/upload', {
        method: 'POST',
        body: form,
      })
    }
    const url = `${getBaseUrl()}/documents/upload`
    return new Promise<DocumentUploadResponse>((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', url)
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && ev.total > 0) {
          onProgress(Math.min(100, Math.round((ev.loaded / ev.total) * 100)))
        }
      }
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            onProgress(100)
            resolve(JSON.parse(xhr.responseText) as DocumentUploadResponse)
          } catch {
            reject(new Error('Invalid JSON response from upload endpoint'))
          }
        } else {
          let message = `Request failed (${xhr.status})`
          try {
            const errBody = JSON.parse(xhr.responseText) as Partial<ApiErrorEnvelope>
            if (errBody?.error?.message) {
              message = `${errBody.error.code}: ${errBody.error.message}`
            }
          } catch {
            // ignore non-JSON errors
          }
          reject(new Error(message))
        }
      }
      xhr.onerror = () => reject(new Error('Network error during document upload'))
      xhr.send(form)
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

  async reverseMatch(
    matchId: string,
    payload?: VerificationActionRequest,
  ): Promise<VerificationActionResponse> {
    return requestJson<VerificationActionResponse>(
      `/verification/${matchId}/reverse`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload ?? {}),
      },
    )
  },

  async getInvoiceHistory(
    invoiceRecordId: string,
  ): Promise<InvoiceHistoryResponse> {
    return requestJson<InvoiceHistoryResponse>(
      `/records/${invoiceRecordId}/history`,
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
      throw new Error(`Failed to download PDF report (${res.status})`)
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
    const res = await requestJson<PaymentEventListResponse>('/payments?limit=200')
    return res.payments
  },

  async getForecastMetadata(filters): Promise<ForecastMetadataResponse> {
    return requestJson<ForecastMetadataResponse>(
      `/forecasting/metadata${toQueryString(filters)}`,
    )
  },

  async createForecastRun(
    payload: ForecastRunCreateRequest,
  ): Promise<ForecastRunDetailResponse> {
    return requestJson<ForecastRunDetailResponse>('/forecasting/runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },

  async listForecastRuns(filters): Promise<ForecastRunListResponse> {
    return requestJson<ForecastRunListResponse>(
      `/forecasting/runs${toQueryString(filters)}`,
    )
  },

  async getForecastRun(runId: string): Promise<ForecastRunDetailResponse> {
    return requestJson<ForecastRunDetailResponse>(`/forecasting/runs/${runId}`)
  },

  async listForecastInvoices(
    runId: string,
    filters,
  ): Promise<ForecastInvoiceListResponse> {
    return requestJson<ForecastInvoiceListResponse>(
      `/forecasting/runs/${runId}/invoices${toQueryString(
        filters
          ? {
              currency: filters.currency,
              limit: filters.limit,
              offset: filters.offset,
              eligible_only:
                filters.eligible_only === undefined
                  ? undefined
                  : String(filters.eligible_only),
            }
          : undefined,
      )}`,
    )
  },

  async listForecastCustomers(
    runId: string,
    filters,
  ): Promise<ForecastCustomerListResponse> {
    return requestJson<ForecastCustomerListResponse>(
      `/forecasting/runs/${runId}/customers${toQueryString(filters)}`,
    )
  },

  async runForecastBacktest(
    payload: ForecastBacktestRequest,
  ): Promise<ForecastEvaluationListResponse> {
    return requestJson<ForecastEvaluationListResponse>('/forecasting/backtest', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  },

  async listForecastEvaluations(filters): Promise<ForecastEvaluationListResponse> {
    return requestJson<ForecastEvaluationListResponse>(
      `/forecasting/evaluations${toQueryString(filters)}`,
    )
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
