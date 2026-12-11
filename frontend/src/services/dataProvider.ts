import type {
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
  InvoiceHistoryResponse,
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

export interface LedgerLensDataProvider {
  readonly mode: 'mock' | 'api'

  getHealth(): Promise<HealthResponse>
  getDashboardSummary(currency?: string): Promise<DashboardSummaryResponse>

  listDocuments(filters?: {
    document_type?: string
    processing_status?: string
    limit?: number
    offset?: number
  }): Promise<DocumentListResponse>
  uploadDocument(
    file: File,
    documentType?: DocumentType | string,
    onProgress?: (pct: number) => void,
  ): Promise<DocumentUploadResponse>
  processDocument(documentId: string): Promise<DocumentProcessResponse>
  getDocument(documentId: string): Promise<DocumentDetailResponse>
  getDocumentFileUrl(documentId: string): string | null
  getExtraction(documentId: string): Promise<DocumentExtractionResponse>

  listRecords(filters?: {
    record_type?: string
    party_name?: string
    document_id?: string
    limit?: number
    offset?: number
  }): Promise<RecordListResponse>
  getRecord(recordId: string): Promise<RecordDetailResponse>
  correctRecordFields(
    recordId: string,
    payload: FieldCorrectionRequest,
  ): Promise<RecordDetailResponse>

  listLinkSuggestions(filters?: {
    record_id?: string
    relationship_type?: string
    status?: string
  }): Promise<LinkSuggestionsResponse>
  reviewLink(
    linkId: string,
    payload: LinkReviewRequest,
  ): Promise<TransactionLinkItem>

  runReconciliation(
    payload?: ReconciliationRunRequest,
  ): Promise<ReconciliationRunResponse>
  listPaymentMatches(filters?: {
    status?: string
    invoice_record_id?: string
    payment_id?: string
    limit?: number
    offset?: number
  }): Promise<PaymentMatchListResponse>
  getInvoiceReconciliation(
    invoiceRecordId: string,
  ): Promise<InvoiceReconciliationResponse>

  approveMatch(
    matchId: string,
    payload?: VerificationActionRequest,
  ): Promise<VerificationActionResponse>
  rejectMatch(
    matchId: string,
    payload?: VerificationActionRequest,
  ): Promise<VerificationActionResponse>
  reverseMatch(
    matchId: string,
    payload?: VerificationActionRequest,
  ): Promise<VerificationActionResponse>
  getInvoiceHistory(
    invoiceRecordId: string,
  ): Promise<InvoiceHistoryResponse>

  listDiscrepancies(filters?: {
    status?: string
    severity?: string
    discrepancy_type?: string
    limit?: number
    offset?: number
  }): Promise<DiscrepancyListResponse>
  getDiscrepancy(discrepancyId: string): Promise<DiscrepancyDetailResponse>

  getTransactionTimeline(
    invoiceRecordId: string,
  ): Promise<TransactionTimelineResponse>
  downloadInvoiceReport(invoiceRecordId: string): Promise<void>

  listBankTransactions(): Promise<BankTransactionItem[]>
  getAuditTrail(): Promise<AuditTrailEntry[]>
  getNotifications(): Promise<NotificationItem[]>
  markAllNotificationsRead(): Promise<void>
  resetDemoData(): Promise<void>
}
