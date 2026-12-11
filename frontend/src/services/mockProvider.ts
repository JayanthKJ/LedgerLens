import { fromCents, toCents } from '@/utils/format'
import type {
  AuditTrailEntry,
  BankTransactionItem,
  DashboardSummaryResponse,
  DiscrepancyDetailResponse,
  DiscrepancyListResponse,
  DocumentDetailResponse,
  DocumentExtractionResponse,
  DocumentListItem,
  DocumentListResponse,
  DocumentProcessResponse,
  DocumentType,
  DocumentUploadResponse,
  ExtractedData,
  FieldCorrectionRequest,
  ForecastBucket,
  ForecastCustomerListResponse,
  ForecastCustomerSummary,
  ForecastEvaluationListResponse,
  ForecastInvoiceContribution,
  ForecastInvoiceListResponse,
  ForecastMetadataResponse,
  ForecastRunCreateRequest,
  ForecastRunDetailResponse,
  ForecastRunListResponse,
  ForecastRunSummary,
  HealthResponse,
  InvoiceReconciliationResponse,
  LinkReviewRequest,
  LinkSuggestionsResponse,
  NotificationItem,
  PaymentMatchItem,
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

const STORAGE_KEY = 'ledgerlens_demo_state_v1'

interface MockState {
  documents: DocumentDetailResponse[]
  documentMeta: Record<
    string,
    {
      uploaded_at: string
      sha256_checksum: string
      record_number: string | null
    }
  >
  records: RecordDetailResponse[]
  bankTransactions: BankTransactionItem[]
  links: TransactionLinkItem[]
  matches: PaymentMatchItem[]
  discrepancies: DiscrepancyDetailResponse[]
  auditTrail: AuditTrailEntry[]
  notifications: NotificationItem[]
}

const DOC_IDS = {
  po: '11111111-1111-4111-8111-111111111041',
  grn: '11111111-1111-4111-8111-111111111088',
  inv: '11111111-1111-4111-8111-111111111042',
  bank: '11111111-1111-4111-8111-111111112026',
}

const REC_IDS = {
  po: '22222222-2222-4222-8222-222222221041',
  grn: '22222222-2222-4222-8222-222222221088',
  inv: '22222222-2222-4222-8222-222222221042',
}

const PAY_IDS = {
  p1: '33333333-3333-4333-8333-333333330001',
  p2: '33333333-3333-4333-8333-333333330002',
  p3: '33333333-3333-4333-8333-333333330003',
}

function createInitialMockState(): MockState {
  const links: TransactionLinkItem[] = [
    {
      id: '44444444-4444-4444-8444-444444440001',
      source_record_id: REC_IDS.po,
      target_record_id: REC_IDS.inv,
      relationship_type: 'po_to_invoice',
      confidence_score: 0.94,
      status: 'confirmed',
      match_reasons: [
        'PO number PO-2026-041 referenced on invoice',
        'Buyer and seller names agree',
      ],
      notes: 'Verified against canonical PO-2026-041 and INV-1042.',
    },
    {
      id: '44444444-4444-4444-8444-444444440002',
      source_record_id: REC_IDS.po,
      target_record_id: REC_IDS.grn,
      relationship_type: 'po_to_grn',
      confidence_score: 0.96,
      status: 'confirmed',
      match_reasons: [
        'PO number PO-2026-041 referenced on GRN',
        'Accepted quantity 100 matches ordered quantity',
      ],
      notes: 'Goods receipt matches purchase order line item.',
    },
  ]

  const records: RecordDetailResponse[] = [
    {
      id: REC_IDS.inv,
      document_id: DOC_IDS.inv,
      record_type: 'invoice',
      record_number: 'INV-1042',
      buyer_name: 'ABC Manufacturing Pvt Ltd',
      seller_name: 'XYZ Components Pvt Ltd',
      issue_date: '2026-12-01',
      due_date: '2026-12-31',
      currency: 'INR',
      total_amount: 100000.0,
      line_items: [
        {
          description: 'Industrial Control Module',
          quantity: '100',
          unit_price: 1000.0,
          line_total: 100000.0,
        },
      ],
      extraction_data: {
        purchase_order_reference: 'PO-2026-041',
        confidence_scores: {
          record_number: 0.99,
          purchase_order_reference: 0.96,
          buyer_name: 0.98,
          seller_name: 0.98,
          issue_date: 0.97,
          due_date: 0.95,
          currency: 0.99,
          total_amount: 0.99,
        },
        corrected_fields: [],
      },
      field_evidence: [
        {
          field: 'record_number',
          page: 1,
          row: null,
          text: 'Invoice No: INV-1042',
        },
        {
          field: 'purchase_order_reference',
          page: 1,
          row: null,
          text: 'PO Ref: PO-2026-041',
        },
        {
          field: 'total_amount',
          page: 1,
          row: null,
          text: 'Total Payable: INR 1,00,000.00',
        },
      ],
      extraction_status: 'extracted',
      source_document: {
        id: DOC_IDS.inv,
        file_name: 'INV-1042.pdf',
        document_type: 'invoice',
        mime_type: 'application/pdf',
        processing_status: 'processed',
      },
      links: [links[0]],
      created_at: '2026-12-01T10:32:00+05:30',
      updated_at: '2026-12-01T10:32:00+05:30',
    },
    {
      id: REC_IDS.grn,
      document_id: DOC_IDS.grn,
      record_type: 'grn',
      record_number: 'GRN-2026-088',
      buyer_name: 'ABC Manufacturing Pvt Ltd',
      seller_name: 'XYZ Components Pvt Ltd',
      issue_date: '2026-11-30',
      due_date: null,
      currency: null,
      total_amount: null,
      line_items: [
        {
          description: 'Industrial Control Module',
          quantity: '100',
          unit_price: 1000.0,
          line_total: 100000.0,
        },
      ],
      extraction_data: {
        purchase_order_reference: 'PO-2026-041',
        accepted_quantity: 100,
        needs_review_reason:
          'Currency was absent on source GRN; confirm before reconciliation.',
        confidence_scores: {
          record_number: 0.97,
          purchase_order_reference: 0.95,
          buyer_name: 0.94,
          seller_name: 0.94,
          issue_date: 0.96,
          currency: 0.0,
        },
        corrected_fields: [],
      },
      field_evidence: [
        {
          field: 'record_number',
          page: 1,
          row: null,
          text: 'GRN No: GRN-2026-088',
        },
        {
          field: 'purchase_order_reference',
          page: 1,
          row: null,
          text: 'Against PO: PO-2026-041',
        },
        {
          field: 'accepted_quantity',
          page: 1,
          row: 1,
          text: 'Received & Accepted: 100 units',
        },
      ],
      extraction_status: 'needs_review',
      source_document: {
        id: DOC_IDS.grn,
        file_name: 'GRN-2026-088.pdf',
        document_type: 'grn',
        mime_type: 'application/pdf',
        processing_status: 'processed',
      },
      links: [links[1]],
      created_at: '2026-11-30T16:05:00+05:30',
      updated_at: '2026-11-30T16:05:00+05:30',
    },
    {
      id: REC_IDS.po,
      document_id: DOC_IDS.po,
      record_type: 'purchase_order',
      record_number: 'PO-2026-041',
      buyer_name: 'ABC Manufacturing Pvt Ltd',
      seller_name: 'XYZ Components Pvt Ltd',
      issue_date: '2026-11-28',
      due_date: null,
      currency: 'INR',
      total_amount: 100000.0,
      line_items: [
        {
          description: 'Industrial Control Module',
          quantity: '100',
          unit_price: 1000.0,
          line_total: 100000.0,
        },
      ],
      extraction_data: {
        confidence_scores: {
          record_number: 0.99,
          buyer_name: 0.99,
          seller_name: 0.99,
          issue_date: 0.98,
          currency: 0.99,
          total_amount: 0.99,
        },
        corrected_fields: [],
      },
      field_evidence: [
        {
          field: 'record_number',
          page: 1,
          row: null,
          text: 'Purchase Order: PO-2026-041',
        },
        {
          field: 'total_amount',
          page: 1,
          row: null,
          text: 'Order Total: INR 1,00,000.00',
        },
      ],
      extraction_status: 'verified',
      source_document: {
        id: DOC_IDS.po,
        file_name: 'PO-2026-041.pdf',
        document_type: 'purchase_order',
        mime_type: 'application/pdf',
        processing_status: 'processed',
      },
      links: [links[0], links[1]],
      created_at: '2026-11-28T09:40:00+05:30',
      updated_at: '2026-11-28T09:40:00+05:30',
    },
  ]

  const bankTransactions: BankTransactionItem[] = [
    {
      id: PAY_IDS.p1,
      document_id: DOC_IDS.bank,
      source_file_name: 'BANK-STATEMENT-2026-12.pdf',
      external_reference: 'UTR-DEMO-AX9-001',
      transaction_date: '2026-12-03',
      amount: 30000.0,
      currency: 'INR',
      direction: 'credit',
      sender_name: 'ABC Manufacturing Pvt Ltd',
      receiver_name: 'XYZ Components Pvt Ltd',
      reference_text: 'INV-1042 PART PAYMENT',
      source_row_number: 1,
    },
    {
      id: PAY_IDS.p2,
      document_id: DOC_IDS.bank,
      source_file_name: 'BANK-STATEMENT-2026-12.pdf',
      external_reference: 'UTR-DEMO-AX9-002',
      transaction_date: '2026-12-05',
      amount: 20000.0,
      currency: 'INR',
      direction: 'credit',
      sender_name: 'ABC MFG',
      receiver_name: 'XYZ Components',
      reference_text: 'SETTLEMENT BATCH 7781',
      source_row_number: 2,
    },
    {
      id: PAY_IDS.p3,
      document_id: DOC_IDS.bank,
      source_file_name: 'BANK-STATEMENT-2026-12.pdf',
      external_reference: 'UTR-DEMO-AX9-003',
      transaction_date: '2026-12-06',
      amount: 12500.0,
      currency: 'INR',
      direction: 'credit',
      sender_name: 'Kaveri Logistics LLP',
      receiver_name: 'XYZ Components Pvt Ltd',
      reference_text: 'FREIGHT-DEC-W1',
      source_row_number: 3,
    },
  ]

  const matches: PaymentMatchItem[] = [
    {
      id: '55555555-5555-4555-8555-555555550001',
      payment_id: PAY_IDS.p1,
      invoice_record_id: REC_IDS.inv,
      allocated_amount: 30000.0,
      currency: 'INR',
      confidence_score: 0.99,
      match_status: 'confirmed',
      match_reasons: [
        'Exact invoice number INV-1042 found in bank reference (INV-1042 PART PAYMENT)',
        'Currency INR and credit direction match; allocation fits remaining payable balance',
        'Sender ABC Manufacturing Pvt Ltd agrees with invoice buyer',
      ],
    },
    {
      id: '55555555-5555-4555-8555-555555550002',
      payment_id: PAY_IDS.p2,
      invoice_record_id: REC_IDS.inv,
      allocated_amount: 20000.0,
      currency: 'INR',
      confidence_score: 0.62,
      match_status: 'pending_review',
      match_reasons: [
        'Payer name (ABC MFG) is consistent with invoice buyer (ABC Manufacturing Pvt Ltd)',
        'Currency INR and credit direction match; allocation fits remaining payable balance',
        'Auto-confirm blocked: No invoice identifier appears in bank reference (SETTLEMENT BATCH 7781)',
      ],
    },
  ]

  const discrepancies: DiscrepancyDetailResponse[] = [
    {
      id: '66666666-6666-4666-8666-666666660001',
      discrepancy_type: 'ambiguous_relationship',
      description:
        'Payment UTR-DEMO-AX9-002 (INR 20,000.00) reference "SETTLEMENT BATCH 7781" does not identify an invoice.',
      severity: 'medium',
      status: 'open',
      related_record_id: REC_IDS.inv,
      related_payment_id: PAY_IDS.p2,
      related_record: {
        id: REC_IDS.inv,
        document_id: DOC_IDS.inv,
        record_type: 'invoice',
        record_number: 'INV-1042',
        party_name: 'ABC Manufacturing Pvt Ltd',
        total_amount: 100000.0,
        currency: 'INR',
        issue_date: '2026-12-01',
        extraction_status: 'extracted',
      },
      related_payment: bankTransactions[1],
      source_documents: [
        {
          id: DOC_IDS.bank,
          file_name: 'BANK-STATEMENT-2026-12.pdf',
          document_type: 'bank_statement',
          mime_type: 'application/pdf',
          processing_status: 'processed',
        },
      ],
      created_at: '2026-12-05T11:20:00+05:30',
      resolved_at: null,
    },
    {
      id: '66666666-6666-4666-8666-666666660002',
      discrepancy_type: 'missing_document',
      description:
        'No delivery note linked to INV-1042 (invoice_to_delivery edge missing).',
      severity: 'medium',
      status: 'open',
      related_record_id: REC_IDS.inv,
      related_payment_id: null,
      related_record: {
        id: REC_IDS.inv,
        document_id: DOC_IDS.inv,
        record_type: 'invoice',
        record_number: 'INV-1042',
        party_name: 'ABC Manufacturing Pvt Ltd',
        total_amount: 100000.0,
        currency: 'INR',
        issue_date: '2026-12-01',
        extraction_status: 'extracted',
      },
      related_payment: null,
      source_documents: [
        {
          id: DOC_IDS.inv,
          file_name: 'INV-1042.pdf',
          document_type: 'invoice',
          mime_type: 'application/pdf',
          processing_status: 'processed',
        },
      ],
      created_at: '2026-12-01T10:32:00+05:30',
      resolved_at: null,
    },
    {
      id: '66666666-6666-4666-8666-666666660003',
      discrepancy_type: 'unmatched_payment',
      description:
        'Payment UTR-DEMO-AX9-003 (INR 12,500.00, Kaveri Logistics LLP) has no matching invoice.',
      severity: 'low',
      status: 'open',
      related_record_id: null,
      related_payment_id: PAY_IDS.p3,
      related_record: null,
      related_payment: bankTransactions[2],
      source_documents: [
        {
          id: DOC_IDS.bank,
          file_name: 'BANK-STATEMENT-2026-12.pdf',
          document_type: 'bank_statement',
          mime_type: 'application/pdf',
          processing_status: 'processed',
        },
      ],
      created_at: '2026-12-06T09:15:00+05:30',
      resolved_at: null,
    },
  ]

  const documents: DocumentDetailResponse[] = [
    {
      id: DOC_IDS.inv,
      file_name: 'INV-1042.pdf',
      document_type: 'invoice',
      mime_type: 'application/pdf',
      file_size_bytes: 245120,
      processing_status: 'processed',
      record_ids: [REC_IDS.inv],
      error_message: null,
    },
    {
      id: DOC_IDS.bank,
      file_name: 'BANK-STATEMENT-2026-12.pdf',
      document_type: 'bank_statement',
      mime_type: 'application/pdf',
      file_size_bytes: 412000,
      processing_status: 'processed',
      record_ids: [],
      error_message: null,
    },
    {
      id: DOC_IDS.grn,
      file_name: 'GRN-2026-088.pdf',
      document_type: 'grn',
      mime_type: 'application/pdf',
      file_size_bytes: 184320,
      processing_status: 'processed',
      record_ids: [REC_IDS.grn],
      error_message: null,
    },
    {
      id: DOC_IDS.po,
      file_name: 'PO-2026-041.pdf',
      document_type: 'purchase_order',
      mime_type: 'application/pdf',
      file_size_bytes: 198400,
      processing_status: 'processed',
      record_ids: [REC_IDS.po],
      error_message: null,
    },
  ]

  const documentMeta: MockState['documentMeta'] = {
    [DOC_IDS.inv]: {
      uploaded_at: '2026-12-01T10:30:00+05:30',
      sha256_checksum:
        '8f9ab31c90e4a1f8b2d3c4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3c412',
      record_number: 'INV-1042',
    },
    [DOC_IDS.bank]: {
      uploaded_at: '2026-12-03T14:10:00+05:30',
      sha256_checksum:
        '3b1ef890a4c2d1e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c590a4',
      record_number: null,
    },
    [DOC_IDS.grn]: {
      uploaded_at: '2026-11-30T16:02:00+05:30',
      sha256_checksum:
        '7d4ca21911e8b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a611e8',
      record_number: 'GRN-2026-088',
    },
    [DOC_IDS.po]: {
      uploaded_at: '2026-11-28T09:35:00+05:30',
      sha256_checksum:
        '1c0bd44155d2e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d655d2',
      record_number: 'PO-2026-041',
    },
  }

  const auditTrail: AuditTrailEntry[] = [
    {
      id: 'aud-1',
      timestamp: '2026-12-05 11:20 IST',
      event:
        'Flagged UTR-DEMO-AX9-002 (INR 20,000.00, SETTLEMENT BATCH 7781) as pending_review (confidence 0.62).',
      actor: 'Reconciliation Engine',
      source_reference: 'BANK-STATEMENT-2026-12.pdf · Row 2',
      document_id: DOC_IDS.bank,
    },
    {
      id: 'aud-2',
      timestamp: '2026-12-03 14:12 IST',
      event:
        'Auto-confirmed exact-reference match UTR-DEMO-AX9-001 (INR 30,000.00) to INV-1042.',
      actor: 'Reconciliation Engine (9-Guard)',
      source_reference: 'BANK-STATEMENT-2026-12.pdf · Row 1',
      document_id: DOC_IDS.bank,
    },
    {
      id: 'aud-3',
      timestamp: '2026-12-01 10:32 IST',
      event:
        'Extracted INV-1042 (INR 1,00,000.00) and linked po_to_invoice to PO-2026-041.',
      actor: 'Gemini Extraction',
      source_reference: 'INV-1042.pdf · Page 1',
      document_id: DOC_IDS.inv,
    },
    {
      id: 'aud-4',
      timestamp: '2026-11-30 16:05 IST',
      event:
        'Extracted GRN-2026-088; marked needs_review due to null currency.',
      actor: 'Gemini Extraction',
      source_reference: 'GRN-2026-088.pdf · Page 1',
      document_id: DOC_IDS.grn,
    },
    {
      id: 'aud-5',
      timestamp: '2026-11-28 09:40 IST',
      event: 'Verified PO-2026-041 (INR 1,00,000.00) extraction.',
      actor: 'Ananya Rao',
      source_reference: 'PO-2026-041.pdf · Page 1',
      document_id: DOC_IDS.po,
    },
  ]

  const notifications: NotificationItem[] = [
    {
      id: 'notif-1',
      title: 'Payment Match Pending Review',
      reference: 'UTR-DEMO-AX9-002',
      badgeTone: 'warning',
      message:
        'Proposed allocation of INR 20,000.00 to INV-1042 (confidence 0.62). Bank narration "SETTLEMENT BATCH 7781" lacks an invoice ID.',
      timestamp: '2026-12-05 11:20 IST',
      read: false,
      route: '/reconciliation',
    },
    {
      id: 'notif-2',
      title: 'Extraction Needs Currency Review',
      reference: 'GRN-2026-088.pdf',
      badgeTone: 'danger',
      message:
        'Currency field returned null on Page 1. Confirm currency before marking reconciliation-ready.',
      timestamp: '2026-11-30 16:05 IST',
      read: false,
      route: `/documents/${DOC_IDS.grn}/review`,
    },
    {
      id: 'notif-3',
      title: 'Exact-Reference Match Auto-Confirmed',
      reference: 'UTR-DEMO-AX9-001',
      badgeTone: 'success',
      message:
        'INR 30,000.00 confirmed against INV-1042 via 9-guard deterministic rule.',
      timestamp: '2026-12-03 14:12 IST',
      read: true,
      route: '/reconciliation',
    },
  ]

  return {
    documents,
    documentMeta,
    records,
    bankTransactions,
    links,
    matches,
    discrepancies,
    auditTrail,
    notifications,
  }
}

function loadState(): MockState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as MockState
      if (parsed && Array.isArray(parsed.documents) && Array.isArray(parsed.matches)) {
        return parsed
      }
    }
  } catch {
    // ignore storage parse failure
  }
  const initial = createInitialMockState()
  saveState(initial)
  return initial
}

