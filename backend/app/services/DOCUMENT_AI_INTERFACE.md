# Document Intelligence & Reconciliation Service Interface

**Baseline Status:** Agreed MVP Baseline (`v1.0-mvp`, Frozen 2026-12-09)  
**Change Policy:** Propose and coordinate contract or interface changes across all four team members before altering shared inputs, outputs, or schemas.

This document defines the Python interfaces exposed by Team Member 1's service packages for direct import by the FastAPI backend (Team Member 2) and consumption by Graph/Reporting (Team Member 4).

## Packages

- `app.services.document_processing` — PDF text extraction (`pypdf`), page rendering (`pypdfium2`), OCR (`RapidOCR` + `Pillow`), MIME validation, and SHA-256 hashing.
- `app.services.extraction` — Gemini structured extraction (`google-genai`), Pydantic normalization/validation, `field_evidence` tracking, and human-correction preservation.
- `app.services.record_linking` — Candidate `po_to_invoice`, `po_to_grn`, and `invoice_to_delivery` link suggestions plus missing/mismatch discrepancies.
- `app.services.reconciliation` — Exact/fuzzy payment matching, 9-guard deterministic auto-confirmation, split-payment candidates, deterministic `Decimal` balances, and transactional verification helpers.

---

## 1. Document Processing (`app.services.document_processing`)

### `compute_sha256(content: bytes) -> str`
Returns lowercase 64-char SHA-256 hex digest for duplicate-file detection before saving/processing.

### `process_document(...) -> ProcessedDocument`
```python
from app.services.document_processing import process_document

processed = process_document(
    source=file_path_or_bytes,
    document_id=document.id,
    original_filename=document.original_filename,
    mime_type=document.mime_type,
    document_type_hint=document.document_type,
)
```
- Supports `application/pdf`, `image/png`, `image/jpeg` (validated via magic bytes).
- Digital PDF pages (`>= 40` chars) use `pypdf`; scanned/image pages automatically render via `pypdfium2` and run `RapidOCR`.
- On failure, `processed.processing_status == "failed"` with safe `error_code` (`UNSUPPORTED_FILE_TYPE`, `VALIDATION_ERROR`, `PROCESSING_FAILED`) and `error_message`.

---

## 2. Document Classification & Type-Specific Extraction (`app.services.extraction`)

### Configuration
- `GEMINI_API_KEY`: API key for `google-genai` (not required when injecting `MockGeminiClient`).
- `GEMINI_MODEL`: Model ID (defaults to `gemini-3.5-flash-lite`).
- `ClassificationConfig` (configurable via `Settings` / env vars):
  - `CLASSIFICATION_CONFIDENCE_THRESHOLD` (default `0.75`): minimum confidence below which `requires_review=True`.
  - `CLASSIFICATION_AMBIGUITY_MARGIN` (default `0.15`): minimum top-1 vs top-2 candidate score margin before flagging `is_ambiguous=True`.
  - `CLASSIFICATION_MIN_EXTRACTION_CONFIDENCE` (default `0.50`): minimum confidence required to invoke typed extraction; below this enters human review directly.
  - `CLASSIFICATION_OCR_CONFIDENCE_THRESHOLD` (default `0.60`): OCR confidence floor below which poor-quality scans flag `requires_review=True`.

### Stage 1: `classify_document(...) -> DocumentClassificationResult`
```python
from app.services.extraction import ClassificationConfig, classify_document

classification = classify_document(
    processed,
    llm_client=client,
    classification_config=ClassificationConfig.from_env(),
)
```
- Uses `ProcessedDocument` OCR/PDF text, layout top-lines, extraction methods, and OCR confidence — independent of uploader hints.
- Supported types (normalized via `normalize_document_type`): `purchase_order`, `grn` (`goods_receipt_note`), `invoice`, `bank_statement`, `payment_receipt` (`payment_advice` / `bank_transaction`), `delivery_note`, `other` (`unknown` / `unsupported`).
- Unknown, unsupported, or ambiguous documents NEVER default to `invoice` and NEVER invoke `GeminiInvoicePayload`.

