# LedgerLens - API Contract

**Contract Status:** Agreed MVP Baseline (`v1.0-mvp`, Frozen 2026-12-09)  
**Change Policy:** Future changes must be proposed and coordinated across all four work packages rather than independently modifying this contract.

This is the shared contract between the React frontend and the Python FastAPI backend. Keep route names, request fields and response shapes stable. Any agreed changes must be reflected in this document and the frontend TypeScript types.

## 1. General conventions

- Base path: `/api/v1`
- Backend: Python FastAPI
- Content type: JSON unless an endpoint says multipart or returns a file.
- IDs: UUID strings.
- Dates: `YYYY-MM-DD`.
- Timestamps: ISO 8601 with timezone where available.
- Money: decimal values represented as JSON numbers in API responses and persisted as PostgreSQL `NUMERIC(14,2)`. Do not use JavaScript floating-point arithmetic for financial calculations; display values received from the backend and avoid client-side recomputation.
- Currency: three-letter code, e.g. `INR`.

## 2. Common error response

Use meaningful HTTP status codes and this response shape:

```json
{
  "error": {
    "code": "DOCUMENT_NOT_FOUND",
    "message": "The requested document was not found.",
    "details": null
  }
}
```

Suggested codes include `VALIDATION_ERROR`, `UNSUPPORTED_FILE_TYPE`, `FILE_TOO_LARGE`, `DOCUMENT_NOT_FOUND`, `RECORD_NOT_FOUND`, `MATCH_NOT_FOUND`, `INVALID_MATCH_STATE`, `ALLOCATION_LIMIT_EXCEEDED`, `PROCESSING_FAILED`, `DATABASE_ERROR`, and `INTERNAL_ERROR`.

Do not return stack traces, API keys, filesystem paths or database credentials to the client.

## 3. Health

### `GET /health`

Full path: `/api/v1/health`

Response `200`:

```json
{
  "status": "healthy",
  "application": "LedgerLens"
}
```

This endpoint confirms the API process is running. A separate readiness check may verify database availability if needed.

## 4. Documents

### 4.1 Upload document

`POST /api/v1/documents/upload`

Request: `multipart/form-data`

| Field | Type | Required | Notes |
|---|---|---:|---|
| `file` | File | Yes | PDF, PNG or JPEG for initial MVP |
| `document_type` | String | No | Optional hint: `purchase_order`, `invoice`, `grn`, `bank_statement`, `delivery_note`, `payment_receipt`, `contract`, `other` |

Response `201`:

```json
{
  "document_id": "<uuid>",
  "file_name": "invoice_1042.pdf",
  "document_type": "invoice",
  "processing_status": "uploaded",
  "uploaded_at": "2026-12-01T10:30:00+05:30"
}
```

### 4.2 List documents

`GET /api/v1/documents`

Optional query parameters: `document_type`, `processing_status`, `limit`, `offset`.

Response `200`:

```json
{
  "documents": [
    {
      "id": "<uuid>",
      "file_name": "invoice_1042.pdf",
      "document_type": "invoice",
      "processing_status": "processed",
      "uploaded_at": "2026-12-01T10:30:00+05:30"
    }
  ],
  "total": 1
}
```

### 4.3 Get document details

`GET /api/v1/documents/{document_id}`

Returns metadata, processing state and linked financial record IDs.

Response `200`:

```json
{
  "id": "<uuid>",
  "file_name": "invoice_1042.pdf",
  "document_type": "invoice",
  "mime_type": "application/pdf",
  "file_size_bytes": 245120,
  "processing_status": "processed",
  "record_ids": ["<uuid>"],
  "error_message": null
}
```

### 4.4 Retrieve original file

`GET /api/v1/documents/{document_id}/file`

Returns the original file with an appropriate content type and safe filename. Do not return a server storage path.

### 4.5 Start processing

`POST /api/v1/documents/{document_id}/process`

Response `202`:

```json
{
  "document_id": "<uuid>",
  "processing_status": "queued",
  "message": "Document processing has been queued."
}
```

For the MVP, FastAPI background tasks may be used for processing that fits the event's workload. If processing is synchronous in an initial prototype, keep the response contract/status semantics consistent and document the behaviour.

### 4.6 Get extraction result

`GET /api/v1/documents/{document_id}/extraction`

Response `200`:

