# LedgerLens Phase 2.4 — Receivables-Based Cash-Inflow Forecasting Design

**Model Identifier:** `ledgerlens_delayed_entry_cash_inflow_v1` (`v2.4.0`)  
**Scope:** **Receivables-based cash inflows only** (`receivables_cash_inflow_only`). LedgerLens does NOT forecast total company net cash flow because verified cash-outflow streams (AP payables, payroll, capex, debt service) are outside the established Phase 2.3/2.4 ledger schema.

---

## 1. Architecture & Reuse of Verified Components

Phase 2.4 connects two frozen, previously audited foundations without rewriting either:

1. **Authoritative Ledger Balances (Phase 2.3 / 2.3.1):**
   - `backend/app/services/reconciliation/balances.py::calculate_invoice_balance` is the sole authority for `net_collectible_amount`, `confirmed_paid`, `pending_payment`, `confirmed_outstanding`, `overpayment_amount`, and write-off/recovery reinstatement.
   - Forecast modules never implement independent ad-hoc balance arithmetic.
2. **Causal Timing Estimators (Phase 2.1–2.1.4):**
   - Reuses `DelayedEntryCustomerClearanceBaseline`, `fit_delayed_entry_kaplan_meier_survival`, `lookup_conditional_delayed_entry_prob`, and `OutstandingInvoiceAgingBaseline` from `backend/app/services/forecasting/snapshot.py`.
   - Reuses `PointInTimeFeatureStore` (`backend/app/services/forecasting/features.py`) and `ForecastingInvoiceRecord` (`backend/app/services/forecasting/schemas.py`).

### Hard Data-Integrity Boundaries
- **HighRadius `total_open_amount` Prohibition:** Never interpreted as original invoice amount, payment amount, or outstanding balance; never used for amount forecasting (`AmountForecastingRestrictedError`).
- **No Synthetic Contamination:** Synthetic payment/event datasets (`backend/app/services/forecasting/synthetic.py`) are isolated from production snapshot builders and historical evaluation metrics.
- **Strict Currency Isolation:** Multi-currency portfolios (`INR`, `USD`, etc.) never sum across currencies. Summaries, customer aggregates, time buckets, and backtests are partitioned strictly by `currency`.

---

## 2. Phase 2.4.1 — Strictly Causal Point-in-Time Snapshots

Implemented in `backend/app/services/forecasting/inflow_snapshot.py::build_point_in_time_snapshot`.

For any valuation date $T_0$ (`snapshot_as_of`):

1. **Invoice Visibility & Versioned Field Replay (`T_0`):** Only `FinancialRecord` rows with `record_type == "invoice"` and effective `issue_date <= T_0` (falling back to `created_at.date()` when `issue_date IS NULL`, flagged in `feature_metadata`) enter the snapshot. Non-invoices (`purchase_order`, `grn`, `delivery_note`) are excluded. Whenever human field corrections were applied via `PATCH /api/v1/records/{id}` (`extraction_data["corrections"]` with `corrected_at`), post-cutoff changes (`corrected_at.date() > T_0`) are deterministically rolled back to their `"before"` values; unlogged SQL/ORM edits bypassing `PATCH` have no separate SQL `financial_record_versions` table and therefore remain an explicit architectural limitation.
2. **Causal Balance Reconstruction:**
   - **Adjustments:** Included only when `verification_status IN {"verified", "confirmed"}` and `effective_date <= T_0`. (Adjustment verification timestamps are not versioned separately from `effective_date`.)
   - **Payment Allocations (`PaymentMatch`):** Visible only when `transaction_date` (or `created_at.date()`) `<= T_0`. Match status is replayed from `VerificationEvent` rows with `created_at.date() <= T_0` (or `verified_at.date()` / `reversed_at.date()` `<= T_0` when audit events were not seeded); pre-cutoff matches approved or rejected after `T_0` preserve `"pending_review"` at `T_0`.
   - **Pending Allocations:** Tracked in `pending_payment` for transparency, but **never** reduce `confirmed_outstanding`.
   - **Critical Conflicts:** `high`-severity `Discrepancy` rows on the invoice created on or before `T_0` that were unresolved at `T_0` (`resolved_at IS NULL` while `open`, or `resolved_at.date() > T_0`) exclude the invoice from inflows even if resolved later.
3. **Eligibility & Exclusion Reasons:**
   Every visible invoice at $T_0$ receives an immutable `PointInTimeInvoiceState` row with `is_eligible` and exact `exclusion_reason` when excluded:
   - `missing_or_unsupported_currency`
   - `unverified_or_non_positive_amount` (`<= 0` or `NULL`)
   - `missing_due_date`
   - `unresolved_critical_conflict` (`extraction_status == "failed"`, unresolved high-severity `Discrepancy`, or `ReconciliationError`)
   - `overpaid_no_collectible_balance`
   - `written_off_or_cancelled` (written-off without reinstatement or cancelled)
   - `fully_settled` (`confirmed_outstanding <= 0`)

Invoices that were fully written off **and later partially recovered** (`recovery_adjustment > 0` yielding `confirmed_outstanding > 0`) remain eligible for the reinstated unpaid receivable balance (`write_off_recovery_state = "partially_recovered"`).

---

## 3. Phase 2.4.2 — Collection Timing Probability Engine

Implemented in `backend/app/services/forecasting/inflow_engine.py`.

For each eligible invoice $i$ unpaid at valuation date $T_0$, let $e_i = T_0 - \text{due\_date}_i$ be elapsed days from due date. Over forecast days $d \in \{1, \dots, H\}$, we estimate the conditional cumulative probability of collection by horizon $T_0 + d$ given survival unpaid through $T_0$:

