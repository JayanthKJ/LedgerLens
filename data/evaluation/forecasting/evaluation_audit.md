# Forecasting Evaluation Audit (Phase 2.1 -> Phase 2.1.4)

Audit of the forecasting foundation across [preparation.py](file:///d:/ledgerlens/backend/app/services/forecasting/preparation.py), [outcomes.py](file:///d:/ledgerlens/backend/app/services/forecasting/outcomes.py), [features.py](file:///d:/ledgerlens/backend/app/services/forecasting/features.py), [metrics.py](file:///d:/ledgerlens/backend/app/services/forecasting/metrics.py), [baselines.py](file:///d:/ledgerlens/backend/app/services/forecasting/baselines.py), [evaluation.py](file:///d:/ledgerlens/backend/app/services/forecasting/evaluation.py), [snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py), and [backend/tests/forecasting/](file:///d:/ledgerlens/backend/tests/forecasting/).

---

## 1. Phase 2.1 & 2.1.1 Code Audit Findings

| Area | Status | Finding |
|---|---|---|
| Probability metric interpretation (`evaluation.py`) | **Corrected / Clarified** | `run_rolling_origin_backtest` filters `test_recs` to `actualClearDate is not None` (excluding all `9,681` open records via `excludedOpenUnknownCount`). Its 7d/30d/60d Brier, LogLoss, and AUC measure `P(clearDate <= dueDate + H | eventually cleared)` (**conditional on eventual clearing**), not unconditional collection probability. |
| Pooled `DueDateBaseline` AUC artifact (`evaluation.py`) | **Documented** | Within each fold, `DueDateBaseline` predicts a fold-constant probability (`rocAuc = 0.5000`, or `null` when `positiveRate = 1.0`). Pooling 3 slightly different per-fold constants yields a spurious pooled `rocAuc` (`0.5745` at 7d, `0.6134` at 30d, `0.2498` at 60d). |
| Point-in-time feature causality (`features.py`) | **Verified (Clean)** | `PointInTimeFeatureStore` and `build_point_in_time_features` strictly enforce `actualClearDate < as_of_date` (`clear_cutoff_inclusive=False` at `postingDate`) or `<= as_of_date` (`True` at end-of-day snapshot `T0`), exclude the target record (`target_key`), scope by `(businessId, customerId, currency)` and `(businessId, currency)`, and never read `isOpen`. |
| `priorOpenCountAtCutoff` (`features.py`) | **Verified with post-split caveat** | Causal through `2020-02-26`; after `2020-02-27`, the HighRadius holdout split strips `actualClearDate`, inflating apparent open counts if evaluated at `T0 > 2020-02-26`. |
| `baselines.py` `fit()` residuals | **Documented (Preserved)** | `CustomerHistoricalMedianDelayBaseline.fit()` and `EmpiricalBayesDelayBaseline.fit()` compute training residuals using full-training-window (`<= originDate`) customer medians. Zero test leakage occurs (`actualClearDate <= originDate`), though training quantile intervals are slightly sharper than out-of-sample residuals. |

---

## 2. Phase 2.1.2 Audit of `HistoricalCustomerClearanceBaseline`

Line-by-line inspection of `HistoricalCustomerClearanceBaseline` ([snapshot.py](file:///d:/ledgerlens/backend/app/services/forecasting/snapshot.py#L289-L356)):

1. **Exact probability denominator:**
   - `delays` stores sorted `(actualClearDate - dueDate).days` for `record.scopedCustomerKey` over cleared training rows (`actualClearDate <= snapshot_date`).
   - `n_surv = len(delays) - bisect_right(delays, elapsed_from_due)`, where `elapsed_from_due = (snapshot_date - record.dueDate).days`.
   - `cust_p = #{d in delays : elapsed_from_due < d <= elapsed_from_due + H} / n_surv`, blended with `OutstandingInvoiceAgingBaseline` via `w = n_surv / (n_surv + 5.0)`.
2. **Treatment of unpaid-at-`T0` & right-censored observations (Identified Defect, Preserved + Sensitivity-Checked):**
   - `sanitize_records_as_of(records, T0)` masks post-`T0` clearances to `actualClearDate = None`, and `fit()` skips them (`if rec.actualClearDate is None: continue`).
   - **Consequence:** Invoices posted `<= T0` that are still unpaid at `T0` are omitted from the customer survival risk set `n_surv` (`73.8%`–`78.7%` of evaluated rows belong to customers with at least one open invoice at `T0` whose elapsed time exceeds the target's `elapsed_from_due`). In principle, omitting overdue open invoices can induce upward (optimistic) bias, and there is no minimum `n_surv` floor before assigning `1 / (1 + 5) = 16.7%` weight to a single survivor.
   - **Empirical verification (Censoring-Aware Kaplan-Meier sensitivity check):** Re-running the exact same 6 valid snapshots (`n = 8,802`) with a full censoring-aware customer Kaplan-Meier risk set (including all unpaid-at-`T0` invoices censored at `T0 - dueDate`) yields virtually identical performance:
     - `7d`: Brier `0.0916` (vs `0.0915`), LogLoss `0.2956` (vs `0.2959`), AUC **`0.9413`** (vs **`0.9409`**), ECE `0.0203` (vs `0.0237`).
     - `30d`: Brier `0.0464` (vs `0.0462`), LogLoss `0.1653` (vs `0.1651`), AUC **`0.9400`** (vs **`0.9396`**), ECE `0.0235` (vs `0.0226`).
     - `60d`: Brier `0.0156` (vs `0.0157`), LogLoss `0.0652` (vs `0.0650`), AUC **`0.9436`** (vs **`0.9421`**), ECE `0.0064` (vs `0.0047`).
   - **Why aggregate estimates are not overly optimistic:** Pooled predicted vs actual clearance counts are `3,185.1 / 3,283` (`7d`), `7,792.0 / 7,967` (`30d`), and `8,513.5 / 8,541` (`60d`), and in the small-history `1-4` bucket (`n = 387`) mean predicted rate (`0.2456`) closely tracks observed (`0.2455`), though `1-4` calibration error (`ECE = 0.0755`) is higher than `20+` (`ECE = 0.0226`).
   - `HistoricalCustomerClearanceBaseline` (`historical_customer_clearance_baseline`) is preserved unchanged as the **legacy cleared-only historical estimator**.
   - `CensoringAwareCustomerClearanceBaseline` (`censoring_aware_customer_clearance_baseline`) is preserved unchanged as the **Phase 2.1.3 common-entry censoring-aware KM estimator**.
   - **Phase 2.1.4 Delayed-Entry Audit Finding & Promotion (`DelayedEntryCustomerClearanceBaseline`):**
     - Auditing `fit_kaplan_meier_survival()` and `CensoringAwareCustomerClearanceBaseline` revealed that `n_at_risk = len(events)` initialized every historical invoice into the risk set at $t = -\infty$ (assuming common entry before the earliest negative delay), and `n_risk` checked only `exit_time > elapsed_from_due` without `entry_time <= elapsed_from_due`.
     - Because credit terms (`dueDate - postingDate`) span `0` to `120` days (`entryTime = postingDate - dueDate` ranges from `-120` to `0`), shorter-term invoices cannot clear prior to their `postingDate`; including them before `entryTime` deflated early negative-time clearing hazards (`7d` pred `0.3589` vs actual `0.3730`).
     - Added `fit_delayed_entry_kaplan_meier_survival()`, `lookup_conditional_delayed_entry_prob()`, and `DelayedEntryCustomerClearanceBaseline` (`delayed_entry_customer_clearance_baseline`) enforcing $\mathcal{R}(t) = \{j \in \mathcal{H}_s(T_0) \setminus \{i\} : L_j \le t \le U_j\}$, improving `7d` Brier (`0.0924 -> 0.0879`), `7d` LogLoss (`0.2975 -> 0.2817`), `7d` AUC (`0.9407 -> 0.9472`), and calibration ECE across all three horizons (`7d`: `0.0192 -> 0.0138`; `30d`: `0.0232 -> 0.0152`; `60d`: `0.0058 -> 0.0030`).
3. **Business and currency isolation:** Verified strictly scoped by `(businessId, customerId, currency)` and `(businessId, currency)` fallback.

### 2.1 Mathematical Definition of `DelayedEntryCustomerClearanceBaseline`
For a target invoice $i$ in scope $s = (\text{businessId}, \text{customerId}, \text{currency})$ evaluated at snapshot $T_0$ with elapsed due-date offset $a_i = (T_0 - \text{dueDate}_i).\text{days}$:
1. Construct the causal customer interval set $\mathcal{H}_{s}(T_0) \setminus \{i\}$ using only records posted $\le T_0$:
   - Entry time: $L_j = (\text{postingDate}_j - \text{dueDate}_j).\text{days}$
   - Exit time & indicator: $(U_j = \text{clearDate}_j - \text{dueDate}_j, e_j = 1)$ if $\text{clearDate}_j \le T_0$, else $(U_j = T_0 - \text{dueDate}_j, e_j = 0)$.
2. At each discrete time $t \in \{L_j\} \cup \{U_j\}$, entries at $t$ join $\mathcal{R}(t) = \{j : L_j \le t \le U_j\}$ first (supporting same-day `postingDate == actualClearDate`), observed payment events $d_t$ are evaluated before right-censorings $c_t$, and all exits leave immediately after $t$, with $n_t = |\mathcal{R}(t)|$.
3. Let $n_{\text{clr}} = \sum_{j \in \mathcal{H}_s \setminus \{i\}} e_j$ and $n_{\text{risk}} = \sum_{j \in \mathcal{H}_s \setminus \{i\}} \mathbb{I}(L_j \le a_i < U_j)$. If $n_{\text{clr}} < 3$ or $n_{\text{risk}} < 2$, predict the bounded `OutstandingInvoiceAgingBaseline` fallback $\hat{p}_{\text{aging}}(H)$.
4. Otherwise compute the delayed-entry conditional clearing probability directly over $(a_i, a_i + H]$ (avoiding $S(a_i)=0$ division artifacts from earlier empty risk-set gaps) and blend via Empirical Bayes shrinkage:
   $$\hat{p}_{\text{KM}}(H) = \mathrm{clip}\!\left(1 - \prod_{a_i < u \le a_i + H} \left(1 - \frac{d_u}{n_u}\right),\; 0,\; 1\right), \quad w = \frac{n_{\text{risk}}}{n_{\text{risk}} + k}, \quad k = 5.0$$
   $$\hat{p}(H) = \mathrm{clip}\!\left(w\,\hat{p}_{\text{KM}}(H) + (1 - w)\,\hat{p}_{\text{aging}}(H),\; 10^{-4},\; 1 - 10^{-4}\right)$$

---

## 3. Invoice-Snapshot Independence & Clustered Bootstrap Methodology

- **Repeated observations across the 6 valid snapshots (`2019-06-30`, `2019-08-31`, `2019-10-31`, `2019-12-31`, `2020-01-31`, `2020-02-26`):**
  - Total observations: **`8,802`**
  - Unique invoices (`sourceDocumentId`): **`8,461`** (`8,126` appear once, `329` appear twice, `6` appear 3 times → **`335` multi-snapshot invoices**, **`341` repeated observations** = `3.87%`).
  - Unique customers: **`621`** (`621` scoped and raw).
  - Because `335` slower-clearing invoices are evaluated in 2 or 3 consecutive snapshots, observations are not strictly i.i.d.; naive row-level confidence intervals slightly understate uncertainty.
- **Clustered bootstrap design (`seed = 42`, `1,000` replicates):**
  - Resamples `8,461` unique `sourceDocumentId` clusters **with replacement**, retaining all corresponding snapshot rows for each sampled invoice, and reports 2.5th–97.5th percentile 95% CIs for Brier score, ROC-AUC, and ECE.
- **Stability verdict for `~0.94` AUC:** Confirmed statistically stable across all 6 snapshot dates (`7d` AUC `0.8877`–`0.9557`; `30d` `0.8740`–`0.9545`; `60d` `0.9336`–`0.9812`), across customer-history sizes (`1-4`: `0.8758`; `5-19`: `0.9176`; `20+`: `0.9447`), and under clustered resampling (`7d` `0.9409 [0.9364, 0.9457]`, `30d` `0.9396 [0.9297, 0.9489]`, `60d` `0.9421 [0.9226, 0.9599]`), while strictly outperforming both `outstanding_invoice_aging_baseline` and `historical_portfolio_clearance_rate` with non-overlapping 95% CIs.

---

## 4. Explicit Interpretation Boundaries

- **What this evaluation establishes:** Within the pre-`2020-02-27` cleared AR cohort, customer-level historical payment delay relative to `dueDate` provides strong, temporally stable discrimination and well-calibrated short-to-medium-horizon clearing timing (`7d`/`30d`/`60d`) beyond aging alone.
- **What it does NOT establish:** It does **not** establish unconditional eventual collection probability, credit-default/bad-debt write-off rates, partial-payment recovery amounts, or general portfolio collection rates across an unpartitioned open AR ledger.
- **Why unconditional eventual collection probability cannot be estimated here:** Pre-`2020-02-27` rows were selected as `isOpen = 0` (`100%` eventually cleared by `2020-05-22`), whereas `2020-02-27+` open rows (`9,681` deduplicated `RV`) have stripped `clear_date` labels.
- **Required additional observations for default/non-payment risk:** An unpartitioned longitudinal invoice + cash-application ledger containing true defaulted/written-off/disputed invoices alongside settled invoices over full multi-month follow-up windows, plus verified original amounts and `bank_transactions`/`payment_matches` allocations.