### Stage 2: Type-Specific Dispatcher (`extract_document_data(...) -> DocumentExtractionResult`)
```python
from app.services.extraction import ClassificationConfig, GeminiConfig, extract_document_data

extraction = extract_document_data(
    processed,
    document_type_hint=document.document_type,
    llm_client=client,
    gemini_config=GeminiConfig.from_env(),
    classification_config=ClassificationConfig.from_env(),
)
```
- Dispatches to dedicated Gemini schemas & prompts (`TYPE_EXTRACTION_SCHEMAS`):
  - `purchase_order` -> `GeminiPurchaseOrderPayload` -> `PurchaseOrderExtractedData` -> `NormalizedFinancialRecord(record_type="purchase_order")`
  - `grn` -> `GeminiGRNPayload` -> `GRNExtractedData` -> `NormalizedFinancialRecord(record_type="grn")`
  - `invoice` -> `GeminiInvoicePayload` -> `InvoiceExtractedData` -> `NormalizedFinancialRecord(record_type="invoice")`
  - `delivery_note` -> `GeminiDeliveryNotePayload` -> `DeliveryNoteExtractedData` -> `NormalizedFinancialRecord(record_type="delivery_note")`
  - `bank_statement` -> `GeminiBankStatementPayload` -> `BankStatementExtractedData` (masked `account_identification`, multi-row `transactions`) -> `list[NormalizedBankTransaction]` (0 `FinancialRecord`s)
  - `payment_receipt` -> `GeminiPaymentAdvicePayload` -> `PaymentAdviceExtractedData` -> `list[NormalizedBankTransaction]` (0 `FinancialRecord`s)
  - `other` / ambiguous / sub-threshold -> `UnknownDocumentExtractedData`, `requires_review=True`, `extraction_status="needs_review"` (0 `FinancialRecord`s, 0 `BankTransaction`s).
- `DocumentExtractionResult.extracted_data` uses the Pydantic discriminated union `ExtractedDataPayload` (`discriminator="schema_type"`).
- Uses `record_type`, `record_number`, `buyer_name`, `seller_name`, `issue_date`, `due_date`, `currency` (`Optional[str]`, never invented), `total_amount` (`Optional[Decimal]`, never `0` for unknown), `line_items`, `extraction_data`, and `field_evidence`.
- Check `record.is_reconciliation_ready` before marking a persisted record ready for payment reconciliation (`currency` must be non-null; invoices also require `record_number` and `total_amount > 0`).
- Call `extraction.to_api_response()` to serialize into the `GET /api/v1/documents/{document_id}/extraction` shared envelope (`document_id`, `document_type`, `classification_confidence`, `classification_evidence`, `candidate_types`, `extraction_status`, `extracted_data`, `extracted_fields`, `field_evidence`, `validation_errors`, `requires_review`, `warnings`, `records`, `bank_transactions`).
- On transient `429`/`503` failures, retries with limited exponential backoff; if still failing, returns `extraction_status == "failed"` with `retryable=True`.

### `apply_field_corrections(...) -> NormalizedFinancialRecord`
Updates corrected fields, sets `extraction_status="verified"`, and snapshots original AI values and `field_evidence` inside `extraction_data["original_extraction"]` without overwriting prior history.

### `validate_extraction_payload(...) -> DocumentExtractionResult`
Re-validates raw JSON/dict payloads (useful for manual retries or edited JSON payloads).

---

## 3. Record Linking (`app.services.record_linking`)