```json
{
  "document_id": "<uuid>",
  "document_type": "invoice",
  "classification_confidence": 0.98,
  "classification_evidence": ["TAX INVOICE", "Invoice No: INV-1042"],
  "candidate_types": [
    {
      "document_type": "invoice",
      "confidence": 0.98,
      "rationale": "Tax invoice header and due date"
    }
  ],
  "extraction_status": "extracted",
  "extracted_data": {
    "schema_type": "invoice",
    "invoice_number": "INV-1042",
    "invoice_date": "2026-12-01",
    "due_date": "2026-12-31",
    "po_reference": "PO-2026-041",
    "buyer": "ABC Manufacturing Pvt Ltd",
    "seller": "XYZ Components Pvt Ltd",
    "currency": "INR",
    "line_items": [
      {
        "description": "Industrial Control Module",
        "quantity": "100",
        "unit_price": "1000.00",
        "line_total": "100000.00"
      }
    ],
    "subtotal": null,
    "tax_amount": null,
    "tax_details": null,
    "total_amount": "100000.00"
  },
  "extracted_fields": {
    "record_type": "invoice",
    "record_number": "INV-1042",
    "buyer_name": "ABC Manufacturing Pvt Ltd",
    "seller_name": "XYZ Components Pvt Ltd",
    "issue_date": "2026-12-01",
    "due_date": "2026-12-31",
    "currency": "INR",
    "total_amount": 100000.00,
    "line_items": [
      {
        "description": "Industrial Control Module",
        "quantity": "100",
        "unit_price": 1000.00,
        "line_total": 100000.00
      }
    ],
    "extraction_data": {
      "purchase_order_reference": "PO-2026-041"
    }
  },
  "field_evidence": [
    {
      "field": "record_number",
      "page": 1,
      "row": null,
      "text": "Invoice No: INV-1042"
    }
  ],
  "validation_errors": [],
  "requires_review": false,
  "warnings": [],
  "records": [],
  "bank_transactions": []
}
```

A field may be `null` when unreadable or absent (including `currency` during initial extraction). Never fill a missing field with a guessed value. `extracted_data` uses a type-specific schema discriminated by `schema_type` (`purchase_order`, `grn`, `invoice`, `bank_statement`, `payment_advice`, `delivery_note`, `unknown`). Multi-record documents (such as bank statements containing multiple transaction rows) return their header metadata plus `transactions` in `extracted_data` and normalized rows in `bank_transactions` (with `extracted_fields: null` and `records: []`), while preserving `field_evidence` per record/row. Unknown or ambiguous documents return `schema_type: "unknown"`, `requires_review: true`, and `extraction_status: "needs_review"`.

## 5. Financial records

### 5.1 List records

`GET /api/v1/records`

Optional query parameters: `record_type`, `party_name`, `document_id`, `limit`, `offset`.

Response `200`:

```json
{
  "records": [
    {
      "id": "<uuid>",
      "document_id": "<uuid>",
      "record_type": "invoice",
      "record_number": "INV-1042",
      "party_name": "ABC Manufacturing Pvt Ltd",
      "total_amount": 100000.00,
      "currency": "INR",
      "issue_date": "2026-12-01",
      "extraction_status": "extracted"
    }
  ],
  "total": 1
}
```

### 5.2 Get record

`GET /api/v1/records/{record_id}`

Returns normalized fields (`record_type`, `record_number`, `buyer_name`, `seller_name`, `issue_date`, `due_date`, `currency`, `total_amount`, `line_items`, `extraction_data`, `field_evidence`), source document metadata, relevant links and extraction status. Note that `currency` may be `null` in initial extraction results (`needs_review`) before being persisted as reconciliation-ready.

## 6. Record links

### 6.1 List link suggestions

`GET /api/v1/links/suggestions`

Optional query parameters: `record_id`, `relationship_type`, `status`.

Response `200`:

```json
{
  "links": [
    {
      "id": "<uuid>",
      "source_record_id": "<uuid>",
      "target_record_id": "<uuid>",
      "relationship_type": "po_to_invoice",
      "confidence_score": 0.94,
      "status": "suggested",
      "match_reasons": ["PO number referenced on invoice", "Buyer and seller names agree"]
    }
  ]
}
```

Allowed `relationship_type` values are `po_to_invoice`, `po_to_grn`, and `invoice_to_delivery`. Indirect GRN-to-invoice relationships are traversed through the shared PO.

### 6.2 Review a link

`PATCH /api/v1/links/{link_id}`

Request:

```json
{
  "status": "confirmed",
  "notes": "PO reference and parties checked against source files."
}
```

Allowed new status: `confirmed` or `rejected`.

Response `200` returns the updated link.

## 7. Payment reconciliation

### 7.1 Run reconciliation

`POST /api/v1/reconciliation/run`

Request:

```json
{
  "invoice_ids": ["<invoice-record-uuid>"],
  "payment_ids": ["<bank-transaction-uuid>"]
}
```

Both fields may be omitted or set to `null` to mean all eligible records in the current demo dataset. An explicitly empty array means no records for that filter; document this consistently in implementation. The endpoint must be safe to run more than once and must not create duplicate allocations. Reconciliation matches invoice `record_number` against bank `reference_text` (not `external_reference`, which is used for transaction identification and duplicate prevention) and applies deterministic auto-confirmation only when all preconditions in `DATA_SCHEMA.md` hold.

Response `200`:

```json
{
  "status": "completed",
  "matches_created": 1,
  "matches_updated": 1,
  "unmatched_payments": 0
}
```

### 7.2 List payment matches

`GET /api/v1/reconciliation/matches`

