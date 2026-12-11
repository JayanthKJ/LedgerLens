# Forecasting Evaluation & Anti-Leakage Plan

## 1. Leakage & Structural Risks Identified in `sample_data/dataset.csv`

1. **Direct status & outcome leakage (`clear_date`, `isOpen`):**
   - `clear_date` is populated **exclusively** for cleared rows (`40,000`), and `isOpen` is **100% deterministic** from `clear_date == ""`. Both must be excluded from model inputs.
2. **Exact duplicate rows crossing splits (`1,161` extra rows):**
   - `1,147` duplicated `doc_id` groups (`833` closed, `314` open) are exact 19-column clones scattered across row indices (median gap `14,344` rows). Without deduplication prior to splitting, identical rows appear in both train and validation/test sets.
3. **Temporal & customer-history leakage under random splitting:**
   - Random K-fold or random 80/20 splitting mixes 2019 and 2020 invoices, allowing future payment delays (and `WAL-MAR` / `cust_number` target encodings) to leak into earlier predictions.
4. **The `2020-02-27` open/closed benchmark split artifact:**
   - Closed rows (`isOpen = 0`) terminate mid-day `2020-02-27` (`posting_date <= 2020-02-27`), while open rows (`isOpen = 1`, `10,000` rows) start mid-day `2020-02-27` and run through `2020-05-22` with **zero** cleared rows—even though `1,551` earlier invoices cleared between `2020-02-28` and `2020-05-22` and `9,593` open invoices have `due_in_date <= 2020-05-22`.
   - **Consequence:** The `10,000` `isOpen = 1` rows **have no observable ground-truth clearing labels** in this CSV and must **not** be evaluated as "never paid" or used to compute accuracy.
5. **Customer identity & multi-entity pitfalls:**
   - Group customer history strictly by `cust_number` (after `.strip()`), **never** by `name_customer` (anonymized suffixes split `770` customers across up to 11 strings). Note `CCU013` spans `U001` (`USD`) and `CA02` (`CAD`); stratify or include `business_code` + `invoice_currency` when computing customer statistics.

---

## 2. Pre-Evaluation Data Hygiene Protocol

1. **Read-only preservation:** Never alter `d:\ledgerlens\sample_data\dataset.csv`.
2. **Deduplication:** Deduplicate exact 19-column clones (keeping 1 row per `doc_id`), reducing `50,000` -> `48,839` rows (`39,158` closed + `9,681` open).
3. **`X2` sensitivity flag:** Retain `6` `X2` rows in staging flagged as `is_standard_invoice = False`; run primary backtests on `RV` (`39,152` closed) and verify sensitivity including all `39,158` closed rows.
4. **Right-censored open-set handling:** Isolate the `9,681` deduplicated `isOpen = 1` rows as an **unlabelled right-censored holdout** (inference-only demonstration), never as negative/default labels.

---

## 3. Recommended Chronological Rolling-Origin Backtesting Design

Evaluate payment-timing models exclusively on the `39,158` deduplicated cleared cohort (`posting_date` `2018-12-30` to `2020-02-27`, `clear_date` `2019-01-03` to `2020-05-22`) using **expanding-window chronological splits** with a **point-in-time feature cutoff**:

| Fold | Training Posting Window (`clear_date <= T_origin`) | Validation / Test Posting Window | Horizon / Censoring Handling |
|---|---|---|---|
| Fold 1 | `2018-12-30` .. `2019-08-31` | `2019-09-01` .. `2019-10-31` | Predict at `posting_date`; historical aggregates strictly use `clear_date <= T_origin` (or `< row.posting_date`). |
| Fold 2 | `2018-12-30` .. `2019-10-31` | `2019-11-01` .. `2019-12-31` | Same strictly causal point-in-time feature construction. |
| Fold 3 (Final OOT) | `2018-12-30` .. `2019-12-31` | `2020-01-01` .. `2020-02-27` (`5,095` raw / ~`5,000` deduped rows; `99.0%` customer overlap with 2019) | Tests 2020 generalization including clearances extending through `2020-05-22` (`1,551` post-Feb-27 clearances). |