function saveState(state: MockState) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  } catch {
    // ignore storage quota errors
  }
}

function computeInvoiceSummary(
  state: MockState,
  invoiceRecordId: string,
): InvoiceReconciliationResponse {
  const rec = state.records.find((r) => r.id === invoiceRecordId)
  if (!rec) {
    throw new Error(`Invoice record ${invoiceRecordId} not found`)
  }
  const totalCents = toCents(rec.total_amount ?? 0)
  const relMatches = state.matches.filter(
    (m) => m.invoice_record_id === invoiceRecordId,
  )
  let confirmedCents = 0
  let pendingCents = 0
  for (const m of relMatches) {
    if (m.match_status === 'confirmed') {
      confirmedCents += toCents(m.allocated_amount)
    } else if (m.match_status === 'pending_review') {
      pendingCents += toCents(m.allocated_amount)
    }
  }
  const outstandingCents = Math.max(0, totalCents - confirmedCents)
  const projectedCents = Math.max(0, outstandingCents - pendingCents)

  return {
    invoice_record_id: rec.id,
    invoice_number: rec.record_number,
    invoice_amount: fromCents(totalCents),
    confirmed_paid: fromCents(confirmedCents),
    pending_payment: fromCents(pendingCents),
    confirmed_outstanding: fromCents(outstandingCents),
    projected_outstanding_if_pending_approved: fromCents(projectedCents),
    currency: rec.currency ?? 'INR',
  }
}