Optional query parameters: `status`, `invoice_record_id`, `payment_id`, `limit`, `offset`.

Response `200`:

```json
{
  "matches": [
    {
      "id": "<uuid>",
      "payment_id": "<uuid>",
      "invoice_record_id": "<uuid>",
      "allocated_amount": 30000.00,
      "currency": "INR",
      "confidence_score": 0.99,
      "match_status": "confirmed",
      "match_reasons": ["Exact invoice number found in bank reference"]
    }
  ],
  "total": 1
}
```

### 7.3 Invoice reconciliation summary

`GET /api/v1/reconciliation/invoices/{invoice_record_id}`

Response `200`:

```json
{
  "invoice_record_id": "<uuid>",
  "invoice_number": "INV-1042",
  "invoice_amount": 100000.00,
  "confirmed_paid": 30000.00,
  "pending_payment": 20000.00,
  "confirmed_outstanding": 70000.00,
  "projected_outstanding_if_pending_approved": 50000.00,
  "currency": "INR"
}
```

The projected value is informational. It must not be labelled confirmed outstanding.

## 8. Human verification

### 8.1 Approve match

`POST /api/v1/verification/{match_id}/approve`

Request:

```json
{
  "notes": "Verified against bank statement."
}
```

Response `200`:

```json
{
  "match_id": "<uuid>",
  "match_status": "confirmed",
  "invoice_record_id": "<uuid>",
  "updated_confirmed_outstanding": 50000.00,
  "currency": "INR"
}
```

### 8.2 Reject match

`POST /api/v1/verification/{match_id}/reject`

Request:

```json
{
  "notes": "Reference does not support this invoice."
}
```

Response `200` returns the updated `rejected` status and unchanged invoice balance summary.

Approval/rejection must be transactional: validate state and allocation, update the match, append a verification event and make the updated balance available. Repeating an identical approval must not create an additional allocation.

## 9. Discrepancies

### 9.1 List discrepancies

`GET /api/v1/discrepancies`

Optional query parameters: `status`, `severity`, `discrepancy_type`, `limit`, `offset`.

Response `200`:

```json
{
  "discrepancies": [
    {
      "id": "<uuid>",
      "discrepancy_type": "ambiguous_relationship",
      "description": "Payment reference does not identify an invoice.",
      "severity": "medium",
      "status": "open",
      "related_payment_id": "<uuid>"
    }
  ],
  "total": 1
}
```

### 9.2 Get discrepancy details

`GET /api/v1/discrepancies/{discrepancy_id}`

Returns the description, status, related records/payments and source documents.

## 10. Dashboard

### `GET /api/v1/dashboard/summary`

Response `200`:

```json
{
  "total_invoiced": 100000.00,
  "total_confirmed_paid": 30000.00,
  "total_confirmed_outstanding": 70000.00,
  "pending_review_amount": 20000.00,
  "open_discrepancies": 1,
  "currency": "INR"
}
```

These are example values for the focal invoice/demo dataset, not hardcoded values. If the dashboard aggregates multiple currencies, do not add unlike currencies together; group by currency or define a conversion policy outside the MVP.

## 11. Transaction timeline

### `GET /api/v1/transactions/{invoice_record_id}/timeline`

Response `200`:

```json
{
  "invoice_record_id": "<uuid>",
  "invoice_number": "INV-1042",
  "events": [
    {
      "event_type": "purchase_order_created",
      "event_date": "2026-11-28",
      "description": "Purchase order PO-2026-041 created.",
      "source_document_id": "<uuid>"
    },
    {
      "event_type": "invoice_created",
      "event_date": "2026-12-01",
      "description": "Invoice INV-1042 issued.",
      "source_document_id": "<uuid>"
    },
    {
      "event_type": "payment_received",
      "event_date": "2026-12-03",
      "description": "INR 30,000 payment confirmed.",
      "source_document_id": "<uuid>"
    }
  ]
}
```

Events should be ordered by event date. Where possible, each event points to a source document.

## 12. PDF report

### `GET /api/v1/reports/invoices/{invoice_record_id}/pdf`

Returns `application/pdf` as a downloadable file. The report should include invoice details, linked PO/GRN/delivery records, confirmed payments, pending/rejected matches, outstanding balance, discrepancies and supporting source-document references. It must distinguish verified/confirmed information from pending or unverified suggestions and must not describe itself as legally certified proof.

## 13. CORS and local development

Allow the configured frontend origin, normally `http://localhost:5173`, through backend settings. Do not use permissive wildcard CORS in a deployed environment unless there is an explicit reason.

FastAPI Swagger UI should be available at `/docs` during development.

## 14. Frontend provider contract

The frontend must use a shared provider abstraction so mock mode and API mode expose the same operations and TypeScript response types. The feature flag is described in `IMPLEMENTATION_PLAN.md`:

- `VITE_DATA_MODE=mock`: use local mock provider.
- `VITE_DATA_MODE=api`: use the FastAPI provider.

No page component should know which provider is active. All pages call the shared provider interface.
