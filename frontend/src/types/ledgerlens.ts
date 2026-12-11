export type DocumentType =
  | 'purchase_order'
  | 'invoice'
  | 'grn'
  | 'bank_statement'
  | 'delivery_note'
  | 'payment_receipt'
  | 'credit_note'
  | 'debit_note'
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
  | 'reversed'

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
  total_overpayment?: number
}

export interface DashboardSummaryResponse {
  total_invoiced: number
  total_confirmed_paid: number
  total_confirmed_outstanding: number
  pending_review_amount: number
  total_overpayment?: number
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
  error_message?: string | null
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

export interface PaymentEvidenceItem {
  id: string
  supporting_document_id: string
  file_name?: string | null
  document_type?: string | null
  evidence_type: string
  external_reference?: string | null
  reported_amount?: number | null
  currency?: string | null
  transaction_date?: string | null
  notes?: string | null
  created_at: string
}

export interface PaymentAllocationSummary {
  match_id: string
  invoice_record_id: string
  invoice_number?: string | null
  allocated_amount: number
  currency: string
  match_status: MatchStatus | string
  allocation_method: string
  evidence_reference?: string | null
  is_overpayment?: boolean
  verified_at?: string | null
  reversed_at?: string | null
  reversal_reason?: string | null
}

export interface BankTransactionItem {
  id: string
  payment_id?: string
  document_id: string
  source_file_name?: string
  source_file?: string | null
  external_reference: string | null
  transaction_date: string | null
  amount: number
  allocated_amount?: number
  unallocated_amount?: number
  currency: string
  direction: PaymentDirection
  sender_name: string | null
  receiver_name: string | null
  reference_text: string | null
  source_row_number: number | null
  payment_method?: string
  verification_status?: string
  event_role?: string
  is_duplicate?: boolean
  duplicate_of_payment_id?: string | null
  allocations?: PaymentAllocationSummary[]
  evidence_links?: PaymentEvidenceItem[]
  extraction_status?: ExtractionStatus
  validation_warnings?: string[]
  field_evidence?: FieldEvidence[]
}

export interface PaymentEventListResponse {
  payments: BankTransactionItem[]
  total: number
}

export interface ClassificationCandidate {
  document_type: DocumentType | string
  confidence: number
  rationale?: string | null
}

export interface PurchaseOrderExtractedData {
  schema_type: 'purchase_order'
  po_number: string | null
  po_date: string | null
  buyer: string | null
  seller: string | null
  currency: string | null
  line_items: Array<{
    description: string
    ordered_quantity: string | number | null
    unit_price: string | number | null
    line_total: string | number | null
  }>
  subtotal: string | number | null
  tax_amount: string | number | null
  tax_information: string | null
  total_amount: string | number | null
  delivery_terms: string | null
}

export interface GRNExtractedData {
  schema_type: 'grn'
  grn_number: string | null
  associated_po_reference: string | null
  supplier: string | null
  buyer: string | null
  receipt_date: string | null
  currency: string | null
  line_items: Array<{
    description: string
    received_quantity: string | number | null
    accepted_quantity: string | number | null
    rejected_quantity: string | number | null
    unit?: string | null
  }>
}

export interface InvoiceExtractedData {
  schema_type: 'invoice'
  invoice_number: string | null
  invoice_date: string | null
  due_date: string | null
  po_reference: string | null
  buyer: string | null
  seller: string | null
  currency: string | null
  line_items: Array<{
    description: string
    quantity: string | number | null
    unit_price: string | number | null
    line_total: string | number | null
  }>
  subtotal: string | number | null
  tax_amount: string | number | null
  tax_details: string | null
  total_amount: string | number | null
}

export interface BankStatementTransactionRow {
  row_number: number | null
  transaction_date: string | null
  description: string | null
  debit_amount: string | number | null
  credit_amount: string | number | null
  balance: string | number | null
  transaction_reference: string | null
  sender_name: string | null
  receiver_name: string | null
  currency: string | null
}

export interface BankStatementExtractedData {
  schema_type: 'bank_statement'
  bank_name: string | null
  account_identification: string | null
  account_holder: string | null
  statement_period: string | null
  currency: string | null
  opening_balance: string | number | null
  closing_balance: string | number | null
  transactions: BankStatementTransactionRow[]
}

export interface PaymentAdviceExtractedData {
  schema_type: 'payment_advice'
  transaction_reference: string | null
  transaction_date: string | null
  sender: string | null
  receiver: string | null
  amount: string | number | null
  currency: string | null
  direction: PaymentDirection
  utr_reference: string | null
  payment_description: string | null
  remittance_details: string | null
}

export interface DeliveryNoteExtractedData {
  schema_type: 'delivery_note'
  delivery_note_number: string | null
  po_reference: string | null
  invoice_reference: string | null
  delivery_date: string | null
  supplier: string | null
  recipient: string | null
  delivered_quantities: string | number | null
  currency: string | null
  line_items: Array<{
    description: string
    delivered_quantity: string | number | null
    unit?: string | null
  }>
}

export interface UnknownDocumentExtractedData {
  schema_type: 'unknown'
  reason: string
  detected_summary?: string | null
  candidate_types: ClassificationCandidate[]
}

export type ExtractedData =
  | PurchaseOrderExtractedData
  | GRNExtractedData
  | InvoiceExtractedData
  | BankStatementExtractedData
  | PaymentAdviceExtractedData
  | DeliveryNoteExtractedData
  | UnknownDocumentExtractedData

export interface DocumentExtractionResponse {
  document_id: string | null
  document_type: DocumentType | string
  classification_confidence?: number | null
  classification_evidence?: string[]
  candidate_types?: ClassificationCandidate[]
  extraction_status: ExtractionStatus
  extracted_data?: ExtractedData | null
  extracted_fields: ExtractedFieldsPayload | null
  field_evidence: FieldEvidence[]
  validation_errors?: string[]
  requires_review?: boolean
  warnings?: string[]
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
  allocation_method?: string
  evidence_reference?: string | null
  is_overpayment?: boolean
  verified_at?: string | null
  reversed_at?: string | null
  reversal_reason?: string | null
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
  confirmed_debit_adjustments?: number
  confirmed_credit_adjustments?: number
  confirmed_write_offs?: number
  confirmed_fee_waivers?: number
  confirmed_fx_rounding?: number
  confirmed_recoveries?: number
  net_payable_amount?: number | null
  overpayment_amount?: number
  invoice_status?: string
}

export interface InvoiceAdjustmentItem {
  id: string
  invoice_record_id: string
  source_document_id?: string | null
  adjustment_type: string
  adjustment_amount: number
  currency: string
  effective_date: string
  verification_status: string
  reference_number?: string | null
  notes?: string | null
  created_at: string
}

export interface InvoiceStatusHistoryItem {
  id: string
  invoice_record_id: string
  source_document_id?: string | null
  status: string
  effective_at: string
  verification_status: string
  reason?: string | null
  created_at: string
}

export interface InvoiceHistoryResponse {
  balance_summary: InvoiceReconciliationResponse
  allocations: PaymentAllocationSummary[]
  adjustments: InvoiceAdjustmentItem[]
  status_history: InvoiceStatusHistoryItem[]
}

export interface VerificationActionRequest {
  notes?: string | null
  reviewer_name?: string | null
  allow_overpayment?: boolean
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