### `suggest_record_links(...) -> LinkingResult`
```python
from app.services.record_linking import LinkingConfig, suggest_record_links

linking_result = suggest_record_links(
    records=persisted_records,       # list[NormalizedFinancialRecord] with record_id set
    existing_links=existing_db_links, # list[ExistingTransactionLink] for idempotency
    config=LinkingConfig(),
)
```
- Emits only `po_to_invoice`, `po_to_grn`, and `invoice_to_delivery`.
- Indirect GRN-to-invoice relationships are represented through the shared PO.
- Never modifies existing `confirmed` or `rejected` links; reuses `existing_link_id` for updates.
- Emits `LinkingDiscrepancy` items (`missing_document`, `amount_mismatch`).

---

## 4. Payment Reconciliation (`app.services.reconciliation`)

### `reconcile_payments(...) -> ReconciliationRunResult`
```python
from app.services.reconciliation import ReconciliationConfig, reconcile_payments

recon = reconcile_payments(
    invoices=persisted_invoices,       # list[NormalizedFinancialRecord]
    payments=persisted_payments,       # list[NormalizedBankTransaction]
    existing_matches=existing_matches, # list[ExistingPaymentMatch]
    config=ReconciliationConfig(),
)
```
- Matches `invoice.record_number` against `payment.reference_text` (uses `external_reference` only for transaction identification and duplicate prevention).
- Auto-confirms ONLY when all 9 deterministic conditions hold (exact reference in `reference_text`, `credit` direction, currency match, compatible payer, non-duplicate, payment & invoice allocation limits respected, unambiguous reference, and `auto_confirm_exact_reference=True`).
- Supports partial payments and evidence-backed multi-invoice split payments (always `pending_review` if per-invoice amounts are not explicit; never splits equally/proportionally without evidence).
- Respects existing `confirmed`/`rejected` matches and reuses `existing_match_id` for `pending_review` reruns.

### `calculate_invoice_balance(invoice, matches) -> InvoiceBalanceSummary`
Computes `confirmed_paid`, `pending_payment`, `confirmed_outstanding`, and `projected_outstanding_if_pending_approved` using deterministic `Decimal` arithmetic (`NUMERIC(14,2)`).

### `apply_verification_decision(...) -> VerificationDecisionResult`
```python
from app.services.reconciliation import apply_verification_decision

decision_result = apply_verification_decision(
    match=existing_match,
    decision="approved",  # or "rejected"
    payment=payment,
    invoice=invoice,
    all_matches=all_invoice_and_payment_matches,
    reviewer_name="Reviewer",
    notes="Verified against bank statement.",
)
```
- Call inside a PostgreSQL transaction before committing `payment_matches`, `verification_events`, and returning updated balances.
- Raises `AllocationLimitExceededError` (`code="ALLOCATION_LIMIT_EXCEEDED"`) or `InvalidMatchStateError` (`code="INVALID_MATCH_STATE"`) on invalid operations.
- Repeating an identical decision is idempotent (`changed=False`, `verification_event=None`).

---

## 5. FastAPI Integration Map & Exceptions (Team Member 2)

