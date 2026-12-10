# LedgerLens Synthetic Dataset Card (`LL-SYNTH-002`)

## Overview

- **Dataset ID:** `LL-SYNTH-002`
- **Purpose:** Realistic multi-invoice synthetic dataset for validating LedgerLens document extraction, payment reconciliation, partial/split allocations, discrepancy detection, evidence reporting, and future Phase 2 Predictive Receivables Intelligence.
- **Relationship to `LL-DEMO-001`:** Complements the focal `INR` demo kit (`LL-DEMO-001` in `expected_outputs/source_truth.json`) without modifying or overwriting any canonical `LL-DEMO-001` files.
- **Privacy & Synthetic Guarantee:** Inspired structurally by a 19-column historical ERP receivables CSV (`dataset.csv`), using **100% fictional company names, customer IDs, addresses, tax identifiers, and bank references**. Zero real customer names or records were copied.

## Contents

- `source_documents/invoices/` — 20 unique commercial invoice PDFs (`INV-2601.pdf` through `INV-2620.pdf`) plus 1 intentional SHA-256 duplicate (`INV-2616-DUPLICATE.pdf`).
- `source_documents/bank_statements/` — 3 multi-row account statement PDFs (`BANK-STATEMENT-USD-2026-08_10.pdf`, `BANK-STATEMENT-USD-2026-11_12.pdf`, `BANK-STATEMENT-CAD-2026-07_12.pdf`) containing 19 incoming credit transactions.
- `source_documents/receipts/` — 4 supporting PDFs (`RCPT-2026-009.pdf`, `RCPT-2026-011.pdf`, `RCPT-2026-015.pdf`, `CN-2026-017.pdf`) illustrating partial remittance, multi-invoice split advice, unclear EFT reference, and overpayment adjustment notice.
- `expected_outputs/invoices.json` — Ground-truth canonical invoice records (including `original_amount`, `confirmed_paid_amount`, `pending_review_amount`, `outstanding_amount`, `isOpen`, `clear_date`, `payment_delay_days`, and `sha256_checksum`).
- `expected_outputs/payments.json` — Ground-truth bank transactions mapped to LedgerLens `bank_transactions` fields.
- `expected_outputs/allocations.json` — Ground-truth `payment_matches` allocations and expected `discrepancies`.
- `manifest.csv` — Master document index mapping all 28 source files to expected record IDs, balances, statuses, and scenario classifications.
- `scenario_definitions.md` — Scenario matrix and customer behaviour profile breakdown.

## Reference CSV Column-to-Canonical Schema Mapping

| Reference CSV Column | LedgerLens Table / Field | Mapping Notes |
|---|---|---|
| `business_code` | `financial_records.extraction_data["business_code"]` | `U001` (US USD entity), `CA02` (Canadian CAD entity). |
| `cust_number` | `parties.id` / `extraction_data["customer_id"]` | Synthetic `CUST-40xxx` identifiers. |
| `name_customer` | `parties.legal_name` (`buyer_party_id`) | Fictional company names normalized via `normalize_party_name`. |
| `clear_date` | `bank_transactions.transaction_date` (on settlement) | Empty/null when `isOpen = 1`; settlement date when `isOpen = 0`. |
| `buisness_year` | `financial_records.extraction_data["business_year"]` | Fiscal year derived from `issue_date` (`2026`). |
| `doc_id` | `financial_records.extraction_data["doc_id"]` | Synthetic 10-digit ERP document ID (`1940100xxx` / `2970100xxx`). |
| `posting_date` | `financial_records.extraction_data["posting_date"]` | ISO `YYYY-MM-DD` ledger posting date. |
| `document_create_date` / `.1` | `financial_records.issue_date` | Mapped to canonical ISO `YYYY-MM-DD` invoice date. |
| `baseline_create_date` | `financial_records.extraction_data["baseline_create_date"]` | Terms baseline date (`YYYY-MM-DD`). |
| `due_in_date` | `financial_records.due_date` | Payment due date (`YYYY-MM-DD`). |
| `invoice_currency` | `financial_records.currency` | 3-letter ISO code (`USD` or `CAD`). |
| `document type` | `financial_records.record_type` / `extraction_data["document_type_code"]` | `RV` billing documents mapped to `record_type = "invoice"`. |
| `posting_id` | `financial_records.extraction_data["posting_id"]` | Preserved as `1`. |
| `area_business` | `financial_records.extraction_data["area_business"]` | Preserved as `null` (empty in reference CSV; never fabricated). |
| `total_open_amount` | `calculate_invoice_balance(...).confirmed_outstanding` | Represents **outstanding amount**, never assumed equal to `total_amount`. |
| `cust_payment_terms` | `financial_records.extraction_data["cust_payment_terms"]` | Preserved (`NAA8`, `NAH4`, `CA10`, `NAD1`, `NAM4`, `NA32`, `NAX2`). |
| `invoice_id` | `financial_records.record_number` | Mapped to human-readable `INV-2601`..`INV-2620` (ERP ID in `doc_id`). |
| `isOpen` | Derived from `confirmed_outstanding > 0` | `0` when settled (`outstanding == 0.00`), `1` when open (`outstanding > 0.00`). |

## Forecasting Support (Phase 2 Readiness)

Every invoice and payment preserves the raw dates and amounts needed to compute:
- `actual_payment_delay_days` (`clear_date - due_date`),
- Customer median & mean payment delay,
- Late payment frequency & partial payment frequency,
- Historical invoice count vs settled invoice count,
- Currency-separated open exposure (`USD` and `CAD`).

No forecasted predictions are stored in ground truth.
