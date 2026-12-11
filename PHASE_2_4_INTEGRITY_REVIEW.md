# LedgerLens — Phase 2.4 Targeted Forecasting Integrity & Evaluation Review

**Review Scope:** Technical audit of the Phase 2.4 receivables-based cash-inflow forecasting engine, causal point-in-time snapshot builder, probability estimators, scenario/uncertainty handling, backtesting framework, and OpenAPI/API contract alignment.  
**Frontend Modifications:** None (`git diff --name-only frontend/` is empty).

---

## 1. Point-in-Time Reconstruction Findings

Inspected `inflow_snapshot.py`, `inflow_engine.py`, `inflow_backtest.py`, `FinancialRecord`, `PaymentMatch`, `VerificationEvent`, `InvoiceAdjustmentRecord`, `InvoiceStatusHistoryRecord`, `Discrepancy`, `record_service.py::apply_record_field_corrections`, and `extractor.py::apply_field_corrections`.

### Verified & Corrected Causal Paths
- **Payment Confirmations & Reversals (`_reconstruct_match_as_of`):**
  - Payment settlement visibility filters strictly on `transaction_date <= snapshot_as_of` (or `match.created_at.date() <= snapshot_as_of` fallback).
  - Match verification status replays `VerificationEvent` (`approved`, `rejected`, `reversed`) filtered strictly to `created_at.date() <= snapshot_as_of` (falling back to `verified_at.date()` / `reversed_at.date()` when audit events are absent).
  - **Defect Found & Fixed (Pre-Cutoff Pending Approvals):** Previously, when a pre-cutoff `pending_review` match had no pre-cutoff `VerificationEvent` row and was approved or rejected after `snapshot_as_of`, `_reconstruct_match_as_of` dropped it (`eff_status = None`) instead of restoring `"pending_review"`. Updated `_reconstruct_match_as_of` so pre-cutoff matches with only future verification events or `verified_at > snapshot_as_of` reconstruct as `"pending_review"` at `snapshot_as_of`.
- **Invoice Status History (`_reconstruct_status_as_of`):**
  - Replays `InvoiceStatusHistoryRecord` with `effective_at.date() <= snapshot_as_of`, preserving pre-cutoff statuses across subsequent state transitions.
- **High-Severity Discrepancies (`inflow_snapshot.py`):**
  - **Defect Found & Fixed (Post-Cutoff Resolution Leakage):** Previously, SQL filtered `Discrepancy.status == "open"`, so resolving a high-severity conflict after `snapshot_as_of` silently stopped excluding the invoice during retrospective `snapshot_as_of` reconstruction. Fixed by filtering on `created_at.date() <= snapshot_as_of` and `(status == "open" and resolved_at is None) or (resolved_at is not None and resolved_at.date() > snapshot_as_of)`.
- **Extraction Field Corrections (`_reconstruct_normalized_record_as_of`):**
  - `FinancialRecord` stores mutable top-level columns (`record_number`, `issue_date`, `due_date`, `currency`, `total_amount`, `buyer_party_id`, `seller_party_id`) with **no separate SQL field-versioning table**. However, human edits made through `PATCH /api/v1/records/{id}` (`apply_field_corrections`) append timestamped `"before"` / `"after"` deltas in `extraction_data["corrections"]`.
  - **Defect Found & Fixed:** `inflow_snapshot.py` previously ignored `extraction_data["corrections"]` and read latest mutable ORM columns. Added `_reconstruct_normalized_record_as_of()` to roll back `corrections` entries with `corrected_at.date() > snapshot_as_of` (`issue_date`, `due_date`, `currency`, `total_amount`, `record_number`, `buyer_name`, `seller_name`) and clear mutated `buyer_party_id` scoping when `buyer_name` was rolled back post-cutoff.

### Remaining Historical Reconstruction Limitations (Architectural)
1. **Direct SQL / ORM Edits Without `PATCH`:** Direct database updates to `FinancialRecord` columns that bypass `apply_field_corrections()` lack a separate `financial_record_versions` history table and cannot be rolled back chronologically.
2. **Party UUID Rebinding:** Because `extraction_data["corrections"]` logs string `buyer_name`/`seller_name` rather than `buyer_party_id` UUIDs, rolling back a post-cutoff `buyer_name` correction drops `customer_party_id` to `None` and scopes by `(seller_name, customer_name, currency)` at `snapshot_as_of`.
3. **Adjustment Effective Date vs Approval Date:** `InvoiceAdjustmentRecord` stores `effective_date` and `verification_status` without a separate `verified_at` audit table; backdated verified adjustments (`effective_date <= T_0` posted at `T_1 > T_0`) are attributed to `effective_date`.
4. **Unreviewed Extraction Status (`needs_review`):** Invoices with `extraction_status == "needs_review"` remain eligible when currency, due date, and positive amount exist (only `"failed"` and `<= 0` / missing amounts are excluded); review status is exposed in `feature_metadata["extraction_status"]`.

