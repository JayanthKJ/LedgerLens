export type DocumentType =
  | 'purchase_order'
  | 'invoice'
  | 'grn'
  | 'bank_statement'
  | 'delivery_note'
  | 'payment_receipt'
  | 'contract'
  | 'other'

export type ProcessingStatus =
  | 'uploaded'
  | 'queued'
  | 'processing'
  | 'processed'
  | 'failed'

export type RecordType =
  | 'purchase_order'
  | 'invoice'
  | 'grn'
  | 'delivery_note'

export type ExtractionStatus =
  | 'extracted'
  | 'needs_review'
  | 'verified'
  | 'failed'

export type PaymentDirection = 'credit' | 'debit' | 'unknown'

export type LinkRelationshipType =
  | 'po_to_invoice'
  | 'po_to_grn'
  | 'invoice_to_delivery'

export type LinkStatus =
  | 'suggested'
  | 'pending_review'
  | 'confirmed'
  | 'rejected'

export type MatchStatus =
  | 'pending_review'
  | 'confirmed'
  | 'rejected'
  | 'unmatched'

export type DiscrepancyType =
  | 'unmatched_payment'
  | 'missing_document'
  | 'amount_mismatch'
  | 'duplicate_document'
  | 'ambiguous_relationship'
  | 'over_allocation_attempt'

export type DiscrepancySeverity = 'low' | 'medium' | 'high'
export type DiscrepancyStatus = 'open' | 'resolved' | 'dismissed'

export interface ApiErrorEnvelope {
  error: {
    code: string
    message: string
    details: unknown
  }
}

export interface HealthResponse {
  status: string
  application: string
}

export interface CurrencyDashboardSummary {
  currency: string
  total_invoiced: number
  total_confirmed_paid: number
  total_confirmed_outstanding: number
  pending_review_amount: number
}

export interface DashboardSummaryResponse {
  total_invoiced: number
  total_confirmed_paid: number
  total_confirmed_outstanding: number
  pending_review_amount: number
  open_discrepancies: number
  currency: string | null
  currency_breakdown?: CurrencyDashboardSummary[]
}

export interface DocumentUploadResponse {
  document_id: string
  file_name: string
  document_type: DocumentType | string
  processing_status: ProcessingStatus
  uploaded_at: string
}

export interface DocumentListItem {
  id: string
  file_name: string
  document_type: DocumentType | string
  processing_status: ProcessingStatus
  uploaded_at: string
  /* Optional UI metadata available in mock mode or detail enrichment */
  sha256_checksum?: string
  file_size_bytes?: number
  record_number?: string | null
  extraction_status?: ExtractionStatus | null
  transaction_count?: number
}

export interface DocumentListResponse {
  documents: DocumentListItem[]
  total: number
}

export interface DocumentDetailResponse {
  id: string
  file_name: string
  document_type: DocumentType | string
  mime_type: string
  file_size_bytes: number
  processing_status: ProcessingStatus
  record_ids: string[]
  error_message: string | null
  sha256_checksum?: string
  uploaded_at?: string
}

export interface DocumentProcessResponse {
  document_id: string
  processing_status: ProcessingStatus
  message: string
}

export interface LineItem {
  description: string
  quantity: string | number
  unit_price: number | string
  line_total: number | string
}

export interface FieldEvidence {
  field: string
  page: number | null
  row: number | null
  text: string
  region?: string | null
}

export interface ExtractedFieldsPayload {
  record_type?: RecordType | string
  record_number?: string | null
  buyer_name?: string | null
  seller_name?: string | null
  issue_date?: string | null
  due_date?: string | null
  currency?: string | null
  total_amount?: number | null
  accepted_quantity?: number | string | null
  line_items?: LineItem[]
  extraction_data?: Record<string, unknown>
}

export interface BankTransactionItem {
  id: string
  document_id: string
  source_file_name?: string
  external_reference: string | null
  transaction_date: string | null
  amount: number
  currency: string
  direction: PaymentDirection
  sender_name: string | null
  receiver_name: string | null
  reference_text: string | null
  source_row_number: number | null
}

export interface DocumentExtractionResponse {
  document_id: string | null
  document_type: DocumentType | string
  extraction_status: ExtractionStatus
  extracted_fields: ExtractedFieldsPayload | null
  field_evidence: FieldEvidence[]
  records: Record<string, unknown>[]
  bank_transactions: BankTransactionItem[]
}