function buildMinimalPdfBytes(lines: string[]): Uint8Array {
  const escapePdf = (s: string) =>
    s.replace(/\\/g, '\\\\').replace(/\(/g, '\\(').replace(/\)/g, '\\)')
  const contentOps = [
    'BT',
    '/F1 11 Tf',
    '48 760 Td',
    '15 TL',
    ...lines.map((line, idx) =>
      idx === 0 ? `(${escapePdf(line)}) Tj` : `T* (${escapePdf(line)}) Tj`,
    ),
    'ET',
  ].join('\n')

  const objects = [
    '1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n',
    '2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n',
    '3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n',
    `4 0 obj\n<< /Length ${contentOps.length} >>\nstream\n${contentOps}\nendstream\nendobj\n`,
    '5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n',
  ]

  let pdf = '%PDF-1.4\n'
  const offsets: number[] = [0]
  for (const obj of objects) {
    offsets.push(pdf.length)
    pdf += obj
  }
  const xrefPos = pdf.length
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`
  for (let i = 1; i < offsets.length; i++) {
    pdf += `${String(offsets[i]).padStart(10, '0')} 00000 n \n`
  }
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF\n`
  return new TextEncoder().encode(pdf)
}

function inferMockDocumentType(
  fileName: string,
  hint?: DocumentType | string,
): DocumentType | string {
  if (hint && hint !== 'auto' && hint !== 'other') {
    return hint
  }
  const lower = fileName.toLowerCase()
  if (/\b(po|purchase[_-]?order)\b/.test(lower) || lower.startsWith('po-')) {
    return 'purchase_order'
  }
  if (/\b(grn|goods[_-]?receipt)\b/.test(lower) || lower.startsWith('grn-')) {
    return 'grn'
  }
  if (/\b(inv|invoice)\b/.test(lower) || lower.startsWith('inv-')) {
    return 'invoice'
  }
  if (/\b(bank|statement|stmt)\b/.test(lower)) {
    return 'bank_statement'
  }
  if (/\b(payment|advice|receipt|remittance|utr)\b/.test(lower) || lower.startsWith('rcpt-')) {
    return 'payment_receipt'
  }
  if (/\b(dn|dc|delivery|challan)\b/.test(lower) || lower.startsWith('dn-') || lower.startsWith('dc-')) {
    return 'delivery_note'
  }
  return 'other'
}

function buildTypedExtractedData(
  docType: string,
  rec: RecordDetailResponse | undefined,
  txns: BankTransactionItem[],
): ExtractedData {
  if (docType === 'bank_statement') {
    return {
      schema_type: 'bank_statement',
      bank_name: 'Demo Commercial Bank',
      account_identification: 'XXXX-XXXX-8841',
      account_holder: 'XYZ Components Pvt Ltd',
      statement_period: '2026-12-01 to 2026-12-31',
      currency: txns[0]?.currency ?? 'INR',
      opening_balance: '142500.00',
      closing_balance: '205000.00',
      transactions: txns.map((t, idx) => ({
        row_number: t.source_row_number ?? idx + 1,
        transaction_date: t.transaction_date,
        description: t.reference_text,
        debit_amount: t.direction === 'debit' ? t.amount.toFixed(2) : null,
        credit_amount: t.direction === 'credit' ? t.amount.toFixed(2) : null,
        balance: null,
        transaction_reference: t.external_reference,
        sender_name: t.sender_name,
        receiver_name: t.receiver_name,
        currency: t.currency,
      })),
    }
  }

  if (docType === 'payment_receipt') {
    const tx = txns[0]
    return {
      schema_type: 'payment_advice',
      transaction_reference: tx?.external_reference ?? null,
      transaction_date: tx?.transaction_date ?? null,
      sender: tx?.sender_name ?? null,
      receiver: tx?.receiver_name ?? null,
      amount: tx ? tx.amount.toFixed(2) : null,
      currency: tx?.currency ?? null,
      direction: tx?.direction ?? 'unknown',
      utr_reference: tx?.external_reference ?? null,
      payment_description: tx?.reference_text ?? null,
      remittance_details: tx?.reference_text ?? null,
    }
  }

  if (!rec) {
    return {
      schema_type: 'unknown',
      reason: 'Document could not be classified into a supported financial schema and requires human review.',
      detected_summary: null,
      candidate_types: [{ document_type: 'other', confidence: 0.35, rationale: 'Unrecognized layout' }],
    }
  }

  const poRef = (rec.extraction_data.purchase_order_reference as string | undefined) ?? null
  if (rec.record_type === 'purchase_order') {
    return {
      schema_type: 'purchase_order',
      po_number: rec.record_number,
      po_date: rec.issue_date,
      buyer: rec.buyer_name,
      seller: rec.seller_name,
      currency: rec.currency,
      line_items: rec.line_items.map((li) => ({
        description: li.description,
        ordered_quantity: li.quantity,
        unit_price: li.unit_price,
        line_total: li.line_total,
      })),
      subtotal: (rec.extraction_data.subtotal as string | number | undefined) ?? rec.total_amount,
      tax_amount: (rec.extraction_data.tax_amount as string | number | undefined) ?? null,
      tax_information: (rec.extraction_data.tax_information as string | undefined) ?? null,
      total_amount: rec.total_amount,
      delivery_terms: (rec.extraction_data.delivery_terms as string | undefined) ?? null,
    }
  }

  if (rec.record_type === 'grn') {
    const acc = (rec.extraction_data.accepted_quantity as string | number | undefined) ?? rec.line_items[0]?.quantity ?? null
    const recQty = (rec.extraction_data.received_quantity as string | number | undefined) ?? acc
    return {
      schema_type: 'grn',
      grn_number: rec.record_number,
      associated_po_reference: poRef,
      supplier: rec.seller_name,
      buyer: rec.buyer_name,
      receipt_date: rec.issue_date,
      currency: rec.currency,
      line_items: rec.line_items.map((li) => ({
        description: li.description,
        received_quantity: recQty ?? li.quantity,
        accepted_quantity: acc ?? li.quantity,
        rejected_quantity: '0',
      })),
    }
  }

  if (rec.record_type === 'delivery_note') {
    return {
      schema_type: 'delivery_note',
      delivery_note_number: rec.record_number,
      po_reference: poRef,
      invoice_reference: (rec.extraction_data.invoice_reference as string | undefined) ?? null,
      delivery_date: rec.issue_date,
      supplier: rec.seller_name,
      recipient: rec.buyer_name,
      delivered_quantities: rec.line_items[0]?.quantity ?? null,
      currency: rec.currency,
      line_items: rec.line_items.map((li) => ({
        description: li.description,
        delivered_quantity: li.quantity,
      })),
    }
  }

  return {
    schema_type: 'invoice',
    invoice_number: rec.record_number,
    invoice_date: rec.issue_date,
    due_date: rec.due_date,
    po_reference: poRef,
    buyer: rec.buyer_name,
    seller: rec.seller_name,
    currency: rec.currency,
    line_items: rec.line_items.map((li) => ({
      description: li.description,
      quantity: li.quantity,
      unit_price: li.unit_price,
      line_total: li.line_total,
    })),
    subtotal: (rec.extraction_data.subtotal as string | number | undefined) ?? rec.total_amount,
    tax_amount: (rec.extraction_data.tax_amount as string | number | undefined) ?? null,
    tax_details: (rec.extraction_data.tax_details as string | undefined) ?? null,
    total_amount: rec.total_amount,
  }
}