---

## 2. Probability Estimator Findings

Inspected `fit_delayed_entry_kaplan_meier_survival()`, `lookup_conditional_delayed_entry_prob()`, `DelayedEntryCustomerClearanceBaseline`, `OutstandingInvoiceAgingBaseline`, `PointInTimeFeatureStore`, and `generate_cash_inflow_forecast()`.

- **Delayed-Entry Risk Set:** Verified `entry_t = postingDate - dueDate <= t <= exit_t` (`actualClearDate - dueDate` for cleared events, `snapshot_date - dueDate` for censored observations), with entries processed before payment events and payment events before censors at tied days. Target invoice exclusion matches `sourceDataset, sourceRowId, sourceDocumentId` cleanly.
- **Conditioning & Isolation:** Conditional hazard product `lookup_conditional_delayed_entry_prob(km_times, km_risk, km_events, elapsed_from_due, elapsed_from_due + eff_h)` conditions strictly on remaining unpaid at `elapsed_from_due`. Customer history (`min_customer_cleared >= 3`, `min_risk_at_cutoff >= 2`) is strictly isolated by `(seller_name, customer_id, currency)` and shrunk via $w = n_{\text{risk}} / (n_{\text{risk}} + 5)$ toward `OutstandingInvoiceAgingBaseline`.
- **Bounds, Monotonicity & Cold-Start:** `_enforce_monotonic_daily_curve` guarantees $0 \le F_i(d_1) \le F_i(d_2) \le 1$; cold-start fallback ($< 5$ portfolio cleared invoices) uses smooth logistic due-date survival with `data_sufficiency = "insufficient_history"`.
- **Defect Found & Fixed (`aging_model` Shifted Horizon Cliff):** Previously, `OutstandingInvoiceAgingBaseline.fit()` only fitted `range(1, horizon_days + 1)`. Under `scenario == "optimistic"`, positive timing shifts pushed `eff_h = d + timing_shift_days > horizon_days`, causing `predict_clearing_probabilities()` to miss fitted bucket/scope caches and silently fall back to `0.5`. Fixed by fitting `aging_model` through `max(horizon_days, horizon_days + timing_shift_days)` and replacing `base_curve.get(eff_h) or 0.5` with explicit `is not None` checking.

---

## 3. Scenario and Uncertainty Interpretation

- **Ordering & Shift Mechanics:** `_scenario_timing_shift` shifts effective horizons via `eff_h = max(0, d + timing_shift_days)`:
  - When `len(cleared_delays) >= 20`: $\Delta_{\text{opt}} = \max(1, \text{round}(q_{50} - q_{25})) > 0$ and $\Delta_{\text{cons}} = -\max(1, \text{round}(q_{75} - q_{50})) < 0$.
  - When `len(cleared_delays) < 20`: prior sensitivity uses $+7$ days (optimistic) and $-14$ days (conservative). (Fixed a documentation error in `CASH_FLOW_FORECASTING_DESIGN.md` that previously stated `-7` days for conservative prior.)
  - Because `F_i` is monotonically non-decreasing, $\text{conservative} \le \text{expected} \le \text{optimistic}$ holds by construction per invoice and per currency.
- **Defect Found & Fixed (`uncertainty_calibrated` Misrepresentation):**
  - Previously, `inflow_engine.py` set `uncertainty_calibrated = True` solely because `len(cleared_delays) >= 20`. That conflated **in-sample empirical IQR timing sensitivity** with **statistically calibrated out-of-sample prediction intervals**.
  - Updated `_scenario_timing_shift` and `generate_cash_inflow_forecast` so `uncertainty_calibrated` remains `False`, while `model_metadata["scenario_method"]` explicitly distinguishes `"empirical_delay_iqr_sensitivity"` from `"prior_timing_sensitivity"`, accompanied by explicit limitations wording.

---

## 4. Backtesting Methodology Findings

