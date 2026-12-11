# LedgerLens - Shared Data Schema

**Contract Status:** Agreed MVP Baseline (`v1.0-mvp`, Frozen 2026-12-09)  
**Change Policy:** Future changes must be proposed and coordinated across all four work packages rather than independently modifying this contract.

This document defines the shared data representation used by the FastAPI backend, extraction/reconciliation modules, frontend and reporting/QA work. All members must use these names and meanings. Any change must be agreed and reflected in the API contract.

## 1. General conventions

- Database: PostgreSQL.
- Internal IDs: UUID.
- Money: PostgreSQL `NUMERIC(14,2)` and Python `Decimal`; never use float for arithmetic.
- Currency: ISO-style three-letter code such as `INR`.
- Dates: `DATE` when the source gives a date; timestamps use timezone-aware `TIMESTAMPTZ`.
- JSON: JSONB for document-specific extraction payloads and evidence metadata.
- Source traceability: every extracted record and payment must point to its source document.
- Status values are controlled strings/enums; do not invent new spelling variants.

## 2. Entity relationships

```text
parties
  +-- financial_records (buyer_party_id / seller_party_id)
  +-- bank_transactions (sender / receiver names retained as extracted text)

documents
  +-- financial_records
  +-- bank_transactions

financial_records
  +-- transaction_links (source and target records)
  +-- payment_matches (invoice side)

bank_transactions
  +-- payment_matches (payment side)

payment_matches
  +-- verification_events

documents / financial_records / bank_transactions
  +-- discrepancies (optional related entity references)
```

`parties` stores normalized business entities. `documents` stores original uploaded files and processing state. `financial_records` stores extracted PO, invoice, GRN and delivery-note data. `bank_transactions` stores individual transactions extracted from statements. `payment_matches` stores candidate/confirmed allocations between a bank transaction and an invoice.

## 3. Tables

### 3.1 `parties`

- ``id`` (UUID; required) - Internal party ID
- ``legal_name`` (VARCHAR(255); required) - Name as shown in source records
- ``normalized_name`` (VARCHAR(255); required) - Normalized name for matching
- ``tax_identifier`` (VARCHAR(50); optional) - Synthetic GSTIN or other identifier, if present
- ``created_at`` (TIMESTAMPTZ; required) - Creation time


Do not fabricate real tax identifiers. Demo identifiers must be clearly synthetic or omitted.

### 3.2 `documents`

- ``id`` (UUID; required) - Internal document ID
- ``original_filename`` (VARCHAR(255); required) - Uploaded filename
- ``storage_path`` (TEXT; required) - Local/cloud storage reference; never expose server filesystem paths to the browser
- ``mime_type`` (VARCHAR(100); required) - Detected MIME type
- ``file_size_bytes`` (BIGINT; required) - File size
- ``sha256_checksum`` (CHAR(64); required) - Duplicate-file detection checksum
- ``document_type`` (VARCHAR(40); required) - PO, invoice, GRN, statement, etc.
- ``processing_status`` (VARCHAR(30); required) - Upload and processing state
- ``error_message`` (TEXT; optional) - Safe failure description
- ``uploaded_at`` (TIMESTAMPTZ; required) - Upload time
- ``processed_at`` (TIMESTAMPTZ; optional) - Successful or terminal processing time


Allowed `document_type` values:

`purchase_order`, `invoice`, `grn`, `bank_statement`, `delivery_note`, `payment_receipt`, `contract`, `other`.

Allowed `processing_status` values:

`uploaded`, `queued`, `processing`, `processed`, `failed`.

The checksum should be indexed and used to warn about duplicate uploads. A duplicate file must not silently create duplicate payments.

### 3.3 `financial_records`

One row represents one extracted business record. A document may produce one or more records.