### Point-in-Time Snapshot Backtest (Portfolio Aging View)
Implemented in `backend/app/services/forecasting/snapshot.py` (`run_portfolio_snapshot_backtest`):
- **Snapshot reconstruction at `T_0`:** Select invoices with `postingDate <= T_0`; retain outstanding cohort where `actualClearDate is None or actualClearDate > T_0` (end-of-day `T_0` semantics: invoices clearing on `T_0` are already cleared).
- **Strict causal sanitization:** `sanitize_records_as_of(records, T_0)` excludes `postingDate > T_0` and masks `actualClearDate > T_0` to `None` before `fit()` and `PointInTimeFeatureStore` feature extraction (`clear_cutoff_inclusive = True`).
- **Observability & censoring gates per `(T_0, H)`:**
  - `T_0 + H <= observation_cutoff` (`2020-05-22`) required; otherwise marked `insufficiently_observed`.
  - `labelCoverage >= min_label_coverage` (`0.95`) required; snapshots contaminated by the `2020-02-27` open-record holdout (`2020-02-27`, `2020-03-31`, `2020-04-30`) are marked `insufficiently_observed` rather than manufacturing negative labels.
  - Valid snapshots on HighRadius CSV: `2019-06-30`, `2019-08-31`, `2019-10-31`, `2019-12-31`, `2020-01-31`, `2020-02-26` (`8,802` pooled outstanding invoice-snapshots across `8,461` unique invoices and `621` customers, with `>= 86` days follow-up and `100%` label coverage).
- **Clustered uncertainty quantification:** Compute 95% confidence intervals via invoice-level clustered bootstrap (`1,000` replicates, deterministic `seed = 42`), resampling unique `sourceDocumentId` clusters with replacement and retaining all snapshot rows per sampled invoice (`335` invoices repeat across snapshots).
- **Portfolio benchmarks (distinct roles):**
  - `HistoricalPortfolioClearanceRateBaseline`: scoped `(businessId, currency)` portfolio base rate.
  - `OutstandingInvoiceAgingBaseline`: scoped invoice-aging fallback (used for cold-start and below-minimum customer histories).
  - `HistoricalCustomerClearanceBaseline`: legacy Phase 2.1.1 cleared-only historical customer estimator (preserved for reproducibility and comparison).
  - `CensoringAwareCustomerClearanceBaseline`: Phase 2.1.3 censoring-aware KM estimator assuming common entry (preserved for comparison).
  - `DelayedEntryCustomerClearanceBaseline`: Phase 2.1.4 left-truncated delayed-entry KM estimator (`entryTime = postingDate - dueDate <= t <= exitTime`, `min_customer_cleared = 3`, `min_risk_at_cutoff = 2`, `shrinkage_k = 5.0`, exact target exclusion, bounded `[1e-4, 1 - 1e-4]`).

---

## 4. Evaluation Metrics (Payment Timing & Probability Distinction)

Because `total_open_amount` semantics are `UNRESOLVED` and partial-payment data are absent, evaluate **only payment-timing and clearing-probability metrics** on this dataset:

1. **Continuous delay regression (`clear_date - due_in_date` and `clear_date - posting_date`):**
   - `MAE` (days), `RMSE` (days), median absolute error (`MedAE`), and pinball loss at quantiles `q10 / q50 / q90`.
   - Report both overall and stratified slices: by history volume (`0`, `1-4`, `5-19`, `20+`), `currency`, `business_code`, and `with_walmar` / `without_walmar` (`200769623`).
2. **Probability definitions (never conflate):**
   - `conditional_on_eventual_clearing`: Rolling-origin invoice-level `horizonMetrics` over cleared records (`P(clearDate <= dueDate + H | eventually cleared)`). Also inspect per-fold AUC alongside pooled AUC for constant-per-fold baselines.
   - `horizon_clearing_within_snapshot`: Portfolio snapshot `P(clearDate <= T_0 + H | outstanding at T_0)` evaluated via Brier score, Log loss, ROC-AUC, 10-bin calibration / ECE, actual vs expected collection counts, prediction coverage, and label coverage.
   - `eventual_clearing`: Explicitly unsupported on HighRadius CSV due to the `2020-02-27` benchmark holdout split.
3. **Cold-start subgroup slice:**
   - Report metrics separately for customers with `0` prior cleared invoices vs `1-4` vs `5-19` vs `20+` at `t_anchor`.

## 5. Readiness Gate Before Implementing Forecasting in LedgerLens

Do **not** deploy collection-amount or cash-allocation forecasting models trained on `sample_data/dataset.csv` until:
1. LedgerLens's own schema ([DATA_SCHEMA.md](file:///d:/ledgerlens/docs/DATA_SCHEMA.md)) supplies verified `total_amount`, `bank_transactions`, and `payment_matches` allocations (via canonical synthetic extension + verified client data).
2. A clearly licensed training/evaluation dataset replaces `sample_data/dataset.csv`.