export const mockProvider: LedgerLensDataProvider = {
  mode: 'mock',

  async getHealth(): Promise<HealthResponse> {
    return { status: 'healthy', application: 'LedgerLens (Mock Mode)' }
  },

  async getDashboardSummary(currency = 'INR'): Promise<DashboardSummaryResponse> {
    const state = loadState()
    const targetCurrency = currency.trim().toUpperCase() || 'INR'
    const invoices = state.records.filter(
      (r) => r.record_type === 'invoice' && Boolean(r.currency),
    )

    const byCurrency = new Map<
      string,
      { invoiced: number; confirmed: number; pending: number; outstanding: number }
    >()

    for (const inv of invoices) {
      const curr = (inv.currency ?? '').trim().toUpperCase()
      if (!curr) continue
      const summary = computeInvoiceSummary(state, inv.id)
      const bucket = byCurrency.get(curr) ?? {
        invoiced: 0,
        confirmed: 0,
        pending: 0,
        outstanding: 0,
      }
      bucket.invoiced += toCents(summary.invoice_amount)
      bucket.confirmed += toCents(summary.confirmed_paid)
      bucket.pending += toCents(summary.pending_payment)
      bucket.outstanding += toCents(summary.confirmed_outstanding)
      byCurrency.set(curr, bucket)
    }

    const breakdown = Array.from(byCurrency.entries()).map(([curr, data]) => ({
      currency: curr,
      total_invoiced: fromCents(data.invoiced),
      total_confirmed_paid: fromCents(data.confirmed),
      total_confirmed_outstanding: fromCents(data.outstanding),
      pending_review_amount: fromCents(data.pending),
    }))

    const selected = byCurrency.get(targetCurrency) ?? {
      invoiced: 0,
      confirmed: 0,
      pending: 0,
      outstanding: 0,
    }

    const openDiscrepancies = state.discrepancies.filter(
      (d) => d.status === 'open',
    ).length

    return {
      total_invoiced: fromCents(selected.invoiced),
      total_confirmed_paid: fromCents(selected.confirmed),
      total_confirmed_outstanding: fromCents(selected.outstanding),
      pending_review_amount: fromCents(selected.pending),
      open_discrepancies: openDiscrepancies,
      currency: targetCurrency,
      currency_breakdown: breakdown,
    }
  },

  async listDocuments(filters): Promise<DocumentListResponse> {
    const state = loadState()
    let items: DocumentListItem[] = state.documents.map((doc) => {
      const meta = state.documentMeta[doc.id]
      const rec = state.records.find((r) => r.document_id === doc.id)
      const txnCount =
        doc.document_type === 'bank_statement' || doc.document_type === 'payment_receipt'
          ? state.bankTransactions.filter((t) => t.document_id === doc.id).length
          : 0
      return {
        id: doc.id,
        file_name: doc.file_name,
        document_type: doc.document_type,
        processing_status: doc.processing_status,
        uploaded_at: meta?.uploaded_at ?? new Date().toISOString(),
        sha256_checksum: meta?.sha256_checksum,
        file_size_bytes: doc.file_size_bytes,
        record_number: rec?.record_number ?? meta?.record_number ?? null,
        extraction_status:
          rec?.extraction_status ??
          (doc.document_type === 'other'
            ? 'needs_review'
            : doc.processing_status === 'processed'
              ? 'extracted'
              : null),
        transaction_count: txnCount,
      }
    })

    if (filters?.document_type && filters.document_type !== 'all') {
      items = items.filter((d) => d.document_type === filters.document_type)
    }
    if (filters?.processing_status && filters.processing_status !== 'all') {
      items = items.filter(
        (d) => d.processing_status === filters.processing_status,
      )
    }
    const total = items.length
    const offset = filters?.offset ?? 0
    const limit = filters?.limit ?? total
    return {
      documents: items.slice(offset, offset + limit),
      total,
    }
  },

  async uploadDocument(
    file: File,
    documentType?: DocumentType | string,
    onProgress?: (pct: number) => void,
  ): Promise<DocumentUploadResponse> {
    onProgress?.(35)
    const state = loadState()
    const duplicate = state.documents.find(
      (d) => d.file_name.toLowerCase() === file.name.toLowerCase(),
    )
    if (duplicate) {
      throw new Error(
        `Duplicate document detected: "${file.name}" matches an existing file checksum and was blocked to prevent duplicate transactions.`,
      )
    }

    const docId = crypto.randomUUID()
    const recId = crypto.randomUUID()
    const resolvedType = inferMockDocumentType(file.name, documentType)
    const now = new Date().toISOString()
    const isRecordType =
      resolvedType === 'delivery_note' ||
      resolvedType === 'invoice' ||
      resolvedType === 'purchase_order' ||
      resolvedType === 'grn'

    const newDoc: DocumentDetailResponse = {
      id: docId,
      file_name: file.name,
      document_type: resolvedType,
      mime_type: file.type || 'application/pdf',
      file_size_bytes: file.size || 162400,
      processing_status: 'processed',
      record_ids: isRecordType ? [recId] : [],
      error_message: null,
    }

    state.documents.unshift(newDoc)
    state.documentMeta[docId] = {
      uploaded_at: now,
      sha256_checksum: docId.replace(/-/g, '').repeat(2).slice(0, 64),
      record_number:
        resolvedType === 'delivery_note'
          ? 'DN-2026-088'
          : isRecordType
            ? file.name.replace(/\.[^.]+$/, '').toUpperCase()
            : null,
    }

    if (isRecordType) {
      const recNo =
        resolvedType === 'delivery_note'
          ? 'DN-2026-088'
          : file.name.replace(/\.[^.]+$/, '').toUpperCase()
      const hasMonetaryTotals =
        resolvedType === 'invoice' || resolvedType === 'purchase_order'
      const newRecord: RecordDetailResponse = {
        id: recId,
        document_id: docId,
        record_type: resolvedType,
        record_number: recNo,
        buyer_name: 'ABC Manufacturing Pvt Ltd',
        seller_name: 'XYZ Components Pvt Ltd',
        issue_date: now.slice(0, 10),
        due_date: resolvedType === 'invoice' ? now.slice(0, 10) : null,
        currency: hasMonetaryTotals ? 'INR' : null,
        total_amount: hasMonetaryTotals ? 100000.0 : null,
        line_items: [
          {
            description: 'Industrial Control Module',
            quantity: '100',
            unit_price: hasMonetaryTotals ? 1000.0 : 0,
            line_total: hasMonetaryTotals ? 100000.0 : 0,
          },
        ],
        extraction_data: {
          purchase_order_reference: resolvedType === 'purchase_order' ? null : 'PO-2026-041',
          accepted_quantity: resolvedType === 'grn' ? '100' : undefined,
          confidence_scores: { record_number: 0.94, buyer_name: 0.94 },
        },
        field_evidence: [
          {
            field: 'record_number',
            page: 1,
            row: null,
            text: `Document Ref: ${recNo}`,
          },
        ],
        extraction_status: 'extracted',
        source_document: {
          id: docId,
          file_name: file.name,
          document_type: resolvedType,
          mime_type: newDoc.mime_type,
          processing_status: 'processed',
        },
        links: [],
        created_at: now,
        updated_at: now,
      }
      state.records.unshift(newRecord)

      if (resolvedType === 'delivery_note') {
        const inv = state.records.find((r) => r.record_number === 'INV-1042')
        if (inv) {
          const newLink: TransactionLinkItem = {
            id: crypto.randomUUID(),
            source_record_id: inv.id,
            target_record_id: recId,
            relationship_type: 'invoice_to_delivery',
            confidence_score: 0.91,
            status: 'suggested',
            match_reasons: [
              'Buyer and seller match INV-1042',
              'Quantity 100 Industrial Control Module aligns',
            ],
          }
          state.links.push(newLink)
          const missingDisc = state.discrepancies.find(
            (d) => d.discrepancy_type === 'missing_document',
          )
          if (missingDisc) {
            missingDisc.status = 'resolved'
            missingDisc.resolved_at = now
          }
        }
      }
    } else if (resolvedType === 'bank_statement') {
      state.bankTransactions.push(
        {
          id: crypto.randomUUID(),
          document_id: docId,
          source_file_name: file.name,
          external_reference: `UTR-MOCK-${docId.slice(0, 6).toUpperCase()}-1`,
          transaction_date: now.slice(0, 10),
          amount: 15000.0,
          currency: 'INR',
          direction: 'credit',
          sender_name: 'ABC Manufacturing Pvt Ltd',
          receiver_name: 'XYZ Components Pvt Ltd',
          reference_text: 'INV-1042 PARTIAL',
          source_row_number: 1,
        },
        {
          id: crypto.randomUUID(),
          document_id: docId,
          source_file_name: file.name,
          external_reference: `UTR-MOCK-${docId.slice(0, 6).toUpperCase()}-2`,
          transaction_date: now.slice(0, 10),
          amount: 4200.0,
          currency: 'INR',
          direction: 'debit',
          sender_name: 'XYZ Components Pvt Ltd',
          receiver_name: 'Logistics Partner LLP',
          reference_text: 'FREIGHT SETTLEMENT',
          source_row_number: 2,
        },
      )
    } else if (resolvedType === 'payment_receipt') {
      state.bankTransactions.push({
        id: crypto.randomUUID(),
        document_id: docId,
        source_file_name: file.name,
        external_reference: `UTR-ADV-${docId.slice(0, 6).toUpperCase()}`,
        transaction_date: now.slice(0, 10),
        amount: 25000.0,
        currency: 'INR',
        direction: 'credit',
        sender_name: 'ABC Manufacturing Pvt Ltd',
        receiver_name: 'XYZ Components Pvt Ltd',
        reference_text: 'PAYMENT ADVICE INV-1042',
        source_row_number: 1,
      })
    }

    state.auditTrail.unshift({
      id: `aud-${Date.now()}`,
      timestamp: `${now.slice(0, 10)} ${now.slice(11, 16)} IST`,
      event: `Uploaded and extracted ${file.name} (${resolvedType}).`,
      actor: 'Ananya Rao',
      source_reference: `${file.name} · Page 1`,
      document_id: docId,
    })

    saveState(state)
    onProgress?.(100)
    return {
      document_id: docId,
      file_name: file.name,
      document_type: resolvedType,
      processing_status: 'processed',
      uploaded_at: now,
    }
  },

  async processDocument(documentId: string): Promise<DocumentProcessResponse> {
    const state = loadState()
    const doc = state.documents.find((d) => d.id === documentId)
    if (!doc) throw new Error('Document not found')
    doc.processing_status = 'processed'
    saveState(state)
    return {
      document_id: documentId,
      processing_status: 'processed',
      message: 'Document processed in Mock Mode.',
    }
  },

  async getDocument(documentId: string): Promise<DocumentDetailResponse> {
    const state = loadState()
    const doc = state.documents.find((d) => d.id === documentId)
    if (!doc) throw new Error(`Document ${documentId} not found`)
    return {
      ...doc,
      sha256_checksum: state.documentMeta[doc.id]?.sha256_checksum,
      uploaded_at: state.documentMeta[doc.id]?.uploaded_at,
    }
  },

  getDocumentFileUrl(): string | null {
    return null
  },

  async getExtraction(documentId: string): Promise<DocumentExtractionResponse> {
    const state = loadState()
    const doc = state.documents.find((d) => d.id === documentId)
    if (!doc) throw new Error(`Document ${documentId} not found`)

    if (doc.document_type === 'bank_statement' || doc.document_type === 'payment_receipt') {
      const txns = state.bankTransactions.filter(
        (t) => t.document_id === documentId,
      )
      const typedData = buildTypedExtractedData(doc.document_type, undefined, txns)
      const validationErrors =
        txns.length === 0 ? ['No transactions extracted from banking document.'] : []
      return {
        document_id: documentId,
        document_type: doc.document_type,
        classification_confidence: 0.97,
        classification_evidence: [
          doc.document_type === 'bank_statement'
            ? 'Bank Statement header and transaction table'
            : 'Payment Advice transfer reference',
        ],
        candidate_types: [{ document_type: doc.document_type, confidence: 0.97 }],
        extraction_status: validationErrors.length > 0 ? 'needs_review' : 'extracted',
        extracted_data: typedData,
        extracted_fields: null,
        field_evidence: [],
        validation_errors: validationErrors,
        requires_review: validationErrors.length > 0,
        warnings: validationErrors,
        records: [],
        bank_transactions: txns,
      }
    }

    const rec = state.records.find((r) => r.document_id === documentId)
    if (!rec) {
      const unknownData = buildTypedExtractedData('other', undefined, [])
      const reason =
        unknownData.schema_type === 'unknown'
          ? unknownData.reason
          : 'Document requires human review.'
      return {
        document_id: documentId,
        document_type: doc.document_type,
        classification_confidence: 0.35,
        classification_evidence: [],
        candidate_types: [{ document_type: 'other', confidence: 0.35 }],
        extraction_status: 'needs_review',
        extracted_data: unknownData,
        extracted_fields: null,
        field_evidence: [],
        validation_errors: [reason],
        requires_review: true,
        warnings: [reason],
        records: [],
        bank_transactions: [],
      }
    }

    const typedData = buildTypedExtractedData(doc.document_type, rec, [])
    const needsReviewReason = rec.extraction_data.needs_review_reason as string | undefined
    const validationErrors =
      rec.extraction_status === 'needs_review' && needsReviewReason
        ? [needsReviewReason]
        : []

    return {
      document_id: documentId,
      document_type: doc.document_type,
      classification_confidence: 0.96,
      classification_evidence: [
        rec.field_evidence[0]?.text ?? `${doc.document_type} header`,
      ],
      candidate_types: [{ document_type: doc.document_type, confidence: 0.96 }],
      extraction_status: rec.extraction_status,
      extracted_data: typedData,
      extracted_fields: {
        record_type: rec.record_type,
        record_number: rec.record_number,
        buyer_name: rec.buyer_name,
        seller_name: rec.seller_name,
        issue_date: rec.issue_date,
        due_date: rec.due_date,
        currency: rec.currency,
        total_amount: rec.total_amount,
        accepted_quantity:
          (rec.extraction_data.accepted_quantity as number | string | undefined) ??
          null,
        line_items: rec.line_items,
        extraction_data: rec.extraction_data,
      },
      field_evidence: rec.field_evidence,
      validation_errors: validationErrors,
      requires_review: rec.extraction_status === 'needs_review',
      warnings: validationErrors,
      records: [rec as unknown as Record<string, unknown>],
      bank_transactions: [],
    }
  },

  async listRecords(filters): Promise<RecordListResponse> {
    const state = loadState()
    let rows = state.records.map((r) => ({
      id: r.id,
      document_id: r.document_id,
      record_type: r.record_type,
      record_number: r.record_number,
      party_name: r.buyer_name ?? r.seller_name,
      total_amount: r.total_amount,
      currency: r.currency,
      issue_date: r.issue_date,
      extraction_status: r.extraction_status,
    }))
    if (filters?.record_type && filters.record_type !== 'all') {
      rows = rows.filter((r) => r.record_type === filters.record_type)
    }
    if (filters?.document_id) {
      rows = rows.filter((r) => r.document_id === filters.document_id)
    }
    if (filters?.party_name) {
      const q = filters.party_name.toLowerCase()
      rows = rows.filter((r) => r.party_name?.toLowerCase().includes(q))
    }
    return { records: rows, total: rows.length }
  },

  async getRecord(recordId: string): Promise<RecordDetailResponse> {
    const state = loadState()
    const rec = state.records.find((r) => r.id === recordId)
    if (!rec) throw new Error(`Record ${recordId} not found`)
    return {
      ...rec,
      links: state.links.filter(
        (l) => l.source_record_id === recordId || l.target_record_id === recordId,
      ),
    }
  },

  async correctRecordFields(
    recordId: string,
    payload: FieldCorrectionRequest,
  ): Promise<RecordDetailResponse> {
    const state = loadState()
    const rec = state.records.find((r) => r.id === recordId)
    if (!rec) throw new Error(`Record ${recordId} not found`)

    const now = new Date().toISOString()
    const correctedKeys = new Set<string>(
      (rec.extraction_data.corrected_fields as string[] | undefined) ?? [],
    )
    const originalSnapshot: Record<string, unknown> = {
      ...((rec.extraction_data.original_values as Record<string, unknown>) ?? {}),
    }

    for (const [key, val] of Object.entries(payload.corrections)) {
      if (key === 'extraction_status') {
        rec.extraction_status = val as RecordDetailResponse['extraction_status']
        continue
      }
      if (key in rec) {
        const recObj = rec as unknown as Record<string, unknown>
        if (!(key in originalSnapshot)) {
          originalSnapshot[key] = recObj[key]
        }
        recObj[key] = val
        correctedKeys.add(key)
      } else {
        if (!(key in originalSnapshot)) {
          originalSnapshot[key] = rec.extraction_data[key] ?? null
        }
        rec.extraction_data[key] = val
        correctedKeys.add(key)
      }
    }

    rec.extraction_data.original_values = originalSnapshot
    rec.extraction_data.corrected_fields = Array.from(correctedKeys)
    if (!payload.corrections.extraction_status) {
      rec.extraction_status = rec.currency ? 'verified' : 'needs_review'
    }
    rec.updated_at = now

    state.auditTrail.unshift({
      id: `aud-${Date.now()}`,
      timestamp: `${now.slice(0, 10)} ${now.slice(11, 16)} IST`,
      event: `Updated ${rec.record_number ?? rec.id} extraction (${rec.extraction_status}).`,
      actor: payload.reviewer_name || 'Ananya Rao',
      source_reference: `${rec.source_document.file_name} · Page 1`,
      document_id: rec.document_id,
    })

    if (rec.currency && rec.record_number === 'GRN-2026-088') {
      const grnNotif = state.notifications.find((n) => n.id === 'notif-2')
      if (grnNotif) grnNotif.read = true
    }

    saveState(state)
    return rec
  },

  async listLinkSuggestions(filters): Promise<LinkSuggestionsResponse> {
    const state = loadState()
    let links = [...state.links]
    if (filters?.record_id) {
      links = links.filter(
        (l) =>
          l.source_record_id === filters.record_id ||
          l.target_record_id === filters.record_id,
      )
    }
    if (filters?.relationship_type) {
      links = links.filter(
        (l) => l.relationship_type === filters.relationship_type,
      )
    }
    if (filters?.status) {
      links = links.filter((l) => l.status === filters.status)
    }
    return { links }
  },

  async reviewLink(
    linkId: string,
    payload: LinkReviewRequest,
  ): Promise<TransactionLinkItem> {
    const state = loadState()
    const link = state.links.find((l) => l.id === linkId)
    if (!link) throw new Error(`Link ${linkId} not found`)
    link.status = payload.status
    link.notes = payload.notes ?? link.notes
    saveState(state)
    return link
  },

  async runReconciliation(
    _payload?: ReconciliationRunRequest,
  ): Promise<ReconciliationRunResponse> {
    const state = loadState()
    const unmatchedCount = state.bankTransactions.filter(
      (t) => !state.matches.some((m) => m.payment_id === t.id),
    ).length
    const now = new Date().toISOString()
    state.auditTrail.unshift({
      id: `aud-${Date.now()}`,
      timestamp: `${now.slice(0, 10)} ${now.slice(11, 16)} IST`,
      event: `Idempotent reconciliation run completed (${state.matches.length} allocations checked, ${unmatchedCount} unmatched).`,
      actor: 'Reconciliation Engine (9-Guard)',
      source_reference: 'BANK-STATEMENT-2026-12.pdf',
      document_id: DOC_IDS.bank,
    })
    saveState(state)
    return {
      status: 'completed',
      matches_created: 0,
      matches_updated: state.matches.length,
      unmatched_payments: unmatchedCount,
    }
  },

  async listPaymentMatches(filters): Promise<PaymentMatchListResponse> {
    const state = loadState()
    let matches = [...state.matches]
    if (filters?.status && filters.status !== 'all') {
      matches = matches.filter((m) => m.match_status === filters.status)
    }
    if (filters?.invoice_record_id) {
      matches = matches.filter(
        (m) => m.invoice_record_id === filters.invoice_record_id,
      )
    }
    if (filters?.payment_id) {
      matches = matches.filter((m) => m.payment_id === filters.payment_id)
    }
    return { matches, total: matches.length }
  },

  async getInvoiceReconciliation(
    invoiceRecordId: string,
  ): Promise<InvoiceReconciliationResponse> {
    const state = loadState()
    return computeInvoiceSummary(state, invoiceRecordId)
  },

  async approveMatch(
    matchId: string,
    payload?: VerificationActionRequest,
  ): Promise<VerificationActionResponse> {
    const state = loadState()
    const match = state.matches.find((m) => m.id === matchId)
    if (!match) throw new Error(`Match ${matchId} not found`)
    if (match.match_status !== 'pending_review') {
      throw new Error(
        `Match is currently "${match.match_status}" and cannot be approved again.`,
      )
    }

    const summaryBefore = computeInvoiceSummary(state, match.invoice_record_id)
    const allocCents = toCents(match.allocated_amount)
    const remainingCents = toCents(summaryBefore.confirmed_outstanding)
    if (allocCents > remainingCents) {
      throw new Error(
        'Allocation limit exceeded: confirmed allocations cannot surpass invoice payable total.',
      )
    }

    match.match_status = 'confirmed'
    const now = new Date().toISOString()

    const disc = state.discrepancies.find(
      (d) =>
        d.related_payment_id === match.payment_id &&
        d.discrepancy_type === 'ambiguous_relationship',
    )
    if (disc) {
      disc.status = 'resolved'
      disc.resolved_at = now
    }

    const pay = state.bankTransactions.find((p) => p.id === match.payment_id)
    const inv = state.records.find((r) => r.id === match.invoice_record_id)
    state.auditTrail.unshift({
      id: `aud-${Date.now()}`,
      timestamp: `${now.slice(0, 10)} ${now.slice(11, 16)} IST`,
      event: `Approved ${pay?.external_reference ?? match.payment_id} (INR ${match.allocated_amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}) for ${inv?.record_number ?? 'invoice'}.${payload?.notes ? ` Notes: ${payload.notes}` : ''}`,
      actor: payload?.reviewer_name || 'Ananya Rao',
      source_reference: `${pay?.source_file_name ?? 'BANK-STATEMENT-2026-12.pdf'} · Row ${pay?.source_row_number ?? 2}`,
      document_id: pay?.document_id ?? null,
    })

    const notif = state.notifications.find((n) => n.id === 'notif-1')
    if (notif) notif.read = true

    saveState(state)
    const updated = computeInvoiceSummary(state, match.invoice_record_id)
    return {
      match_id: match.id,
      match_status: match.match_status,
      invoice_record_id: match.invoice_record_id,
      updated_confirmed_outstanding: updated.confirmed_outstanding,
      currency: updated.currency,
    }
  },

  async rejectMatch(
    matchId: string,
    payload?: VerificationActionRequest,
  ): Promise<VerificationActionResponse> {
    const state = loadState()
    const match = state.matches.find((m) => m.id === matchId)
    if (!match) throw new Error(`Match ${matchId} not found`)
    if (match.match_status !== 'pending_review') {
      throw new Error(
        `Match is currently "${match.match_status}" and cannot be rejected.`,
      )
    }

    match.match_status = 'rejected'
    const now = new Date().toISOString()

    const disc = state.discrepancies.find(
      (d) =>
        d.related_payment_id === match.payment_id &&
        d.discrepancy_type === 'ambiguous_relationship',
    )
    if (disc) {
      disc.status = 'dismissed'
      disc.resolved_at = now
    }

    const pay = state.bankTransactions.find((p) => p.id === match.payment_id)
    const inv = state.records.find((r) => r.id === match.invoice_record_id)
    state.auditTrail.unshift({
      id: `aud-${Date.now()}`,
      timestamp: `${now.slice(0, 10)} ${now.slice(11, 16)} IST`,
      event: `Rejected candidate ${pay?.external_reference ?? match.payment_id} for ${inv?.record_number ?? 'invoice'}; confirmed outstanding unchanged.${payload?.notes ? ` Notes: ${payload.notes}` : ''}`,
      actor: payload?.reviewer_name || 'Ananya Rao',
      source_reference: `${pay?.source_file_name ?? 'BANK-STATEMENT-2026-12.pdf'} · Row ${pay?.source_row_number ?? 2}`,
      document_id: pay?.document_id ?? null,
    })

    const notif = state.notifications.find((n) => n.id === 'notif-1')
    if (notif) notif.read = true

    saveState(state)
    const updated = computeInvoiceSummary(state, match.invoice_record_id)
    return {
      match_id: match.id,
      match_status: match.match_status,
      invoice_record_id: match.invoice_record_id,
      updated_confirmed_outstanding: updated.confirmed_outstanding,
      currency: updated.currency,
    }
  },

  async listDiscrepancies(filters): Promise<DiscrepancyListResponse> {
    const state = loadState()
    let rows = state.discrepancies.map((d) => ({
      id: d.id,
      discrepancy_type: d.discrepancy_type,
      description: d.description,
      severity: d.severity,
      status: d.status,
      related_payment_id: d.related_payment_id,
      related_record_id: d.related_record_id,
    }))
    if (filters?.status && filters.status !== 'all') {
      rows = rows.filter((d) => d.status === filters.status)
    }
    if (filters?.severity && filters.severity !== 'all') {
      rows = rows.filter((d) => d.severity === filters.severity)
    }
    if (filters?.discrepancy_type && filters.discrepancy_type !== 'all') {
      rows = rows.filter((d) => d.discrepancy_type === filters.discrepancy_type)
    }
    return { discrepancies: rows, total: rows.length }
  },

  async getDiscrepancy(
    discrepancyId: string,
  ): Promise<DiscrepancyDetailResponse> {
    const state = loadState()
    const item = state.discrepancies.find((d) => d.id === discrepancyId)
    if (!item) throw new Error(`Discrepancy ${discrepancyId} not found`)
    return item
  },

  async getTransactionTimeline(
    invoiceRecordId: string,
  ): Promise<TransactionTimelineResponse> {
    const state = loadState()
    const inv = state.records.find((r) => r.id === invoiceRecordId)
    if (!inv) throw new Error(`Invoice ${invoiceRecordId} not found`)

    const events = [
      {
        event_type: 'purchase_order_created',
        event_date: '2026-11-28',
        description:
          'Purchase Order PO-2026-041 created by ABC Manufacturing Pvt Ltd (INR 100,000.00).',
        source_document_id: DOC_IDS.po,
      },
      {
        event_type: 'grn_received',
        event_date: '2026-11-30',
        description:
          'Goods Receipt Note GRN-2026-088 recorded (100 units accepted against PO-2026-041).',
        source_document_id: DOC_IDS.grn,
      },
      {
        event_type: 'invoice_created',
        event_date: '2026-12-01',
        description:
          'Invoice INV-1042 issued by XYZ Components Pvt Ltd (INR 100,000.00).',
        source_document_id: DOC_IDS.inv,
      },
    ]

    for (const m of state.matches.filter(
      (x) => x.invoice_record_id === invoiceRecordId,
    )) {
      const pay = state.bankTransactions.find((p) => p.id === m.payment_id)
      if (!pay) continue
      events.push({
        event_type:
          m.match_status === 'confirmed'
            ? 'payment_confirmed'
            : m.match_status === 'rejected'
              ? 'payment_rejected'
              : 'payment_pending_review',
        event_date: pay.transaction_date ?? '2026-12-05',
        description: `${pay.external_reference}: ${pay.currency} ${pay.amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })} (${m.match_status.replace('_', ' ')}).`,
        source_document_id: pay.document_id,
      })
    }

    events.sort((a, b) => a.event_date.localeCompare(b.event_date))
    return {
      invoice_record_id: inv.id,
      invoice_number: inv.record_number,
      events,
    }
  },

  async downloadInvoiceReport(invoiceRecordId: string): Promise<void> {
    const state = loadState()
    const summary = computeInvoiceSummary(state, invoiceRecordId)
    const inv = state.records.find((r) => r.id === invoiceRecordId)
    const matches = state.matches.filter(
      (m) => m.invoice_record_id === invoiceRecordId,
    )
    const lines = [
      'LEDGERLENS EVIDENCE-LINKED INVOICE REPORT (DEMO DATA)',
      'Disclaimer: Generated from synthetic mock data. Not legally certified proof.',
      `Invoice: ${summary.invoice_number ?? invoiceRecordId} | Currency: ${summary.currency}`,
      `Buyer: ${inv?.buyer_name ?? '—'} | Seller: ${inv?.seller_name ?? '—'}`,
      `Invoice Amount: ${summary.currency} ${summary.invoice_amount.toFixed(2)}`,
      `Confirmed Paid: ${summary.currency} ${summary.confirmed_paid.toFixed(2)}`,
      `Pending Review Payment: ${summary.currency} ${summary.pending_payment.toFixed(2)}`,
      `Confirmed Outstanding: ${summary.currency} ${summary.confirmed_outstanding.toFixed(2)}`,
      `Projected Outstanding (if pending approved): ${summary.currency} ${summary.projected_outstanding_if_pending_approved.toFixed(2)}`,
      '--- Payment Allocations ---',
      ...matches.map((m) => {
        const pay = state.bankTransactions.find((p) => p.id === m.payment_id)
        return `${pay?.external_reference ?? m.payment_id} | ${m.match_status.toUpperCase()} | ${m.currency} ${m.allocated_amount.toFixed(2)} | Ref: ${pay?.reference_text ?? '—'}`
      }),
      '--- Linked Records (PO -> GRN / Invoice) ---',
      ...state.links.map(
        (l) => `${l.relationship_type} | ${l.status} | score ${l.confidence_score ?? 0}`,
      ),
    ]
    const pdfBytes = buildMinimalPdfBytes(lines)
    const blob = new Blob([pdfBytes.buffer as ArrayBuffer], {
      type: 'application/pdf',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `LedgerLens-Invoice-Report-${summary.invoice_number ?? invoiceRecordId}.pdf`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  },

  async listBankTransactions(): Promise<BankTransactionItem[]> {
    return [...loadState().bankTransactions]
  },

  async getForecastMetadata(filters): Promise<ForecastMetadataResponse> {
    const state = loadState()
    const targetCurr = filters?.currency_filter?.trim().toUpperCase() || null
    const invoices = state.records.filter((r) => r.record_type === 'invoice')
    const currenciesPresent = Array.from(
      new Set(
        invoices
          .map((i) => i.currency?.trim().toUpperCase())
          .filter((c): c is string => Boolean(c)),
      ),
    )
    const eligible = invoices.filter(
      (i) =>
        i.currency &&
        i.extraction_status !== 'needs_review' &&
        (!targetCurr || i.currency.trim().toUpperCase() === targetCurr),
    )
    const excluded = invoices.length - eligible.length
    const clearedCount = state.matches.filter(
      (m) => m.match_status === 'confirmed',
    ).length
    return {
      model_name: 'LedgerLens Survival-Prior Hazard Model',
      model_version: '2.4.0-demo',
      scope: 'invoice_receivables_cash_inflow',
      supported_scenarios: ['conservative', 'expected', 'optimistic'],
      supported_granularities: ['daily', 'weekly', 'monthly'],
      supported_horizons_backtest: [7, 14, 30, 60, 90],
      reused_phase2_1_models: [
        'VerifiedRecord (invoice net payable & currency isolation)',
        'PaymentMatch (confirmed vs pending_review exclusion discipline)',
      ],
      current_data_sufficiency:
        clearedCount >= 5 ? 'moderate' : 'insufficient_history',
      current_uncertainty_calibrated: clearedCount >= 5,
      observed_cleared_history_count: clearedCount,
      current_eligible_invoice_count: eligible.length,
      current_excluded_invoice_count: excluded,
      currencies_present: currenciesPresent.length ? currenciesPresent : ['INR'],
      exclusion_counts: excluded > 0 ? { missing_currency_or_needs_review: excluded } : {},
      assumptions: [
        'Curated single-currency forecasting; cross-currency totals are never aggregated.',
        'Pending-review allocations do not reduce outstanding until verified.',
      ],
      limitations: [
        'Canonical demo dataset contains limited historical settlements; uncertainty bounds are uncalibrated.',
      ],
    }
  },

  async createForecastRun(
    payload: ForecastRunCreateRequest,
  ): Promise<ForecastRunDetailResponse> {
    const state = loadState()
    const asOf = payload.snapshot_as_of ?? new Date().toISOString().slice(0, 10)
    const horizonDays = payload.horizon_days ?? 90
    const scenario = payload.scenario ?? 'expected'
    const currFilter = payload.currency_filter?.trim().toUpperCase() || null
    const factor =
      scenario === 'conservative' ? 0.72 : scenario === 'optimistic' ? 0.96 : 0.86

    const invoices = state.records.filter((r) => r.record_type === 'invoice')
    const byCurr = new Map<
      string,
      {
        eligible: number
        excluded: number
        outstandingCents: number
        pendingCents: number
      }
    >()
    const invoiceItems: ForecastInvoiceContribution[] = []
    const runId = `demo-fcst-${asOf}-${scenario}-${horizonDays}-${currFilter ?? 'ALL'}`

    for (const inv of invoices) {
      const sum = computeInvoiceSummary(state, inv.id)
      const curr = (inv.currency ?? '').trim().toUpperCase()
      const matchesFilter = !currFilter || curr === currFilter
      const isEligible = Boolean(
        curr &&
          inv.extraction_status !== 'needs_review' &&
          sum.confirmed_outstanding > 0 &&
          matchesFilter,
      )
      const exclusionReason = !curr
        ? 'missing_currency_null_guard'
        : inv.extraction_status === 'needs_review'
          ? 'extraction_needs_review'
          : !matchesFilter
            ? 'filtered_out_by_currency'
            : sum.confirmed_outstanding <= 0
              ? 'zero_confirmed_outstanding'
              : null

      const bucketKey = curr || 'INR'
      if (!currFilter || bucketKey === currFilter) {
        const curBucket = byCurr.get(bucketKey) ?? {
          eligible: 0,
          excluded: 0,
          outstandingCents: 0,
          pendingCents: 0,
        }
        if (isEligible) {
          curBucket.eligible += 1
          curBucket.outstandingCents += toCents(sum.confirmed_outstanding)
          curBucket.pendingCents += toCents(sum.pending_payment)
        } else {
          curBucket.excluded += 1
        }
        byCurr.set(bucketKey, curBucket)
      }

      const expCollected = isEligible
        ? fromCents(Math.round(toCents(sum.confirmed_outstanding) * factor))
        : 0

      invoiceItems.push({
        id: `demo-inv-fcst-${inv.id}`,
        forecast_run_id: runId,
        invoice_record_id: inv.id,
        invoice_number: inv.record_number,
        customer_party_id: null,
        customer_name: inv.buyer_name ?? 'Counterparty',
        snapshot_as_of: asOf,
        currency: inv.currency,
        issue_date: inv.issue_date,
        due_date: inv.due_date,
        invoice_age_days: 14,
        days_past_due: 0,
        is_eligible: isEligible,
        exclusion_reason: exclusionReason,
        original_amount: inv.total_amount,
        net_collectible_amount: inv.total_amount,
        confirmed_paid: sum.confirmed_paid,
        pending_payment: sum.pending_payment,
        confirmed_outstanding: sum.confirmed_outstanding,
        expected_collected_in_horizon: expCollected,
        cumulative_probability_horizon: isEligible ? factor : 0,
        probability_source: 'canonical_prior_hazard',
        customer_prior_cleared_count: 0,
        partial_payment_count: state.matches.filter(
          (m) => m.invoice_record_id === inv.id && m.match_status === 'confirmed',
        ).length,
        write_off_recovery_state: 'active',
        adjustment_summary: {},
        feature_metadata: {},
      })
    }

    const currencySummaries = Array.from(byCurr.entries()).map(([currency, b]) => {
      const horizonVal = fromCents(Math.round(b.outstandingCents * factor))
      return {
        currency,
        eligible_invoice_count: b.eligible,
        excluded_invoice_count: b.excluded,
        total_confirmed_outstanding: fromCents(b.outstandingCents),
        total_pending_review_amount: fromCents(b.pendingCents),
        expected_inflow_7d: fromCents(Math.round(toCents(horizonVal) * 0.25)),
        expected_inflow_14d: fromCents(Math.round(toCents(horizonVal) * 0.45)),
        expected_inflow_30d: fromCents(Math.round(toCents(horizonVal) * 0.72)),
        expected_inflow_60d: fromCents(Math.round(toCents(horizonVal) * 0.9)),
        expected_inflow_horizon: horizonVal,
        implied_horizon_collection_rate: b.outstandingCents > 0 ? factor : 0,
      }
    })

    const monthlyBuckets: ForecastBucket[] = []
    const weeklyBuckets: ForecastBucket[] = []
    for (const cs of currencySummaries) {
      const weights = [0.45, 0.35, 0.2]
      let cumCents = 0
      const base = new Date(asOf)
      weights.forEach((w, idx) => {
        const start = new Date(base)
        start.setDate(start.getDate() + idx * 30)
        const end = new Date(start)
        end.setDate(end.getDate() + 29)
        const inflowCents = Math.round(toCents(cs.expected_inflow_horizon) * w)
        cumCents += inflowCents
        monthlyBuckets.push({
          id: `${runId}-m-${cs.currency}-${idx}`,
          forecast_run_id: runId,
          granularity: 'monthly',
          currency: cs.currency,
          bucket_start_date: start.toISOString().slice(0, 10),
          bucket_end_date: end.toISOString().slice(0, 10),
          bucket_label: `Month ${idx + 1}`,
          expected_inflow: fromCents(inflowCents),
          cumulative_expected_inflow: fromCents(cumCents),
          invoice_count: cs.eligible_invoice_count,
        })
      })
      const wWeights = [0.15, 0.22, 0.24, 0.21, 0.18]
      let wCum = 0
      wWeights.forEach((w, idx) => {
        const start = new Date(base)
        start.setDate(start.getDate() + idx * 7)
        const end = new Date(start)
        end.setDate(end.getDate() + 6)
        const inflowCents = Math.round(toCents(cs.expected_inflow_horizon) * w)
        wCum += inflowCents
        weeklyBuckets.push({
          id: `${runId}-w-${cs.currency}-${idx}`,
          forecast_run_id: runId,
          granularity: 'weekly',
          currency: cs.currency,
          bucket_start_date: start.toISOString().slice(0, 10),
          bucket_end_date: end.toISOString().slice(0, 10),
          bucket_label: `W${idx + 1}`,
          expected_inflow: fromCents(inflowCents),
          cumulative_expected_inflow: fromCents(wCum),
          invoice_count: cs.eligible_invoice_count,
        })
      })
    }

    const meta = await mockProvider.getForecastMetadata({
      snapshot_as_of: asOf,
      currency_filter: currFilter ?? undefined,
    })
    const runSummary: ForecastRunSummary = {
      id: runId,
      idempotency_key: runId,
      snapshot_as_of: asOf,
      generated_at: new Date().toISOString(),
      horizon_days: horizonDays,
      scenario,
      model_name: meta.model_name,
      model_version: meta.model_version,
      data_sufficiency: meta.current_data_sufficiency,
      uncertainty_calibrated: meta.current_uncertainty_calibrated,
      eligible_invoice_count: currencySummaries.reduce(
        (acc, c) => acc + c.eligible_invoice_count,
        0,
      ),
      excluded_invoice_count: currencySummaries.reduce(
        (acc, c) => acc + c.excluded_invoice_count,
        0,
      ),
      currency_summaries: currencySummaries,
      model_metadata: { scenario_factor: factor },
      assumptions: meta.assumptions,
      limitations: meta.limitations,
    }

    return {
      run: runSummary,
      daily_buckets: [],
      weekly_buckets: weeklyBuckets,
      monthly_buckets: monthlyBuckets,
      exclusion_counts: meta.exclusion_counts,
      idempotent_replay: false,
    }
  },

  async listForecastRuns(): Promise<ForecastRunListResponse> {
    const runDetail = await mockProvider.createForecastRun({
      currency_filter: 'INR',
      scenario: 'expected',
      horizon_days: 90,
    })
    return {
      items: [runDetail.run],
      total: 1,
      limit: 50,
      offset: 0,
    }
  },

  async getForecastRun(): Promise<ForecastRunDetailResponse> {
    return mockProvider.createForecastRun({
      currency_filter: 'INR',
      scenario: 'expected',
      horizon_days: 90,
    })
  },

  async listForecastInvoices(
    _runId: string,
    filters,
  ): Promise<ForecastInvoiceListResponse> {
    const detail = await mockProvider.createForecastRun({
      currency_filter: filters?.currency,
      scenario: 'expected',
      horizon_days: 90,
    })
    const state = loadState()
    const invoices = state.records.filter((r) => r.record_type === 'invoice')
    const items: ForecastInvoiceContribution[] = invoices
      .map((inv) => {
        const sum = computeInvoiceSummary(state, inv.id)
        const curr = inv.currency?.trim().toUpperCase() ?? null
        const matchesFilter = !filters?.currency || curr === filters.currency
        const isEligible = Boolean(
          curr &&
            inv.extraction_status !== 'needs_review' &&
            sum.confirmed_outstanding > 0 &&
            matchesFilter,
        )
        return {
          id: `demo-inv-fcst-${inv.id}`,
          forecast_run_id: detail.run.id,
          invoice_record_id: inv.id,
          invoice_number: inv.record_number,
          customer_party_id: null,
          customer_name: inv.buyer_name ?? 'Counterparty',
          snapshot_as_of: detail.run.snapshot_as_of,
          currency: inv.currency,
          issue_date: inv.issue_date,
          due_date: inv.due_date,
          invoice_age_days: 14,
          days_past_due: 0,
          is_eligible: isEligible,
          exclusion_reason: isEligible ? null : 'excluded_or_settled',
          original_amount: inv.total_amount,
          net_collectible_amount: inv.total_amount,
          confirmed_paid: sum.confirmed_paid,
          pending_payment: sum.pending_payment,
          confirmed_outstanding: sum.confirmed_outstanding,
          expected_collected_in_horizon: isEligible
            ? fromCents(Math.round(toCents(sum.confirmed_outstanding) * 0.86))
            : 0,
          cumulative_probability_horizon: isEligible ? 0.86 : 0,
          probability_source: 'canonical_prior_hazard',
          customer_prior_cleared_count: 0,
          partial_payment_count: 0,
          write_off_recovery_state: 'active',
          adjustment_summary: {},
          feature_metadata: {},
        }
      })
      .filter((item) => (!filters?.eligible_only ? true : item.is_eligible))
    return {
      forecast_run_id: detail.run.id,
      items,
      total: items.length,
      limit: filters?.limit ?? 50,
      offset: filters?.offset ?? 0,
    }
  },

  async listForecastCustomers(
    runId: string,
    filters,
  ): Promise<ForecastCustomerListResponse> {
    const invRes = await mockProvider.listForecastInvoices(runId, {
      eligible_only: true,
      currency: filters?.currency,
    })
    const byCust = new Map<string, ForecastCustomerSummary>()
    for (const item of invRes.items) {
      const curr = item.currency ?? 'INR'
      const key = `${item.customer_name}::${curr}`
      const cur = byCust.get(key) ?? {
        customer_party_id: null,
        customer_name: item.customer_name,
        currency: curr,
        eligible_invoice_count: 0,
        total_confirmed_outstanding: 0,
        total_expected_inflow: 0,
        weighted_collection_probability: item.cumulative_probability_horizon,
        max_customer_prior_cleared_count: 0,
      }
      cur.eligible_invoice_count += 1
      cur.total_confirmed_outstanding = fromCents(
        toCents(cur.total_confirmed_outstanding) + toCents(item.confirmed_outstanding),
      )
      cur.total_expected_inflow = fromCents(
        toCents(cur.total_expected_inflow) +
          toCents(item.expected_collected_in_horizon),
      )
      byCust.set(key, cur)
    }
    const items = Array.from(byCust.values())
    return {
      forecast_run_id: runId,
      items,
      total: items.length,
      limit: filters?.limit ?? 50,
      offset: filters?.offset ?? 0,
    }
  },

  async runForecastBacktest(): Promise<ForecastEvaluationListResponse> {
    return { items: [], total: 0, limit: 50, offset: 0 }
  },

  async listForecastEvaluations(): Promise<ForecastEvaluationListResponse> {
    return { items: [], total: 0, limit: 50, offset: 0 }
  },

  async reverseMatch(matchId: string) {
    const state = loadState()
    const m = state.matches.find((item) => item.id === matchId)
    if (!m) {
      throw new Error('Payment match not found in mock store')
    }
    m.match_status = 'reversed'
    saveState(state)
    const bal = await mockProvider.getInvoiceReconciliation(m.invoice_record_id)
    return {
      match_id: m.id,
      match_status: 'reversed' as const,
      invoice_record_id: m.invoice_record_id,
      updated_confirmed_outstanding: bal.confirmed_outstanding,
      currency: bal.currency,
    }
  },

  async getInvoiceHistory(invoiceRecordId: string) {
    const state = loadState()
    const summary = await mockProvider.getInvoiceReconciliation(invoiceRecordId)
    const allocs = state.matches
      .filter((m) => m.invoice_record_id === invoiceRecordId)
      .map((m) => ({
        match_id: m.id,
        invoice_record_id: m.invoice_record_id,
        invoice_number: summary.invoice_number,
        allocated_amount: m.allocated_amount,
        currency: m.currency,
        match_status: m.match_status,
        allocation_method: 'exact_reference',
      }))
    return {
      balance_summary: summary,
      allocations: allocs,
      adjustments: [],
      status_history: [],
    }
  },

  async getAuditTrail(): Promise<AuditTrailEntry[]> {
    return [...loadState().auditTrail]
  },

  async getNotifications(): Promise<NotificationItem[]> {
    return [...loadState().notifications]
  },

  async markAllNotificationsRead(): Promise<void> {
    const state = loadState()
    state.notifications = state.notifications.map((n) => ({
      ...n,
      read: true,
    }))
    saveState(state)
  },

  async resetDemoData(): Promise<void> {
    const fresh = createInitialMockState()
    saveState(fresh)
  },
}
