# Schema Mapping — HighRadius CSV to LedgerLens MVP (`DATA_SCHEMA.md`)

This document maps `sample_data/dataset.csv` onto the frozen LedgerLens MVP schema defined in [DATA_SCHEMA.md](file:///d:/ledgerlens/docs/DATA_SCHEMA.md) and [API_CONTRACT.md](file:///d:/ledgerlens/docs/API_CONTRACT.md). Neither contract is modified; all incompatibility gaps are flagged explicitly.

## 1. Architectural Mismatch Summary

LedgerLens MVP models an **end-to-end document-to-bank-allocation graph** (`documents` -> `financial_records` (`purchase_order`, `invoice`, `grn`, `delivery_note`) <-> `transaction_links` <-> `payment_matches` <-> `bank_transactions`).  
By contrast, `sample_data/dataset.csv` is a **single flat AR ledger export** containing invoice-level rows with an optional clearing date (`clear_date`) and no underlying source documents, line items, PO/GRN links, or bank payment transactions.

## 2. Column-by-Column Mapping

| HighRadius Column | Target LedgerLens Entity & Column | Transformation / Normalization Required | Compatibility & Semantic Guardrails |
|---|---|---|---|
| `business_code` | `parties` (seller entity proxy, e.g., `normalized_name = business_code`) | Map 6 codes (`U001`, `CA02`, `U013`, `U002`, `U005`, `U007`) to synthetic seller `parties` records; retain raw code in `extraction_data`. | No legal seller name exists; `business_code` is an internal ERP company code. |
| `cust_number` | `parties.normalized_name` / `extraction_data.cust_number` (buyer) | Strip whitespace; preserve exact alphanumeric/9-digit ID (`1,099` unique) as canonical buyer key. | **Primary buyer identity key** in this dataset. |
| `name_customer` | `parties.legal_name` (buyer display label only) | Trim trailing spaces (`4,607` rows). Do **not** use as matching/grouping key. | Contains synthetic 11-suffix obfuscation (`770` customers have multiple names). |
| `doc_id` | `financial_records.extraction_data.erp_doc_id` | Store as string; deduplicate exact 19-column row clones (`1,161` extra rows) first. | Equals `invoice_id` on all `49,994` `RV` rows; present (`95...`) on `6` `X2` rows where `invoice_id` is blank. |
| `invoice_id` | `financial_records.record_number` | Map `RV` rows (`49,994`) as string; keep `NULL` on `6` `X2` rows. | `X2` rows are not standard `invoice` records (`record_type` needs review or `other`/adjustment classification). |
| `document type` | `financial_records.record_type` + `extraction_data.erp_document_type` | `RV` -> `invoice`; `X2` -> flag `needs_review` / non-invoice AR item (not auto-mapped to `invoice`). | `DATA_SCHEMA.md` restricts `financial_records.record_type` to `purchase_order`, `invoice`, `grn`, `delivery_note`. |
| `posting_date` | `financial_records.issue_date` (or `extraction_data.posting_date`) | Parse strict `M/D/YYYY` -> ISO `DATE YYYY-MM-DD`. | Verify whether `issue_date` maps to `document_create_date` or `posting_date`; preserve both in `extraction_data`. |
| `document_create_date` | `financial_records.extraction_data.document_create_date` | Parse `YYYYMMDD` -> `YYYY-MM-DD`. | True ERP creation date (`-60` to `+23` days relative to `posting_date`). |
| `document_create_date.1` | `financial_records.extraction_data.document_create_date_1` (diagnostic only) | Parse `YYYYMMDD` -> `YYYY-MM-DD`. | Identical to `posting_date` on `100%` of `RV` rows (`49,994`) and `baseline_create_date` on `X2` rows. |
| `baseline_create_date` | `financial_records.extraction_data.baseline_create_date` | Parse `YYYYMMDD` -> `YYYY-MM-DD`. | Baseline date used with `cust_payment_terms` to compute `due_in_date`. |
| `due_in_date` | `financial_records.due_date` | Parse `YYYYMMDD` -> `YYYY-MM-DD`. | Directly compatible with `financial_records.due_date`. |
| `invoice_currency` | `financial_records.currency` | Preserve `USD` / `CAD` (`CHAR(3)`). | **Never sum `USD` and `CAD` together** (per `API_CONTRACT.md` Section 10). |
| `total_open_amount` | **No direct safe mapping** to `total_amount` or `confirmed_outstanding` (`extraction_data.total_open_amount` only) | Parse as `NUMERIC(14,2)` (`Decimal`); **never** use float. | **UNRESOLVED semantics.** Cannot be asserted as original `financial_records.total_amount` or remaining `confirmed_outstanding` without payment/invoice proof. |
| `cust_payment_terms` | `financial_records.extraction_data.cust_payment_terms` | Preserve 4-char code (`74` unique). | Useful metadata for forecasting and due-date verification. |
| `buisness_year` | `financial_records.extraction_data.business_year` | Parse integer (`2019` or `2020`). | Fiscal year (transitions Dec 29/30), not strict calendar year. |
| `clear_date` | **No direct mapping** to `bank_transactions.transaction_date` | Parse `M/D/YYYY H:MM` -> `DATE YYYY-MM-DD` (time is always `0:00`); store only as `extraction_data.ar_clear_date` if staging. | A clearing date is **not** a bank transaction: no payment amount, no UTR (`external_reference`), no `direction`, no `reference_text`, and no partial-payment split exist. |
| `isOpen` | Derived status only (`clear_date IS NULL`) | Boolean (`0`/`1`); omit as independent stored truth. | Redundant with `clear_date` availability (`100%` deterministic). |
| `posting_id` | Drop / store in `extraction_data` if auditing | Constant `"1"`. | Zero variance. |
| `area_business` | Drop / `NULL` | Empty string (`50,000 / 50,000`). | 100% missing. |

## 3. Missing LedgerLens MVP Entities

The following LedgerLens tables from [DATA_SCHEMA.md](file:///d:/ledgerlens/docs/DATA_SCHEMA.md) have **zero source coverage** in `sample_data/dataset.csv`:
- `documents` (no PDFs/images, no MIME types, no page/row `field_evidence` locators)
- `transaction_links` (no `purchase_order`, `grn`, or `delivery_note` records)
- `bank_transactions` (no bank statement rows, UTRs, sender/receiver strings, or payment amounts)
- `payment_matches` (no invoice-to-payment `allocated_amount` or confidence/status history)
- `verification_events` & `discrepancies` (no human audit trail or reconciliation discrepancy records)
