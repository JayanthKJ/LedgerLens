# LedgerLens — Comprehensive Implementation Audit & Master Checklist

**Audit Date:** 2026-12-11  
**Audit Scope:** Full-repository code, schema, API, AI/statistical pipeline, frontend, test, and dataset inspection (read-only audit; zero source, config, schema, or dataset modifications).  
**Verification Executed During Audit:**
- Backend offline test suite: `.\.venv\Scripts\python.exe -m pytest tests -v` (in `backend/`) — **80 passed, 0 failed, 0 skipped** in `22.54s` (using isolated `pgserver` PostgreSQL, `RapidOCR`, and `MockGeminiClient`).
- Frontend typecheck & lint: `npx tsc -b --noEmit` (exit code `0`) and `npm run lint` (`oxlint`: **0 errors, 16 warnings** across 30 files) in `frontend/`.
- Not executed in this audit: live Gemini API calls (`backend/scripts/test_gemini_extraction.py`), live external PostgreSQL check (`backend/scripts/test_postgres_connection.py`), live browser E2E testing, or `sample_data/scripts/validate_image_documents_ocr.py`.

---

## 1. Executive Summary

LedgerLens has a **strong, well-tested deterministic core backend** for the P0 Hackathon MVP workflow (document upload -> PDF/RapidOCR -> typed Pydantic validation -> PO/GRN/Delivery/Invoice linking -> exact/fuzzy payment reconciliation -> transactional human approval/rejection -> deterministic `Decimal` balances -> ReportLab evidence PDF), alongside a **mathematically rigorous offline Phase 2.1 statistical forecasting research package** (`backend/app/services/forecasting/`) and a **polished React/TypeScript/Three.js frontend** (`frontend/`).

However, the audit reveals critical integration gaps, unimplemented secondary capabilities, and frontend/backend mismatches that separate the current build from a complete production or multi-invoice operational release:

1. **Disjointed Forecasting Module:** All Phase 2.1–2.1.4 forecasting work is strictly offline on HighRadius CSV (`sample_data/dataset.csv`). None of it is wired to PostgreSQL (`financial_records` / `payment_matches`), FastAPI routes, or the React UI, and amount forecasting is explicitly blocked due to unresolved `total_open_amount` semantics.
2. **Missing NetworkX Graph & Backend Customer Views:** `networkx>=3.4` is declared in `backend/requirements.txt` and planned in `docs/IMPLEMENTATION_PLAN.md`, but **zero Python files import or use NetworkX**. Relationship traversal is limited to fixed SQL queries per invoice, and `RelationshipExplorer.tsx` renders only the first PO/GRN/Invoice/Delivery Note in a Three.js scene. No customer-level receivables view exists.
3. **Frontend–Backend Contract & Workflow Bugs:**
   - **Split-payment leg loss in UI:** `ReconciliationWorkspace.tsx` and `BankTransactions.tsx` index `payment_matches` via `new Map(matches.map(m => [m.payment_id, m]))`, silently overwriting earlier legs of 1-to-N split payments.
   - **Dead field-origin badges in API mode:** `ExtractionReview.tsx` reads `extraction_data.corrected_fields` and `extraction_data.confidence_scores`, neither of which is populated by the backend.
   - **No-op settings & date filters:** `WorkspaceSettings.tsx` guardrail checkboxes only write to `localStorage`; `ReportsAuditTrail.tsx` date inputs only affect the exported CSV filename; PDF download and dashboard focal breakdown only target the first invoice.
   - **Non-editable non-record documents:** `bank_statement`, `payment_receipt`, and `unknown`/`other` documents cannot be corrected, reclassified, or reprocessed once `"processed"`.
4. **Reconciliation Edge-Case Bug:** Rejecting a single candidate payment match in `verify_payment_match()` marks its open `ambiguous_relationship` discrepancy as `"resolved"`, and subsequent `run_reconciliation()` runs skip rejected pairs without creating an `unmatched_payment` discrepancy.
5. **Security & Production Ops Absent:** Zero authentication, authorization, rate limiting, structured logging, containerization/CI, or durable background job queue (FastAPI `BackgroundTasks` drops in-flight `"queued"`/`"processing"` jobs on restart, leaving them stuck at `409`).

---

## 2. Overall Implementation Status

Summary counts computed directly from the **136** checklist items in Section 3:

| Module | Implemented | Partial | Unverified | Missing | Blocked |
|---|---:|---:|---:|---:|---:|
| A. Document Intelligence | 10 | 4 | 1 | 0 | 0 |
| B. Financial Data Foundation | 7 | 3 | 0 | 0 | 0 |
| C. Record Linking & Reconciliation | 11 | 4 | 0 | 1 | 0 |
| D. Relationship Graph & Investigation | 4 | 3 | 0 | 2 | 0 |
| E. Financial Calculations & Receivables | 4 | 4 | 0 | 1 | 0 |
| F. Forecasting & Statistical Intelligence | 18 | 2 | 0 | 0 | 2 |
| G. AI & LLM Capabilities | 5 | 4 | 1 | 5 | 0 |
| H. Frontend & User Experience | 0 | 8 | 5 | 2 | 0 |
| I. APIs, Infrastructure & Security | 7 | 4 | 0 | 2 | 0 |
| J. Testing, Data & Evaluation | 8 | 3 | 1 | 0 | 0 |
| **Total (136 items)** | **74** | **39** | **8** | **13** | **2** |

**Status Legend:**
- `[x]` **IMPLEMENTED & VERIFIED** — Functionality exists and has supporting test or execution evidence that actually validates the behavior.
- `[~]` **PARTIALLY IMPLEMENTED** — Some functionality exists, but important parts are incomplete or buggy.
- `[!]` **IMPLEMENTED BUT UNVERIFIED** — Code exists, but functionality was not adequately tested/verified in this audit.
- `[ ]` **NOT IMPLEMENTED** — No meaningful implementation exists.
- `[B]` **BLOCKED** — Implementation depends on missing data, credentials, external services, or unresolved semantics.
- `[N/A]` **NOT APPLICABLE** — Not required for current scope (0 items classified as N/A).

---

## 3. Module-Wise Implementation Checklist

### A. Document Intelligence

- `[x]` **Multi-format document upload**
  - **Details:** Streaming upload validates byte size (`MAX_UPLOAD_SIZE_MB=15`), magic-byte MIME detection (`application/pdf`, `image/png`, `image/jpeg`), filename sanitization, and SHA-256 deduplication; stores files under `UPLOAD_DIR/{uuid}{ext}`.
  - **Code:** [documents.py](file:///d:/ledgerlens/backend/app/api/routes/documents.py#L41-L65), [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L89-L196), [processor.py](file:///d:/ledgerlens/backend/app/services/document_processing/processor.py#L97-L122).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L93-L156) validates 415/400/413/409 errors, download, and path concealment.
  - **Limitations:** Only PDF, PNG, JPEG supported (no CSV/XLSX/DOCX/TIFF).

- `[~]` **Document-type identification**
  - **Details:** Pre-extraction classifier `classify_document()` classifies OCR/PDF text + top layout lines into `purchase_order`, `grn`, `invoice`, `bank_statement`, `payment_receipt`, `delivery_note`, `contract`, or `other`, ignoring misleading uploader hints and flagging ambiguity (`CLASSIFICATION_AMBIGUITY_MARGIN=0.15`, `CLASSIFICATION_CONFIDENCE_THRESHOLD=0.75`).
  - **Code:** [classifier.py](file:///d:/ledgerlens/backend/app/services/extraction/classifier.py#L67-L194), [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L21-L70).
  - **Evidence:** [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L53-L125) verifies alias normalization, wrong-hint override, and ambiguity gating using `MockGeminiClient`.
  - **Remaining work:** Live Gemini classification accuracy across `sample_data/source_documents/` (`LL-SYNTH-002-INR`) was not verified in this audit; `contract` and `credit_note` have no extraction schema (despite `CN-2026-017.pdf` existing in `sample_data/`).

- `[x]` **Invoice extraction**
  - **Details:** `GeminiInvoicePayload` -> `_normalize_invoice()` -> `InvoiceExtractedData` + `NormalizedFinancialRecord(record_type="invoice")` with line items, subtotal, tax, PO reference, due date, currency, total.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L311-L361), [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L341-L450).
  - **Evidence:** [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L30-L204), [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L72-L125).
  - **Limitations:** Tests use `MockGeminiClient`; live Gemini accuracy on multi-page/noisy invoices unverified here.

- `[x]` **Purchase order extraction**
  - **Details:** `GeminiPurchaseOrderPayload` -> `_normalize_purchase_order()` -> `PurchaseOrderExtractedData` + `NormalizedFinancialRecord(record_type="purchase_order")` with `ordered_quantity`, `tax_information`, `delivery_terms`.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L222-L271), [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L123-L230).
  - **Evidence:** [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L127-L159) and [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L30-L185).
  - **Limitations:** Tested with `MockGeminiClient` and `validate_extraction_payload`.

- `[x]` **GRN extraction**
  - **Details:** `GeminiGRNPayload` -> `_normalize_grn()` -> `GRNExtractedData` + `NormalizedFinancialRecord(record_type="grn")` capturing `received_quantity`, `accepted_quantity`, `rejected_quantity`, and `associated_po_reference` without requiring invoice prices/totals.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L273-L309), [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L232-L339).
  - **Evidence:** [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L160-L187).
  - **Limitations:** Tested with `MockGeminiClient`.

- `[x]` **Bank statement extraction**
  - **Details:** `GeminiBankStatementPayload` -> `_normalize_bank_statement()` -> `BankStatementExtractedData` (masking account numbers to last 4 digits via `mask_account_identification()`) + multi-row `NormalizedBankTransaction` list (0 `FinancialRecord`s).
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L363-L420), [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L452-L551).
  - **Evidence:** [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L188-L204) and [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L192-L195).
  - **Limitations:** Unreadable statement rows go to `DocumentExtraction.unpersisted_items` with no UI/API edit path; tested with `MockGeminiClient`.

- `[x]` **Payment receipt extraction**
  - **Details:** `GeminiPaymentAdvicePayload` -> `_normalize_payment_advice()` -> `PaymentAdviceExtractedData` + single `NormalizedBankTransaction` using `utr_reference` or `transaction_reference` and combined description/remittance `reference_text`.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L422-L451), [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L553-L620).
  - **Evidence:** [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L205-L213) and lines `365-370`.
  - **Limitations:** Tested with `MockGeminiClient`.

- `[x]` **Delivery record extraction**
  - **Details:** `GeminiDeliveryNotePayload` -> `_normalize_delivery_note()` -> `DeliveryNoteExtractedData` + `NormalizedFinancialRecord(record_type="delivery_note")` capturing `po_reference`, `invoice_reference`, and `delivered_quantities`.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L453-L494), [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L622-L708).
  - **Evidence:** [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L214-L222) and lines `388-397`.
  - **Limitations:** `credit_notes` (`CN-2026-017.pdf`) are not supported; tested with `MockGeminiClient`.