Inspected `run_cash_inflow_backtest()`, `_actual_collections_in_window()`, and `_evaluate_model_at_horizon()`.

- **Causal Cutoff & Actual Measurement:** `_actual_collections_in_window()` reuses `_reconstruct_match_as_of(m, snapshot_as_of=eval_end)` and counts confirmed, non-reversed allocations settled strictly within `(cutoff_date, min(observation_cutoff, cutoff_date + h)]`, capped per invoice at `[0, confirmed_outstanding]`.
- **Right-Censoring & Currency Isolation:** Any `(cutoff_date, h)` with `cutoff_date + h > observation_cutoff` is flagged `evaluation_status = "insufficiently_observed"` with null `mae`, `wape`, `brier_score`, and `interval_coverage`. Currencies are never pooled.
- **Baselines & Metrics:** Compares primary model against `due_date_cash_baseline` and `outstanding_invoice_aging_baseline`. Computes invoice-level cash `mae`, `wape` (`null` when `actual_collected_amount == 0.00`), `cash_collection_error`, `brier_score`, `ece`, `mce`, and 5-bin calibration buckets.
- **Correction Applied (`interval_coverage` vs `scenario_band_containment_rate`):** Because scenario bounds are sensitivity bands rather than formally calibrated prediction intervals, `HorizonEvaluationRecord.interval_coverage` remains `None` while observed containment `[cons, opt]` is recorded transparently as `metrics_detail["scenario_band_containment_rate"]`.

---

## 5. Actual Backtest / Database Status Findings

- **Configured Environment Inspection (Read-Only):** Checked configured PostgreSQL target from `.env`. That database currently contains only the 10 frozen MVP tables (`alembic_version` + 9 MVP tables; migrations `0002`–`0004` are not applied on it, respecting the managed-DB safety rule) with `financial_records = 4`, `bank_transactions = 6`, and `payment_matches = 1`.
- **Conclusion:** **Zero persisted operational `forecast_evaluations` backtest results exist**, and live ledger volume is insufficient (`1` confirmed payment match) to conduct an empirical real-world cash-inflow accuracy comparison or claim model superiority. All Phase 2.4 backtesting behavior is verified through deterministic PostgreSQL test scenarios in `pgserver`; Phase 2.1 HighRadius timing artifacts (`data/evaluation/forecasting/baseline_eval_report.json`) remain untouched and restricted strictly to payment-timing research.

---

## 6. API & OpenAPI Consistency

Verified all 9 Phase 2.4 FastAPI operations across 8 routes (`POST/GET /api/v1/forecasting/runs`, `GET /runs/{run_id}`, `GET /runs/{run_id}/buckets`, `GET /runs/{run_id}/invoices`, `GET /runs/{run_id}/customers`, `POST /backtest`, `GET /evaluations`, `GET /metadata`) against `schemas/forecasting.py`, `routes/forecasting.py`, `forecasting_service.py`, `app.openapi()`, and `API_CONTRACT.md` Section 3.13:

- **Fixed in `API_CONTRACT.md`:** Aligned the `POST /api/v1/forecasting/runs` sample response (`model_metadata.scenario_method`, `observed_total_timing_records`, `exclusion_counts`, `reused_phase2_1_models`, exact `assumptions`/`limitations` wording, non-empty bucket illustration note) and `POST /api/v1/forecasting/backtest` `interval_coverage` / `metrics_detail` description with actual serializer output.
- Confirmed standardized `ErrorEnvelope` responses (`400`, `404`, `422`) and `MoneyNumber` / `OptionalMoneyNumber` / `ScoreNumber` JSON serialization match OpenAPI cleanly.

---

## 7. Summary of Defects Found & Corrections Made

