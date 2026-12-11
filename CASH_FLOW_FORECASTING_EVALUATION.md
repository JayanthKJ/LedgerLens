# LedgerLens Phase 2.4 — Receivables Cash-Inflow Forecasting Evaluation Methodology & Limitations

**Model Identifier:** `ledgerlens_delayed_entry_cash_inflow_v1` (`v2.4.0`)  
**Related Historical Timing Audit:** [data/evaluation/forecasting/evaluation_audit.md](file:///d:/ledgerlens/data/evaluation/forecasting/evaluation_audit.md)

---

## 1. Evaluation Objectives & Causal Protocol

Phase 2.4 evaluates whether expected future receivables collections generated strictly from point-in-time ledger snapshots match subsequent verified cash settlements without temporal leakage.

For each cutoff date $T_0$, horizon $h \in \{7, 14, 30, 60, 90\}$ days, and currency $c$:

1. **Snapshot Reconstruction (`T_0`):** Build `PointInTimePortfolioSnapshot` using strictly events $\le T_0$ (issue date, settlement date, verification events, adjustments, conflicts). Future invoices, payments, reversals, or ledger edits after $T_0$ are invisible.
2. **Model Predictions (`T_0`):** Fit and evaluate strictly on information $\le T_0$:
   - Primary engine: `ledgerlens_delayed_entry_cash_inflow_v1` (`conservative`, `expected`, `optimistic`)
   - Baseline 1: `due_date_cash_baseline` (predicts 100% settlement on `due_date`)
   - Baseline 2: `outstanding_invoice_aging_baseline` (Phase 2.1 portfolio aging hazard)
3. **Retrospective Target Measurement `(T_0, min(observation_cutoff, T_0 + h)]`:**
   - Sum confirmed, non-reversed payment allocations (`PaymentMatch`) settled in $(T_0, \min(\text{obs\_cutoff}, T_0 + h)]$, bounded per invoice by $[0, B_i]$.
   - Binary settlement indicator $y_i \in \{0, 1\}$ equals `1` if incremental confirmed collections in window settle $B_i$ within $0.01$.
4. **Right-Censoring Enforcement (`insufficiently_observed`):**
   - Whenever $T_0 + h > \text{observation\_cutoff}$, the horizon follow-up window is incomplete. The backtester **never** converts unobserved remaining invoices into "0 collected / defaulted" training labels; instead it marks the row `evaluation_status = "insufficiently_observed"` and leaves `mae`, `wape`, `brier_score`, and `interval_coverage` as `null`.

---

## 2. Evaluation Metrics Computed

For every `(cutoff_date, horizon_days, currency, model_name)` tuple with `evaluation_status == "evaluated"`:

| Metric | Definition | Interpretation |
|---|---|---|
| `forecast_expected_amount` | $\sum_i E_i(h)$ (currency-isolated `Decimal`) | Predicted portfolio cash inflow over $(T_0, T_0 + h]$ |
| `actual_collected_amount` | $\sum_i A_i(h)$ (currency-isolated `Decimal`) | Verified non-reversed collections over $(T_0, T_0 + h]$ |
| `cash_collection_error` | $\sum_i E_i(h) - \sum_i A_i(h)$ | Signed aggregate cash projection error (`+` = over-predicted) |
| `mae` | $\frac{1}{n} \sum_i \|E_i(h) - A_i(h)\|$ | Invoice-level expected-cash Mean Absolute Error |
| `wape` | $\frac{\sum_i \|E_i(h) - A_i(h)\|}{\sum_i A_i(h)}$ | Weighted Absolute Percentage Error (`null` when actual collections = `0.00`) |
| `brier_score` | $\frac{1}{n} \sum_i (F_i(h) - y_i)^2$ | Probabilistic calibration + discrimination score of horizon settlement probability |
| `ece` / `mce` | Expected / Max Calibration Error across 5 bins | Stored inside `metrics_detail.calibration_buckets` |
| `interval_coverage` | `null` unless `uncertainty_calibrated == true` | Uncalibrated scenario-band containment (`cons <= actual <= opt`) is recorded under `metrics_detail.scenario_band_containment_rate`; `interval_coverage` stays `null` until formal statistical PI calibration exists |

---

## 3. Historical HighRadius Limitations vs. Operational Ledger Requirements

1. **HighRadius CSV (`H2HBABBA2708.csv`) Limitations Preserved:**
   - `total_open_amount` has unresolved accounting semantics and is never mapped to `original_amount`, `confirmed_outstanding`, or collection amount targets.
   - `clear_date` supports timing-delay research only (`DelayedEntryCustomerClearanceBaseline`); it provides no partial-payment events, reversals, or write-off/default labels, and the 9,681 open benchmark rows are right-censored without follow-up outcomes.
2. **Cold-Start Ledger Behaviour (`insufficient_history`):**
   - In a freshly deployed workspace with $< 5$ settled historical invoices, `generate_cash_inflow_forecast` automatically operates in **research/cold-start mode** (`data_sufficiency = "insufficient_history"`, `uncertainty_calibrated = false`, using a smooth due-date logistic survival prior).
   - Once verified settled ledger invoices reach $\ge 5$ (portfolio) and $\ge 3$ per customer with $\ge 2$ delayed-entry risk-set observations, Phase 2.1 `DelayedEntryCustomerClearanceBaseline` activates automatically.
   - Once settled history reaches $\ge 20$ invoices, conservative/optimistic timing bounds switch from prior sensitivity (`+7` / `-14` days) to empirical payment-delay IQR sensitivity (`scenario_method = "empirical_delay_iqr_sensitivity"`), while keeping `uncertainty_calibrated = false` so in-sample IQR shifts are never mistaken for out-of-sample calibrated prediction intervals.
3. **Synthetic Data Boundary:**
   - Phase 2.2 synthetic multi-payment scenarios (`backend/app/services/forecasting/synthetic.py`) validate edge-case invariants in unit/integration tests, but are never mixed with observed application data in backtesting reports.

---

## 4. Known Remaining Limitations Before Production Model Upgrades (Phase 2.5+)

- **No Verified Cash Outflows:** Forecast covers receivables cash inflows only; AP outflows and net liquidity require a separate verified outflow ledger.
- **No Unconditional Default / Bad-Debt Risk Model:** Default probability cannot be learned until real-world write-offs and non-performing cohorts are observed across full aging cycles.
- **Zero-Actual Denominator Guard on WAPE:** Over quiet windows where `actual_collected_amount == 0.00`, `wape` returns `null` rather than raising division-by-zero or fabricating a finite percentage.
- **Cold-Start Sensitivity Precision:** Below 20 cleared historical invoices, `conservative`/`optimistic` represent structured timing sensitivity rather than empirical coverage guarantees (`interval_coverage` omitted in evaluations).
