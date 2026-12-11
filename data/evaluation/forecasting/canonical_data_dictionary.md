# LedgerLens Phase 2.2 — Updated Data Dictionary

This dictionary covers (1) the Phase 2.2 canonical AR entities ([canonical.py](file:///d:/ledgerlens/backend/app/services/forecasting/canonical.py)), (2) the safely enriched HighRadius AR dataset ([enrichment.py](file:///d:/ledgerlens/backend/app/services/forecasting/enrichment.py)), and (3) explicitly unavailable/unresolved fields.

---

## 1. Provenance & Partition Classification

| Tag / Field | Allowed Values | Meaning |
|---|---|---|
| `origin` | `OBSERVED`, `DERIVED`, `SYNTHETIC` | Epistemic status of the value. Observed = directly present in verified source data or raw CSV; Derived = deterministic calculation from observed fields; Synthetic = generated in `synthetic_event_lab`. |
| `dataset_partition` | `highradius_observed`, `canonical_observed`, `synthetic_event_lab` | Hard isolation boundary preventing synthetic records from entering real-world evaluations. |

---

## 2. Preserved Raw HighRadius Columns (`highradius_observed`, `origin = OBSERVED`)

All 19 raw columns of `sample_data/dataset.csv` are retained unmodified inside `EnrichedHighRadiusRecord.raw`:

| Raw Column | Observed Format | Role & Notes |
|---|---|---|
| `business_code` | String (`U001`, `CA02`, `U013`, `U002`, `U005`, `U007`) | Seller entity code. |
| `cust_number` | 9-digit / `CC*` alphanumeric string | Canonical customer key (`1,099` unique). |
| `name_customer` | String (synthetic suffix noise) | Display label only; never an entity key. |
| `clear_date` | `M/D/YYYY H:MM` or `""` | Observed invoice clearing date (`""` for all `9,681` open deduplicated rows). |
| `buisness_year` | `2019` / `2020` string | Source fiscal-year spelling preserved verbatim. |
| `doc_id` | 10-digit string | Accounting document ID (`48,839` unique after exact-clone dedup). |
| `posting_date` | `M/D/YYYY` | Accounting posting date. |
| `document_create_date` | `YYYYMMDD` | Raw document creation date. |
| `document_create_date.1` | `YYYYMMDD` | Equals `posting_date` on `RV`; `baseline_create_date` on `X2`. |
| `due_in_date` | `YYYYMMDD` | Net payment due date. |
| `invoice_currency` | `USD` / `CAD` | Invoice currency. |
| `document type` | `RV` (`48,833`) / `X2` (`6`) | Accounting document class. |
| `posting_id` | `"1"` | Constant across all rows. |
| `area_business` | `""` | Empty across `100%` (`50,000`) of rows. |
| `total_open_amount` | Numeric string (`0.72`..`668,593.36`) | **UNRESOLVED** semantics (cannot verify original invoice vs pre-clearing balance). |
| `baseline_create_date` | `YYYYMMDD` | Net-due calculation anchor date. |
| `cust_payment_terms` | 4-char code (`74` unique) | Customer payment terms key. |
| `invoice_id` | 10-digit string or `""` | Equals `doc_id` on `RV`; blank on `6` `X2` rows. |
| `isOpen` | `"0"` / `"1"` | `100%` redundant with `clear_date == ""`; forbidden as model input. |

---

## 3. HighRadius Safely Derived Fields (`EnrichedHighRadiusRecord`, `origin = DERIVED`)

All derived fields are parametrized by `snapshot_date` (default cutoff `2020-05-22`).

| Derived Field | Type | Deterministic Formula | Null Condition & Reason |
|---|---|---|---|
| `is_cleared` | `bool` | `parsed_clear_date is not None and parsed_posting_date <= snapshot_date and parsed_clear_date <= snapshot_date` | Never null; False if open, future-posted, or cleared after `snapshot_date`. |
| `payment_delay_days` | `Optional[int]` | `(parsed_clear_date - parsed_due_in_date).days` if `is_cleared` | `None` if open (`missing_clear_date_post_split_holdout_unlabeled` / `missing_clear_date_open_unknown_outcome`), right-censored (`right_censored_cleared_after_snapshot`), or `not_yet_posted_at_snapshot`. |
| `days_to_payment` | `Optional[int]` | `(parsed_clear_date - parsed_posting_date).days` if `is_cleared` | Same null semantics as `payment_delay_days`. |
| `invoice_age_at_snapshot` | `Optional[int]` | `(snapshot_date - parsed_posting_date).days` if `parsed_posting_date <= snapshot_date` | `None` with `not_yet_posted_at_snapshot` when `posting_date > snapshot_date`. |
| `days_past_due_at_snapshot` | `Optional[int]` | `max(0, (snapshot_date - parsed_due_in_date).days)` if posted | `None` with `not_yet_posted_at_snapshot` when `posting_date > snapshot_date`. |
| `signed_days_from_due_at_snapshot` | `Optional[int]` | `(snapshot_date - parsed_due_in_date).days` if posted | `None` when `posting_date > snapshot_date`. |
| `credit_term_days` | `int` | `(parsed_due_in_date - parsed_baseline_create_date).days` | Always computable from parsed dates. |
| `creation_to_posting_lag_days` | `int` | `(parsed_posting_date - parsed_document_create_date).days` | Always computable from parsed dates. |

---

## 4. Explicitly Unavailable / Unresolved Fields on HighRadius

| Field on Enriched Record | Value in HighRadius | Recorded `data_quality_reasons` Key |
|---|---|---|
| `total_open_amount_semantics` | `"UNRESOLVED"` | `total_open_amount: unresolved_financial_semantics_original_vs_pre_clearing` |
| `original_amount` | `None` | `original_amount: unavailable_total_open_amount_semantics_unresolved` |
| `confirmed_paid_amount` | `None` | `confirmed_paid_amount: unavailable_no_payment_events_or_allocations_in_source` |
| `confirmed_outstanding_amount` | `None` | `confirmed_outstanding_amount: unavailable_no_payment_events_or_allocations_in_source` |
| `partial_payment_count` | `None` | `partial_payment_count: unavailable_no_payment_events_or_allocations_in_source` |
| `default_or_writeoff_outcome` | `None` | `default_or_writeoff_outcome: unavailable_no_default_or_writeoff_evidence_in_source` |

---

## 5. Canonical Ledger Fields (`canonical_observed` and `synthetic_event_lab`)

- `Invoice`: `invoice_id` (PK), `customer_id`, `issue_date`, `due_date`, `original_amount` (`Decimal`), `currency`, `invoice_status`, optional `seller_id`, `invoice_number`, `source_record_id`, `source_document_id`, `payment_terms_code`, `verification_status`.
- `PaymentEvent`: `payment_id` (PK), `transaction_date`, `transaction_amount` (`Decimal`), `currency`, `payment_reference`, `external_reference`, `payer_id`, `payee_id`, `payment_method`, `source_document_id`, `verification_status`, `direction`, `is_duplicate`, `duplicate_of_payment_id` (self-FK).
- `PaymentAllocation`: `allocation_id` (PK), `payment_id` (FK), `invoice_id` (FK), `allocated_amount` (`Decimal`), `currency`, `allocation_date`, `allocation_status`, `allocation_method`, `evidence_reference`, `verified_at`, `is_overpayment`, `is_post_writeoff_recovery`.
- `InvoiceStatusHistory`: `status_event_id` (PK), `invoice_id` (FK), `status`, `effective_at`, `source_document_id`, `verification_status`, `reason`.
- `InvoiceAdjustment`: `adjustment_id` (PK), `invoice_id` (FK), `adjustment_type`, `adjustment_amount` (`Decimal`), `currency`, `effective_date`, `source_document_id`, `verification_status`, `notes`.