| API Endpoint | Service Function(s) | Key Inputs | Persisted / Returned Output | Exceptions / Error Codes |
|---|---|---|---|---|
| `POST /api/v1/documents/upload` | `compute_sha256`, `detect_mime_type` | Uploaded file bytes, filename, declared MIME | `sha256_checksum`, detected MIME, duplicate check against `documents` | `UNSUPPORTED_FILE_TYPE`, `VALIDATION_ERROR` |
| `POST /api/v1/documents/{id}/process` | `process_document` -> `extract_document_data` | Stored file path/bytes, `document_id`, `document_type_hint`, `GeminiConfig.from_env()` | `ProcessedDocument` + `DocumentExtractionResult` (`records`, `bank_transactions`, `field_evidence`) | `ProcessedDocument.error_code` / `DocumentExtractionResult.error_code` (`PROCESSING_FAILED`, `VALIDATION_ERROR`); `retryable=True` when `429`/`503` or schema error |
| `GET /api/v1/documents/{id}/extraction` | `DocumentExtractionResult.to_api_response` | Persisted extraction payload / `field_evidence` | Contract JSON with `extracted_fields`, `field_evidence`, `records`, `bank_transactions` | `DOCUMENT_NOT_FOUND` (route layer) |
| `GET /api/v1/links/suggestions` / link job | `suggest_record_links` | `NormalizedFinancialRecord` list (with DB `record_id`), `ExistingTransactionLink` list | `LinkingResult` (`links` + `discrepancies`) | `ValueError` if a record lacks persisted `record_id` |
| `POST /api/v1/reconciliation/run` | `reconcile_payments` | `NormalizedFinancialRecord` invoices, `NormalizedBankTransaction` payments, `ExistingPaymentMatch` list | `ReconciliationRunResult` (`matches`, `discrepancies`, `unmatched_payment_ids`, counts) | `ValueError` if invoice/payment lacks persisted UUID |
| `GET /api/v1/reconciliation/invoices/{id}` | `calculate_invoice_balance` | Invoice `NormalizedFinancialRecord`, all `ExistingPaymentMatch` rows | `InvoiceBalanceSummary` (`Decimal` fields serialized for JSON response) | `ReconciliationError` (`VALIDATION_ERROR`), `AllocationLimitExceededError` (`ALLOCATION_LIMIT_EXCEEDED`) |
| `POST /api/v1/verification/{match_id}/approve` or `/reject` | `apply_verification_decision` | `ExistingPaymentMatch`, `"approved"`/`"rejected"`, payment, invoice, `all_matches` | `VerificationDecisionResult` (`updated_match`, `verification_event`, `balance_summary`, `changed`) | `AllocationLimitExceededError` (`ALLOCATION_LIMIT_EXCEEDED`), `InvalidMatchStateError` (`INVALID_MATCH_STATE`) |

### Notes for Team Member 2
- Normalize `buyer_name` / `seller_name` to `parties` using `normalize_party_name` (`app.services.record_linking`).
- Never persist a record with `currency is None` as reconciliation-ready; keep `extraction_status="needs_review"` until resolved via `apply_field_corrections`.
- Wrap `apply_verification_decision` in a database transaction (`SELECT ... FOR UPDATE` or serializable guard on `payment_matches`) before committing `payment_matches` and appending `verification_events`.

---

## 6. Relationship Graph & Reporting Contracts (Team Member 4)

Team Member 4 consumes persisted database entities (or the matching Pydantic schemas below) without duplicating extraction, linking, or balance-calculation logic.

### 6.1 NetworkX Relationship Graph (`services/graph/`)
Build the in-memory graph solely from persisted UUIDs and schema-defined relationships:
- **Record nodes:** `NormalizedFinancialRecord` (`record_id`, `document_id`, `record_type`, `record_number`, `buyer_name`, `seller_name`, `issue_date`, `total_amount`, `currency`, `extraction_status`).
- **Payment nodes:** `NormalizedBankTransaction` (`payment_id`, `document_id`, `external_reference`, `transaction_date`, `amount`, `currency`, `direction`).
- **Record-to-record edges:** `RecordLinkCandidate` / `transaction_links` (`source_record_id -> target_record_id`, `relationship_type` in `{"po_to_invoice", "po_to_grn", "invoice_to_delivery"}`, `status`, `confidence_score`, `match_reasons`).
  - Do **not** add direct `grn_to_invoice` edges; represent GRN-to-invoice traceability through the shared PO (`GRN <- po_to_grn <- PO -> po_to_invoice -> Invoice`).
- **Payment-to-invoice edges:** `PaymentMatchCandidate` / `payment_matches` (`payment_id -> invoice_record_id`, `allocated_amount`, `match_status`, `confidence_score`, `match_reasons`).