export interface RecordListItem {
  id: string
  document_id: string
  record_type: RecordType | string
  record_number: string | null
  party_name: string | null
  total_amount: number | null
  currency: string | null
  issue_date: string | null
  extraction_status: ExtractionStatus
}

export interface RecordListResponse {
  records: RecordListItem[]
  total: number
}

export interface SourceDocumentMeta {
  id: string
  file_name: string
  document_type: DocumentType | string
  mime_type: string
  processing_status: ProcessingStatus
}

export interface TransactionLinkItem {
  id: string
  source_record_id: string
  target_record_id: string
  relationship_type: LinkRelationshipType
  confidence_score: number | null
  status: LinkStatus
  match_reasons: string[]
  notes?: string | null
}

export interface RecordDetailResponse {
  id: string
  document_id: string
  record_type: RecordType | string
  record_number: string | null
  buyer_name: string | null
  seller_name: string | null
  issue_date: string | null
  due_date: string | null
  currency: string | null
  total_amount: number | null
  line_items: LineItem[]
  extraction_data: Record<string, unknown>
  field_evidence: FieldEvidence[]
  extraction_status: ExtractionStatus
  source_document: SourceDocumentMeta
  links: TransactionLinkItem[]
  created_at: string
  updated_at: string
}

export interface FieldCorrectionRequest {
  corrections: Record<string, unknown>
  reviewer_name?: string | null
  notes?: string | null
}

export interface LinkSuggestionsResponse {
  links: TransactionLinkItem[]
}

export interface LinkReviewRequest {
  status: 'confirmed' | 'rejected'
  notes?: string | null
}

export interface ReconciliationRunRequest {
  invoice_ids?: string[] | null
  payment_ids?: string[] | null
}

export interface ReconciliationRunResponse {
  status: 'completed'
  matches_created: number
  matches_updated: number
  unmatched_payments: number
}

export interface PaymentMatchItem {
  id: string
  payment_id: string
  invoice_record_id: string
  allocated_amount: number
  currency: string
  confidence_score: number | null
  match_status: MatchStatus
  match_reasons: string[]
}

export interface PaymentMatchListResponse {
  matches: PaymentMatchItem[]
  total: number
}

export interface InvoiceReconciliationResponse {
  invoice_record_id: string
  invoice_number: string | null
  invoice_amount: number
  confirmed_paid: number
  pending_payment: number
  confirmed_outstanding: number
  projected_outstanding_if_pending_approved: number
  currency: string
}

export interface VerificationActionRequest {
  notes?: string | null
  reviewer_name?: string | null
}

export interface VerificationActionResponse {
  match_id: string
  match_status: MatchStatus
  invoice_record_id: string
  updated_confirmed_outstanding: number
  currency: string
}

export interface DiscrepancyListItem {
  id: string
  discrepancy_type: DiscrepancyType | string
  description: string
  severity: DiscrepancySeverity
  status: DiscrepancyStatus
  related_payment_id: string | null
  related_record_id: string | null
}

export interface DiscrepancyListResponse {
  discrepancies: DiscrepancyListItem[]
  total: number
}

export interface DiscrepancyDetailResponse {
  id: string
  discrepancy_type: DiscrepancyType | string
  description: string
  severity: DiscrepancySeverity
  status: DiscrepancyStatus
  related_record_id: string | null
  related_payment_id: string | null
  related_record: RecordListItem | null
  related_payment: BankTransactionItem | null
  source_documents: SourceDocumentMeta[]
  created_at: string
  resolved_at: string | null
}

export interface TimelineEventItem {
  event_type: string
  event_date: string
  description: string
  source_document_id: string | null
}

export interface TransactionTimelineResponse {
  invoice_record_id: string
  invoice_number: string | null
  events: TimelineEventItem[]
}

export interface AuditTrailEntry {
  id: string
  timestamp: string
  event: string
  actor: string
  source_reference: string
  document_id?: string | null
}

export interface NotificationItem {
  id: string
  title: string
  reference: string
  badgeTone: 'warning' | 'danger' | 'success' | 'info'
  message: string
  timestamp: string
  read: boolean
  route: string
}

export type ThemeMode = 'light' | 'dark' | 'system'
export type DataMode = 'mock' | 'api'

export interface WorkspaceSettings {
  organisationName: string
  syntheticTaxId: string
  reviewerLabel: string
  defaultCurrency: 'INR' | 'USD'
  dataMode: DataMode
  nullCurrencyGuard: boolean
  duplicateChecksumGuard: boolean
  exactReferenceAutoConfirm: boolean
  enforceAllocationCeiling: boolean
  themeMode: ThemeMode
}