- ``id`` (UUID; required) - Internal record ID
- ``document_id`` (UUID FK; required) - Original source document
- ``record_type`` (VARCHAR(40); required) - `purchase_order`, `invoice`, `grn`, `delivery_note`
- ``record_number`` (VARCHAR(100); optional) - PO/invoice/GRN reference
- ``buyer_party_id`` (UUID FK; optional) - Buyer, if extracted
- ``seller_party_id`` (UUID FK; optional) - Seller, if extracted
- ``issue_date`` (DATE; optional) - Document date
- ``due_date`` (DATE; optional) - Invoice due date
- ``currency`` (CHAR(3); optional during initial extraction if absent/unreadable; required before persisting as reconciliation-ready) - Currency code
- ``total_amount`` (NUMERIC(14,2); optional) - Document total; nullable if unreadable
- ``extraction_status`` (VARCHAR(30); required) - `extracted`, `needs_review`, `verified`, `failed`
- ``extraction_data`` (JSONB; required) - Full normalized document-specific fields (e.g. `purchase_order_reference`, `accepted_quantity`, `line_items`, and preserved original extracted values if corrected)
- ``field_evidence`` (JSONB; optional) - Per-field source references (`field`, `page`, optional `row`, `text`, optional `region`) where available
- ``created_at`` (TIMESTAMPTZ; required) - Creation time
- ``updated_at`` (TIMESTAMPTZ; required) - Last update


Do not use `0` to represent an unknown amount or invent a missing `currency`. Use `NULL` and set `extraction_status = 'needs_review'` (with a reason) when required fields are absent or unreadable; a record with `currency IS NULL` must not enter payment reconciliation until resolved. Preserve original extracted text/values and `field_evidence` separately when users correct extracted fields.

### 3.4 `bank_transactions`

One row represents one statement transaction or separately uploaded payment receipt.

- ``id`` (UUID; required) - Internal payment/transaction ID
- ``document_id`` (UUID FK; required) - Statement or receipt source
- ``external_reference`` (VARCHAR(120); optional) - UTR/bank transaction reference used primarily for transaction identification and duplicate prevention (not as the invoice-reference field)
- ``transaction_date`` (DATE; optional) - Bank transaction date
- ``amount`` (NUMERIC(14,2); required) - Transaction amount, positive magnitude
- ``currency`` (CHAR(3); required) - Currency code
- ``direction`` (VARCHAR(10); required) - `credit`, `debit`, `unknown`
- ``sender_name`` (VARCHAR(255); optional) - Extracted sender/payer
- ``receiver_name`` (VARCHAR(255); optional) - Extracted receiver/payee
- ``reference_text`` (TEXT; optional) - Narration/memo/reference as printed; primary text searched for invoice references
- ``source_row_number`` (INTEGER; optional) - Statement row/page locator
- ``created_at`` (TIMESTAMPTZ; required) - Creation time


For receivables, incoming funds to the seller's account are normally `credit`. Confirm account perspective before interpreting direction.

### 3.5 `transaction_links`

Stores relationships between financial records, such as PO-to-invoice or PO-to-GRN.

- ``id`` (UUID; required) - Link ID
- ``source_record_id`` (UUID FK; required) - First record
- ``target_record_id`` (UUID FK; required) - Related record
- ``relationship_type`` (VARCHAR(40); required) - `po_to_invoice`, `po_to_grn`, `invoice_to_delivery`
- ``confidence_score`` (NUMERIC(5,4); optional) - Candidate score from 0 to 1
- ``status`` (VARCHAR(20); required) - `suggested`, `pending_review`, `confirmed`, `rejected`
- ``match_reasons`` (JSONB; optional) - Reasons/evidence for the proposed link
- ``created_at`` (TIMESTAMPTZ; required) - Creation time
- ``updated_at`` (TIMESTAMPTZ; required) - Last update


Prevent duplicate active links for the same pair and relationship type. Validate that source and target record types make sense for the relationship. Do not introduce a direct `grn_to_invoice` or `invoice_to_grn` relationship type; represent indirect GRN-to-invoice relationships through the shared Purchase Order (`po_to_grn` and `po_to_invoice`).

### 3.6 `payment_matches`

Stores a proposed or confirmed allocation of a bank transaction to an invoice. Multiple rows may reference one payment to support allocation across invoices. Multiple payments may reference one invoice.

- ``id`` (UUID; required) - Match ID
- ``payment_id`` (UUID FK; required) - `bank_transactions.id`
- ``invoice_record_id`` (UUID FK; required) - Invoice `financial_records.id`
- ``allocated_amount`` (NUMERIC(14,2); required) - Amount proposed/confirmed for this invoice
- ``confidence_score`` (NUMERIC(5,4); optional) - Candidate score from 0 to 1
- ``match_status`` (VARCHAR(20); required) - `pending_review`, `confirmed`, `rejected`, `unmatched`
- ``match_reasons`` (JSONB; optional) - Candidate reasons such as reference, party, date and amount
- ``created_at`` (TIMESTAMPTZ; required) - Creation time
- ``updated_at`` (TIMESTAMPTZ; required) - Last update