$$F_i(d) = \widehat{P}(T \le e_i + d_{\text{eff}} \mid T > e_i)$$

### Three-Tier Adaptive Hierarchy & Cold-Start Fallback
1. **`delayed_entry_customer_km` (`sufficient_customer_history`):**
   - Active when portfolio has $\ge \text{min\_portfolio\_cleared}$ (`5`) cleared invoices **and** the scoped customer `(seller, customer, currency)` has $\ge \text{min\_customer\_cleared}$ (`3`) cleared invoices and $\ge \text{min\_risk\_at\_cutoff}$ (`2`) invoices in the delayed-entry Kaplan–Meier risk set at $e_i$.
   - Blends customer delayed-entry KM conditional probability $p_{\text{KM}}$ with portfolio aging baseline $p_{\text{aging}}$ via empirical-Bayes shrinkage $w = \frac{n_{\text{risk}}}{n_{\text{risk}} + 5}$, bounded within $[\epsilon, 1 - \epsilon]$.
2. **`portfolio_aging_fallback` (`sufficient_portfolio_history`):**
   - Active when portfolio has $\ge 5$ cleared invoices, but the specific customer history is below threshold. Uses `OutstandingInvoiceAgingBaseline`.
3. **`due_date_cold_start_prior` (`insufficient_history`):**
   - Active when portfolio has $< 5$ cleared invoices at $T_0$. Uses a deterministic, smooth logistic survival prior centered at due date ($S(t) = \frac{1}{1 + \exp(t / 14)}$), reporting `data_sufficiency = "insufficient_history"` and `uncertainty_calibrated = False`.

All curves pass through `_enforce_monotonic_daily_curve` so $0 \le F_i(1) \le F_i(2) \le \dots \le F_i(H) \le 1$.

---

## 4. Phase 2.4.3 — Cash-Inflow Aggregation & Penny Reconciliation

For eligible invoice $i$ with confirmed outstanding $B_i > 0$:

- **Cumulative expected inflow through day $d$:** $E_i(d) = \text{round}_{0.01}(B_i \cdot F_i(d))$, clamped so $0 \le E_i(d-1) \le E_i(d) \le B_i$.
- **Daily marginal inflow:** $\Delta E_i(T_0 + d) = E_i(d) - E_i(d-1) \ge 0$.
- Because daily marginal inflows are exact first differences of rounded cumulative values with $E_i(0) = 0$, $\sum_{d=1}^{H} \Delta E_i(T_0 + d) \equiv E_i(H)$ holds to the exact cent (`0.01`), guaranteeing:
  - Daily, weekly (`Monday–Sunday` ISO weeks), and monthly bucket sums reconcile identically to `expected_inflow_horizon` per currency.
  - Double counting across buckets or currencies is impossible.
  - Expected inflows never exceed verified `confirmed_outstanding`.

---

## 5. Phase 2.4.4 — Scenarios & Uncertainty Representation

Rather than applying arbitrary multiplicative haircuts to dollar balances, scenarios shift collection **timing** along the monotone hazard curve: $d_{\text{eff}} = \max(0, d + \Delta_{\text{scenario}})$.

- **Empirical Delay-IQR Sensitivity (`observed_cleared_history_count >= 20`):** Empirical payment-delay IQR anchors timing shifts ($\Delta_{\text{opt}} = \max(1, \text{round}(q_{50} - q_{25})) > 0$, $\Delta_{\text{cons}} = -\max(1, \text{round}(q_{75} - q_{50})) < 0$), reported under `model_metadata.scenario_method = "empirical_delay_iqr_sensitivity"`. Because empirical IQR timing shifts are in-sample sensitivity heuristics rather than out-of-sample calibrated prediction intervals, `uncertainty_calibrated` remains `False` until conformal/out-of-sample interval calibration is formally validated.
- **Prior Sensitivity Mode (`< 20` cleared invoices):** Uses explicit prior timing shifts ($\Delta_{\text{opt}} = +7$ days earlier, $\Delta_{\text{cons}} = -14$ days later) under `model_metadata.scenario_method = "prior_timing_sensitivity"` with `uncertainty_calibrated = False`.
- **Ordering Guarantee:** Because $d_{\text{eff}}^{\text{cons}} \le d_{\text{eff}}^{\text{exp}} \le d_{\text{eff}}^{\text{opt}}$ on monotone $F_i(\cdot)$, every invoice and currency total satisfies:
  $$\text{ExpectedInflow}_{\text{conservative}} \le \text{ExpectedInflow}_{\text{expected}} \le \text{ExpectedInflow}_{\text{optimistic}}$$

---

## 6. Database Persistence & Immutability (`0004`)

Alembic migration `20261211_0004_phase2_4_cash_inflow_forecasting.py` adds four additive PostgreSQL tables without modifying Phase 1–2.3 tables:
- `forecast_runs` (SHA-256 `idempotency_key` over `(snapshot_as_of, horizon_days, scenario, currency_filter, model_name, model_version)`)
- `forecast_invoice_snapshots` (persists both eligible and excluded invoices with full ledger snapshot and exclusion reasons)
- `forecast_time_buckets` (`daily`, `weekly`, `monthly` currency-isolated inflows)
- `forecast_evaluations` (persists point-in-time backtest evaluations across cutoffs, horizons, currencies, and baselines)

Later edits, confirmations, adjustments, or reversals to `financial_records` never mutate persisted `forecast_runs`, `forecast_invoice_snapshots`, or `forecast_time_buckets`.