- `[x]` **OCR processing**
  - **Details:** Digital PDF pages (`>= 40` chars) use `pypdf.PdfReader`; image uploads (with EXIF orientation fix via `ImageOps.exif_transpose`) and scanned/low-text PDF pages render via `pypdfium2` (`scale=2.0`) and run local ONNX `RapidOCR`, recording line text, bounding boxes, and mean `ocr_confidence`.
  - **Code:** [processor.py](file:///d:/ledgerlens/backend/app/services/document_processing/processor.py#L35-L248).
  - **Evidence:** [test_document_processing.py](file:///d:/ledgerlens/backend/tests/test_document_processing.py#L17-L77) and [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L578-L587) run real `RapidOCR` on PNG and scanned PDF fixtures.
  - **Limitations:** `ocr_confidence` threshold (`0.60`) triggers review, but OCR bounding boxes (`OcrLine.bbox`) are not persisted into `FieldEvidence.region`.

- `[!]` **Gemini-powered structured extraction**
  - **Details:** `GeminiStructuredClient` calls `google-genai` `client.interactions.create(..., response_format={"type": "json", "schema": ...})` with fallback to `client.models.generate_content(...)` and exponential backoff on `429/502/503/504`.
  - **Code:** [gemini_client.py](file:///d:/ledgerlens/backend/app/services/extraction/gemini_client.py#L94-L220).
  - **Evidence:** Retry logic verified via fake SDK in [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L292-L332); live smoke script [test_gemini_extraction.py](file:///d:/ledgerlens/backend/scripts/test_gemini_extraction.py) exists, but live Gemini API execution was **not run/verified** in this audit.
  - **Remaining work:** Run `test_gemini_extraction.py --all-types` and evaluate live extraction accuracy against `LL-SYNTH-002-INR` ground truth.

- `[~]` **Field-level evidence and confidence handling**
  - **Details:** `FieldEvidence(field, page, row, text, region)` is extracted, persisted per `FinancialRecord` and inside `DocumentExtraction.payment_evidence`, and exposed via API/PDF; classification confidence and mean OCR confidence are persisted.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L159-L167), [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L548-L658).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L190), [test_reporting.py](file:///d:/ledgerlens/backend/tests/test_reporting.py#L218-L238).
  - **Remaining work:** Per-field confidence scores are never extracted or stored (`ExtractionReview.tsx` reads `extraction_data.confidence_scores`, which is always empty in API mode), and `FieldEvidence.region` is never populated.

- `[x]` **Missing-field handling**
  - **Details:** Prompts prohibit inventing missing values or outputting `"0"` for unknown amounts; Pydantic validators treat `"null"`, `"N/A"`, `"-"` as `None`; `is_reconciliation_ready` blocks records with `currency is None` (or non-positive/missing invoice totals) from reconciliation and flags `needs_review`.
  - **Code:** [prompts.py](file:///d:/ledgerlens/backend/app/services/extraction/prompts.py#L29-L36), [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L554-L611).
  - **Evidence:** [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L206-L235), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L480-L510).
  - **Limitations:** None on `FinancialRecord`; missing fields on `BankTransaction` rows cannot be edited via API.

- `[x]` **Validation and extraction error handling**
  - **Details:** Strips markdown JSON fences, catches `ValidationError`/`ValueError`/`JSONDecodeError`, validates PO/Invoice line-item sums vs totals, checks GRN `accepted + rejected <= received`, and returns structured `failed` / `needs_review` with `retryable` flags.
  - **Code:** [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L179-L412), [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L966-L1342).
  - **Evidence:** [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L310-L328), [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L334-L346).
  - **Limitations:** None significant within supported types.

- `[~]` **User correction and reprocessing**
  - **Details:** `PATCH /api/v1/records/{record_id}` (`apply_record_field_corrections`) updates `FinancialRecord` fields, parties, and `line_items`, resolves incomplete-record discrepancies, and re-runs `sync_record_links()`. `POST /documents/{id}/process` allows retrying `"failed"` documents.
  - **Code:** [record_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/record_service.py#L177-L247), [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L267-L291).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L511-L553).
  - **Remaining work:** Processed documents cannot be reprocessed (`409`); `BankTransaction` rows and `unpersisted_items` have no edit endpoint; `"unknown"`/`"other"` or misclassified documents cannot be manually reclassified and extracted.

- `[~]` **Original extraction preservation**
  - **Details:** `apply_field_corrections()` snapshots initial top-level fields (`record_number`, `buyer_name`, `seller_name`, `issue_date`, `due_date`, `currency`, `total_amount`) and `field_evidence` into `extraction_data["original_extraction"]` and appends audit entries to `extraction_data["corrections"]`.
  - **Code:** [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L1345-L1415), [record_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/record_service.py#L199-L221).
  - **Evidence:** [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L260-L290), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L536-L541).
  - **Remaining work:** `line_items` patches in `record_service.py` bypass `apply_field_corrections()` and are neither snapshotted in `original_extraction` nor recorded in `corrections[].changes`; `ExtractionReview.tsx` checks `corrected_fields` instead of `corrections`.

---

### B. Financial Data Foundation

- `[x]` **Canonical record schema**
  - **Details:** 9 PostgreSQL/SQLAlchemy tables (`parties`, `documents`, `document_extractions`, `financial_records`, `bank_transactions`, `transaction_links`, `payment_matches`, `verification_events`, `discrepancies`) + Pydantic domain schemas `NormalizedFinancialRecord` and `NormalizedBankTransaction`.
  - **Code:** [models.py](file:///d:/ledgerlens/backend/app/models/models.py#L56-L396), [enums.py](file:///d:/ledgerlens/backend/app/models/enums.py#L5-L88).
  - **Evidence:** [test_migrations_and_models.py](file:///d:/ledgerlens/backend/tests/test_migrations_and_models.py#L31-L61).

- `[x]` **Document normalization**
  - **Details:** Type-specific payloads normalize into `NormalizedFinancialRecord` (`PO`, `GRN`, `Invoice`, `DeliveryNote`) or `NormalizedBankTransaction` (`BankStatement`, `PaymentAdvice`); party legal names normalize via `normalize_party_name()` stripping legal suffixes (`PVT`, `LTD`, etc.) and expanding abbreviations.
  - **Code:** [party_matching.py](file:///d:/ledgerlens/backend/app/services/record_linking/party_matching.py#L44-L53), [mappers.py](file:///d:/ledgerlens/backend/app/services/orchestration/mappers.py#L19-L131), [party_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/party_service.py#L14-L32).
  - **Evidence:** [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L385-L412).

- `[x]` **Database persistence**
  - **Details:** Full PostgreSQL persistence via SQLAlchemy 2.0 sessions (`pool_pre_ping=True`, `expire_on_commit=False`), JSONB columns on PostgreSQL, durable across simulated app restarts.
  - **Code:** [session.py](file:///d:/ledgerlens/backend/app/database/session.py#L18-L94), [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L410-L677).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L653-L683), [test_migrations_and_models.py](file:///d:/ledgerlens/backend/tests/test_migrations_and_models.py#L109-L138).

- `[x]` **Primary and foreign key relationships**
  - **Details:** UUID primary keys across all 9 tables; foreign keys with `CASCADE`/`SET NULL`, unique constraints (`sha256_checksum`, `document_extractions.document_id`, `(source_record_id, target_record_id, relationship_type)`, `(payment_id, invoice_record_id)`), and `CHECK` constraints (`amount > 0`, `allocated_amount > 0`, `source != target`, confidence `[0,1]`, enum checks).
  - **Code:** [models.py](file:///d:/ledgerlens/backend/app/models/models.py#L82-L396).
  - **Evidence:** [test_migrations_and_models.py](file:///d:/ledgerlens/backend/tests/test_migrations_and_models.py#L116-L138) verifies `IntegrityError` enforcement on DB constraints.

- `[x]` **Duplicate detection**
  - **Details:** File-level SHA-256 unique index blocks identical file re-uploads (`409`); transaction-level normalized `external_reference` (UTR) deduplication prevents persisting or matching duplicate bank rows across revised statements and opens `duplicate_document` discrepancies.
  - **Code:** [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L142-L191), [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L554-L614).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L134-L141) and lines `554-576`.
  - **Limitations:** No duplicate check on `financial_records.record_number` if the same invoice is scanned twice with different file checksums.

- `[x]` **Data validation**
  - **Details:** Strict Pydantic `field_validator`s for dates, ISO 3-letter currencies, positive `Decimal`s, enum strings, and DB `CHECK` constraints.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L93-L157), [enums.py](file:///d:/ledgerlens/backend/app/models/enums.py#L5-L93).
  - **Evidence:** [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L206-L258), [test_migrations_and_models.py](file:///d:/ledgerlens/backend/tests/test_migrations_and_models.py#L116-L138).

- `[~]` **Currency handling**
  - **Details:** `normalize_currency_code()` enforces 3-letter ISO codes (`Rs.`/`₹` -> `INR`); null currency stays `None`; matching, linking, and dashboard aggregations strictly isolate currencies.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L143-L156), [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py#L45-L162).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L588-L625).
  - **Remaining work:** No FX conversion/multi-currency normalization (explicitly out of MVP scope), and frontend [BankTransactions.tsx](file:///d:/ledgerlens/frontend/src/pages/BankTransactions.tsx#L167-L220) hardcodes `'INR'` in KPI totals.

- `[~]` **Decimal-based financial calculations**
  - **Details:** All backend database columns use `NUMERIC(14,2)` and Python services (`balances.py`, `matcher.py`, `dashboard_service.py`, `preparation.py`) use `Decimal` quantized to `0.01`.
  - **Code:** [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py#L45-L170), [models.py](file:///d:/ledgerlens/backend/app/models/models.py#L189-L327).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L70-L159), [test_preparation.py](file:///d:/ledgerlens/backend/tests/forecasting/test_preparation.py#L118-L138).
  - **Remaining work:** API response schema [common.py](file:///d:/ledgerlens/backend/app/schemas/common.py#L11-L32) serializes `MoneyNumber` via `float(v)` to match `API_CONTRACT.md` JSON numbers, and frontend uses JS `number` (with `toCents`/`fromCents` only in `OverviewDashboard`, `BankTransactions`, `mockProvider`).

- `[x]` **Source document traceability**
  - **Details:** Every `FinancialRecord`, `BankTransaction`, timeline event, discrepancy, and PDF report section links back to `document_id`, original filename, `source_row_number`, and `field_evidence`, with safe `/api/v1/documents/{id}/file` download.
  - **Code:** [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L251-L265), [interface.py](file:///d:/ledgerlens/backend/app/services/reporting/interface.py#L125-L348).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L331-L377).

- `[~]` **Data provenance and correction history**
  - **Details:** `VerificationEvent` provides an append-only table for payment match approve/reject audit trail; `extraction_data["original_extraction"]` + `["corrections"]` record human field edits; `DocumentExtraction.model_used` tracks model provenance.
  - **Code:** [models.py](file:///d:/ledgerlens/backend/app/models/models.py#L347-L366), [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L1345-L1415).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L308-L315) and lines `536-541`.
  - **Remaining work:** `line_items` edits lack `original_extraction`/`corrections` tracking; `TransactionLink` reviews lack a dedicated append-only audit table (only `notes` + `status` on `transaction_links`); `BankTransaction` has no correction history.

---

### C. Record Linking & Reconciliation

- `[x]` **PO-to-invoice matching**
  - **Details:** `_score_po_to_invoice()` scores exact PO ref (`+0.55`), buyer/seller RapidFuzz agreement (`+0.25`/`+0.12`), currency/total equality (`+0.15`), and chronological dates (`+0.05`); disqualifies mismatched explicit PO refs.
  - **Code:** [linker.py](file:///d:/ledgerlens/backend/app/services/record_linking/linker.py#L46-L109).
  - **Evidence:** [test_record_linking.py](file:///d:/ledgerlens/backend/tests/test_record_linking.py#L61-L91).

- `[x]` **PO-to-GRN matching**
  - **Details:** `_score_po_to_grn()` scores PO ref (`+0.60`), accepted/received quantity agreement (`+0.20`), receiving buyer (`+0.10`), and issue/receipt date order (`+0.10`), routing conflicts to `pending_review`.
  - **Code:** [linker.py](file:///d:/ledgerlens/backend/app/services/record_linking/linker.py#L111-L161).
  - **Evidence:** [test_record_linking.py](file:///d:/ledgerlens/backend/tests/test_record_linking.py#L61-L70), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L213-L215).

- `[x]` **Invoice-to-delivery matching**
  - **Details:** `_score_invoice_to_delivery()` links via `invoice_reference` (`+0.55`) or shared `po_reference` (`+0.45`), buyer agreement (`+0.25`), and delivered vs invoiced quantity (`+0.20`).
  - **Code:** [linker.py](file:///d:/ledgerlens/backend/app/services/record_linking/linker.py#L164-L207).
  - **Evidence:** [test_record_linking.py](file:///d:/ledgerlens/backend/tests/test_record_linking.py#L61-L70), [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L413-L420).

- `[x]` **Invoice-to-bank-transaction matching**
  - **Details:** `reconcile_payments()` evaluates eligible (`is_reconciliation_ready`) invoices against bank transactions, prioritizing exact reference, explicit split reference, and fuzzy/context matching.
  - **Code:** [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L120-L597).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L70-L159), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L231-L255).

- `[x]` **Exact reference matching**
  - **Details:** Searches strictly `payment.reference_text` (never `external_reference`) for `invoice.record_number`; auto-confirms (`0.9900`) only when all 9 deterministic guards pass (single exact invoice token, `credit` direction, currency match, payer RapidFuzz `>= 80%`, no conflicting unknown `INV` tokens, non-zero remaining balance, amount `<= rem_inv`, not previously rejected, `auto_confirm_exact_reference=True`).
  - **Code:** [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L274-L384).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L161-L214).

- `[x]` **Fuzzy matching**
  - **Details:** RapidFuzz `token_sort_ratio` + `token_set_ratio` party matching (`parties_match`), receiver match (`+0.10`), date proximity (`+0.10`/`+0.04`), and exact remaining-balance match (`+0.15`), capped at `0.8500` and always routed to `pending_review` when exactly 1 open invoice qualifies.
  - **Code:** [party_matching.py](file:///d:/ledgerlens/backend/app/services/record_linking/party_matching.py#L55-L87), [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L489-L561).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L70-L106).

- `[ ]` **Semantic matching, if implemented**
  - **Details:** Not implemented. Matching uses deterministic regex/date/amount rules and RapidFuzz lexical/token similarity only; no embedding vectors or LLM semantic matching exist.
  - **Code:** N/A (absent from `record_linking/` and `reconciliation/`).

- `[x]` **Party and currency compatibility**
  - **Details:** Matching requires exact `payment.currency == invoice.currency` (cross-currency matches are never proposed) and `parties_match(sender_name, buyer_name)` for auto-confirmation and fuzzy matching.
  - **Code:** [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L290-L303), [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py#L150-L155).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L178-L191).

- `[x]` **Partial payments**
  - **Details:** Tracks `confirmed_invoice_paid` across matches so multiple partial credits sequentially settle one invoice without exceeding `total_amount`.
  - **Code:** [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L158-L202), [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py#L131-L170).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L250-L330).

- `[~]` **Split payments**
  - **Details:** Backend supports 1-to-N split payments when `reference_text` names multiple invoices with explicit per-invoice amounts (`_extract_explicit_split_amounts`) or exact sum of remaining balances, creating `pending_review` matches and tracking `confirmed_payment_used` across legs.
  - **Code:** [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L79-L103), [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L386-L474).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L302-L336), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L685-L765).
  - **Remaining work:** Frontend [ReconciliationWorkspace.tsx](file:///d:/ledgerlens/frontend/src/pages/ReconciliationWorkspace.tsx#L112) and [BankTransactions.tsx](file:///d:/ledgerlens/frontend/src/pages/BankTransactions.tsx#L72) key matches by `payment_id` in a `Map`, overwriting earlier split legs; no UI/API exists to manually split an unreferenced lump-sum payment.

- `[~]` **Payment allocation**
  - **Details:** Deterministic allocation caps enforced in both `reconcile_payments()` and `validate_allocation_limits()` (`ALLOCATION_LIMIT_EXCEEDED` `409`).
  - **Code:** [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py#L131-L170).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L246-L300), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L402-L435).
  - **Remaining work:** No manual `POST /reconciliation/matches` or `PATCH` endpoint exists for humans to create/adjust allocations for unmatched or multi-candidate payments.

- `[x]` **Ambiguous match handling**
  - **Details:** Unreferenced payments matching 1 invoice go to `pending_review` + `ambiguous_relationship`; payments matching `>1` open invoices without evidence emit `ambiguous_relationship` without arbitrary splitting.
  - **Code:** [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L536-L575).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L322-L336).

- `[~]` **Human confirmation workflows**
  - **Details:** Transactional `POST /verification/{match_id}/approve|reject` (with `SELECT ... FOR UPDATE`, state checks, and `VerificationEvent` append) and `PATCH /links/{link_id}` (`confirmed`/`rejected`).
  - **Code:** [reconciliation_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/reconciliation_service.py#L350-L462), [linking_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/linking_service.py#L171-L202).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L216-L323), lines `394-401`, and `757-765`.
  - **Remaining work:** Bug in `verify_payment_match()` ([reconciliation_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/reconciliation_service.py#L416-L453)): rejecting the sole candidate match marks `ambiguous_relationship` as `"resolved"` without creating an `unmatched_payment` discrepancy. Also, confirmed/rejected links and matches are terminal (cannot be undone).

- `[x]` **Duplicate payment detection**
  - **Details:** Normalized `external_reference` tracked across DB and in-run payments; duplicates are skipped and flagged as `duplicate_document` (`high` severity).
  - **Code:** [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L223-L244), [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L586-L614).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L216-L224), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L554-L576).

- `[~]` **Unmatched transaction handling**
  - **Details:** Debits, unreadable rows, and unmatched credits emit `unmatched_payment` discrepancies and appear in `unmatched_payment_ids`; stale `unmatched_payment` discrepancies auto-resolve if a later run matches them.
  - **Code:** [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L246-L269), [reconciliation_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/reconciliation_service.py#L187-L205).
  - **Evidence:** Verified for initial runs in `test_reconciliation.py`.
  - **Remaining work:** When a single candidate match is `rejected`, `matcher.py` lines `347-350` and `540-542` skip it without emitting an `unmatched_payment` discrepancy; no manual linking action exists in UI/API.

- `[x]` **Reprocessing and idempotency**
  - **Details:** Re-running `suggest_record_links` and `reconcile_payments` leaves `confirmed`/`rejected` rows untouched, updates `pending_review`/`suggested` in place via `existing_*_id`, and deduplicates open discrepancies; repeat `approve`/`reject` is a no-op (`changed=False`).
  - **Code:** [reconciliation_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/reconciliation_service.py#L160-L233), [linking_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/linking_service.py#L47-L127).
  - **Evidence:** [test_record_linking.py](file:///d:/ledgerlens/backend/tests/test_record_linking.py#L93-L117), [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L225-L244), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L241-L315).

---

### D. Relationship Graph & Financial Investigation

- `[ ]` **NetworkX graph construction**
  - **Details:** `networkx>=3.4` is listed in `backend/requirements.txt` and `services/graph/` is specified in `docs/IMPLEMENTATION_PLAN.md` and `DOCUMENT_AI_INTERFACE.md` §6.1, but **no NetworkX code or `services/graph/` directory exists** anywhere in `backend/`.
  - **Code:** `backend/requirements.txt` line 12 (unused dependency).

- `[~]` **Document-to-document relationships**
  - **Details:** `transaction_links` persists `po_to_invoice`, `po_to_grn`, `invoice_to_delivery` (enforcing no direct `grn_to_invoice`); frontend renders an interactive Three.js 3D graph (`FinancialGraph3D.tsx`) with node inspection and link confirm/reject actions.
  - **Code:** [RelationshipExplorer.tsx](file:///d:/ledgerlens/frontend/src/pages/RelationshipExplorer.tsx#L85-L285), [FinancialGraph3D.tsx](file:///d:/ledgerlens/frontend/src/components/relationships/FinancialGraph3D.tsx#L42-L501).
  - **Evidence:** Link persistence tested in [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L206-L230).
  - **Remaining work:** `RelationshipExplorer.tsx` only selects the first `purchase_order`, `grn`, `invoice`, and `delivery_note` (`records.find(...)`), hardcodes `"PO-2026-041 ↔ INV-1042"` dropdown text, and draws PO-GRN / PO-Invoice edges whenever records exist even if `links` lacks that link.

- `[x]` **Transaction lineage**
  - **Details:** `get_invoice_timeline()` and `build_invoice_report_context()` reconstruct chronological lineage: PO -> GRN (strictly via shared PO) -> Delivery Note -> Invoice -> Payment Matches -> Verification Events -> Discrepancies, each tagged with `source_document_id`.
  - **Code:** [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py#L165-L395), [interface.py](file:///d:/ledgerlens/backend/app/services/reporting/interface.py#L95-L348).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L331-L342) and lines `674-681`.

- `[x]` **Evidence retrieval**
  - **Details:** Dedicated endpoints return raw OCR text, `field_evidence`, `classification_evidence`, `match_reasons`, `verification_events`, discrepancy source documents, and original uploaded files.
  - **Code:** [documents.py](file:///d:/ledgerlens/backend/app/api/routes/documents.py#L139-L201), [discrepancies.py](file:///d:/ledgerlens/backend/app/api/routes/discrepancies.py#L38-L44), [reports.py](file:///d:/ledgerlens/backend/app/api/routes/reports.py#L29-L35).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L149-L195) and lines `278-289`.

- `[~]` **Discrepancy identification**
  - **Details:** Persists and filters 6 discrepancy types (`unmatched_payment`, `missing_document`, `amount_mismatch`, `duplicate_document`, `ambiguous_relationship`, `over_allocation_attempt`) with severity and status, auto-resolving linking/incomplete/payment discrepancies when resolved by new uploads, corrections, or approvals.
  - **Code:** [discrepancy_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/discrepancy_service.py#L24-L158), [linking_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/linking_service.py#L82-L125).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L277-L289), lines `505-552`, `638-652`.
  - **Remaining work:** No `PATCH /discrepancies/{id}` endpoint or UI to manually resolve or dismiss (`dismissed` status unused); rejected-match bug (see C.13); fragile `ilike("%...%")` description matching in `sync_record_links()`.

- `[x]` **Missing-document detection**
  - **Details:** Flags `missing_document` when an invoice/GRN references an absent PO, an invoice has no PO link, or an invoice lacks currency/amount; auto-resolves regardless of upload order when the missing document is later uploaded.
  - **Code:** [linker.py](file:///d:/ledgerlens/backend/app/services/record_linking/linker.py#L286-L355), [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L142-L155).
  - **Evidence:** [test_record_linking.py](file:///d:/ledgerlens/backend/tests/test_record_linking.py#L72-L79), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L627-L652).
  - **Limitations:** Does not flag missing GRNs or missing Delivery Notes when PO/Invoice exist without them.

- `[~]` **Cross-document investigation**
  - **Details:** Cross-document joins work per invoice (`GET /transactions/{id}/timeline`, `GET /reports/invoices/{id}/context`, `GET /discrepancies/{id}`).
  - **Code:** [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py#L165-L395), [discrepancy_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/discrepancy_service.py#L81-L158).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L278-L377).
  - **Remaining work:** No multi-invoice graph exploration, no line-item cross-document comparison (price/qty variance beyond PO-vs-Invoice total and PO-vs-GRN total qty), and no search by reference/party across the full graph.

- `[ ]` **Graph traversal**
  - **Details:** No NetworkX or generalized graph traversal (`shortest_path`, connected components, subgraph extraction, orphan detection) exists.
  - **Code:** Absent; fixed 1-hop SQL queries only.

- `[x]` **Explainable investigation results**
  - **Details:** Every candidate link (`match_reasons`), payment match (`match_reasons` + `confidence_score`), discrepancy (`description`), timeline event, and PDF report section provides human-readable, source-linked explanations.
  - **Code:** [pdf_generator.py](file:///d:/ledgerlens/backend/app/services/reporting/pdf_generator.py#L238-L694), [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L285-L588).
  - **Evidence:** [test_reporting.py](file:///d:/ledgerlens/backend/tests/test_reporting.py#L218-L238), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L282-L289).

---

### E. Financial Calculations & Receivables

- `[x]` **Invoice totals**
  - **Details:** Persisted as `NUMERIC(14,2)`, cross-checked against `sum(line_items) + tax_amount` during extraction normalization.
  - **Code:** [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L399-L412), [models.py](file:///d:/ledgerlens/backend/app/models/models.py#L189).
  - **Evidence:** [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L186-L195).

- `[x]` **Verified payment totals**
  - **Details:** `confirmed_allocated_for_invoice()` sums only `match_status == "confirmed"` allocations using quantized `Decimal`.
  - **Code:** [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py#L61-L75).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L99-L150).

- `[x]` **Outstanding balances**
  - **Details:** `calculate_invoice_balance()` computes `confirmed_outstanding = invoice_total - confirmed_paid` and keeps `pending_payment` and `projected_outstanding_if_pending_approved` strictly distinct.
  - **Code:** [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py#L93-L129).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L256-L267) and lines `394-401`.

- `[x]` **Partial-payment balance updates**
  - **Details:** Approving pending partial-payment legs updates `confirmed_paid`, `confirmed_outstanding`, and dashboard totals transactionally.
  - **Code:** [reconciliation_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/reconciliation_service.py#L350-L462).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L290-L330).

- `[~]` **Overpayment handling**
  - **Details:** Over-allocation (`payment > remaining_invoice` or `sum_alloc > payment.amount`) is blocked (`AllocationLimitExceededError` -> `409`), flagged as `over_allocation_attempt`, and capped to `min(available_payment, rem_inv)` for `pending_review` when exact-referenced.
  - **Code:** [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py#L156-L170), [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L325-L343).
  - **Evidence:** [test_reconciliation.py](file:///d:/ledgerlens/backend/tests/test_reconciliation.py#L246-L300), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L402-L435).
  - **Remaining work:** No unapplied-credit / customer-overpayment ledger or credit-note (`CN-2026-017.pdf`) adjustment model exists.

- `[~]` **Currency consistency**
  - **Details:** Backend `get_dashboard_summary()` groups strictly by `FinancialRecord.currency` (`currency_breakdown`), never summing unlike currencies; `validate_allocation_limits()` rejects cross-currency matches.
  - **Code:** [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py#L45-L162), [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py#L150-L154).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L588-L625).
  - **Remaining work:** Frontend [BankTransactions.tsx](file:///d:/ledgerlens/frontend/src/pages/BankTransactions.tsx#L167-L220) hardcodes `'INR'` when formatting statement KPIs, mixing/mislabeling USD or multi-currency rows.

- `[ ]` **Customer-level receivables aggregation**
  - **Details:** Not implemented. No service, endpoint, or UI aggregates open balances, paid amounts, or DSO/aging by `Party` / customer.
  - **Code:** `Party` table exists in [models.py](file:///d:/ledgerlens/backend/app/models/models.py#L56-L77), but only used for FK lookup/filtering.

- `[~]` **Portfolio-level receivables aggregation**
  - **Details:** `GET /api/v1/dashboard/summary` computes per-currency `total_invoiced`, `total_confirmed_paid`, `total_confirmed_outstanding`, `pending_review_amount`, and `open_discrepancies`.
  - **Code:** [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py#L39-L162).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L268-L276) and lines `616-625`.
  - **Remaining work:** Lacks invoice counts, overdue vs current totals, aging buckets, and collection-rate KPIs.

- `[~]` **Reconciliation status calculation**
  - **Details:** Match statuses (`confirmed`, `pending_review`, `rejected`, `unmatched`) and numeric balance summaries exist; `ReportsAuditTrail.tsx` computes `'Partially Paid'`/`'Settled'` client-side for a single invoice.
  - **Code:** [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py#L93-L129), [ReportsAuditTrail.tsx](file:///d:/ledgerlens/frontend/src/pages/ReportsAuditTrail.tsx#L365-L367).
  - **Remaining work:** No canonical backend invoice settlement status (`unpaid`, `partially_paid`, `paid`, `overdue`) in `InvoiceBalanceSummary` or `RecordListItem`.

---

### F. Forecasting & Statistical Intelligence

*Note on Model Taxonomy:* **All models in `backend/app/services/forecasting/` are non-AI, non-ML deterministic statistical estimators** (empirical medians, Empirical Bayes shrinkage, aging-bucket base rates, and Kaplan-Meier / delayed-entry Kaplan-Meier survival curves). Zero neural, tree-based ML, or LLM models are implemented in forecasting.

- `[x]` **Forecasting data preparation**
  - **Details:** `prepare_highradius_dataset()` streams `sample_data/dataset.csv` (`50,000` rows), verifies SHA-256 and 19 expected columns, removes exact 19-column clones (`1,161` extra -> `48,839` unique: `48,833` `RV`, `6` `X2`) while preserving 217 legitimate repeat invoices, parses mixed dates (`M/D/YYYY`, `M/D/YYYY H:MM`, `YYYYMMDD`), and preserves `Decimal` amounts tagged `unresolved_total_open_amount`.
  - **Code:** [preparation.py](file:///d:/ledgerlens/backend/app/services/forecasting/preparation.py#L68-L283).
  - **Evidence:** [test_preparation.py](file:///d:/ledgerlens/backend/tests/forecasting/test_preparation.py#L57-L155) passes against both synthetic CSVs and `sample_data/dataset.csv`.

- `[x]` **Point-in-time feature generation**
  - **Details:** `build_point_in_time_features()` and O(log N) indexed `PointInTimeFeatureStore` compute `priorClearedCount`, `historicalMedianDelayDays`, `historicalMeanDelayDays`, early/on-time/late rates, std dev, portfolio fallback stats, `daysPastDueAtCutoff`, and `priorOpenCountAtCutoff`, strictly scoped by `(businessId, customerId, currency)` and `(businessId, currency)`.
  - **Code:** [features.py](file:///d:/ledgerlens/backend/app/services/forecasting/features.py#L26-L331).
  - **Evidence:** [test_features_and_outcomes.py](file:///d:/ledgerlens/backend/tests/forecasting/test_features_and_outcomes.py#L52-L224) verifies store equivalence, `cust_number` grouping (ignoring `name_customer` suffix obfuscation), and currency/business isolation.

- `[x]` **Leakage prevention**
  - **Details:** Enforces `clear_cutoff_inclusive=False` at `postingDate` and `True` at end-of-day snapshot `T0`, excludes the target record from its own history/risk set, masks future clearances via `sanitize_records_as_of()`, ignores redundant `isOpen`, and validates `testStartDate > originDate` in `RollingOriginFold`.
  - **Code:** [features.py](file:///d:/ledgerlens/backend/app/services/forecasting/features.py#L83-L310), [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L43-L61), [evaluation.py](file:///d:/ledgerlens/backend/app/services/forecasting/evaluation.py#L38-L50).
  - **Evidence:** [test_features_and_outcomes.py](file:///d:/ledgerlens/backend/tests/forecasting/test_features_and_outcomes.py#L96-L174), [test_snapshot_and_audit.py](file:///d:/ledgerlens/backend/tests/forecasting/test_snapshot_and_audit.py#L56-L100), [test_evaluation_harness.py](file:///d:/ledgerlens/backend/tests/forecasting/test_evaluation_harness.py#L93-L103).

- `[x]` **Due-date baseline** *(Statistical — zero-delay rule + Laplace-smoothed empirical CDF)*
  - **Details:** `DueDateBaseline` predicts `0.0` delay days and horizon probabilities from training empirical residual CDF.
  - **Code:** [baselines.py](file:///d:/ledgerlens/backend/app/services/forecasting/baselines.py#L108-L145).
  - **Evidence:** [test_evaluation_harness.py](file:///d:/ledgerlens/backend/tests/forecasting/test_evaluation_harness.py#L117-L156), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L17-L22).

- `[x]` **Portfolio median baseline** *(Statistical — scoped empirical quantiles & CDF)*
  - **Details:** `PortfolioMedianDelayBaseline` predicts `(businessId, currency)`-scoped empirical q10/q50/q90 and smoothed CDF probabilities.
  - **Code:** [baselines.py](file:///d:/ledgerlens/backend/app/services/forecasting/baselines.py#L148-L189).
  - **Evidence:** [test_evaluation_harness.py](file:///d:/ledgerlens/backend/tests/forecasting/test_evaluation_harness.py#L117-L156), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L20).

- `[x]` **Customer historical median baseline** *(Statistical — causal empirical median + residual quantiles)*
  - **Details:** `CustomerHistoricalMedianDelayBaseline` uses causal customer median when `priorClearedCount >= min_customer_history`, falling back to scoped portfolio median, with training residual spread for quantiles/horizon probabilities.
  - **Code:** [baselines.py](file:///d:/ledgerlens/backend/app/services/forecasting/baselines.py#L192-L272).
  - **Evidence:** [test_evaluation_harness.py](file:///d:/ledgerlens/backend/tests/forecasting/test_evaluation_harness.py#L147-L156), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L21).

- `[x]` **Empirical Bayes baseline** *(Statistical — conjugate-style shrinkage estimator)*
  - **Details:** `EmpiricalBayesDelayBaseline` blends causal customer median with scoped portfolio median via `w = n / (n + shrinkage_k)` (`k=5.0`).
  - **Code:** [baselines.py](file:///d:/ledgerlens/backend/app/services/forecasting/baselines.py#L275-L361).
  - **Evidence:** [test_evaluation_harness.py](file:///d:/ledgerlens/backend/tests/forecasting/test_evaluation_harness.py#L138-L146), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L22).

- `[x]` **Historical customer clearance baseline** *(Statistical — legacy Phase 2.1.1 cleared-only conditional empirical estimator)*
  - **Details:** `HistoricalCustomerClearanceBaseline` computes empirical conditional clearance rate over cleared-only customer delays `> elapsed_from_due`, shrunk toward `OutstandingInvoiceAgingBaseline`. Preserved for comparison; documented as omitting unpaid right-censored invoices.
  - **Code:** [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L291-L363).
  - **Evidence:** [test_km_and_finalized_baseline.py](file:///d:/ledgerlens/backend/tests/forecasting/test_km_and_finalized_baseline.py#L74-L100), [test_snapshot_and_audit.py](file:///d:/ledgerlens/backend/tests/forecasting/test_snapshot_and_audit.py).

- `[x]` **Censoring-aware Kaplan-Meier estimator** *(Statistical — Phase 2.1.3 product-limit survival estimator)*
  - **Details:** `fit_kaplan_meier_survival()`, `lookup_km_survival()`, and `CensoringAwareCustomerClearanceBaseline` include unpaid-at-`T0` invoices as right-censored at `T0 - dueDate`, with `min_customer_cleared=3`, `min_risk_at_cutoff=2`, target exclusion, and aging shrinkage.
  - **Code:** [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L366-L570).
  - **Evidence:** [test_km_and_finalized_baseline.py](file:///d:/ledgerlens/backend/tests/forecasting/test_km_and_finalized_baseline.py#L52-L100) verifies exact hand-calculated KM survival values and tie handling.

- `[x]` **Delayed-entry Kaplan-Meier estimator** *(Statistical — Phase 2.1.4 left-truncated survival estimator)*
  - **Details:** `fit_delayed_entry_kaplan_meier_survival()`, `lookup_conditional_delayed_entry_prob()`, and `DelayedEntryCustomerClearanceBaseline` enforce `entry_time = postingDate - dueDate <= t <= exit_time` so invoices do not enter the risk set prior to posting, avoiding `S(t)=0` division artifacts.
  - **Code:** [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L573-L843).
  - **Evidence:** [test_delayed_entry_km.py](file:///d:/ledgerlens/backend/tests/forecasting/test_delayed_entry_km.py#L51-L100) verifies hand calculations, same-day clearing, and posting-date risk-set isolation.

- `[x]` **Outstanding invoice aging baseline** *(Statistical — bucketed Laplace-smoothed hazard rate)*
  - **Details:** `OutstandingInvoiceAgingBaseline` stratifies by `(businessId, currency)` and 6 aging buckets (`due_gt_14d` .. `past_due_gt_30d`) across historical reference dates `t_ref <= snapshot_date - H`.
  - **Code:** [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L203-L289).
  - **Evidence:** [test_snapshot_and_audit.py](file:///d:/ledgerlens/backend/tests/forecasting/test_snapshot_and_audit.py), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L33-L35).

- `[x]` **Portfolio-level clearance baseline** *(Statistical — scoped Laplace-smoothed base rate)*
  - **Details:** `HistoricalPortfolioClearanceRateBaseline` estimates `(businessId, currency)` historical clearance rate over `reference_step_days=14` reference grids without customer ID.
  - **Code:** [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L131-L201).
  - **Evidence:** [test_snapshot_and_audit.py](file:///d:/ledgerlens/backend/tests/forecasting/test_snapshot_and_audit.py), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L30-L32).

- `[~]` **Invoice-level payment timing predictions**
  - **Details:** `PaymentDelayPredictor` interface and 4 delay baselines produce `DelayPrediction` (`predictedDelayDays`, q10/q50/q90, 7/30/60d probabilities) in offline backtesting (`evaluation.py`).
  - **Code:** [baselines.py](file:///d:/ledgerlens/backend/app/services/forecasting/baselines.py#L19-L78), [evaluation.py](file:///d:/ledgerlens/backend/app/services/forecasting/evaluation.py#L174-L300).
  - **Evidence:** [test_evaluation_harness.py](file:///d:/ledgerlens/backend/tests/forecasting/test_evaluation_harness.py#L117-L156).
  - **Remaining work:** Zero integration with PostgreSQL `FinancialRecord`s, FastAPI endpoints, or frontend UI; no ML/gradient-boosted survival models implemented yet.

- `[~]` **Portfolio-level collection predictions**
  - **Details:** `PortfolioSnapshotPredictor` models produce invoice-level horizon clearing probabilities summed to `predictedExpectedClearedCount` and `predictedClearanceRate` across snapshots (`snapshot.py`).
  - **Code:** [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L104-L129) and lines `1020-1051`.
  - **Evidence:** [test_snapshot_and_audit.py](file:///d:/ledgerlens/backend/tests/forecasting/test_snapshot_and_audit.py), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L28-L45).
  - **Remaining work:** Offline count-based predictions on HighRadius CSV only; not connected to live PostgreSQL AR balances, API routes, or frontend; no dollar-amount collection forecasting.

- `[x]` **Evaluation metrics**
  - **Details:** Implements `compute_mae`, `compute_rmse`, `compute_medae`, `compute_pinball_loss`, `compute_brier_score`, `compute_log_loss`, `compute_roc_auc` (average-rank Mann-Whitney U returning `None` on single-class slices), and censoring-aware `compute_horizon_probability_metrics`.
  - **Code:** [metrics.py](file:///d:/ledgerlens/backend/app/services/forecasting/metrics.py#L65-L247).
  - **Evidence:** [test_evaluation_harness.py](file:///d:/ledgerlens/backend/tests/forecasting/test_evaluation_harness.py#L105-L115), [test_snapshot_and_audit.py](file:///d:/ledgerlens/backend/tests/forecasting/test_snapshot_and_audit.py).

- `[x]` **Calibration analysis**
  - **Details:** `compute_calibration_metrics()` computes 10-bin Expected Calibration Error (ECE) and per-bucket `CalibrationBucket` predicted vs observed rates; snapshot backtests also compute `collectionCountError`.
  - **Code:** [metrics.py](file:///d:/ledgerlens/backend/app/services/forecasting/metrics.py#L161-L208), [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L1020-L1051).
  - **Evidence:** [test_snapshot_and_audit.py](file:///d:/ledgerlens/backend/tests/forecasting/test_snapshot_and_audit.py), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md).

- `[x]` **Per-snapshot evaluation**
  - **Details:** Evaluates 9 snapshot dates (`2019-06-30`..`2020-04-30`), gating each `(T0, H)` cell on `T0 + H <= observation_cutoff` and `labelCoverage >= 0.95`, marking `2020-02-27`, `2020-03-31`, `2020-04-30` as `insufficiently_observed`.
  - **Code:** [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L952-L1051) and lines `1277-1481`.
  - **Evidence:** [test_snapshot_and_audit.py](file:///d:/ledgerlens/backend/tests/forecasting/test_snapshot_and_audit.py), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L71-L165).

- `[x]` **Customer-history bucket evaluation**
  - **Details:** Stratifies metrics across `"0"`, `"1-4"`, `"5-19"`, and `"20+"` `priorClearedCount` buckets in both `evaluation.py` and `snapshot.py`, plus Walmart (`200769623`) ablation in `evaluation.py`.
  - **Code:** [evaluation.py](file:///d:/ledgerlens/backend/app/services/forecasting/evaluation.py#L119-L127), [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L1054-L1062).
  - **Evidence:** [test_evaluation_harness.py](file:///d:/ledgerlens/backend/tests/forecasting/test_evaluation_harness.py#L153), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L166-L229).

- `[x]` **Clustered bootstrap confidence intervals**
  - **Details:** `compute_clustered_bootstrap_cis()` resamples unique `sourceDocumentId` clusters (`8,461` clusters across `8,802` snapshot rows, `seed=42`, `1,000` replicates) to compute 95% CIs for Brier, ROC-AUC, and ECE; `compute_snapshot_independence_summary()` quantifies invoice repetition (`335` multi-snapshot invoices).
  - **Code:** [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L1099-L1234).
  - **Evidence:** [test_snapshot_and_audit.py](file:///d:/ledgerlens/backend/tests/forecasting/test_snapshot_and_audit.py), [baseline_eval_summary.md](file:///d:/ledgerlens/data/evaluation/forecasting/baseline_eval_summary.md#L46-L70).

- `[x]` **Statistical assumptions and limitations**
  - **Details:** Thoroughly audited and documented in `evaluation_audit.md`, `gap_analysis.md`, `dataset_card.md`, and report `probabilityDefinitionNote`s: clarifies conditional (`P(<= due+H | cleared)`) vs snapshot horizon clearing within the pre-`2020-02-27` cleared partition, non-generalizability to unconditional default risk, `DueDateBaseline` pooled AUC artifact, and unverified HighRadius licence.
  - **Code:** [evaluation.py](file:///d:/ledgerlens/backend/app/services/forecasting/evaluation.py#L109-L115), [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L942-L948), [evaluation_audit.md](file:///d:/ledgerlens/data/evaluation/forecasting/evaluation_audit.md).

- `[B]` **Amount forecasting readiness**
  - **Details:** Blocked by unresolved financial semantics of HighRadius `total_open_amount` (`sourceAmountSemantics="unresolved_total_open_amount"`). `AmountForecastingInterface` and `VerifiedInvoiceAmountInput` are placeholder contracts only; `assert_amount_training_allowed()` raises `AmountForecastingRestrictedError` if invoked without verified amounts.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/forecasting/schemas.py#L29-L212).
  - **Evidence:** [test_preparation.py](file:///d:/ledgerlens/backend/tests/forecasting/test_preparation.py#L136-L138).

- `[B]` **Missing payment-event and allocation data dependencies**
  - **Details:** Blocked for `sample_data/dataset.csv` (zero bank rows, UTRs, partial payments, or allocations; only scalar `clear_date` exists). `PaymentEventTarget` placeholder contract exists, and `bank_transactions` / `payment_matches` in PostgreSQL are not yet bridged to `forecasting/`.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/forecasting/schemas.py#L164-L174), [gap_analysis.md](file:///d:/ledgerlens/data/evaluation/forecasting/gap_analysis.md#L24-L60).

---

### G. AI & LLM Capabilities

- `[!]` **Gemini integration**
  - **Details:** `GeminiStructuredClient` wraps `google-genai` (`interactions.create` + `models.generate_content` fallback) with `temperature=0.0` and `429/502/503/504` exponential backoff.
  - **Code:** [gemini_client.py](file:///d:/ledgerlens/backend/app/services/extraction/gemini_client.py#L94-L220).
  - **Evidence:** Retry and schema-passing logic tested via fake SDK in `test_extraction.py`; live Gemini API execution not verified during this audit.

- `[x]` **OCR-based AI**
  - **Details:** `RapidOcrEngine` executes ONNX neural OCR models locally on PNG, JPEG, and `pypdfium2`-rendered scanned PDF pages.
  - **Code:** [processor.py](file:///d:/ledgerlens/backend/app/services/document_processing/processor.py#L35-L79).
  - **Evidence:** [test_document_processing.py](file:///d:/ledgerlens/backend/tests/test_document_processing.py#L50-L77), [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L578-L587).

- `[~]` **Document understanding**
  - **Details:** Combines `pypdf`/`RapidOCR` text extraction with `_build_layout_context()` (page count, extraction method, mean OCR confidence, top 8 lines of pages 1–2) passed as text prompt to Gemini.
  - **Code:** [prompts.py](file:///d:/ledgerlens/backend/app/services/extraction/prompts.py#L72-L134).
  - **Remaining work:** Does not send raw document images/PDFs natively to Gemini multimodal vision; relies entirely on text OCR quality (columnar bank statements or faint stamps can degrade before reaching Gemini).

- `[~]` **Document classification**
  - **Details:** Dedicated Stage-1 `classify_document()` with `GeminiClassificationPayload`, candidate ranking, ambiguity margin, and OCR quality gating.
  - **Code:** [classifier.py](file:///d:/ledgerlens/backend/app/services/extraction/classifier.py#L67-L194).
  - **Evidence:** Verified offline with `MockGeminiClient` in [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L72-L308); live Gemini classification not verified in this audit.

- `[~]` **Structured extraction**
  - **Details:** Dedicated Stage-2 prompts and `Gemini*Payload` schemas per document type (`purchase_order`, `grn`, `invoice`, `bank_statement`, `payment_receipt`, `delivery_note`).
  - **Code:** [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L56-L64), lines `1291-1343`.
  - **Evidence:** Verified offline with `MockGeminiClient`; live Gemini extraction unverified in this audit, and `credit_note`/`contract` lack extraction schemas.

- `[ ]` **Semantic embeddings**
  - **Details:** Not implemented. No embedding generation, vector storage, or semantic similarity search exists.

- `[ ]` **AI-assisted reconciliation**
  - **Details:** Not implemented. All record linking and payment reconciliation are 100% deterministic rules + RapidFuzz string similarity.

- `[ ]` **AI-powered financial investigation**
  - **Details:** Not implemented. No AI agent queries or investigates discrepancies or transaction trails.

- `[ ]` **Natural-language querying**
  - **Details:** Not implemented (aligned with non-chatbot MVP boundary).

- `[ ]` **AI-generated explanations**
  - **Details:** Not implemented. All `match_reasons`, discrepancy descriptions, timeline events, and PDF report prose are deterministic Python strings.

- `[x]` **Evidence-grounded responses**
  - **Details:** Extraction enforces verbatim `field_evidence` (`field`, `page`, `row`, `text`) and `classification_evidence` snippets; UI and PDF render source references.
  - **Code:** [schemas.py](file:///d:/ledgerlens/backend/app/services/extraction/schemas.py#L159-L167), [prompts.py](file:///d:/ledgerlens/backend/app/services/extraction/prompts.py#L29-L36).
  - **Evidence:** [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L191-L195), [test_reporting.py](file:///d:/ledgerlens/backend/tests/test_reporting.py#L218-L238).

- `[x]` **Hallucination prevention**
  - **Details:** `_token_present_in_source()` and `_decimal_token_present()` verify extracted identifiers, PO/invoice refs, UTRs, and amounts against `raw_text`, routing unverified outputs to `needs_review`; unknown/ambiguous docs never default to `invoice`.
  - **Code:** [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L66-L90), lines `1242-1290`.
  - **Evidence:** [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L237-L258), [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L224-L258).

- `[x]` **LLM output validation**
  - **Details:** Strips markdown code fences, parses JSON via Pydantic `Gemini*Payload` schemas, normalizes into discriminated union `ExtractedDataPayload` and canonical models, and catches invalid types/dates/decimals safely.
  - **Code:** [extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L966-L1178).
  - **Evidence:** [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L121-L125) and `310-328`.

- `[x]` **Prompt management**
  - **Details:** Version-controlled typed system instructions (`CLASSIFICATION_SYSTEM_INSTRUCTION`, `PO_SYSTEM_INSTRUCTION`, `GRN_SYSTEM_INSTRUCTION`, `INVOICE_SYSTEM_INSTRUCTION`, `BANK_STATEMENT_SYSTEM_INSTRUCTION`, `PAYMENT_ADVICE_SYSTEM_INSTRUCTION`, `DELIVERY_NOTE_SYSTEM_INSTRUCTION`) and prompt builders in `prompts.py`.
  - **Code:** [prompts.py](file:///d:/ledgerlens/backend/app/services/extraction/prompts.py#L9-L158).

- `[~]` **Model configuration and fallback handling**
  - **Details:** Configured via `GEMINI_MODEL` (default `gemini-3.5-flash-lite`) and `GEMINI_API_KEY`; retries `429/502/503/504` up to 3 times; falls back from `interactions.create` to `models.generate_content`; swaps cleanly with `MockGeminiClient`.
  - **Code:** [gemini_client.py](file:///d:/ledgerlens/backend/app/services/extraction/gemini_client.py#L58-L181).
  - **Remaining work:** No secondary Gemini model fallback (e.g., to `gemini-2.5-flash` or `gemini-3.5-flash`) if the primary model fails/deprioritizes, and no deterministic fallback extractor if Gemini is unreachable.

---

### H. Frontend & User Experience

*Note:* Zero automated frontend unit or E2E tests exist in `frontend/`. `tsc -b --noEmit` (`0` errors) and `oxlint` (`0` errors, `16` warnings) passed during this audit.

- `[~]` **Dashboard**
  - **Details:** `OverviewDashboard.tsx` renders 5 KPI cards, pending action cards (pending matches & `needs_review` records), focal invoice breakdown bar, recent activity table, and navigation links.
  - **Code:** [OverviewDashboard.tsx](file:///d:/ledgerlens/frontend/src/pages/OverviewDashboard.tsx#L42-L600).
  - **Remaining work:** Hardcodes `limit: 50` without pagination; focal breakdown only displays the first invoice (`recsRes.records.find(r => r.record_type === 'invoice')`); no automated UI tests.

- `[!]` **Document upload**
  - **Details:** `DocumentManagement.tsx` supports drag-and-drop / file picker, category hint selector (`auto` default), auto-triggers `/process` in API mode, and polls every `1.5s` while documents are `uploaded`/`queued`/`processing`.
  - **Code:** [DocumentManagement.tsx](file:///d:/ledgerlens/frontend/src/pages/DocumentManagement.tsx#L119-L318).
  - **Evidence:** Typechecked; no automated frontend tests or live browser verification in this audit.

- `[~]` **Document review and correction**
  - **Details:** `ExtractionReview.tsx` renders split-pane original file preview (`<img>`/`<iframe>` in API mode, synthetic preview card in mock mode), classification evidence/candidates, validation alerts, typed views for all 6 types + unknown, and edit/approve/flag controls for financial records.
  - **Code:** [ExtractionReview.tsx](file:///d:/ledgerlens/frontend/src/pages/ExtractionReview.tsx#L98-L1253).
  - **Remaining work:** (1) Reads `extraction_data.corrected_fields` and `extraction_data.confidence_scores` which backend never populates; (2) PDF multi-page controls (`Page 1 of 1`) are hardcoded disabled; (3) `bank_statement`, `payment_receipt`, and `unknown` documents have no edit/reclassify/reprocess UI; (4) no frontend tests.

- `[~]` **Reconciliation interface**
  - **Details:** `ReconciliationWorkspace.tsx` provides status tabs (`All`, `Matched`, `Pending Review`, `Unmatched`, `Discrepancy`), `Run Reconciliation` trigger, invoice balance breakdown (confirmed vs projected), `match_reasons` list, and `Approve`/`Reject` with notes.
  - **Code:** [ReconciliationWorkspace.tsx](file:///d:/ledgerlens/frontend/src/pages/ReconciliationWorkspace.tsx#L56-L606).
  - **Remaining work:** (1) `new Map(matches.map(m => [m.payment_id, m]))` (line 112) silently drops earlier legs of 1-to-N split payments; (2) no manual invoice-to-payment match creation UI; (3) no frontend tests.

- `[~]` **Financial record views**
  - **Details:** `DocumentManagement.tsx` "Extracted Financial Records" tab lists PO/Invoice/GRN/Delivery records with search/type/status filters; `BankTransactions.tsx` lists extracted bank rows with evidence inspector.
  - **Code:** [DocumentManagement.tsx](file:///d:/ledgerlens/frontend/src/pages/DocumentManagement.tsx#L325-L618), [BankTransactions.tsx](file:///d:/ledgerlens/frontend/src/pages/BankTransactions.tsx#L35-L427).
  - **Remaining work:** `BankTransactions.tsx` hardcodes `'INR'` in KPI totals, drops split-payment legs via `Map(payment_id)`, and relies on `apiProvider.listBankTransactions()` N+1 extraction fetches.

- `[ ]` **Customer-level views**
  - **Details:** Not implemented. No customer directory, customer profile, or customer receivables/payment-history page exists in `frontend/src/pages/`.

- `[~]` **Outstanding receivables**
  - **Details:** Portfolio confirmed vs pending amounts shown on Dashboard and Reports; per-invoice confirmed vs projected balance shown in `ReconciliationWorkspace.tsx` and `ReportsAuditTrail.tsx`.
  - **Remaining work:** No portfolio-wide invoice receivables aging table showing outstanding balances across all invoices simultaneously.

- `[ ]` **Forecast visualizations**
  - **Details:** Not implemented. No routes, charts, or UI components render payment-timing or portfolio-collection forecasts.

- `[~]` **Investigation interface**
  - **Details:** `RelationshipExplorer.tsx` + `FinancialGraph3D.tsx` provide an interactive Three.js 3D node-edge graph with camera presets, inspector sidebar, and link confirm/reject buttons; `ReportsAuditTrail.tsx` shows discrepancies, timeline, and audit trail.
  - **Code:** [RelationshipExplorer.tsx](file:///d:/ledgerlens/frontend/src/pages/RelationshipExplorer.tsx#L34-L609), [FinancialGraph3D.tsx](file:///d:/ledgerlens/frontend/src/components/relationships/FinancialGraph3D.tsx#L42-L501).
  - **Remaining work:** Only displays one chain (`records.find(...)` first PO/GRN/Invoice/Delivery Note), hardcodes `"PO-2026-041 ↔ INV-1042"`, draws edges from record presence instead of actual `TransactionLink`s, and lacks discrepancy resolution actions.

- `[!]` **Evidence links**
  - **Details:** Clickable links across Dashboard, Reconciliation, Transactions, Relationships, and Reports route directly to `/documents/{document_id}/review` and display `field_evidence` snippets.
  - **Code:** [ExtractionReview.tsx](file:///d:/ledgerlens/frontend/src/pages/ExtractionReview.tsx#L1177-L1194), [ReportsAuditTrail.tsx](file:///d:/ledgerlens/frontend/src/pages/ReportsAuditTrail.tsx#L440-L498).
  - **Evidence:** Typechecked; no automated frontend tests.

- `[~]` **Reports and exports**
  - **Details:** `ReportsAuditTrail.tsx` downloads the backend evidence PDF (`downloadInvoiceReport`) and exports a client-side CSV summary, plus displays tabs for Discrepancies, Timeline, and Audit Trail.
  - **Code:** [ReportsAuditTrail.tsx](file:///d:/ledgerlens/frontend/src/pages/ReportsAuditTrail.tsx#L99-L196).
  - **Remaining work:** PDF export only targets the first invoice (`recsRes.records[0]`); `From`/`To` date inputs only change the CSV filename and do not filter data; `getAuditTrail()` issues N+1 timeline calls (`limit: 20`).

- `[!]` **Loading, error and empty states**
  - **Details:** `StateMessage.tsx` provides `LoadingState`, `ErrorState` (with retry callback), and `EmptyState` across all data-fetching pages.
  - **Code:** [StateMessage.tsx](file:///d:/ledgerlens/frontend/src/components/common/StateMessage.tsx).
  - **Evidence:** Typechecked; not verified in automated UI tests.

- `[~]` **Backend integration**
  - **Details:** `apiProvider.ts` implements `LedgerLensDataProvider` against all 23 `/api/v1` endpoints; `frontend/.env` defaults to `VITE_DATA_MODE=api`.
  - **Code:** [apiProvider.ts](file:///d:/ledgerlens/frontend/src/services/apiProvider.ts#L77-L373).
  - **Remaining work:** N+1 workarounds in `listBankTransactions()` and `getAuditTrail()`; `WorkspaceSettings.tsx` guardrail toggles (`nullCurrencyGuard`, `exactReferenceAutoConfirm`, etc.) only mutate `localStorage` and never call backend settings; `corrected_fields`/`confidence_scores`/split-payment Map mismatches.

- `[!]` **Mock-data versus actual-backend feature flag**
  - **Details:** `settingsStore.ts` validates `VITE_DATA_MODE` (`mock` | `api`), `services/index.ts` switches between `mockProvider` and `apiProvider`, `AppShell.tsx` shows `DEMO DATA` vs `LIVE API` badge, and `WorkspaceSettings.tsx` allows runtime switching.
  - **Code:** [settingsStore.ts](file:///d:/ledgerlens/frontend/src/services/settingsStore.ts#L10-L82), [index.ts](file:///d:/ledgerlens/frontend/src/services/index.ts#L1-L19).
  - **Evidence:** Typechecked; runtime parity not verified by automated UI tests.

- `[!]` **Responsive behaviour**
  - **Details:** Uses Tailwind CSS responsive breakpoints (`sm:`, `md:`, `lg:`), collapsible desktop rail / mobile slide-over drawer in `AppShell.tsx`, and scrollable `TableWrapper`.
  - **Code:** [AppShell.tsx](file:///d:/ledgerlens/frontend/src/components/layout/AppShell.tsx#L137-L390).
  - **Evidence:** Typechecked; not visually verified across viewports in this audit.

---

### I. APIs, Infrastructure & Security

- `[x]` **FastAPI endpoints**
  - **Details:** 23 `/api/v1` endpoints across 9 route modules (`health`, `documents`, `records`, `links`, `reconciliation`, `verification`, `discrepancies`, `dashboard`, `reports`) + root `/`, with Swagger/OpenAPI enabled in development.
  - **Code:** [router.py](file:///d:/ledgerlens/backend/app/api/router.py#L1-L28), [main.py](file:///d:/ledgerlens/backend/app/main.py#L14-L52).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L40-L76), [test_reporting.py](file:///d:/ledgerlens/backend/tests/test_reporting.py#L298-L353).

- `[x]` **API validation**
  - **Details:** Pydantic request/response schemas, query bounds (`ge=1, le=200`), UUID path parsing, and explicit enum validation (`ValidationAppError` `400`, `RequestValidationError` `422`).
  - **Code:** [schemas/](file:///d:/ledgerlens/backend/app/schemas/), [exceptions.py](file:///d:/ledgerlens/backend/app/core/exceptions.py#L192-L201).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L93-L123) and `622-624`.

- `[x]` **Error handling**
  - **Details:** Centralized exception handlers map domain/DB/validation errors to `{error: {code, message, details}}` without exposing stack traces, filesystem paths, or secrets.
  - **Code:** [exceptions.py](file:///d:/ledgerlens/backend/app/core/exceptions.py#L117-L233).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L146-L156) and `428-431`.

- `[x]` **Database connection and persistence**
  - **Details:** Singleton SQLAlchemy engine/sessionmaker with `normalize_database_url()` (`psycopg` v3), `pool_pre_ping=True`, `SELECT ... FOR UPDATE` row locking, and `readiness_check` verifying both `SELECT 1` and presence of all 9 ORM tables.
  - **Code:** [session.py](file:///d:/ledgerlens/backend/app/database/session.py#L18-L94), [health.py](file:///d:/ledgerlens/backend/app/api/routes/health.py#L24-L52).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L45-L90), [test_migrations_and_models.py](file:///d:/ledgerlens/backend/tests/test_migrations_and_models.py#L63-L138).

- `[x]` **Migrations**
  - **Details:** Two Alembic revisions (`20261210_0001_initial_schema.py` and `20261211_0002_classification_and_typed_extraction.py`) supporting `upgrade` and `downgrade`.
  - **Code:** [20261210_0001_initial_schema.py](file:///d:/ledgerlens/backend/migrations/versions/20261210_0001_initial_schema.py), [20261211_0002_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/migrations/versions/20261211_0002_classification_and_typed_extraction.py).
  - **Evidence:** [test_migrations_and_models.py](file:///d:/ledgerlens/backend/tests/test_migrations_and_models.py#L31-L61) passes full `downgrade("base")` -> `upgrade("head")` roundtrip on PostgreSQL.

- `[x]` **Environment configuration**
  - **Details:** `pydantic-settings` `Settings` loads root/backend `.env`, validates numeric ranges, restricts CORS origins without `*` wildcards, and provides `.env.example` templates.
  - **Code:** [config.py](file:///d:/ledgerlens/backend/app/core/config.py#L29-L119), [cors.py](file:///d:/ledgerlens/backend/app/core/cors.py#L11-L19).
  - **Evidence:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L58-L76), [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py#L334-L337).

- `[x]` **Secret handling**
  - **Details:** `.gitignore` ignores `.env`/`.env.*`; `Settings` strips placeholder keys; `resolve_document_file()` enforces `upload_dir` containment; `test_postgres_connection.py` redacts DSN credentials; no secrets leaked in API errors or frontend `VITE_*` variables.
  - **Code:** [config.py](file:///d:/ledgerlens/backend/app/core/config.py#L71-L79), [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L251-L264), [test_postgres_connection.py](file:///d:/ledgerlens/backend/scripts/test_postgres_connection.py#L25-L30).
  - **Evidence:** Verified by code inspection and [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py#L145-L153).

- `[ ]` **Authentication**
  - **Details:** Not implemented. Zero authentication middleware, login endpoints, JWT/session handling, or API-key auth exists.

- `[ ]` **Authorization**
  - **Details:** Not implemented. Zero RBAC, multi-tenant organization scoping, or reviewer identity verification (`reviewer_name` is an unauthenticated free-text string).

- `[~]` **Logging**
  - **Details:** Standard Python `logging` (`logger.warning`/`logger.exception`) in `processor.py`, `exceptions.py`, and `document_service.py`, plus `start-dev.ps1` pane separation.
  - **Remaining work:** No structured JSON log formatter, correlation/request IDs, log-level env var, or audit log shipping.

- `[~]` **Deployment**
  - **Details:** Windows dev orchestration script [start-dev.ps1](file:///d:/ledgerlens/start-dev.ps1) (`-Mode Split|Separate|DryRun`) and Neon PostgreSQL DSN support exist.
  - **Remaining work:** No `Dockerfile`, `docker-compose.yml`, CI/CD pipeline (`.github/workflows`), cloud deployment manifests, or production process/TLS config exist.

- `[~]` **External service dependencies**
  - **Details:** Depends on PostgreSQL (local or Neon), Google Gemini API (`GEMINI_API_KEY`), and `RapidOCR` ONNX model weights.
  - **Remaining work:** Live Neon DB and Gemini API smoke tests exist as scripts (`backend/scripts/`) but were not executed in this audit; `RapidOCR` requires first-run model download unless cached locally.

- `[~]` **Operational reliability**
  - **Details:** Transactional DB locking (`with_for_update`), idempotent linking/reconciliation, `429/503` backoff, `/health/ready` table checks.
  - **Remaining work:** `BackgroundTasks` in `documents.py` runs in-process without a durable queue—if Uvicorn restarts mid-job, documents remain stuck in `"queued"` or `"processing"` and `queue_document_processing()` rejects retries with `409`; no HTTP rate limiting or image decompression-bomb limits.

---

### J. Testing, Data & Evaluation

- `[x]` **Unit tests**
  - **Details:** Covers document processing, classification, typed extraction, record linking, reconciliation, balance math, PDF rendering, and all forecasting modules.
  - **Code:** [backend/tests/](file:///d:/ledgerlens/backend/tests/).
  - **Evidence:** All **80/80** pytest cases passed in `22.54s` during this audit (note: LLM extraction tests validate schemas/guards against mocked responses, not live Gemini output).

- `[x]` **Integration tests**
  - **Details:** [test_end_to_end_pipeline.py](file:///d:/ledgerlens/backend/tests/test_end_to_end_pipeline.py) and [test_migrations_and_models.py](file:///d:/ledgerlens/backend/tests/test_migrations_and_models.py) validate multi-stage pipeline and Alembic/PostgreSQL constraint behavior.

- `[x]` **API tests**
  - **Details:** [test_api_workflow.py](file:///d:/ledgerlens/backend/tests/test_api_workflow.py), [test_reporting.py](file:///d:/ledgerlens/backend/tests/test_reporting.py), and [test_classification_and_typed_extraction.py](file:///d:/ledgerlens/backend/tests/test_classification_and_typed_extraction.py#L330-L425) exercise the full FastAPI router against isolated `pgserver` PostgreSQL.

- `[x]` **Offline tests**
  - **Details:** Complete 80-test pytest suite runs with zero network/API credentials via `MockGeminiClient`, local `RapidOCR`, and `pgserver`.

- `[!]` **Live integration smoke tests**
  - **Details:** [test_postgres_connection.py](file:///d:/ledgerlens/backend/scripts/test_postgres_connection.py) and [test_gemini_extraction.py](file:///d:/ledgerlens/backend/scripts/test_gemini_extraction.py) exist and are documented in `README.md`.
  - **Remaining work:** Not executed against live Neon/Gemini during this audit; `README.md` reports earlier passes from `2026-12-09`/initial commits.

- `[x]` **Synthetic fixtures**
  - **Details:** 13 PDF/PNG fixtures and generator [builders.py](file:///d:/ledgerlens/backend/tests/fixtures/builders.py) covering canonical `LL-DEMO-001`, multi-row bank statement, payment advice, delivery note, scanned PNG/PDF, poor scan, ambiguous PO/INV, and unknown HR memo.

- `[~]` **Canonical sample data**
  - **Details:** `sample_data/expected_outputs/` (`source_truth.json`, `expected_extraction.json`, `expected_reconciliation.json`, `invoices.json`, `payments.json`, `allocations.json`) and 33 `LL-SYNTH-002-INR` PNG/JPG/PDF docs exist in `sample_data/image_documents/` and `sample_data/source_documents/` (plus POs, DCs, USD variants, and `CN-2026-017`).
  - **Remaining work:** [manifest.csv](file:///d:/ledgerlens/sample_data/manifest.csv) is empty (header only); [README.md](file:///d:/ledgerlens/README.md#L163-L171) still inaccurately claims `sample_data/source_documents/` only has `.gitkeep` placeholders; `expected_extraction.json` omits `GRN-2026-088` currency.

- `[x]` **Data quality checks**
  - **Details:** [profile_dataset.py](file:///d:/ledgerlens/data/evaluation/forecasting/profile_dataset.py), [profile_summary.json](file:///d:/ledgerlens/data/evaluation/forecasting/profile_summary.json), [data_quality_report.md](file:///d:/ledgerlens/data/evaluation/forecasting/data_quality_report.md), and [validate_image_documents_ocr.py](file:///d:/ledgerlens/sample_data/scripts/validate_image_documents_ocr.py) check checksums, duplicates, date formats, and OCR token presence.

- `[~]` **Evaluation datasets**
  - **Details:** HighRadius `sample_data/dataset.csv` (`50,000` rows) and `LL-SYNTH-002-INR` (`20` invoices, `19` transactions, `33` images/PDFs).
  - **Remaining work:** `dataset.csv` has `UNVERIFIED` licence, artificial `2020-02-27` open/closed split, and no payment/allocation records; `LL-SYNTH-002-INR` has no automated end-to-end Gemini+API evaluation script verifying precision/recall against `expected_outputs/allocations.json`.

- `[x]` **Reproducibility**
  - **Details:** Deterministic pytest runs, pinned `seed=42` clustered bootstrap, SHA-256 dataset verification, and [run_phase2_1_baseline_eval.py](file:///d:/ledgerlens/data/evaluation/forecasting/run_phase2_1_baseline_eval.py) regenerating `baseline_eval_report.json` and `baseline_eval_summary.md`.
  - **Evidence:** `test_preparation.py`, `test_evaluation_harness.py`, `test_snapshot_and_audit.py` assert deterministic equality across repeated runs.

- `[~]` **Regression coverage**
  - **Details:** Strong backend regression suite (`80` tests) covering TC-01..TC-12, schema constraints, classification isolation, reporting, and forecasting invariants.
  - **Remaining work:** **Zero** frontend unit/component/E2E tests (missed the split-payment `Map` bug and `corrected_fields` mismatch); no automated API regression test ingesting the full `LL-SYNTH-002-INR` (`INV-2601`..`INV-2620`) multi-invoice scenario.

- `[x]` **Known limitations**
  - **Details:** Well-documented in `evaluation_audit.md`, `gap_analysis.md`, `dataset_card.md`, `schema_mapping.md`, and `DOCUMENT_AI_INTERFACE.md` (with minor stale docs in root `README.md`).

---

## 4. Implemented AI Capabilities vs. Non-AI Capabilities

| Capability | Category | Implementation Status | Actual Mechanism |
|---|---|---|---|
| **OCR on scanned PDFs & PNG/JPEG** | **AI (Local ONNX Computer Vision)** | Implemented & Verified | `RapidOCR` + `onnxruntime` via `RapidOcrEngine` ([processor.py](file:///d:/ledgerlens/backend/app/services/document_processing/processor.py)) |
| **Document Classification** | **Generative AI (LLM)** | Partially Implemented / Live Unverified | `google-genai` `GeminiStructuredClient` + `GeminiClassificationPayload` ([classifier.py](file:///d:/ledgerlens/backend/app/services/extraction/classifier.py)); mocked in pytest |
| **Structured Document Extraction** | **Generative AI (LLM)** | Partially Implemented / Live Unverified | `google-genai` typed `Gemini*Payload` schemas ([extractor.py](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py)); mocked in pytest |
| **Digital PDF Text Extraction** | **Deterministic Non-AI** | Implemented & Verified | `pypdf.PdfReader` + `pypdfium2` page rendering |
| **Anti-Hallucination & Schema Guards** | **Deterministic Non-AI** | Implemented & Verified | Regex/Decimal substring checks (`_token_present_in_source`, `_decimal_token_present`), Pydantic discriminated union |
| **Party Normalization & Fuzzy Matching** | **Deterministic Lexical/String** | Implemented & Verified | Legal suffix stripping + `rapidfuzz` `token_sort_ratio` / `token_set_ratio` ([party_matching.py](file:///d:/ledgerlens/backend/app/services/record_linking/party_matching.py)) |
| **PO / GRN / Delivery / Invoice Linking** | **Deterministic Rule Scoring** | Implemented & Verified | Weighted rules on reference numbers, parties, totals, quantities, dates ([linker.py](file:///d:/ledgerlens/backend/app/services/record_linking/linker.py)) |
| **Payment Reconciliation & Balances** | **Deterministic Rule + `Decimal` Math** | Implemented & Verified | 9-guard exact-ref auto-confirm, regex split parsing, `Decimal` caps ([matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py), [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py)) |
| **Timeline, Discrepancies & PDF Report** | **Deterministic SQL + ReportLab** | Implemented & Verified | SQLAlchemy queries + ReportLab Platypus PDF ([interface.py](file:///d:/ledgerlens/backend/app/services/reporting/interface.py), [pdf_generator.py](file:///d:/ledgerlens/backend/app/services/reporting/pdf_generator.py)) |
| **Payment Timing & Collection Forecasting** | **Deterministic Statistical (Non-ML/Non-AI)** | Implemented Offline Only | Empirical medians, Empirical Bayes shrinkage, aging buckets, Kaplan-Meier & delayed-entry KM ([forecasting/](file:///d:/ledgerlens/backend/app/services/forecasting/)) |
| **Embeddings / AI Investigation / NL Query / AI Explanations** | **AI / ML** | **Not Implemented** | Absent from codebase |

---

## 5. Implemented Statistical and Forecasting Capabilities

All implemented forecasting components reside in [backend/app/services/forecasting/](file:///d:/ledgerlens/backend/app/services/forecasting/) and are **strictly statistical** (no ML/GBDT/neural or LLM components):

1. **Data Pipeline & Causal Feature Store:** `prepare_highradius_dataset()` ingests `sample_data/dataset.csv` (`50,000` -> `48,839` deduplicated rows: `39,152` cleared `RV`, `9,681` open `RV`, `6` `X2`). `PointInTimeFeatureStore` computes causal features scoped by `(businessId, customerId, currency)` and `(businessId, currency)` without leaking future `actualClearDate` or reading `isOpen`.
2. **Invoice-Level Rolling-Origin Delay Models (`baselines.py`, `evaluation.py`):**
   - `DueDateBaseline` (zero-delay + empirical CDF)
   - `PortfolioMedianDelayBaseline` (scoped portfolio quantiles + CDF)
   - `CustomerHistoricalMedianDelayBaseline` (causal customer median + portfolio fallback)
   - `EmpiricalBayesDelayBaseline` (shrinkage `n / (n + 5.0)` toward portfolio median)
   - *Evaluated on `15,442` cleared RV test invoices across 3 folds (`baseline_eval_summary.md`):* `EmpiricalBayesDelayBaseline` achieves `MAE = 2.847d`, `MedAE = 1.003d`, conditional 7d ROC-AUC `0.8655` (`0.9225` at 30d).
3. **Portfolio-Level Snapshot Survival Models (`snapshot.py`):**
   - `HistoricalPortfolioClearanceRateBaseline` (scoped historical horizon base rate)
   - `OutstandingInvoiceAgingBaseline` (6 aging buckets + scoped prior)
   - `HistoricalCustomerClearanceBaseline` (legacy cleared-only customer estimator)
   - `CensoringAwareCustomerClearanceBaseline` (common-entry Kaplan-Meier with right-censored unpaid rows)
   - `DelayedEntryCustomerClearanceBaseline` (left-truncated delayed-entry Kaplan-Meier enforcing `postingDate - dueDate <= t <= exitTime`, `min_customer_cleared=3`, `min_risk_at_cutoff=2`, `shrinkage_k=5.0`)
   - *Evaluated on `8,802` observations (`8,461` unique invoices) across 6 valid pre-split snapshots (`2019-06-30`..`2020-02-26`):* `DelayedEntryCustomerClearanceBaseline` achieves `7d` Brier `0.0879`, LogLoss `0.2817`, ROC-AUC `0.9472 [0.9431, 0.9516]`, ECE `0.0138 [0.0114, 0.0217]`.
4. **Statistical Boundaries:** Metrics on HighRadius CSV measure clearing timing **within the pre-`2020-02-27` cleared partition** and do **not** estimate unconditional credit-default risk or collection dollar amounts (`total_open_amount` semantics remain unresolved).

---

## 6. Missing and Partially Implemented Features

### Completely Missing (`[ ]` — 13 items)
- **NetworkX Relationship Graph & Traversal (`D.1`, `D.8`):** `networkx` dependency is unused; no `services/graph/` module or graph traversal API exists.
- **Customer-Level Receivables Aggregation & UI (`E.7`, `H.6`):** No per-customer balance, aging, or payment-pattern summary in backend or frontend.
- **Forecast Visualizations (`H.8`):** No forecasting UI or API endpoints expose Phase 2.1 predictions.
- **Authentication & Authorization (`I.8`, `I.9`):** No login, session/JWT, RBAC, or tenant isolation.
- **Semantic Matching, Embeddings, AI Reconciliation, AI Investigation, NL Querying, AI Explanations (`C.7`, `G.6`–`G.10`):** Zero semantic vector or generative investigation/explanation features exist.

### Partially Implemented / Blocked (`[~]` / `[!]` / `[B]` — 49 items; highest-impact gaps)
- **Split-payment UI & manual allocation (`C.10`, `C.11`, `H.4`, `H.5`):** Backend handles 1-to-N split payments, but frontend `Map(payment_id -> match)` drops earlier legs; no manual match creation/split UI or API.
- **Forecasting production & amount integration (`F.13`, `F.14`, `F.21`, `F.22`):** Offline statistical models only; blocked on verified original invoice amounts and `payment_matches` event streams for amount forecasting.
- **Live Gemini & Multimodal Document Understanding (`A.2`, `A.10`, `G.1`, `G.3`–`G.5`, `G.15`):** Live Gemini API calls were not verified in this audit; Gemini only receives OCR text (not image/PDF bytes), lacks secondary model fallback, and lacks `credit_note`/`contract` schemas.
- **UI–Backend Parity & Multi-Invoice Exploration (`H.1`, `H.3`, `H.7`, `H.9`, `H.11`, `H.13`):** `corrected_fields`/`confidence_scores` never populated by backend; `RelationshipExplorer` shows only 1 chain; `ReportsAuditTrail` PDF/breakdown targets only the first invoice; `BankTransactions` hardcodes `'INR'`; `WorkspaceSettings` toggles are local-only; `BankTransaction` / `unknown` docs cannot be edited or reclassified; no frontend tests.
- **Discrepancy & Operational Lifecycle (`C.13`, `C.15`, `D.5`, `I.10`–`I.13`):** Rejecting a sole match closes `ambiguous_relationship` without opening `unmatched_payment`; no `PATCH /discrepancies/{id}` resolve/dismiss route; `BackgroundTasks` drops in-flight jobs on restart; no Dockerfile/CI.

---

## 7. Cross-Module Dependencies

```text
[A. OCR & Gemini Extraction]
        │  (produces NormalizedFinancialRecord / NormalizedBankTransaction; null currency blocks readiness)
        ▼
[B. PostgreSQL Persistence & Party Normalization]
        │  (provides persisted UUIDs, SHA-256 & UTR dedup, original_extraction)
        ├──────────────────────────────┐
        ▼                              ▼
[C. Record Linking]           [C. Payment Reconciliation]
  (po_to_invoice, po_to_grn,     (exact-ref 9 guards, fuzzy, split;
   invoice_to_delivery)           transactional approve/reject)
        │                              │
        └──────────────┬───────────────┘
                       ▼
[D/E. Lineage, Discrepancies, Balances & PDF Reporting]
  (depends on persisted links + verified payment_matches;
   pending/rejected MUST NOT enter confirmed_paid)
                       │
        ┌──────────────┴──────────────┐
        ▼                             ▼
[F. Phase 2.2+ Forecasting]   [H. React Frontend]
  (BLOCKED until verified       (depends on B/C/D/E APIs;
   original amounts +            currently breaks on split legs,
   payment_matches events        missing customer/forecast APIs,
   replace HighRadius CSV)       and N+1 bank-tx/audit fetches)
```

Key broken/missing dependency chains:
1. **Forecasting -> Live Ledger (`F` <- `B`, `C`, `E`):** `AmountForecastingInterface` cannot function on `sample_data/dataset.csv` because `total_open_amount` is unresolved and `bank_transactions`/`payment_matches` do not exist in the CSV; conversely, LedgerLens's PostgreSQL tables are not yet fed into `forecasting/`.
2. **Frontend Split-Payment Review -> Backend Reconciliation (`H.4` <- `C.10`):** Backend emits multiple `PaymentMatch` rows per `payment_id`, but `ReconciliationWorkspace.tsx` and `BankTransactions.tsx` flatten matches into a 1:1 `Map` keyed by `payment_id`, breaking split-payment review end to end.
3. **Frontend Field Badges -> Backend Extraction (`H.3` <- `A.11`, `A.15`):** `ExtractionReview.tsx` expects `corrected_fields` and `confidence_scores` in `extraction_data`, which backend `extractor.py` does not emit.
4. **Graph Investigation -> NetworkX (`D.1`, `D.8`, `H.9` <- `B`, `C`):** `RelationshipExplorer.tsx` attempts to visualize the full transaction graph without a backend graph service, leading to hardcoded single-chain rendering and guessed PO edges.

---

## 8. Critical Bugs and Technical Risks

| Severity | Issue | Location | Impact |
|---|---|---|---|
| **High** | **Split-payment legs dropped in UI** | [ReconciliationWorkspace.tsx:112](file:///d:/ledgerlens/frontend/src/pages/ReconciliationWorkspace.tsx#L112), [BankTransactions.tsx:72](file:///d:/ledgerlens/frontend/src/pages/BankTransactions.tsx#L72) | `new Map(matches.map(m => [m.payment_id, m]))` overwrites earlier `PaymentMatch` rows when one payment splits across multiple invoices, hiding legs from human approval. |
| **High** | **Rejection prematurely closes payment discrepancy** | [reconciliation_service.py:431-453](file:///d:/ledgerlens/backend/app/services/orchestration/reconciliation_service.py#L431-L453), [matcher.py:540-542](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py#L540-L542) | Rejecting a single candidate match marks `ambiguous_relationship` `"resolved"`, and re-running reconciliation skips rejected pairs without emitting `unmatched_payment` — leaving an unreconciled bank credit with zero open discrepancies. |
| **High** | **In-process `BackgroundTasks` orphans jobs on restart** | [documents.py:179](file:///d:/ledgerlens/backend/app/api/routes/documents.py#L179), [document_service.py:275-279](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py#L275-L279) | Server restart during `"queued"`/`"processing"` leaves documents permanently stuck; retrying `/process` returns `409 Conflict`. |
| **Medium** | **Hardcoded `'INR'` & single-invoice UI assumptions** | [BankTransactions.tsx:167-220](file:///d:/ledgerlens/frontend/src/pages/BankTransactions.tsx#L167-L220), [RelationshipExplorer.tsx:86-89](file:///d:/ledgerlens/frontend/src/pages/RelationshipExplorer.tsx#L86-L89), [ReportsAuditTrail.tsx:74](file:///d:/ledgerlens/frontend/src/pages/ReportsAuditTrail.tsx#L74) | Mislabels USD/multi-currency bank totals as `INR`; 3D graph and PDF report button only inspect the first record instead of user-selected invoices/chains. |
| **Medium** | **`RelationshipExplorer` draws unpersisted edges** | [RelationshipExplorer.tsx:167-188](file:///d:/ledgerlens/frontend/src/pages/RelationshipExplorer.tsx#L167-L188) | Draws `po -> grn` and `po -> inv` edges whenever both records exist, even if no `TransactionLink` row exists. |
| **Medium** | **Frontend/Backend `extraction_data` contract drift** | [ExtractionReview.tsx:288-294](file:///d:/ledgerlens/frontend/src/pages/ExtractionReview.tsx#L288-L294), [extractor.py:1355-1406](file:///d:/ledgerlens/backend/app/services/extraction/extractor.py#L1355-L1406) | UI checks `corrected_fields` & `confidence_scores`; backend writes `corrections` & `original_extraction` (and omits `line_items` from `original_extraction` in `record_service.py`). |
| **Medium** | **Mocked LLM in all automated tests** | [conftest.py:38](file:///d:/ledgerlens/backend/tests/conftest.py#L38), [test_extraction.py](file:///d:/ledgerlens/backend/tests/test_extraction.py) | 80/80 pytest tests pass with `MockGeminiClient`; real Gemini prompt compliance on the 33 `LL-SYNTH-002-INR` documents is unverified automatically. |
| **Medium** | **Zero auth / RBAC on financial & file APIs** | [router.py](file:///d:/ledgerlens/backend/app/api/router.py) | All upload, file download, field edit, reconciliation, and approval endpoints are unauthenticated. |
| **Low** | **Stale documentation & empty `manifest.csv`** | [README.md:163](file:///d:/ledgerlens/README.md#L163), [sample_data/manifest.csv](file:///d:/ledgerlens/sample_data/manifest.csv) | `README.md` and `DOCUMENT_AI_INTERFACE.md` still state `sample_data/source_documents/` only has `.gitkeep` placeholders despite 33+ generated files now existing. |

---

## 9. Data and External Dependency Blockers

1. **Google Gemini API (`GEMINI_API_KEY`) & Network:** Required for live document classification and structured extraction (`GeminiStructuredClient`); offline tests bypass this via `MockGeminiClient`.
2. **PostgreSQL (Local or Neon `DATABASE_URL`):** Required at runtime; `pgserver` enables isolated test runs, while live Neon connectivity was not re-tested during this audit.
3. **RapidOCR ONNX Weights:** Downloaded/cached locally on first OCR run if not pre-baked into deployment images.
4. **HighRadius CSV (`sample_data/dataset.csv`) Semantic & Legal Blockers:**
   - **Licence `UNVERIFIED`:** Cannot be redistributed or used in commercial/production models.
   - **Unresolved `total_open_amount` & Missing Payment Events:** Blocks collection-amount forecasting (`AmountForecastingRestrictedError`) and cash-application evaluation until bridged to LedgerLens's verified `financial_records` + `bank_transactions` + `payment_matches` ledger.
   - **`2020-02-27` Split Artifact:** Prevents estimating unconditional credit-default rates.
5. **Credit Note Support:** `sample_data/source_documents/credit_notes/CN-2026-017.pdf` exists in the dataset, but `credit_note` is unsupported in `DOCUMENT_TYPES`, `RECORD_TYPES`, `classifier.py`, and reconciliation balances.

---

## 10. Recommended Implementation Priorities

1. **P0 — Fix Critical Frontend & Reconciliation Correctness Bugs:**
   - Key `ReconciliationWorkspace.tsx` and `BankTransactions.tsx` by `match.id` (supporting 1-to-N split legs per `payment_id`); fix `verify_payment_match` + `matcher.py` so rejecting a candidate match emits/keeps `unmatched_payment` open.
   - Fix `BankTransactions.tsx` currency formatting (no hardcoded `'INR'`), sync `corrected_fields` / `line_items` provenance between backend and `ExtractionReview.tsx`, and allow selecting any invoice in `ReportsAuditTrail.tsx` / `OverviewDashboard.tsx`.
2. **P0 — Verify Live Gemini & Multi-Invoice Dataset End-to-End:**
   - Run `test_gemini_extraction.py --all-types` and add an evaluation harness against `LL-SYNTH-002-INR` (`INV-2601`..`INV-2620`, `expected_outputs/allocations.json`), adding `credit_note` handling if in scope.
3. **P1 — Wire Missing MVP+ Operational Endpoints & Frontend Parity:**
   - Add `GET /api/v1/bank-transactions` (eliminating N+1 `getExtraction` calls), `PATCH /api/v1/discrepancies/{id}` (resolve/dismiss), manual match allocation/editing, and stale-job recovery on backend startup for orphaned `"queued"`/`"processing"` documents.
4. **P1 — Implement NetworkX Graph Service & Customer Receivables Views:**
   - Build `backend/app/services/graph/` using `networkx` over persisted UUIDs (`GET /api/v1/graph/invoices/{id}` or `/graph/portfolio`) and update `RelationshipExplorer.tsx` to let users select any invoice chain and render only persisted edges.
   - Add customer-level receivables & payment-behavior endpoint (`GET /api/v1/customers/summary`) + UI page.
5. **P2 — Integrate Forecasting & Production Readiness (Auth, Tests, Deployment):**
   - Connect `DelayedEntryCustomerClearanceBaseline` / `EmpiricalBayesDelayBaseline` to live PostgreSQL `FinancialRecord` + `PaymentMatch` data and expose forecast API + UI charts.
   - Add Vitest/Playwright frontend tests, JWT/session auth + RBAC, and `Dockerfile`/`docker-compose.yml` + CI workflow.

---

## 11. Suggested Next Development Phase

**Phase 2.2 — Multi-Invoice Integration, Graph & Live Forecasting Activation:**
1. **Hardening & Parity Sprint:** Fix the 5 high/medium bugs above (split-payment UI `Map`, rejected-match discrepancy state, N+1 bank-transaction/audit endpoints, `BankTransactions` currency display, and startup recovery for orphaned `BackgroundTasks`), plus add frontend Playwright/Vitest coverage.
2. **Graph & Customer Intelligence Sprint:** Implement `backend/app/services/graph/` (NetworkX), multi-chain `RelationshipExplorer`, customer receivables/aging endpoints, and live `LL-SYNTH-002-INR` Gemini + reconciliation accuracy benchmarking.
3. **Forecasting Adapter & Deployment Sprint:** Build a PostgreSQL-to-`ForecastingInvoiceRecord` / `VerifiedInvoiceAmountInput` adapter so Phase 2.1 statistical timing/collection predictors run on verified LedgerLens invoices, add a `/api/v1/forecasting/*` route + dashboard visualizations, and add auth + Docker/CI.

---

## 12. Final Assessment of MVP Readiness

- **Hackathon P0 MVP Backend (Canonical `LL-DEMO-001` Flow):** **Ready / Verified** (against `MockGeminiClient` and `pgserver` PostgreSQL; **80/80** backend tests pass; live Gemini smoke test script exists and should be run right before live demo).
- **Hackathon P0 MVP Frontend:** **Demo-Ready in Single-Invoice Flow with Caveats** (`tsc` and `oxlint` pass with 0 errors; works cleanly on `LL-DEMO-001` in mock or API mode, but lacks automated UI tests and has defects on multi-invoice portfolios, multi-currency bank views, and 1-to-N split-payment legs).
- **Production / Full Platform Readiness:** **Not Ready.** Requires fixing the split-payment UI and rejected-match discrepancy bugs, adding authentication/authorization, replacing in-process `BackgroundTasks` with durable job recovery, implementing NetworkX graph & customer receivables views, and wiring the offline statistical forecasting module to live PostgreSQL data.
