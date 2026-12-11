# LedgerLens — Complete Backend API Contract & Integration Guide

**Contract Version:** `1.0.0` (Phase 2.3.2 Backend Integration-Ready Specification)  
**Base URL:** `/api/v1` (default local dev: `http://localhost:8000/api/v1`)  
**OpenAPI Specs (when `APP_ENV=development`):** `/openapi.json`, Swagger UI `/docs`, ReDoc `/redoc`  
**Previous Frozen MVP Spec:** [docs/API_CONTRACT.md](file:///d:/ledgerlens/docs/API_CONTRACT.md) (`v1.0-mvp`, preserved for historical reference; superseded by this document for all Phase 2.3+ integrations)

> **Critical Rule for Frontend Integration:**  
> Never recompute authoritative invoice balances, net payable amounts, overpayment liabilities, or portfolio totals in JavaScript/TypeScript. All monetary calculations are computed authoritatively in Python using `Decimal` (`NUMERIC(14,2)` in PostgreSQL) and exposed by backend endpoints.

---

## 1. Global Conventions & Error Envelope

### 1.1 Transport & Data Types
- **Content Type:** `application/json` unless explicitly marked `multipart/form-data` (uploads) or binary stream (`application/pdf`, `image/png`, `image/jpeg`).
- **Identifiers:** UUID v4 strings (`UUID`).
- **Dates:** ISO 8601 calendar dates `YYYY-MM-DD`.
- **Timestamps:** ISO 8601 UTC/timezone-aware timestamps (`2026-12-08T10:30:00Z` / `+00:00`).
- **Money (`MoneyNumber` / `OptionalMoneyNumber`):** Persisted as `NUMERIC(14,2)` and serialized as JSON numbers (`float` in OpenAPI/JSON) rounded to 2 decimal places (`Decimal("0.01")`). Currency codes are 3-letter uppercase ISO codes (e.g., `INR`, `USD`). Multi-currency ledgers are strictly isolated per currency and **never summed across currencies**.
- **Authentication / Authorization:** Not enforced in current MVP/Phase 2.3.2 backend; endpoints accept an optional `reviewer_name` string for audit trails.
- **CORS:** Configured via `FRONTEND_URL` and `CORS_ORIGINS` (`app/core/cors.py`).

### 1.2 Standard Error Envelope (`ErrorEnvelope`)
All 4xx/5xx API errors (including FastAPI schema validation errors and unexpected exceptions) serialize to:

```json
{
  "error": {
    "code": "ALLOCATION_LIMIT_EXCEEDED",
    "message": "Allocating 1150.00 would exceed invoice payable total 1000.00 (already confirmed: 0.00).",
    "details": null
  }
}
```

| HTTP Code | `error.code` | Cause |
|---|---|---|
| `400` | `VALIDATION_ERROR` / `ReconciliationError.code` | Invalid enum/query parameter, missing required invoice/payment fields, currency mismatch, or invalid adjustment payload. |
| `404` | `DOCUMENT_NOT_FOUND` / `RECORD_NOT_FOUND` / `MATCH_NOT_FOUND` | UUID not found (or `financial_record` / `bank_transaction` / `discrepancy` missing). |
| `409` | `VALIDATION_ERROR` (`duplicate: true`), `PROCESSING_FAILED`, `ALLOCATION_LIMIT_EXCEEDED`, `INVALID_MATCH_STATE` | SHA-256 duplicate upload, already processed/in-flight document, over-allocation attempt, duplicate payment allocation attempt, or invalid match/link state transition. |
| `413` | `FILE_TOO_LARGE` | File size exceeds `max_upload_size_mb` (default `15` MB); `details: {"max_upload_size_mb": 15}`. |
| `415` | `UNSUPPORTED_FILE_TYPE` | Magic-byte/extension MIME check rejected file (only PDF, PNG, JPEG supported). |
| `422` | `VALIDATION_ERROR` | Pydantic request body, path UUID, or query validation failure (`details` contains sanitized `[{loc, msg, type}]`). |
| `500` | `DATABASE_ERROR` / `INTERNAL_ERROR` | Database or unhandled server failure (stack traces & secrets never exposed). |
| `501` | `REPORTING_NOT_IMPLEMENTED` | PDF renderer module unavailable (`DependencyNotAvailableError`). |
| `503` | `DATABASE_ERROR` | PostgreSQL unreachable or missing tables on `/health/ready`. |

---

## 2. Endpoint Inventory

| Module | Method & Path | Status | Summary |
|---|---|---|---|
| **Meta** | `GET /` | Implemented (`include_in_schema=False`) | Service metadata & health/docs discovery |
| **Health** | `GET /api/v1/health` | Implemented | Process liveness check |
| **Health** | `GET /api/v1/health/ready` | Implemented | PostgreSQL connectivity & table readiness check |
| **Documents** | `POST /api/v1/documents/upload` | Implemented | Upload PDF/PNG/JPEG with SHA-256 dedup |
| **Documents** | `GET /api/v1/documents` | Implemented | Paginated/filtered uploaded document list |
| **Documents** | `GET /api/v1/documents/{document_id}` | Implemented | Document detail + linked `record_ids` + `sha256_checksum` |
| **Documents** | `GET /api/v1/documents/{document_id}/file` | Implemented | Stream raw source PDF/image |
| **Documents** | `POST /api/v1/documents/{document_id}/process` | Implemented | Queue background OCR + Gemini classification/extraction |
| **Documents** | `GET /api/v1/documents/{document_id}/extraction` | Implemented | Full extraction payload, records, bank txns, field evidence |
| **Records** | `GET /api/v1/records` | Implemented | Paginated/filtered PO, invoice, GRN, delivery note list |
| **Records** | `GET /api/v1/records/{record_id}` | Implemented | Record detail, `record_status`, `line_items`, links, evidence |
| **Records** | `PATCH /api/v1/records/{record_id}` | Implemented | Apply human field corrections preserving AI audit |
| **Adjustments** | `GET /api/v1/records/{record_id}/adjustments` | Implemented | List adjustments for an invoice |
| **Adjustments** | `POST /api/v1/records/{record_id}/adjustments` | Implemented | Record debit/credit note, write-off, waiver, FX rounding, recovery |
| **History** | `GET /api/v1/records/{record_id}/history` | Implemented | Authoritative balance + allocations + adjustments + status history |
| **Payments** | `GET /api/v1/payments` | Implemented | List persisted payment events, allocations & supporting evidence |
| **Payments** | `GET /api/v1/payments/{payment_id}` | Implemented | Single payment detail with allocations & evidence links |
| **Links** | `GET /api/v1/links/suggestions` | Implemented | Sync & list PO/GRN/Invoice/Delivery links |
| **Links** | `PATCH /api/v1/links/{link_id}` | Implemented | Confirm or reject a suggested record link |
| **Reconciliation** | `POST /api/v1/reconciliation/run` | Implemented | Run idempotent exact/fuzzy/split matching engine |
| **Reconciliation** | `GET /api/v1/reconciliation/matches` | Implemented | List matches filtered by status, invoice, or payment |
| **Reconciliation** | `GET /api/v1/reconciliation/invoices/{invoice_record_id}` | Implemented | Authoritative invoice balance & adjustment breakdown |
| **Reconciliation** | `POST /api/v1/reconciliation/matches` | Implemented | Manual single-pair allocation (`confirmed` or `pending_review`) |
| **Reconciliation** | `POST /api/v1/reconciliation/payments/{payment_id}/split-allocations` | Implemented | Atomic multi-invoice split allocation in one transaction |
| **Verification** | `POST /api/v1/verification/{match_id}/approve` | Implemented | Approve pending match & update confirmed balance |
| **Verification** | `POST /api/v1/verification/{match_id}/reject` | Implemented | Reject pending match without altering confirmed balance |
| **Verification** | `POST /api/v1/verification/{match_id}/reverse` | Implemented | Reverse confirmed match & restore invoice balance |
| **Discrepancies** | `GET /api/v1/discrepancies` | Implemented | Paginated discrepancy queue (`status`, `severity`, `type`) |
| **Discrepancies** | `GET /api/v1/discrepancies/{discrepancy_id}` | Implemented | Discrepancy detail + related record/payment + source docs |
| **Dashboard** | `GET /api/v1/dashboard/summary` | Implemented | Authoritative per-currency & primary receivables KPIs |
| **Timeline** | `GET /api/v1/transactions/{invoice_record_id}/timeline` | Implemented | Chronological source-linked audit timeline for an invoice |
| **Reports** | `GET /api/v1/reports/invoices/{invoice_record_id}/context` | Implemented | Full JSON report context for an invoice |
| **Reports** | `GET /api/v1/reports/invoices/{invoice_record_id}/pdf` | Implemented | Generate & stream ReportLab PDF evidence report |
| **Forecasting** | `POST /api/v1/forecasting/runs` | Implemented | Generate or idempotently replay a point-in-time receivables cash-inflow forecast run |
| **Forecasting** | `GET /api/v1/forecasting/runs` | Implemented | List persisted historical forecast runs (`scenario`, `snapshot_as_of` filters) |
| **Forecasting** | `GET /api/v1/forecasting/runs/{run_id}` | Implemented | Retrieve forecast run metadata + daily, weekly, monthly buckets |
| **Forecasting** | `GET /api/v1/forecasting/runs/{run_id}/buckets` | Implemented | Retrieve filtered bucketed cash-inflow projections (`granularity`, `currency`) |
| **Forecasting** | `GET /api/v1/forecasting/runs/{run_id}/invoices` | Implemented | Retrieve paginated invoice-level snapshots, exclusions, and expected inflows |
| **Forecasting** | `GET /api/v1/forecasting/runs/{run_id}/customers` | Implemented | Retrieve paginated customer-level single-currency expected inflow summaries |
| **Forecasting** | `POST /api/v1/forecasting/backtest` | Implemented | Execute point-in-time historical backtesting & persist `forecast_evaluations` |
| **Forecasting** | `GET /api/v1/forecasting/evaluations` | Implemented | List persisted forecast-vs-actual evaluation metrics & baseline comparisons |
| **Forecasting** | `GET /api/v1/forecasting/metadata` | Implemented | Inspect model metadata, data sufficiency level & exclusion counts |

---

## 3. Detailed Endpoint Contracts

### 3.1 Health & Readiness

#### `GET /api/v1/health`
- **A. Identity:** Health module · `GET /api/v1/health` · Status: **Implemented**. Confirms API process is up.
- **B. Request:** No path/query params, no body.
- **C. Response (`200 OK`):**
  - `status`: `string` (`"healthy"`)
  - `application`: `string` (`"LedgerLens"`)
  ```json
  { "status": "healthy", "application": "LedgerLens" }
  ```
- **D. Errors:** `500 INTERNAL_ERROR` only on unexpected failure.
- **E. Side Effects:** Read-only, idempotent, no DB writes.
- **F. Integration Notes:** Used by `WorkspaceSettings.tsx` / `apiProvider.getHealth()`.

#### `GET /api/v1/health/ready`
- **A. Identity:** Health module · `GET /api/v1/health/ready` · Status: **Implemented**. Verifies PostgreSQL connectivity and presence of required tables (all MVP, Phase 2.3, and Phase 2.4 tables, including `forecast_runs`, `forecast_invoice_snapshots`, `forecast_time_buckets`, `forecast_evaluations`).
- **B. Request:** No params/body.
- **C. Response (`200 OK`):**
  ```json
  { "status": "ready", "application": "LedgerLens", "database": "connected" }
  ```
- **D. Errors:** `503 SERVICE_UNAVAILABLE` with `code: "DATABASE_ERROR"` when DB is unreachable or migrations have not run (`details: {"missing_tables": [...]}`).
- **E. Side Effects:** Read-only SQL probe, idempotent.
- **F. Integration Notes:** Run before automated E2E flows or environment health indicators.

---

### 3.2 Documents

Allowed `document_type` enum: `purchase_order`, `invoice`, `grn`, `bank_statement`, `delivery_note`, `payment_receipt`, `credit_note`, `debit_note`, `contract`, `other`.  
Allowed `processing_status` enum: `uploaded`, `queued`, `processing`, `processed`, `failed`.

#### `POST /api/v1/documents/upload`
- **A. Identity:** Documents · `POST /api/v1/documents/upload` · Status: **Implemented**. Uploads PDF, PNG, or JPEG file and persists `Document` row.
- **B. Request:** `Content-Type: multipart/form-data`
  - `file` (`UploadFile`, **required**): Binary PDF/PNG/JPEG (max `15` MB default).
  - `document_type` (`string`, optional form field): Hint (`auto`/`auto_detect`/`unknown` map to `other`; `goods_receipt_note` -> `grn`; `payment_advice` -> `payment_receipt`). Note: pre-extraction classifier overrides wrong hints during processing.
- **C. Response (`201 Created`):**
  ```json
  {
    "document_id": "2c8b0234-55d2-4d7c-9e42-7f9a3d5d1a11",
    "file_name": "INV-1042.pdf",
    "document_type": "invoice",
    "processing_status": "uploaded",
    "uploaded_at": "2026-12-08T10:30:00Z"
  }
  ```
- **D. Errors:** `400 VALIDATION_ERROR` (empty file or invalid `document_type`), `409 VALIDATION_ERROR` (`details.duplicate: true`, `existing_document_id`, `existing_file_name`, `sha256_checksum`), `413 FILE_TOO_LARGE`, `415 UNSUPPORTED_FILE_TYPE`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Writes file to `UPLOAD_DIR/{uuid}{ext}`; inserts `documents` row (`processing_status="uploaded"`). Not idempotent on retry (returns `409` with existing `document_id` so UI can link to it).
- **F. Integration Notes:** Consumed by `DocumentManagement.tsx`. Next step: call `POST /api/v1/documents/{document_id}/process`.

#### `GET /api/v1/documents`
- **A. Identity:** Documents · `GET /api/v1/documents` · Status: **Implemented**. Lists uploaded documents.
- **B. Request:** Query params (all optional):
  - `document_type` (`string`, optional): Filter by `DOCUMENT_TYPES`.
  - `processing_status` (`string`, optional): Filter by `PROCESSING_STATUSES`.
  - `limit` (`int`, default `50`, `1..200`), `offset` (`int`, default `0`, `>=0`).
- **C. Response (`200 OK`):** Sorted by `uploaded_at DESC`. Empty DB returns `{"documents": [], "total": 0}`.
  ```json
  {
    "documents": [
      {
        "id": "2c8b0234-55d2-4d7c-9e42-7f9a3d5d1a11",
        "file_name": "INV-1042.pdf",
        "document_type": "invoice",
        "processing_status": "processed",
        "uploaded_at": "2026-12-08T10:30:00Z",
        "sha256_checksum": "3a7bd3e2...",
        "file_size_bytes": 245120,
        "extraction_status": "extracted",
        "transaction_count": 0,
        "error_message": null
      }
    ],
    "total": 1
  }
  ```
  `extraction_status` is nullable (`null` before processing, `"failed"`, or computed from linked `financial_records`/`document_extractions`).
- **D. Errors:** `400 VALIDATION_ERROR` (unknown enum filter), `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Consumed by `DocumentManagement.tsx`, `ExtractionReview.tsx`, `OverviewDashboard.tsx`.

#### `GET /api/v1/documents/{document_id}`
- **A. Identity:** Documents · `GET /api/v1/documents/{document_id}` · Status: **Implemented**. Poll processing state and discover `record_ids`.
- **B. Request:** Path: `document_id: UUID`.
- **C. Response (`200 OK`):**
  ```json
  {
    "id": "2c8b0234-55d2-4d7c-9e42-7f9a3d5d1a11",
    "file_name": "INV-1042.pdf",
    "document_type": "invoice",
    "mime_type": "application/pdf",
    "file_size_bytes": 245120,
    "processing_status": "processed",
    "record_ids": ["99a1e2f3-12ab-4c5d-8e9f-001122334455"],
    "error_message": null,
    "sha256_checksum": "3a7bd3e2...",
    "uploaded_at": "2026-12-08T10:30:00Z"
  }
  ```
  Note: `bank_statement`, `payment_receipt`, `credit_note`, `debit_note`, `contract`, and `other` documents produce `record_ids: []`.
- **D. Errors:** `404 DOCUMENT_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Poll every `~1.5s` after `/process` until `processing_status` is `"processed"` or `"failed"`.

#### `GET /api/v1/documents/{document_id}/file`
- **A. Identity:** Documents · `GET /api/v1/documents/{document_id}/file` · Status: **Implemented**. Streams source PDF/image safely (never exposes server paths).
- **B. Request:** Path: `document_id: UUID`.
- **C. Response (`200 OK`):** Binary stream (`application/pdf`, `image/png`, or `image/jpeg`) with `Content-Disposition` filename.
- **D. Errors:** `404 DOCUMENT_NOT_FOUND` (missing DB row or missing file on disk).
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Used in `<iframe src>` / `<img>` previewers on `DocumentManagement.tsx` & `ExtractionReview.tsx`.

#### `POST /api/v1/documents/{document_id}/process`
- **A. Identity:** Documents · `POST /api/v1/documents/{document_id}/process` · Status: **Implemented**. Queues background OCR, pre-extraction classification, type-specific LLM extraction, deduplication/evidence linking, and PO/GRN/DN link syncing.
- **B. Request:** Path: `document_id: UUID`. No request body required.
- **C. Response (`202 Accepted`):**
  ```json
  {
    "document_id": "2c8b0234-55d2-4d7c-9e42-7f9a3d5d1a11",
    "processing_status": "queued",
    "message": "Document processing has been queued."
  }
  ```
- **D. Errors:** `404 DOCUMENT_NOT_FOUND`, `409 PROCESSING_FAILED` when `processing_status` is already `"queued"`, `"processing"`, or `"processed"` (retry only permitted when `"uploaded"` or `"failed"`).
- **E. Side Effects:** Transitions `documents.processing_status` -> `"queued"` -> `"processing"` -> `"processed"`/`"failed"`. Updates `documents.document_type` to classified type. Creates `document_extractions`, `financial_records`, `invoice_status_history`, `invoice_adjustments` (from `credit_note`/`debit_note`), `bank_transactions`, `payment_evidence_links`, `transaction_links`, and `discrepancies`. Blocks duplicate reprocessing (`409`).
- **F. Integration Notes:** Poll `GET /api/v1/documents/{document_id}` until terminal state, then fetch `/extraction`. Note: FastAPI `BackgroundTasks` drops in-flight tasks if the server restarts mid-processing.

#### `GET /api/v1/documents/{document_id}/extraction`
- **A. Identity:** Documents · `GET /api/v1/documents/{document_id}/extraction` · Status: **Implemented**. Returns classification scores, typed extraction JSON, derived records, bank rows, and field evidence.
- **B. Request:** Path: `document_id: UUID`.
- **C. Response (`200 OK`):**
  ```json
  {
    "document_id": "2c8b0234-55d2-4d7c-9e42-7f9a3d5d1a11",
    "document_type": "invoice",
    "classification_confidence": 0.97,
    "classification_evidence": ["TAX INVOICE", "Invoice Number: INV-1042"],
    "candidate_types": [{"document_type": "invoice", "confidence": 0.97, "rationale": "Explicit invoice header"}],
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
      "line_items": [{"description": "CNC Housing", "quantity": "10", "unit_price": "10000.00", "line_total": "100000.00"}],
      "subtotal": "100000.00",
      "tax_amount": "0.00",
      "tax_details": null,
      "total_amount": "100000.00"
    },
    "extracted_fields": {
      "record_id": "99a1e2f3-12ab-4c5d-8e9f-001122334455",
      "record_type": "invoice",
      "record_number": "INV-1042",
      "buyer_name": "ABC Manufacturing Pvt Ltd",
      "seller_name": "XYZ Components Pvt Ltd",
      "issue_date": "2026-12-01",
      "due_date": "2026-12-31",
      "currency": "INR",
      "total_amount": 100000.0,
      "extraction_data": {"purchase_order_reference": "PO-2026-041"}
    },
    "field_evidence": [{"field": "record_number", "page": 1, "row": null, "text": "INV-1042"}],
    "validation_errors": [],
    "requires_review": false,
    "warnings": [],
    "records": ["...NormalizedFinancialRecord dicts..."],
    "bank_transactions": ["...NormalizedBankTransaction + unpersisted duplicate/unreadable items..."]
  }
  ```
  - `extracted_data.schema_type` discriminates across `"purchase_order"`, `"grn"`, `"invoice"`, `"bank_statement"`, `"payment_advice"`, `"delivery_note"`, `"credit_note"`, `"debit_note"`, and `"unknown"`.
  - `extracted_fields` is `records[0]` when `records` is non-empty, otherwise `null`.
- **D. Errors:** `404 DOCUMENT_NOT_FOUND`, `409 PROCESSING_FAILED` if `processing_status` is still `"uploaded"`, `"queued"`, or `"processing"`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Consumed by `ExtractionReview.tsx`. Call only after `processing_status` is `"processed"` or `"failed"`.

---

### 3.3 Financial Records & Corrections

Allowed `record_type` enum: `purchase_order`, `invoice`, `grn`, `delivery_note`.  
Allowed `extraction_status` enum: `extracted`, `needs_review`, `verified`, `failed`.

#### `GET /api/v1/records`
- **A. Identity:** Records · `GET /api/v1/records` · Status: **Implemented**. Lists normalized PO, invoice, GRN, and delivery note records.
- **B. Request:** Optional query params: `record_type`, `party_name` (case-insensitive substring match against buyer/seller), `document_id` (`UUID`), `limit` (`1..200`, default `50`), `offset` (`>=0`, default `0`).
- **C. Response (`200 OK`):** Sorted by `created_at DESC`. Empty returns `{"records": [], "total": 0}`.
  ```json
  {
    "records": [
      {
        "id": "99a1e2f3-12ab-4c5d-8e9f-001122334455",
        "document_id": "2c8b0234-55d2-4d7c-9e42-7f9a3d5d1a11",
        "record_type": "invoice",
        "record_number": "INV-1042",
        "party_name": "ABC Manufacturing Pvt Ltd",
        "total_amount": 100000.0,
        "currency": "INR",
        "issue_date": "2026-12-01",
        "extraction_status": "extracted",
        "record_status": "partially_paid"
      }
    ],
    "total": 1
  }
  ```
- **D. Errors:** `400 VALIDATION_ERROR` (unsupported `record_type`), `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Used across `OverviewDashboard`, `DocumentManagement`, `ReconciliationWorkspace`, `RelationshipExplorer`, and `ReportsAuditTrail`.

#### `GET /api/v1/records/{record_id}`
- **A. Identity:** Records · `GET /api/v1/records/{record_id}` · Status: **Implemented**. Full record detail, `line_items`, `field_evidence`, `source_document`, and `links`.
- **B. Request:** Path: `record_id: UUID`.
- **C. Response (`200 OK`):**
  ```json
  {
    "id": "99a1e2f3-12ab-4c5d-8e9f-001122334455",
    "document_id": "2c8b0234-55d2-4d7c-9e42-7f9a3d5d1a11",
    "record_type": "invoice",
    "record_number": "INV-1042",
    "buyer_name": "ABC Manufacturing Pvt Ltd",
    "seller_name": "XYZ Components Pvt Ltd",
    "issue_date": "2026-12-01",
    "due_date": "2026-12-31",
    "currency": "INR",
    "total_amount": 100000.0,
    "line_items": [{"description": "CNC Housing", "quantity": 10.0, "unit_price": 10000.0, "line_total": 100000.0}],
    "extraction_data": {"purchase_order_reference": "PO-2026-041"},
    "field_evidence": [{"field": "record_number", "page": 1, "row": null, "text": "INV-1042"}],
    "extraction_status": "extracted",
    "record_status": "issued",
    "source_document": {
      "id": "2c8b0234-55d2-4d7c-9e42-7f9a3d5d1a11",
      "file_name": "INV-1042.pdf",
      "document_type": "invoice",
      "mime_type": "application/pdf",
      "processing_status": "processed",
      "uploaded_at": "2026-12-08T10:30:00Z"
    },
    "links": [],
    "created_at": "2026-12-08T10:30:05Z",
    "updated_at": "2026-12-08T10:30:05Z"
  }
  ```
- **D. Errors:** `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Consumed by `ExtractionReview.tsx`.

#### `PATCH /api/v1/records/{record_id}`
- **A. Identity:** Records · `PATCH /api/v1/records/{record_id}` · Status: **Implemented**. Applies human field corrections without overwriting original AI extraction or `field_evidence`.
- **B. Request:** `Content-Type: application/json`
  ```json
  {
    "corrections": {
      "total_amount": "100000.00",
      "currency": "INR",
      "due_date": "2026-12-31"
    },
    "reviewer_name": "AR Analyst",
    "notes": "Verified total against signed PDF."
  }
  ```
  `corrections` (`dict`, non-empty, **required**) supports top-level fields (`record_number`, `buyer_name`, `seller_name`, `issue_date`, `due_date`, `currency`, `total_amount`, `line_items`, `extraction_status`) plus nested `extraction_data` keys (e.g. `purchase_order_reference`).
- **C. Response (`200 OK`):** Updated `RecordDetailResponse`. Sets `extraction_status = "verified"` (unless overridden cleanly), snapshots `extraction_data.original_extraction`, appends audit object to `extraction_data.corrections`, and updates `extraction_data.corrected_fields` (`string[]`).
- **D. Errors:** `400 VALIDATION_ERROR`, `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Row-locks `financial_records`, resolves `"missing required currency or amount"` discrepancy if now reconciliation-ready, re-runs `sync_record_links()`.
- **F. Integration Notes:** Consumed by `ExtractionReview.tsx`. Re-fetch reconciliation/dashboard data if amount or currency changed.

---

### 3.4 Invoice Adjustments

Allowed `adjustment_type`: `credit_note`, `debit_note`, `write_off`, `fee_waiver`, `fx_rounding`, `recovery_adjustment`.

#### `GET /api/v1/records/{record_id}/adjustments`
- **A. Identity:** Invoice Adjustments · `GET /api/v1/records/{record_id}/adjustments` · Status: **Implemented**.
- **B. Request:** Path: `record_id: UUID`.
- **C. Response (`200 OK`):** Sorted by `effective_date ASC, created_at ASC`. Empty returns `{"invoice_record_id": "...", "adjustments": [], "total": 0}`.
  ```json
  {
    "invoice_record_id": "99a1e2f3-12ab-4c5d-8e9f-001122334455",
    "adjustments": [
      {
        "id": "a1111111-1111-4111-8111-111111111111",
        "invoice_record_id": "99a1e2f3-12ab-4c5d-8e9f-001122334455",
        "source_document_id": null,
        "adjustment_type": "credit_note",
        "adjustment_amount": 1500.0,
        "currency": "INR",
        "effective_date": "2026-12-06",
        "verification_status": "verified",
        "reference_number": "CN-2026-01",
        "notes": "Damaged units credit",
        "created_at": "2026-12-06T12:00:00Z"
      }
    ],
    "total": 1
  }
  ```
- **D. Errors:** `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Not yet wired in `apiProvider.ts`.

#### `POST /api/v1/records/{record_id}/adjustments`
- **A. Identity:** Invoice Adjustments · `POST /api/v1/records/{record_id}/adjustments` · Status: **Implemented**. Persists an adjustment and recomputes invoice balances and status.
- **B. Request:** `Content-Type: application/json`
  - `adjustment_type` (**required**): `credit_note | debit_note | write_off | fee_waiver | fx_rounding | recovery_adjustment`
  - `adjustment_amount` (`Decimal`, **required**): Strictly `> 0` for all types **except `fx_rounding`**, where signed non-zero (`!= 0`) is allowed (`+` reduces `net_collectible`, `-` increases `net_collectible`).
  - `currency` (`CHAR(3)`, **required**): Must match invoice currency.
  - `effective_date` (`date YYYY-MM-DD`, **required**).
  - `verification_status` (default `"verified"`): `extracted | needs_review | pending_review | verified | confirmed | rejected`. Only `"verified"`/`"confirmed"` affect authoritative balances.
  - `reference_number` (`string <= 120`, optional), `notes` (`string`, optional), `source_document_id` (`UUID`, optional).
  ```json
  {
    "adjustment_type": "fx_rounding",
    "adjustment_amount": "-10.50",
    "currency": "USD",
    "effective_date": "2026-12-05",
    "reference_number": "FX-001",
    "notes": "Favorable FX settlement variance"
  }
  ```
- **C. Response (`201 Created`):** Returns full `InvoiceReconciliationResponse` (see §3.8).
- **D. Errors:** `400 VALIDATION_ERROR` (non-invoice record, currency mismatch, negative net collectible, recovery > write-off), `404 RECORD_NOT_FOUND`, `409 ALLOCATION_LIMIT_EXCEEDED` (credit/write-off reduces `net_payable` below already `confirmed_paid` without overpayment flag), `422 VALIDATION_ERROR` (amount `<= 0` or `0` on `fx_rounding`).
- **E. Side Effects:** Inserts `invoice_adjustments`, updates `financial_records.record_status`, appends `invoice_status_history` if status changes. Not idempotent on duplicate POSTs.
- **F. Integration Notes:** Backend ready; awaiting frontend adjustment form integration.

---

### 3.5 Invoice History

#### `GET /api/v1/records/{record_id}/history`
- **A. Identity:** Invoice History · `GET /api/v1/records/{record_id}/history` · Status: **Implemented**. Complete ledger snapshot for an invoice.
- **B. Request:** Path: `record_id: UUID` (must be `record_type == "invoice"`).
- **C. Response (`200 OK`):**
  ```json
  {
    "balance_summary": { "...InvoiceReconciliationResponse..." },
    "allocations": [
      {
        "match_id": "m-uuid",
        "invoice_record_id": "99a1e2f3-12ab-4c5d-8e9f-001122334455",
        "invoice_number": "INV-1042",
        "allocated_amount": 4000.0,
        "currency": "INR",
        "match_status": "confirmed",
        "allocation_method": "exact_reference",
        "evidence_reference": "NEFT INV-1042",
        "is_overpayment": false,
        "verified_at": "2026-12-08T11:00:00Z",
        "reversed_at": null,
        "reversal_reason": null
      }
    ],
    "adjustments": ["...InvoiceAdjustmentItem[]..."],
    "status_history": [
      {
        "id": "st-uuid",
        "invoice_record_id": "99a1e2f3-12ab-4c5d-8e9f-001122334455",
        "source_document_id": "2c8b0234-55d2-4d7c-9e42-7f9a3d5d1a11",
        "status": "issued",
        "effective_at": "2026-12-01T08:00:00Z",
        "verification_status": "extracted",
        "reason": "Invoice INV-1042 extracted from INV-1042.pdf.",
        "created_at": "2026-12-08T10:30:05Z"
      }
    ]
  }
  ```
- **D. Errors:** `400 VALIDATION_ERROR` (non-invoice record), `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Consumed by `ReconciliationWorkspace.tsx` via `apiProvider.getInvoiceHistory()`.

---

### 3.6 Payments & Supporting Evidence

Allowed `event_role`: `bank_settlement`, `receipt_evidence`, `reversal_or_refund`, `duplicate_ignored`.  
Allowed `payment_method`: `ach`, `wire`, `neft`, `rtgs`, `imps`, `check`, `card`, `cash`, `other`, `unknown`.  
Allowed `verification_status`: `extracted`, `needs_review`, `pending_review`, `verified`, `confirmed`, `rejected`.

#### `GET /api/v1/payments`
- **A. Identity:** Payments · `GET /api/v1/payments` · Status: **Implemented**. Lists persisted payment events with allocations and supporting document evidence links.
- **B. Request:** Query params (optional): `event_role`, `unmatched_only` (`bool`, default `false` — filters `unallocated_amount > 0`), `limit` (`1..200`, default `100`), `offset` (`>=0`, default `0`).
- **C. Response (`200 OK`):** Sorted by `transaction_date ASC, created_at ASC`. Empty returns `{"payments": [], "total": 0}`.
  ```json
  {
    "payments": [
      {
        "id": "p-uuid",
        "payment_id": "p-uuid",
        "document_id": "doc-stmt-uuid",
        "source_file_name": "BANK-STATEMENT-2026-12.pdf",
        "external_reference": "UTR-9001-RCPT",
        "transaction_date": "2026-12-04",
        "amount": 4000.0,
        "allocated_amount": 4000.0,
        "unallocated_amount": 0.0,
        "currency": "INR",
        "direction": "credit",
        "sender_name": "Alpha Industries",
        "receiver_name": "Beta Supplies",
        "reference_text": "NEFT INV-9001 PARTIAL",
        "source_row_number": 1,
        "payment_method": "neft",
        "verification_status": "confirmed",
        "event_role": "bank_settlement",
        "is_duplicate": false,
        "duplicate_of_payment_id": null,
        "allocations": ["...PaymentAllocationSummary[]..."],
        "evidence_links": [
          {
            "id": "ev-uuid",
            "supporting_document_id": "doc-rcpt-uuid",
            "file_name": "RCPT-9001.pdf",
            "document_type": "payment_receipt",
            "evidence_type": "payment_receipt",
            "external_reference": "UTR-9001-RCPT",
            "reported_amount": 4000.0,
            "currency": "INR",
            "transaction_date": "2026-12-04",
            "notes": "NEFT INV-9001 PARTIAL",
            "created_at": "2026-12-08T10:31:00Z"
          }
        ],
        "created_at": "2026-12-08T10:31:00Z"
      }
    ],
    "total": 1
  }
  ```
- **D. Errors:** `400 VALIDATION_ERROR`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Consumed by `BankTransactions.tsx`, `ReconciliationWorkspace.tsx`, `OverviewDashboard.tsx` via `apiProvider.listBankTransactions()`.

#### `GET /api/v1/payments/{payment_id}`
- **A. Identity:** Payments · `GET /api/v1/payments/{payment_id}` · Status: **Implemented**. Single `PaymentEventItem` detail.
- **B. Request:** Path: `payment_id: UUID`.
- **C. Response (`200 OK`):** Single `PaymentEventItem`.
- **D. Errors:** `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Use for drill-down drawer showing multi-leg split allocations & receipt-to-statement evidence links.

---

### 3.7 Record Links

Allowed `relationship_type`: `po_to_invoice`, `po_to_grn`, `invoice_to_delivery`. Note: **GRNs never link directly to invoices** (`GRN <-> PO <-> Invoice`).

#### `GET /api/v1/links/suggestions`
- **A. Identity:** Record Links · `GET /api/v1/links/suggestions` · Status: **Implemented**.
- **B. Request:** Optional query: `record_id: UUID`, `relationship_type: string`, `status: suggested|pending_review|confirmed|rejected`, `refresh: bool = true`.
- **C. Response (`200 OK`):** `{"links": [TransactionLinkItem...]}`.
- **D. Errors:** `400 VALIDATION_ERROR`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** When `refresh=true`, runs idempotent `sync_record_links(db)` creating/updating non-confirmed/non-rejected link rows and linking discrepancies.
- **F. Integration Notes:** Consumed by `RelationshipExplorer.tsx`.

#### `PATCH /api/v1/links/{link_id}`
- **A. Identity:** Record Links · `PATCH /api/v1/links/{link_id}` · Status: **Implemented**.
- **B. Request:** Path: `link_id: UUID`. Body: `{"status": "confirmed" | "rejected", "notes": "optional"}`.
- **C. Response (`200 OK`):** Updated `TransactionLinkItem`.
- **D. Errors:** `400 VALIDATION_ERROR`, `404 RECORD_NOT_FOUND`, `409 INVALID_MATCH_STATE` (cannot flip once `confirmed`/`rejected`), `422 VALIDATION_ERROR`.
- **E. Side Effects:** Locks link row, transitions state (`confirmed`/`rejected`) idempotently if repeating same state.
- **F. Integration Notes:** Consumed by `RelationshipExplorer.tsx`.

---

### 3.8 Reconciliation & Allocations

#### `POST /api/v1/reconciliation/run`
- **A. Identity:** Reconciliation · `POST /api/v1/reconciliation/run` · Status: **Implemented**. Executes deterministic exact-reference & fuzzy matching engine.
- **B. Request:** Optional JSON body: `{"invoice_ids": [UUID] | null, "payment_ids": [UUID] | null}`. Empty/`null` body runs across all records.
- **C. Response (`200 OK`):**
  ```json
  { "status": "completed", "matches_created": 2, "matches_updated": 0, "unmatched_payments": 0 }
  ```
- **D. Errors:** `400 VALIDATION_ERROR` (`invoice_ids` references non-invoice record), `404 RECORD_NOT_FOUND` (missing requested UUID), `422 VALIDATION_ERROR`.
- **E. Side Effects:** Acquires row locks (`with_for_update`), upserts `pending_review` or auto-confirmed `confirmed` matches (exact reference auto-confirm requires: `auto_confirm_exact_reference=true`, credit direction, currency match, party similarity >= 80%, `available_payment <= remaining_invoice`, `event_role != "receipt_evidence"`), preserves existing `confirmed`/`rejected`/`reversed` matches, syncs `invoice_status_history` and `discrepancies`. Idempotent on reruns.
- **F. Integration Notes:** Consumed by `ReconciliationWorkspace.tsx`. Call after processing new invoices/statements.

#### `GET /api/v1/reconciliation/matches`
- **A. Identity:** Reconciliation · `GET /api/v1/reconciliation/matches` · Status: **Implemented**.
- **B. Request:** Optional query params: `status` (`pending_review | confirmed | rejected | unmatched | reversed`), `invoice_record_id: UUID`, `payment_id: UUID`, `limit` (`1..200`, default `50`), `offset` (`>=0`, default `0`).
- **C. Response (`200 OK`):** Sorted `created_at ASC`.
  ```json
  {
    "matches": [
      {
        "id": "m-uuid",
        "payment_id": "p-uuid",
        "invoice_record_id": "inv-uuid",
        "allocated_amount": 4000.0,
        "currency": "INR",
        "confidence_score": 0.99,
        "match_status": "confirmed",
        "allocation_method": "exact_reference",
        "evidence_reference": null,
        "is_overpayment": false,
        "verified_at": "2026-12-08T11:00:00Z",
        "reversed_at": null,
        "reversal_reason": null,
        "match_reasons": ["Exact invoice number INV-9001 found in bank reference_text"]
      }
    ],
    "total": 1
  }
  ```
- **D. Errors:** `400 VALIDATION_ERROR`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Always group matches by `payment_id` (`Map<string, PaymentMatchItem[]>`) because one payment can have multiple split legs.

#### `GET /api/v1/reconciliation/invoices/{invoice_record_id}`
- **A. Identity:** Reconciliation · `GET /api/v1/reconciliation/invoices/{invoice_record_id}` · Status: **Implemented**.
- **B. Request:** Path: `invoice_record_id: UUID`.
- **C. Response (`200 OK`):**
  ```json
  {
    "invoice_record_id": "inv-uuid",
    "invoice_number": "INV-9001",
    "invoice_amount": 10000.0,
    "confirmed_paid": 4000.0,
    "pending_payment": 0.0,
    "confirmed_outstanding": 6000.0,
    "projected_outstanding_if_pending_approved": 6000.0,
    "currency": "INR",
    "confirmed_debit_adjustments": 500.0,
    "confirmed_credit_adjustments": 1500.0,
    "confirmed_write_offs": 0.0,
    "confirmed_fee_waivers": 0.0,
    "confirmed_fx_rounding": 0.0,
    "confirmed_recoveries": 0.0,
    "net_payable_amount": 9000.0,
    "overpayment_amount": 0.0,
    "invoice_status": "partially_paid"
  }
  ```
- **D. Errors:** `400 VALIDATION_ERROR` (non-invoice or missing `total_amount`/`currency`), `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Authoritative single-invoice balance source for `OverviewDashboard` and `ReconciliationWorkspace`.

#### `POST /api/v1/reconciliation/matches`
- **A. Identity:** Reconciliation · `POST /api/v1/reconciliation/matches` · Status: **Implemented** (Phase 2.3 + enhanced in 2.3.2 with optional `match_status`). Manual single-pair allocation (partial, explicit overpayment, or proposed manual match).
- **B. Request:** `Content-Type: application/json`
  - `payment_id` (`UUID`, **required**)
  - `invoice_record_id` (`UUID`, **required**)
  - `allocated_amount` (`Decimal > 0`, **required**)
  - `allocation_method` (default `"manual_review"`): `exact_reference | manual_review | fuzzy_matched | remittance_advice`
  - `match_status` (default `"confirmed"`): `confirmed | pending_review`
  - `allow_overpayment` (`bool`, default `false`)
  - `reviewer_name` (`string <= 120`, optional), `notes` (`string`, optional)
  ```json
  {
    "payment_id": "p-uuid",
    "invoice_record_id": "inv-uuid",
    "allocated_amount": "1150.00",
    "allocation_method": "manual_review",
    "match_status": "confirmed",
    "allow_overpayment": true,
    "reviewer_name": "AR Manager",
    "notes": "Customer remitted excess credit"
  }
  ```
- **C. Response (`201 Created`):** `VerificationActionResponse` (see §3.9).
- **D. Errors:** `400 VALIDATION_ERROR` (currency mismatch, duplicate `is_duplicate=true` payment, outgoing debit, unknown method), `404 RECORD_NOT_FOUND`, `409 ALLOCATION_LIMIT_EXCEEDED` (exceeds payment amount or invoice `net_payable` without `allow_overpayment=true`) or `409 INVALID_MATCH_STATE` (active confirmed pair already exists), `422 VALIDATION_ERROR`.
- **E. Side Effects:** Row-locks payment, invoice, and related matches (`SELECT ... FOR UPDATE`). When `match_status="confirmed"`, confirms payment, creates `VerificationEvent("approved")`, syncs `record_status` + `invoice_status_history`, and resolves open `unmatched_payment`/`ambiguous_relationship` discrepancies for that payment. When `match_status="pending_review"`, leaves confirmed balances untouched.
- **F. Integration Notes:** Backend ready; frontend manual allocation modal pending.

#### `POST /api/v1/reconciliation/payments/{payment_id}/split-allocations`
- **A. Identity:** Reconciliation · `POST /api/v1/reconciliation/payments/{payment_id}/split-allocations` · Status: **Implemented (New in Phase 2.3.2)**. Atomically splits one payment across `N >= 1` invoices in a single database transaction.
- **B. Request:** Path: `payment_id: UUID`. Body (`application/json`):
  ```json
  {
    "allocations": [
      { "invoice_record_id": "inv-1-uuid", "allocated_amount": "600.00", "allow_overpayment": false },
      { "invoice_record_id": "inv-2-uuid", "allocated_amount": "400.00", "allow_overpayment": false }
    ],
    "allocation_method": "manual_review",
    "match_status": "confirmed",
    "reviewer_name": "AR Lead",
    "notes": "Split remittance across INV-1 and INV-2"
  }
  ```
- **C. Response (`201 Created`):**
  ```json
  {
    "payment_id": "p-uuid",
    "match_status": "confirmed",
    "allocations": [
      { "match_id": "m1-uuid", "match_status": "confirmed", "invoice_record_id": "inv-1-uuid", "updated_confirmed_outstanding": 0.0, "currency": "INR" },
      { "match_id": "m2-uuid", "match_status": "confirmed", "invoice_record_id": "inv-2-uuid", "updated_confirmed_outstanding": 0.0, "currency": "INR" }
    ],
    "payment_allocated_amount": 1000.0,
    "payment_unallocated_amount": 0.0,
    "currency": "INR"
  }
  ```
- **D. Errors:** Same `400`/`404`/`409`/`422` as `/matches` plus `400 VALIDATION_ERROR` on duplicate `invoice_record_id` in `allocations`. On any failure on any leg, **all legs roll back atomically**.
- **E. Side Effects:** Row-locks payment + all target invoices + related matches; updates all legs in one commit.
- **F. Integration Notes:** Recommended for UI split-allocation workflows instead of issuing multiple sequential `POST /matches` calls.

---

### 3.9 Human Verification & Reversals

#### `POST /api/v1/verification/{match_id}/approve`
- **A. Identity:** Human Verification · `POST /api/v1/verification/{match_id}/approve` · Status: **Implemented**.
- **B. Request:** Path: `match_id: UUID`. Optional JSON body: `{"notes": "string|null", "reviewer_name": "string|null", "allow_overpayment": false}`.
- **C. Response (`200 OK`):**
  ```json
  {
    "match_id": "m-uuid",
    "match_status": "confirmed",
    "invoice_record_id": "inv-uuid",
    "updated_confirmed_outstanding": 50000.0,
    "currency": "INR"
  }
  ```
- **D. Errors:** `400 VALIDATION_ERROR`, `404 MATCH_NOT_FOUND` / `RECORD_NOT_FOUND`, `409 INVALID_MATCH_STATE` (if currently `rejected`/`reversed`) or `409 ALLOCATION_LIMIT_EXCEEDED`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Row-locks match/payment/invoice; sets `match_status="confirmed"`, `verified_at=now()`, `payment.verification_status="confirmed"`, creates append-only `VerificationEvent(decision="approved")`, updates `record_status` + `invoice_status_history`, resolves linked discrepancies. **Idempotent** if already `confirmed` (`changed=false`, zero duplicate events).
- **F. Integration Notes:** Consumed by `ReconciliationWorkspace.tsx`.

#### `POST /api/v1/verification/{match_id}/reject`
- **A. Identity:** Human Verification · `POST /api/v1/verification/{match_id}/reject` · Status: **Implemented**.
- **B. Request:** Path: `match_id: UUID`. Optional JSON body: `{"notes": "string|null", "reviewer_name": "string|null"}`.
- **C. Response (`200 OK`):** `VerificationActionResponse` (`match_status: "rejected"`, `updated_confirmed_outstanding` unchanged).
- **D. Errors:** `404 MATCH_NOT_FOUND`, `409 INVALID_MATCH_STATE` (cannot reject once `confirmed` or `reversed`; use `/reverse` for `confirmed`), `422 VALIDATION_ERROR`.
- **E. Side Effects:** Transitions `pending_review -> rejected`; appends `VerificationEvent("rejected")`; resolves pair `ambiguous_relationship` and opens `unmatched_payment` discrepancy if payment is credit with zero remaining active matches. Idempotent if already `rejected`.
- **F. Integration Notes:** Consumed by `ReconciliationWorkspace.tsx`.

#### `POST /api/v1/verification/{match_id}/reverse`
- **A. Identity:** Human Verification · `POST /api/v1/verification/{match_id}/reverse` · Status: **Implemented**. Reverses a `confirmed` allocation (bounced check, chargeback, refund) and restores invoice balance.
- **B. Request:** Path: `match_id: UUID`. Optional JSON body: `{"notes": "string|null", "reviewer_name": "string|null"}`.
- **C. Response (`200 OK`):** `VerificationActionResponse` (`match_status: "reversed"`, `updated_confirmed_outstanding` restored).
- **D. Errors:** `404 MATCH_NOT_FOUND`, `409 INVALID_MATCH_STATE` (only `confirmed` allocations can be reversed; `pending_review`/`rejected` return `409`), `422 VALIDATION_ERROR`.
- **E. Side Effects:** Sets `match_status="reversed"`, `reversed_at=now()`, `reversal_reason`; appends `VerificationEvent("reversed")`; recalculates invoice `record_status` and appends `invoice_status_history`; resets `payment.verification_status` back to `"verified"` (or `"pending_review"` for `receipt_evidence`) when no confirmed allocations remain on that payment. **Idempotent** on retry (`changed=false`).
- **F. Integration Notes:** Consumed by `ReconciliationWorkspace.tsx`.

---

### 3.10 Discrepancies

Allowed `status`: `open`, `resolved`, `dismissed`.  
Allowed `severity`: `low`, `medium`, `high`.  
Allowed `discrepancy_type`: `unmatched_payment`, `missing_document`, `amount_mismatch`, `duplicate_document`, `ambiguous_relationship`, `over_allocation_attempt`.

#### `GET /api/v1/discrepancies`
- **A. Identity:** Discrepancies · `GET /api/v1/discrepancies` · Status: **Implemented**.
- **B. Request:** Optional query params: `status`, `severity`, `discrepancy_type`, `limit` (`1..200`, default `50`), `offset` (`>=0`, default `0`).
- **C. Response (`200 OK`):** Sorted `created_at DESC`. `{"discrepancies": [...DiscrepancyListItem], "total": int}`.
- **D. Errors:** `400 VALIDATION_ERROR`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Consumed by `OverviewDashboard`, `ReconciliationWorkspace`, `ReportsAuditTrail`. Note: there is currently no `PATCH /discrepancies/{id}` endpoint to manually set `dismissed`; discrepancies resolve automatically through workflows.

#### `GET /api/v1/discrepancies/{discrepancy_id}`
- **A. Identity:** Discrepancies · `GET /api/v1/discrepancies/{discrepancy_id}` · Status: **Implemented**.
- **B. Request:** Path: `discrepancy_id: UUID`.
- **C. Response (`200 OK`):** `DiscrepancyDetailResponse` with optional `related_record`, optional `related_payment` (`DiscrepancyRelatedPayment`: minimal payment summary without `allocations`/`evidence_links`), and deduplicated `source_documents`.
- **D. Errors:** `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Consumed by `OverviewDashboard.tsx`.

---

### 3.11 Receivables Dashboard & Timeline

#### `GET /api/v1/dashboard/summary`
- **A. Identity:** Dashboard · `GET /api/v1/dashboard/summary` · Status: **Implemented**. Computes per-currency and primary receivables metrics per invoice via `calculate_invoice_balance()`.
- **B. Request:** Optional query param `currency` (`3`-letter ISO code, `min_length=3, max_length=3`).
- **C. Response (`200 OK`):**
  ```json
  {
    "total_invoiced": 1500.0,
    "total_confirmed_paid": 1150.0,
    "total_confirmed_outstanding": 500.0,
    "pending_review_amount": 0.0,
    "total_overpayment": 150.0,
    "open_discrepancies": 1,
    "currency": "USD",
    "currency_breakdown": [
      {
        "currency": "USD",
        "total_invoiced": 1500.0,
        "total_confirmed_paid": 1150.0,
        "total_confirmed_outstanding": 500.0,
        "pending_review_amount": 0.0,
        "total_overpayment": 150.0
      }
    ]
  }
  ```
  Empty DB returns `currency: null`, zero metrics, `currency_breakdown: []`. When `currency` filter matches nothing, returns zero metrics with `currency: "<FILTER>"` plus full `currency_breakdown`.
- **D. Errors:** `400 VALIDATION_ERROR`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only. Overpayment on one invoice **never** reduces another invoice's outstanding total.
- **F. Integration Notes:** Consumed by `OverviewDashboard.tsx`. Display `currency_breakdown` when multiple currencies exist rather than assuming single currency.

#### `GET /api/v1/transactions/{invoice_record_id}/timeline`
- **A. Identity:** Timeline · `GET /api/v1/transactions/{invoice_record_id}/timeline` · Status: **Implemented**. Chronological audit timeline across PO -> GRN (via PO) -> Invoice -> Delivery Note -> Payments -> Verification Events -> Adjustments.
- **B. Request:** Path: `invoice_record_id: UUID`.
- **C. Response (`200 OK`):**
  ```json
  {
    "invoice_record_id": "inv-uuid",
    "invoice_number": "INV-1042",
    "events": [
      {
        "event_type": "purchase_order_created",
        "event_date": "2026-11-28",
        "description": "Purchase order PO-2026-041 created.",
        "source_document_id": "po-doc-uuid"
      }
    ]
  }
  ```
  `event_type` values include `purchase_order_created`, `goods_received`, `invoice_created`, `delivery_note_recorded`, `payment_received`, `payment_candidate`, `payment_rejected`, `payment_reversed`, `payment_unmatched`, `verification_approved`, `verification_rejected`, and `adjustment_<type>`.
- **D. Errors:** `400 VALIDATION_ERROR` (non-invoice record), `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Consumed by `ReportsAuditTrail.tsx` and `apiProvider.getAuditTrail()`.

---

### 3.12 Evidence Reports

#### `GET /api/v1/reports/invoices/{invoice_record_id}/context`
- **A. Identity:** Reports · `GET /api/v1/reports/invoices/{invoice_record_id}/context` · Status: **Implemented**. Assembles `InvoiceReportContext` (authoritative `balance_summary` including adjustments, `linked_records`, `confirmed_matches`, `pending_matches`, `rejected_matches`, `verification_events`, `discrepancies`, `timeline_events`, `source_documents`, `disclaimer`).
- **B. Request:** Path: `invoice_record_id: UUID`.
- **C. Response (`200 OK`):** JSON matching `InvoiceReportContext`.
- **D. Errors:** `400 VALIDATION_ERROR`, `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Useful for previewing evidence report data before downloading PDF.

#### `GET /api/v1/reports/invoices/{invoice_record_id}/pdf`
- **A. Identity:** Reports · `GET /api/v1/reports/invoices/{invoice_record_id}/pdf` · Status: **Implemented**. Renders evidence-linked ReportLab PDF from `build_invoice_report_context()`.
- **B. Request:** Path: `invoice_record_id: UUID`.
- **C. Response (`200 OK`):** `Content-Type: application/pdf`, `Content-Disposition: attachment; filename="LedgerLens-Invoice-Report-<number>.pdf"`.
- **D. Errors:** `400 VALIDATION_ERROR`, `404 RECORD_NOT_FOUND`, `422 VALIDATION_ERROR`, `501 REPORTING_NOT_IMPLEMENTED`.
- **E. Side Effects:** Read-only.
- **F. Integration Notes:** Consumed by `ReportsAuditTrail.tsx` (`apiProvider.downloadInvoiceReport()`).

---

### 3.13 Receivables Cash-Inflow Forecasting (Phase 2.4)

> **Scope & Financial Safety Guarantees:**  
> Forecasting endpoints cover **receivables-based cash inflows only** (`receivables_cash_inflow_only`), never total net cash flow. All balances come exclusively from causal replay of `calculate_invoice_balance` on or before `snapshot_as_of`. Multi-currency portfolios are isolated strictly per currency (`INR`, `USD`, etc.). HighRadius `total_open_amount` and synthetic datasets are never used as invoice amounts or live inputs.

#### `POST /api/v1/forecasting/runs`
- **A. Identity:** Cash-Inflow Forecasting · `POST /api/v1/forecasting/runs` · Status: **Implemented**. Generates and persists an immutable point-in-time receivables cash-inflow forecast run (idempotent over `(snapshot_as_of, horizon_days, scenario, currency_filter, model_name, model_version)`).
- **B. Request (`application/json`, `ForecastRunCreateRequest`):**
  - `snapshot_as_of`: `date | null` (ISO `YYYY-MM-DD`, defaults to today UTC)
  - `horizon_days`: `integer` (`1..365`, default `90`)
  - `scenario`: `"conservative" | "expected" | "optimistic"` (default `"expected"`)
  - `currency_filter`: `string | null` (3-letter ISO-4217 code, e.g. `"INR"` or `"USD"`)
  ```json
  { "snapshot_as_of": "2026-03-01", "horizon_days": 90, "scenario": "expected", "currency_filter": "USD" }
  ```
- **C. Response (`201 Created`, `ForecastRunDetailResponse`):**
  ```json
  {
    "run": {
      "id": "b7f1e880-0d1c-4b92-83c2-2d9f77e1a004",
      "idempotency_key": "4a18d2...",
      "snapshot_as_of": "2026-03-01",
      "generated_at": "2026-12-11T18:00:00Z",
      "horizon_days": 90,
      "scenario": "expected",
      "model_name": "ledgerlens_delayed_entry_cash_inflow_v1",
      "model_version": "2.4.0",
      "data_sufficiency": "insufficient_history",
      "uncertainty_calibrated": false,
      "eligible_invoice_count": 2,
      "excluded_invoice_count": 0,
      "currency_summaries": [
        {
          "currency": "USD",
          "eligible_invoice_count": 2,
          "excluded_invoice_count": 0,
          "total_confirmed_outstanding": 1000.0,
          "total_pending_review_amount": 0.0,
          "expected_inflow_7d": 212.45,
          "expected_inflow_14d": 421.18,
          "expected_inflow_30d": 768.92,
          "expected_inflow_60d": 958.31,
          "expected_inflow_horizon": 991.40,
          "implied_horizon_collection_rate": 0.9914
        }
      ],
      "model_metadata": {
        "observed_cleared_history_count": 0,
        "observed_total_timing_records": 2,
        "timing_shift_days": 0,
        "scenario_method": "prior_timing_sensitivity",
        "min_portfolio_cleared": 5,
        "min_customer_cleared": 3,
        "min_risk_at_cutoff": 2,
        "reused_phase2_1_models": [
          "delayed_entry_customer_clearance_baseline",
          "outstanding_invoice_aging_baseline"
        ],
        "currency_filter": "USD",
        "exclusion_counts": {}
      },
      "assumptions": [
        "Forecast covers verified confirmed outstanding receivables only (net of confirmed credits, waivers, write-offs, and confirmed payments).",
        "Pending allocations (pending_review) do not reduce current confirmed_outstanding until approved.",
        "Scenario 'expected' applies timing-shift sensitivity of +0 days (method=prior_timing_sensitivity, uncertainty_calibrated=False); balances B_i are never scaled by arbitrary multipliers.",
        "Distinct currencies are strictly isolated; no implicit FX conversion is applied."
      ],
      "limitations": [
        "Forecasts gross receivables-based cash inflows only; verified cash-outflow schedules are unavailable so total net cash flow is not forecasted.",
        "HighRadius public CSV is never used for original invoice amounts or synthetic payment fabrication.",
        "Conservative/optimistic timing shifts represent scenario sensitivity (empirical delay IQR or prior bounds), not statistically calibrated prediction intervals with guaranteed coverage.",
        "Observed cleared PostgreSQL invoice count (0) is below threshold (5); cold-start due-date timing prior used and uncertainty intervals remain uncalibrated."
      ]
    },
    "daily_buckets": ["... 90 daily TimeBucket objects ..."],
    "weekly_buckets": ["... weekly TimeBucket objects ..."],
    "monthly_buckets": ["... monthly TimeBucket objects ..."],
    "exclusion_counts": {},
    "idempotent_replay": false
  }
  ```
- **D. Errors:** `400 VALIDATION_ERROR` (non-3-letter currency), `422 VALIDATION_ERROR` (invalid scenario or `horizon_days` outside `1..365`).
- **E. Side Effects:** First call inserts immutable `forecast_runs`, `forecast_invoice_snapshots`, and `forecast_time_buckets`. Repeated identical requests return `idempotent_replay: true` with existing persisted rows unchanged even if underlying invoices are later modified.

#### `GET /api/v1/forecasting/runs`
- **A. Identity:** Cash-Inflow Forecasting · `GET /api/v1/forecasting/runs` · Status: **Implemented**. Lists persisted historical forecast runs.
- **B. Request:** Query: `scenario?` (`conservative|expected|optimistic`), `snapshot_as_of?` (`date`), `limit` (`1..200`, default `50`), `offset` (`>=0`, default `0`).
- **C. Response (`200 OK`, `ForecastRunListResponse`):** `{ "items": [ForecastRunSummarySchema...], "total": int, "limit": int, "offset": int }`.
- **D. Errors:** `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.

#### `GET /api/v1/forecasting/runs/{run_id}`
- **A. Identity:** Cash-Inflow Forecasting · `GET /api/v1/forecasting/runs/{run_id}` · Status: **Implemented**. Retrieves full run metadata and `daily_buckets`, `weekly_buckets`, `monthly_buckets`.
- **B. Request:** Path: `run_id: UUID`.
- **C. Response (`200 OK`, `ForecastRunDetailResponse`):** Same schema as `POST /api/v1/forecasting/runs` (`idempotent_replay: false`).
- **D. Errors:** `404 FORECAST_RUN_NOT_FOUND`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Read-only.

#### `GET /api/v1/forecasting/runs/{run_id}/buckets`
- **A. Identity:** Cash-Inflow Forecasting · `GET /api/v1/forecasting/runs/{run_id}/buckets` · Status: **Implemented**. Returns filtered bucketed inflows for a forecast run.
- **B. Request:** Path: `run_id: UUID`. Query: `granularity?` (`daily|weekly|monthly`), `currency?` (3-letter ISO).
- **C. Response (`200 OK`, `ForecastBucketListResponse`):** `{ "forecast_run_id": UUID, "granularity": str|null, "currency": str|null, "items": [ForecastBucketSchema...], "total": int }`.
- **D. Errors:** `400 VALIDATION_ERROR`, `404 FORECAST_RUN_NOT_FOUND`, `422 VALIDATION_ERROR`.

#### `GET /api/v1/forecasting/runs/{run_id}/invoices`
- **A. Identity:** Cash-Inflow Forecasting · `GET /api/v1/forecasting/runs/{run_id}/invoices` · Status: **Implemented**. Returns paginated point-in-time invoice snapshots (both eligible contributors and excluded invoices with `exclusion_reason`).
- **B. Request:** Path: `run_id: UUID`. Query: `eligible_only?` (`bool`), `currency?` (3-letter ISO), `limit` (`1..200`, default `50`), `offset` (`>=0`).
- **C. Response (`200 OK`, `ForecastInvoiceListResponse`):** `{ "forecast_run_id": UUID, "items": [ForecastInvoiceContributionSchema...], "total": int, "limit": int, "offset": int }`.
- **D. Errors:** `400 VALIDATION_ERROR`, `404 FORECAST_RUN_NOT_FOUND`, `422 VALIDATION_ERROR`.

#### `GET /api/v1/forecasting/runs/{run_id}/customers`
- **A. Identity:** Cash-Inflow Forecasting · `GET /api/v1/forecasting/runs/{run_id}/customers` · Status: **Implemented**. Returns customer-level single-currency receivables forecast summaries ordered by descending confirmed outstanding.
- **B. Request:** Path: `run_id: UUID`. Query: `currency?`, `limit` (`1..200`, default `50`), `offset` (`>=0`).
- **C. Response (`200 OK`, `ForecastCustomerListResponse`):** `{ "forecast_run_id": UUID, "items": [ForecastCustomerSummarySchema...], "total": int, "limit": int, "offset": int }`.
- **D. Errors:** `400 VALIDATION_ERROR`, `404 FORECAST_RUN_NOT_FOUND`, `422 VALIDATION_ERROR`.

#### `POST /api/v1/forecasting/backtest`
- **A. Identity:** Cash-Inflow Forecasting · `POST /api/v1/forecasting/backtest` · Status: **Implemented**. Executes point-in-time causal backtesting across cutoffs & horizons (`7, 14, 30, 60, 90`) against verified subsequent collections and persists `ForecastEvaluation` rows for the primary model plus `due_date_cash_baseline` and `outstanding_invoice_aging_baseline`.
- **B. Request (`application/json`, `ForecastBacktestRequest`):**
  ```json
  { "cutoff_dates": ["2026-03-01"], "observation_cutoff": "2026-04-15", "horizons": [7, 14, 30, 60, 90], "currency_filter": "USD" }
  ```
- **C. Response (`201 Created`, `ForecastEvaluationListResponse`):** Returns persisted evaluation rows with `evaluation_status` (`"evaluated" | "insufficiently_observed" | "insufficient_history"`), `actual_collected_amount`, `forecast_expected_amount`, `cash_collection_error`, `mae`, `wape`, `brier_score`, `interval_coverage` (`null` until statistical PI calibration is implemented), and `metrics_detail` (`ece`, `mce`, `scenario_band_containment_rate`, `calibration_buckets`). Right-censored horizons (`cutoff_date + horizon_days > observation_cutoff`) set `evaluation_status = "insufficiently_observed"` and null error metrics.
- **D. Errors:** `400 VALIDATION_ERROR`, `422 VALIDATION_ERROR`.
- **E. Side Effects:** Persists rows in `forecast_evaluations`. Never modifies invoices, payments, or historical forecast runs.

#### `GET /api/v1/forecasting/evaluations`
- **A. Identity:** Cash-Inflow Forecasting · `GET /api/v1/forecasting/evaluations` · Status: **Implemented**. Lists persisted backtesting evaluation records.
- **B. Request:** Query: `model_name?`, `currency?`, `horizon_days?` (`1..365`), `limit` (`1..200`), `offset` (`>=0`).
- **C. Response (`200 OK`, `ForecastEvaluationListResponse`):** `{ "items": [ForecastEvaluationSchema...], "total": int, "limit": int, "offset": int }`.

#### `GET /api/v1/forecasting/metadata`
- **A. Identity:** Cash-Inflow Forecasting · `GET /api/v1/forecasting/metadata` · Status: **Implemented**. Read-only inspection of model version, reused Phase 2.1 estimators, current ledger data sufficiency (`insufficient_history` | `sufficient_portfolio_history` | `sufficient_customer_history`), uncertainty calibration flag, and invoice exclusion counts at `snapshot_as_of`.
- **B. Request:** Query: `snapshot_as_of?` (`date`), `currency_filter?` (3-letter ISO).
- **C. Response (`200 OK`, `ForecastMetadataResponse`)** with zero DB writes.

---

## 4. Financial Calculation Conventions & Authoritative Ledger Rules

Verified directly from [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py) and [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py):

$$\text{net\_collectible} = \text{original\_amount} + \text{debit\_note} - \text{credit\_note} - \text{fee\_waiver} - \text{fx\_rounding}$$
$$\text{net\_written\_off} = \max(0.00,\ \text{write\_off} - \text{recovery\_adjustment}), \quad 0 \le \text{recovery\_adjustment} \le \text{write\_off}$$
$$\text{net\_payable} = \text{net\_collectible} - \text{net\_written\_off}$$
$$\text{confirmed\_outstanding} = \max(0.00,\ \text{net\_payable} - \text{confirmed\_paid})$$
$$\text{projected\_outstanding\_if\_pending\_approved} = \max(0.00,\ \text{net\_payable} - \text{confirmed\_paid} - \text{pending\_payment})$$
$$\text{overpayment\_amount} = \max(0.00,\ \text{confirmed\_paid} - \text{net\_payable})$$

- **Pending vs Confirmed Allocations:** Only `match_status == "confirmed"` allocations reduce `confirmed_outstanding` or increase `confirmed_paid`. `pending_review`, `rejected`, `unmatched`, and `reversed` rows **never** alter confirmed totals.
- **Overpayments:** Unflagged allocations exceeding `net_payable` fail with `409 ALLOCATION_LIMIT_EXCEEDED`. With `allow_overpayment=true`, `confirmed_outstanding` clamps at `0.00`, `overpayment_amount` captures excess customer credit, `invoice_status` transitions to `"overpaid"`, and `/dashboard/summary` exposes `total_overpayment` separately without reducing other invoices' `total_confirmed_outstanding`.
- **Credit & Debit Notes:** Uploaded `credit_note`/`debit_note` PDFs populate `invoice_adjustments` (never `financial_records`), matched case-insensitively by `invoice_reference` if currency matches; unknown invoice references or currency mismatches open a `Discrepancy`.
- **Write-Offs & Post-Write-Off Recoveries:** `write_off` reduces `net_payable` without fabricating cash paid. `recovery_adjustment` reinstates written-off principal onto `net_payable` (`- write_off + recovery_adjustment`), 1:1 with the incoming cash `PaymentMatch`, so payment clearing and recovery reinstatement never double-deduct. Status becomes `"partially_recovered"` once `confirmed_paid > 0` while `net_written_off > 0`.
- **Signed FX Rounding:** `fx_rounding` is the only adjustment type permitting signed non-zero amounts (`!= 0.00`): positive values reduce `net_collectible`; negative values increase `net_collectible` (`- (-delta) = +delta`).
- **Reversals:** Reversing a `confirmed` match decrements `confirmed_paid` and restores `confirmed_outstanding` while preserving an immutable `VerificationEvent("reversed")` + `InvoiceStatusHistoryRecord`.

---

## 5. End-to-End Integration Workflows

### Workflow A — Uploading & Processing an Invoice
1. `POST /api/v1/documents/upload` (`multipart/form-data`, `file=INV-1042.pdf`, optional `document_type="invoice"`) -> capture `document_id`.
2. `POST /api/v1/documents/{document_id}/process` -> expect `202 Accepted`.
3. Poll `GET /api/v1/documents/{document_id}` until `processing_status == "processed"` -> read `record_ids[0]` (`invoice_record_id`).
4. `GET /api/v1/documents/{document_id}/extraction` (for OCR/classification review) and `GET /api/v1/records/{invoice_record_id}` (for normalized record + links). If `extraction_status == "needs_review"`, allow human edit via `PATCH /api/v1/records/{invoice_record_id}`.

### Workflow B — Recording Payment Evidence & Deduplication
1. Upload & process receipt: `POST /api/v1/documents/upload` (`PAYMENT-ADVICE.pdf`) -> `/process`. Receipt persists `BankTransaction` with `event_role: "receipt_evidence"`, `verification_status: "pending_review"` (never enters `financial_records`, never auto-confirmed).
2. Upload & process bank statement: `POST /api/v1/documents/upload` (`BANK-STATEMENT.pdf`) -> `/process`.
3. Fetch `GET /api/v1/payments`:
   - **Clean UTR match (same UTR, amount, currency, compatible direction & payer/payee, 1 candidate):** Statement row promotes existing `receipt_evidence` -> `bank_settlement` (or receipt attaches onto existing `bank_settlement`) with both documents in `evidence_links` on a single payment.
   - **Conflicting UTR (different amount/currency/direction/party, or multiple candidates) or missing UTR collision:** Kept unmerged with `verification_status: "needs_review"` and an open `amount_mismatch` or `ambiguous_relationship` discrepancy (`GET /api/v1/discrepancies?status=open`).
   - **Exact duplicate statement row:** Skipped from active ledger with `duplicate_document` discrepancy.

### Workflow C — Reconciling & Confirming a Payment
1. Inspect `GET /api/v1/records?record_type=invoice` and `GET /api/v1/payments?unmatched_only=true`.
2. Trigger `POST /api/v1/reconciliation/run` -> creates `confirmed` (exact unambiguous bank settlement) or `pending_review` (fuzzy/receipt) matches.
3. Inspect candidates via `GET /api/v1/reconciliation/matches?status=pending_review`.
4. Confirm or reject:
   - `POST /api/v1/verification/{match_id}/approve` (`{"reviewer_name": "AR Clerk"}`), or
   - Manual pairing via `POST /api/v1/reconciliation/matches` (`payment_id`, `invoice_record_id`, `allocated_amount`, `match_status="confirmed"`).
5. Refresh `GET /api/v1/reconciliation/invoices/{invoice_record_id}` and `GET /api/v1/payments/{payment_id}`.

### Workflow D — Partial, Multi-Invoice Split Payments & Reversals
- **Multiple partial payments -> 1 invoice:** Run `/reconciliation/run` or `POST /reconciliation/matches` per incoming payment; `confirmed_paid` equals sum of confirmed legs and `confirmed_outstanding = net_payable - confirmed_paid`.
- **1 payment -> multiple invoices (atomic split):** Call `POST /api/v1/reconciliation/payments/{payment_id}/split-allocations` with `allocations: [{invoice_record_id, allocated_amount}, ...]` and optional `match_status: "pending_review" | "confirmed"`. Backend validates combined sum `<= remaining_payment`, currency matches, and per-invoice caps atomically.
- **Reversal:** Call `POST /api/v1/verification/{match_id}/reverse` (`{"reviewer_name": "Controller", "notes": "Cheque bounced"}`) -> transitions match to `"reversed"`, resets `payment.verification_status` if no other confirmed legs exist, and restores `confirmed_outstanding`.

### Workflow E — Invoice Adjustments
1. Document-driven (`credit_note` / `debit_note` PDF): Upload & process via `/documents/upload` + `/process`; backend extracts adjustment without creating an invoice record.
2. API-driven (`write_off`, `fee_waiver`, signed `fx_rounding`, `recovery_adjustment`, or manual credit/debit note): Call `POST /api/v1/records/{invoice_record_id}/adjustments`.
3. Inspect applied entries with `GET /api/v1/records/{invoice_record_id}/adjustments`; backend immediately updates `net_payable_amount`, `confirmed_outstanding`, and `invoice_status`.

### Workflow F — Reconstructing Invoice State & Receivables Summaries
1. Full single-invoice ledger view: `GET /api/v1/records/{invoice_record_id}/history` (`balance_summary`, `allocations`, `adjustments`, `status_history`).
2. Cross-document chronological audit events: `GET /api/v1/transactions/{invoice_record_id}/timeline`.
3. Portfolio KPIs: `GET /api/v1/dashboard/summary` (optional `?currency=INR`). Display `total_confirmed_outstanding` and `total_overpayment` directly from backend response per currency.

---

## 6. Backend–Frontend Compatibility Matrix (Read-Only Frontend Audit)

| Area | Frontend Expectation (`frontend/src/...`) | Actual Backend State | Status / Action for Frontend Teammate |
|---|---|---|---|
| Health, Documents list/upload/process/file, Records list/detail/PATCH, Links, Reconciliation run/matches/invoice balance, Approve/Reject/Reverse, Invoice History, Discrepancies, Dashboard, Timeline, Reports PDF | `apiProvider.ts` matches routes & JSON payloads cleanly | Implemented & tested | **Aligned** |
| `DocumentDetailResponse` (`sha256_checksum`, `uploaded_at`), `RecordListItem`/`RecordDetailResponse` (`record_status`), `ExtractionReview` `extraction_data.corrected_fields` | Expected by `types/ledgerlens.ts` & `ExtractionReview.tsx` | **Aligned in Phase 2.3.2** | Ready automatically on frontend |
| `DashboardSummaryResponse.total_overpayment` | Added optional `total_overpayment?: number` | **Implemented in Phase 2.3.1** | Display `currency_breakdown[].total_overpayment` if showing multi-currency cards |
| `DocumentType` & `ExtractedData` unions | `types/ledgerlens.ts` omits `credit_note`, `debit_note`, `AdjustmentNoteExtractedData` | Backend emits `credit_note`, `debit_note`, `schema_type: "credit_note" \| "debit_note"` | **Frontend update needed:** Add `credit_note`, `debit_note` to `DocumentType` & `AdjustmentNoteExtractedData` to `ExtractedData` |
| `DiscrepancyDetailResponse.related_payment` | Typed as `BankTransactionItem \| null` | Backend returns minimal `DiscrepancyRelatedPayment` (no `allocations` / `evidence_links` / `event_role`) | **Frontend update needed:** Narrow TypeScript type so UI does not assume `allocations` on discrepancy modal payment |
| Manual Allocation & Atomic Split Allocation UI | Missing in `apiProvider.ts` / `ReconciliationWorkspace.tsx` | Backend exposes `POST /reconciliation/matches` & `POST /reconciliation/payments/{payment_id}/split-allocations` | **Frontend feature needed:** Add provider methods & UI modal using backend schemas |
| Invoice Adjustments UI (`write_off`, `fee_waiver`, `fx_rounding`, `recovery_adjustment`, credit/debit notes) | Missing in `apiProvider.ts` / `ReconciliationWorkspace.tsx` | Backend exposes `GET` & `POST /records/{id}/adjustments` | **Frontend feature needed:** Add provider methods & adjustment modal/drawer |
| Extraction `confidence_scores` & Re-open non-record docs | `ExtractionReview.tsx` reads `extraction_data.confidence_scores`; retry disabled for `"processed"` | Backend exposes `classification_confidence` & row `validation_warnings`, not per-field `confidence_scores`; `/process` intentionally blocks reprocessing once `"processed"` (`409`) | **Frontend adjustment:** Use `classification_confidence` + `field_evidence` |
| Discrepancy dismissal (`dismissed`) & Customer endpoints | `DiscrepancyStatus` includes `'dismissed'` | No `PATCH /discrepancies/{id}` or `/customers` routes implemented in backend | **Unavailable in backend:** Do not call `PATCH /discrepancies/{id}` |
| Forecasting endpoints | None in current Phase 2.3 frontend | **Implemented in Phase 2.4** (`/api/v1/forecasting/*`, 9 operations across 8 paths) | **Frontend feature ready for Phase 2.5:** Integrate `/forecasting/metadata`, `/forecasting/runs`, and `/forecasting/evaluations` using Section 3.13 |