Rules:

- `allocated_amount` must be greater than zero.
- The invoice reference must point to a record whose type is `invoice`.
- Sum of confirmed allocations for a payment cannot exceed that payment's amount.
- Sum of confirmed allocations for an invoice cannot exceed the invoice's payable total in the MVP.
- A pending or rejected match is not included in confirmed paid totals.
- Reconciliation reruns must update/reuse candidate matches rather than creating duplicate rows.
- Enforce allocation constraints in transactional service logic; database constraints should be added where they can safely express the rule.
- For one payment covering multiple invoices (split payment), generate candidates only when there is sufficient evidence; never distribute an amount equally or proportionally without evidence, and require `pending_review` if individual invoice allocation amounts are not explicit in the source evidence.

### 3.7 `verification_events`

Append-only history of human decisions.

- ``id`` (UUID; required) - Event ID
- ``payment_match_id`` (UUID FK; required) - Match being reviewed
- ``decision`` (VARCHAR(20); required) - `approved`, `rejected`
- ``reviewer_name`` (VARCHAR(120); optional) - Name/label; authentication is outside MVP
- ``notes`` (TEXT; optional) - Human explanation
- ``created_at`` (TIMESTAMPTZ; required) - Decision time


Do not overwrite the history of prior decisions. For the MVP, the current match status is kept on `payment_matches`, while every review action is recorded in `verification_events`.

### 3.8 `discrepancies`

- ``id`` (UUID; required) - Discrepancy ID
- ``related_record_id`` (UUID FK; optional) - Related financial record
- ``related_payment_id`` (UUID FK; optional) - Related bank transaction
- ``discrepancy_type`` (VARCHAR(40); required) - Controlled issue type
- ``description`` (TEXT; required) - Human-readable explanation
- ``severity`` (VARCHAR(20); required) - `low`, `medium`, `high`
- ``status`` (VARCHAR(20); required) - `open`, `resolved`, `dismissed`
- ``created_at`` (TIMESTAMPTZ; required) - Creation time
- ``resolved_at`` (TIMESTAMPTZ; optional) - Resolution time


Suggested discrepancy types: `unmatched_payment`, `missing_document`, `amount_mismatch`, `duplicate_document`, `ambiguous_relationship`, `over_allocation_attempt`.

## 4. Normalized extraction payload examples

### Invoice record

```json
{
  "record_type": "invoice",
  "record_number": "INV-1042",
  "buyer_name": "ABC Manufacturing Pvt Ltd",
  "seller_name": "XYZ Components Pvt Ltd",
  "issue_date": "2026-12-01",
  "due_date": "2026-12-31",
  "currency": "INR",
  "total_amount": "100000.00",
  "line_items": [
    {
      "description": "Industrial Control Module",
      "quantity": "100",
      "unit_price": "1000.00",
      "line_total": "100000.00"
    }
  ],
  "extraction_data": {
    "purchase_order_reference": "PO-2026-041"
  },
  "field_evidence": [
    {
      "field": "record_number",
      "page": 1,
      "row": null,
      "text": "Invoice No: INV-1042"
    }
  ]
}
```

### Payment candidate/result

```json
{
  "payment_id": "<bank-transaction-uuid>",
  "invoice_record_id": "<invoice-record-uuid>",
  "allocated_amount": "20000.00",
  "confidence_score": "0.6200",
  "match_status": "pending_review",
  "match_reasons": [
    "Payer name is consistent with the invoice buyer",
    "No invoice identifier appears in the bank reference"
  ]
}
```

The UUIDs above are placeholders. Use actual database UUIDs in the application.

## 5. Status lifecycle

### Document processing

`uploaded -> queued -> processing -> processed` or `failed`.

### Extraction review

`extracted`, `needs_review`, `verified`, `failed`.

### Transaction link

`suggested -> pending_review -> confirmed` or `rejected`.

### Payment match

`pending_review -> confirmed` or `rejected`; unmatched payments may remain `unmatched` until new data or a later reconciliation run.

Do not treat a high confidence score as a human approval unless the explicit exact-reference auto-confirm rule applies. Deterministic auto-confirmation is allowed only when ALL of the following hold:

1. Exact invoice `record_number` appears in the bank transaction's `reference_text`.
2. Transaction `direction` is `credit` from the seller's account perspective.
3. `currency` matches between payment and invoice.
4. Payer (`sender_name`) is compatible with the invoice buyer (`buyer_name`).
5. The payment is not duplicated or already allocated.
6. `allocated_amount` does not exceed available payment amount.
7. `allocated_amount` does not exceed remaining invoice payable balance.
8. There is no conflicting or ambiguous invoice reference.
9. The auto-confirm rule is enabled through configuration.

Any failed condition must result in `pending_review` or a discrepancy. For the demo scenario, `UTR-DEMO-AX9-001` passes all conditions and is confirmed, while `UTR-DEMO-AX9-002` remains `pending_review`.

## 6. Balance calculation definitions

For a given invoice:

- `confirmed_paid` = sum of `allocated_amount` for matches with `match_status = confirmed`.
- `pending_payment` = sum of `allocated_amount` for matches with `match_status = pending_review`.
- `confirmed_outstanding` = invoice payable total minus `confirmed_paid`.
- `projected_outstanding_if_pending_approved` = invoice payable total minus `confirmed_paid` minus `pending_payment`.

The projected amount is informational and must never be labelled confirmed outstanding. Validate that the calculation cannot become negative in the MVP; flag over-allocation instead.

## 7. Source evidence requirements

Every important extracted value or match should be traceable to:

- `document_id`;
- original filename;
- page number or statement row where available;
- field name or matched reference;
- extracted text snippet or source locator where available.

A link to a source record is preferable to copying long document text into the UI. Keep original files unchanged.

---

## 8. Phase 2.3 & Phase 2.4 Additive Tables (Migrations `0002`–`0004`)

In addition to the frozen MVP schema in Sections 1–7, migrations `0002`–`0004` add the following normalized PostgreSQL tables without breaking any MVP columns or contracts:

### Phase 2.3 (`0002` & `0003`) — Payment Events, Adjustments & Status History
- `payment_evidence_links`: Links supporting receipt/advice/statement documents (`supporting_document_id`) to canonical `bank_transactions` (`payment_id`) with `evidence_type`, `external_reference`, `reported_amount` (`NUMERIC(14,2)`), `currency` (`CHAR(3)`), `transaction_date`, and unique `(payment_id, supporting_document_id)`.
- `invoice_adjustments`: Stores `credit_note`, `debit_note`, `write_off`, `fee_waiver`, signed `fx_rounding`, and `recovery` entries against `financial_records` (`invoice_record_id`) with `effective_date` and `verification_status`.
- `invoice_status_history`: Append-only lifecycle state transitions for invoices (`status`, `effective_at`, `verification_status`, `reason`, optional `source_document_id`).

### Phase 2.4 (`0004`) — Receivables Cash-Inflow Forecasting Persistence
- `forecast_runs`: Immutable point-in-time run metadata (`idempotency_key` unique SHA-256, `snapshot_as_of`, `horizon_days` `1..365`, `scenario` in `conservative`/`expected`/`optimistic`, `model_name`, `model_version`, `data_sufficiency`, `uncertainty_calibrated`, currency-isolated `currency_summaries` `JSONB`, `model_metadata`, `assumptions`, `limitations`).
- `forecast_invoice_snapshots`: Immutable invoice-level point-in-time ledger reconstruction (`is_eligible`, `exclusion_reason`, `original_amount`, `net_collectible_amount`, `confirmed_paid`, `pending_payment`, `confirmed_outstanding`, `expected_collected_in_horizon`, `cumulative_probability_horizon` `NUMERIC(7,6)`, `probability_source`, `write_off_recovery_state`, `adjustment_summary`, `feature_metadata`), unique per `(forecast_run_id, invoice_record_id)`.
- `forecast_time_buckets`: Aggregated `daily`, `weekly`, and `monthly` projections strictly partitioned by `currency` (`bucket_start_date`, `bucket_end_date`, `bucket_label`, `expected_inflow`, `cumulative_expected_inflow`, `invoice_count`), unique per `(forecast_run_id, granularity, currency, bucket_start_date)`.
- `forecast_evaluations`: Historical point-in-time backtesting results across `(cutoff_date, observation_cutoff, horizon_days, currency, model_name)` tracking `evaluation_status` (`evaluated`, `insufficiently_observed`, `insufficient_history`), `actual_collected_amount`, `forecast_expected_amount`, `cash_collection_error`, `mae`, `wape`, `brier_score`, `interval_coverage`, and `metrics_detail` (`JSONB`).