### 6.2 PDF Evidence Report (`services/reporting/`)
- **Balances:** Call `calculate_invoice_balance(invoice, matches)` -> `InvoiceBalanceSummary`. Display `confirmed_paid` and `confirmed_outstanding` separately from `pending_payment` and `projected_outstanding_if_pending_approved` (never label projected balances as confirmed).
- **Match breakdown:** Partition `ExistingPaymentMatch` items by `match_status` (`confirmed`, `pending_review`, `rejected`) and include `match_reasons`.
- **Source references:** Use `document_id`, `source_file` / original filename, `FieldEvidence` (`field`, `page`, `row`, `text`), and `NormalizedBankTransaction.source_row_number` / `external_reference`.
- **Discrepancies:** Include `LinkingDiscrepancy` and `ReconciliationDiscrepancy` records (`discrepancy_type`, `severity`, `description`, `related_record_id`, `related_payment_id`).

---

## 7. Minimum End-to-End Integration Sequence & Canonical Compatibility

### Minimum End-to-End Test Sequence
1. **Upload:** Compute `sha256_checksum` via `compute_sha256` and verify MIME via `detect_mime_type` for `PO-2026-041.pdf`, `GRN-2026-088.pdf`, `INV-1042.pdf`, and `BANK-STATEMENT-2026-12.pdf` (rejecting duplicate checksums).
2. **Process & Extract:** Run `process_document` -> `extract_document_data` on all 4 documents, verifying `field_evidence` page/row snippets and `is_reconciliation_ready == True`.
3. **Normalize & Link:** Assign persisted UUIDs (`record_id`, `payment_id`), run `suggest_record_links`, and verify `po_to_invoice` and `po_to_grn` links (with zero direct GRN-to-invoice links).
4. **Reconcile:** Run `reconcile_payments` and verify `UTR-DEMO-AX9-001` (`INR 30,000.00`) is `confirmed` and `UTR-DEMO-AX9-002` (`INR 20,000.00`) is `pending_review`.
5. **Balances & Verification:** Call `calculate_invoice_balance` before review (`confirmed_outstanding=70000.00`, `projected=50000.00`), run `apply_verification_decision(..., "approved")` -> verify `confirmed_outstanding=50000.00`, and verify rejection path keeps `confirmed_outstanding=70000.00`.
6. **Evidence Output:** Verify `to_api_response()` and `InvoiceBalanceSummary` carry `document_id`, `source_file`, `field_evidence`, and `match_reasons` for timeline and PDF rendering.

### Canonical Dataset Compatibility Notes (`sample_data/`)
- `backend/tests/fixtures/` synthetic PDFs/images match `sample_data/expected_outputs/source_truth.json` and `expected_reconciliation.json` values (`PO-2026-041`, `GRN-2026-088`, `INV-1042`, `UTR-DEMO-AX9-001`, `UTR-DEMO-AX9-002`, `INR 100,000.00`, `30,000.00`, `20,000.00`).
- **Observed differences in untouched `sample_data/`:**
  1. `sample_data/source_documents/` currently contains only `.gitkeep` placeholders (source PDFs/images are still to be generated by Team Member 4).
  2. `sample_data/expected_outputs/expected_extraction.json` omits `currency` on `GRN-2026-088.pdf` (whereas `source_truth.json` lists `"currency": "INR"`) and places `purchase_order_reference` / `accepted_quantity` at the top level rather than nested under `extraction_data` — `NormalizedFinancialRecord` maps those extra fields into `extraction_data` automatically.

### Verification Status (2026-12-09)
- **Offline test suite:** 21/21 tests passing (`python -m pytest backend/tests -v`).
- **PostgreSQL smoke test:** Verified read-only connectivity (`SELECT version(), current_database(), current_user;`) against Neon PostgreSQL via `backend/scripts/test_postgres_connection.py` (no schema/table mutations, credentials omitted).
- **Gemini live smoke test:** Verified structured extraction and Pydantic validation against `gemini-3.5-flash-lite` via `backend/scripts/test_gemini_extraction.py` (credentials omitted).
