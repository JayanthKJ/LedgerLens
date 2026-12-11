# LedgerLens Phase 2.2 — Data-Quality Validation Report

All statistics below were generated reproducibly by [run_phase2_2_data_foundation.py](file:///d:/ledgerlens/data/evaluation/forecasting/run_phase2_2_data_foundation.py) and persisted to [phase2_2_validation_summary.json](file:///d:/ledgerlens/data/evaluation/forecasting/phase2_2_validation_summary.json).

---

## 1. HighRadius Safe Enrichment Validation (`sample_data/dataset.csv`)

- **Source File Preservation:** Untouched raw CSV (`SHA-256: 139482BDC3325A734474D08F48CEEE71AB67C84B106F2A0C0FE9479D71BE8431`), `50,000` raw rows × `19` original columns.
- **Exact-Clone Deduplication:** `1,161` identical full-row clones excluded; **`48,839`** deduplicated enriched rows retained (`48,833` `RV`, `6` `X2`).
- **Snapshot Date (`observation_cutoff`):** `2020-05-22`.

### Derived Field Coverage & Empirical Ranges

| Derived Field | Populated Count | Missing Count | Observed Range | Missingness Reasons |
|---|---:|---:|---|---|
| `is_cleared` | `48,839` (`39,158` True / `9,681` False) | `0` | Boolean | — |
| `payment_delay_days` | `39,158` | `9,681` | `-89` to `+204` days | `missing_clear_date_post_split_holdout_unlabeled` (`9,681`) |
| `days_to_payment` | `39,158` | `9,681` | `0` to `+205` days | `missing_clear_date_post_split_holdout_unlabeled` (`9,681`) |
| `invoice_age_at_snapshot` | `48,839` | `0` | `0` to `509` days | `0` not yet posted at `2020-05-22` |
| `days_past_due_at_snapshot` | `48,839` | `0` | `0` to `515` days | `0` not yet posted at `2020-05-22` |

### Strict Non-Fabrication Verification

| Prohibited Fabrication Check | Observed Count | Status |
|---|---:|---|
| Payment events fabricated from `clear_date` | `0` | Verified (`confirmed_paid_amount = None`) |
| Payment allocations fabricated from `clear_date` | `0` | Verified (`confirmed_outstanding_amount = None`) |
| Partial-payment counts invented | `0` | Verified (`partial_payment_count = None`) |
| Default / write-off labels assigned without evidence | `0` | Verified (`default_or_writeoff_outcome = None`) |
| Unresolved `total_open_amount` rows flagged `UNRESOLVED` | `48,839` | Verified (`original_amount = None`) |

### Persistent Data-Quality Flag Counts (`48,839` Deduplicated Rows)
- `area_business:empty_in_100pct_of_source_rows`: `48,839`
- `total_open_amount:unresolved_financial_semantics_original_vs_pre_clearing`: `48,839`
- `name_customer:trailing_whitespace_and_synthetic_suffix_obfuscation`: `4,485`
- `invoice_id:empty_on_non_standard_X2_adjustment_item`: `6`
- `payment_delay_days:missing_clear_date_post_split_holdout_unlabeled`: `9,681`

---

## 2. Synthetic Event Lab Validation (`LL-SYNTH-PHASE22-001`)

- **Partition & Provenance:** `origin = SYNTHETIC`, `dataset_partition = synthetic_event_lab`.
- **Entities Generated & Validated:** `55` `Invoice`s, `55` `PaymentEvent`s, `55` `PaymentAllocation`s (`52` `confirmed`, `3` `rejected`), `110` `InvoiceStatusHistory` events, `13` `InvoiceAdjustment`s (`4` `credit_note`, `6` `write_off`, `3` `recovery_adjustment`).
- **Integrity Checks Passed:**
  - `0` primary key collisions or missing FK references.
  - `0` currency mismatches across invoices, allocations, payments, or adjustments.
  - `0` payment over-allocations and `0` unflagged invoice overpayments.
  - `3` duplicate payments cleanly isolated (`is_duplicate=True`, rejected allocations, zero double-counting).
  - `7` unallocated payments preserved (`4` explicit `unallocated_bank_transaction` + `3` rejected `duplicate_payment`s whose confirmed allocation = `0.00`).
  - Point-in-time separated bundle test at `2026-07-31` (`horizon=30d`): `11` open inputs, `2` future amount targets, `11` timing targets, `11` default-risk targets.