| # | Severity | Area | Defect | Smallest Defensible Fix |
|---|---|---|---|---|
| 1 | High | Point-in-time snapshot | SQL `Discrepancy.status == "open"` filter caused post-cutoff conflict resolution to erase historical conflicts | Filter in Python on `created_at <= T_0` and (`status == "open"` with `resolved_at is None`, or `resolved_at > T_0`) |
| 2 | High | Point-in-time snapshot | `inflow_snapshot.py` ignored `extraction_data["corrections"]`, letting post-cutoff `PATCH /records/{id}` mutate historical snapshots | Added `_reconstruct_normalized_record_as_of()` to roll back `corrections` with `corrected_at.date() > T_0` |
| 3 | Medium | Point-in-time snapshot | Pre-cutoff `pending_review` matches without pre-cutoff `VerificationEvent` vanished after post-cutoff approval/rejection | Restored `"pending_review"` in `_reconstruct_match_as_of` when created `<= T_0` with future decision/events |
| 4 | Medium | Probability engine | `aging_model.fit()` stopped at `horizon_days`, causing `optimistic` shifted days `> horizon_days` to drop to `0.5` | Fitted `aging_model` through `max(horizon_days, horizon_days + timing_shift_days)` |
| 5 | Medium | Uncertainty honesty | `uncertainty_calibrated` was `True` whenever `len(cleared_delays) >= 20` without out-of-sample PI calibration | Kept `uncertainty_calibrated = False`; added `scenario_method` and moved backtest containment to `metrics_detail["scenario_band_containment_rate"]` |
| 6 | Low | Docs & contract | `CASH_FLOW_FORECASTING_DESIGN.md` stated `-7` instead of `-14` prior shift; `API_CONTRACT.md` example omitted new metadata keys | Updated `CASH_FLOW_FORECASTING_DESIGN.md`, `CASH_FLOW_FORECASTING_EVALUATION.md`, and `API_CONTRACT.md` |

---

## 8. Remaining Limitations

1. **Unlogged Direct SQL Record Edits:** Direct SQL/ORM mutations to `FinancialRecord` columns (`total_amount`, `due_date`, `issue_date`, `currency`, `buyer_party_id`, `seller_party_id`) bypassing `PATCH /api/v1/records/{id}` have no separate SQL `financial_record_versions` audit table.
2. **Party UUID Rebinding:** Rolling back post-cutoff `buyer_name` edits via `extraction_data["corrections"]` restores `customer_name` strings cleanly but clears mutated `customer_party_id` UUIDs (`None`), falling back to name-based customer scoping at `T_0`.
3. **Adjustment Verification Timestamps:** `InvoiceAdjustmentRecord` stores `effective_date` and `verification_status` without a separate verification timestamp column (`verified_at`).
4. **Live Ledger Data Volume:** With only 1 confirmed payment match in the configured development database (which still holds the 10-table MVP schema), empirical out-of-sample forecast accuracy and default/bad-debt risk remain unverified on production/live data.
5. **Scope & Calibration:** Forecasts gross receivables cash inflows only (cash outflows are absent); conservative/optimistic scenarios represent timing sensitivity (`uncertainty_calibrated = False`), not statistically calibrated prediction intervals.

---

## 9. Test Results

Ran after all final code edits against isolated PostgreSQL 16.2 (`pgserver`):

- **Focused forecasting suite:**  
  `d:\ledgerlens\.venv\Scripts\python.exe -m pytest tests/forecasting/ tests/test_phase2_4_cash_inflow_forecasting.py -v`  
  -> **`49 passed in 12.45s`** (`0` failed, `0` skipped)
- **Complete backend suite (including Alembic `base -> head` roundtrip & Phase 1–2.4 tests):**  
  `d:\ledgerlens\.venv\Scripts\python.exe -m pytest -v`  
  -> **`108 passed in 28.95s`** (`0` failed, `0` skipped)
- **Frontend cleanliness check:** `git diff --name-only frontend/` and untracked scan returned empty.

---

## 10. Exact Files Modified

- [backend/app/services/forecasting/inflow_snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/inflow_snapshot.py)
- [backend/app/services/forecasting/inflow_engine.py](file:///d:/ledgerlens/backend/app/services/forecasting/inflow_engine.py)
- [backend/app/services/forecasting/inflow_backtest.py](file:///d:/ledgerlens/backend/app/services/forecasting/inflow_backtest.py)
- [backend/tests/test_phase2_4_cash_inflow_forecasting.py](file:///d:/ledgerlens/backend/tests/test_phase2_4_cash_inflow_forecasting.py)
- [API_CONTRACT.md](file:///d:/ledgerlens/API_CONTRACT.md)
- [CASH_FLOW_FORECASTING_DESIGN.md](file:///d:/ledgerlens/CASH_FLOW_FORECASTING_DESIGN.md)
- [CASH_FLOW_FORECASTING_EVALUATION.md](file:///d:/ledgerlens/CASH_FLOW_FORECASTING_EVALUATION.md)
- Created: [PHASE_2_4_INTEGRITY_REVIEW.md](file:///d:/ledgerlens/PHASE_2_4_INTEGRITY_REVIEW.md)
