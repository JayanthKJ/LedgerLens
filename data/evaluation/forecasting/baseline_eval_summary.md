# Phase 2.1 - 2.1.4 Baseline Backtest Summary

- **Dataset:** `sample_data/dataset.csv` (SHA-256: `139482BDC3325A734474D08F48CEEE71AB67C84B106F2A0C0FE9479D71BE8431`)
- **Raw rows -> Deduplicated:** `50000` -> `48839` (`48833` RV, `6` X2)
- **RV Cleared / Open:** `39152` cleared / `9681` open (excluded from unlabelled denominators)
- **Portfolio model roles:**
  - `historical_portfolio_clearance_rate`: scoped portfolio base rate
  - `outstanding_invoice_aging_baseline`: invoice-aging fallback (used for cold-start / below-minimum customer history)
  - `historical_customer_clearance_baseline`: legacy Phase 2.1.1 cleared-only customer estimator (preserved for comparison)
  - `censoring_aware_customer_clearance_baseline`: Phase 2.1.3 censoring-aware KM estimator (assumes common entry, preserved for comparison)
  - `delayed_entry_customer_clearance_baseline`: Phase 2.1.4 left-truncated delayed-entry KM estimator (`entryTime = postingDate - dueDate <= t <= exitTime`, `min_customer_cleared=3`, `min_risk_at_cutoff=2`, `shrinkage_k=5.0`)

## 1. Phase 2.1 Invoice-Level Rolling-Origin Backtest (Preserved)

> **Probability Semantics Note:** The 7d/30d/60d probability metrics below exclude all `9,681` open records with unknown clearing dates and therefore measure `P(cleared <= dueDate + H | eventually cleared)` (**conditional on eventual clearing**), not unconditional collection probability.

| Model | N | MAE (d) | RMSE (d) | MedAE (d) | Pinball q10 | Pinball q50 | Pinball q90 | Cond. 7d Brier | Cond. 7d AUC | Cond. 30d Brier | Cond. 30d AUC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `due_date_baseline` | 15442 | 4.248 | 9.215 | 2.000 | 1.964 | 2.124 | 2.283 | 0.0573 | 0.5745 | 0.0179 | 0.6134 |
| `portfolio_median_baseline` | 15442 | 4.173 | 9.106 | 2.000 | 1.117 | 2.087 | 1.582 | 0.0558 | 0.6506 | 0.0178 | 0.6207 |
| `customer_historical_median_baseline` | 15442 | 2.865 | 7.057 | 1.000 | 1.020 | 1.433 | 0.998 | 0.0386 | 0.8650 | 0.0071 | 0.9165 |
| `empirical_bayes_shrinkage_baseline` | 15442 | 2.847 | 6.850 | 1.003 | 0.994 | 1.424 | 0.998 | 0.0380 | 0.8655 | 0.0067 | 0.9225 |

## 2. Phase 2.1.1 Portfolio-Level Snapshot Backtest (Valid Snapshots Pooled)

> **Probability Semantics:** Measures `P(actualClearDate <= T0 + H | outstanding at T0)` across historical snapshots with `T0 + H <= 2020-05-22` and `>= 95%` label coverage (`2019-06-30`, `2019-08-31`, `2019-10-31`, `2019-12-31`, `2020-01-31`, `2020-02-26`). Snapshots `2020-02-27`, `2020-03-31`, and `2020-04-30` are marked `insufficiently_observed`. Because pre-Feb-27 rows belong to the cleared partition, this reflects timing within the pre-split cleared cohort rather than unconditional credit-default risk.

| Model | Horizon | Valid N | Observed Rate | Actual Cleared | Predicted Cleared | Count Error | Brier | LogLoss | ROC-AUC | ECE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `historical_portfolio_clearance_rate` | 7d | 8802 | 0.3730 | 3283 | 3198.1 | -84.9 | 0.2316 | 0.6547 | 0.5214 | 0.0111 |
| `historical_portfolio_clearance_rate` | 30d | 8802 | 0.9051 | 7967 | 7779.5 | -187.5 | 0.0838 | 0.3064 | 0.5553 | 0.0219 |
| `historical_portfolio_clearance_rate` | 60d | 8802 | 0.9703 | 8541 | 8509.5 | -31.5 | 0.0285 | 0.1311 | 0.5399 | 0.0036 |
| `outstanding_invoice_aging_baseline` | 7d | 8802 | 0.3730 | 3283 | 3026.5 | -256.5 | 0.2000 | 0.5729 | 0.7125 | 0.0408 |
| `outstanding_invoice_aging_baseline` | 30d | 8802 | 0.9051 | 7967 | 7739.3 | -227.7 | 0.0701 | 0.2284 | 0.8674 | 0.0259 |
| `outstanding_invoice_aging_baseline` | 60d | 8802 | 0.9703 | 8541 | 8501.0 | -40.0 | 0.0274 | 0.1095 | 0.8284 | 0.0045 |
| `historical_customer_clearance_baseline` | 7d | 8802 | 0.3730 | 3283 | 3185.1 | -97.9 | 0.0915 | 0.2959 | 0.9409 | 0.0237 |
| `historical_customer_clearance_baseline` | 30d | 8802 | 0.9051 | 7967 | 7792.0 | -175.0 | 0.0462 | 0.1651 | 0.9396 | 0.0226 |
| `historical_customer_clearance_baseline` | 60d | 8802 | 0.9703 | 8541 | 8513.5 | -27.5 | 0.0157 | 0.0650 | 0.9421 | 0.0047 |
| `censoring_aware_customer_clearance_baseline` | 7d | 8802 | 0.3730 | 3283 | 3158.8 | -124.2 | 0.0924 | 0.2975 | 0.9407 | 0.0192 |
| `censoring_aware_customer_clearance_baseline` | 30d | 8802 | 0.9051 | 7967 | 7763.0 | -204.0 | 0.0472 | 0.1670 | 0.9391 | 0.0232 |
| `censoring_aware_customer_clearance_baseline` | 60d | 8802 | 0.9703 | 8541 | 8494.0 | -47.0 | 0.0159 | 0.0662 | 0.9426 | 0.0058 |
| `delayed_entry_customer_clearance_baseline` | 7d | 8802 | 0.3730 | 3283 | 3231.4 | -51.6 | 0.0879 | 0.2817 | 0.9472 | 0.0138 |
| `delayed_entry_customer_clearance_baseline` | 30d | 8802 | 0.9051 | 7967 | 7839.4 | -127.6 | 0.0481 | 0.1647 | 0.9354 | 0.0152 |
| `delayed_entry_customer_clearance_baseline` | 60d | 8802 | 0.9703 | 8541 | 8551.1 | +10.1 | 0.0191 | 0.0748 | 0.9353 | 0.0030 |

## 3. Phase 2.1.2 Invoice-Snapshot Independence & Clustered Bootstrap 95% CIs

- **Total valid observations:** `8802` across `6` snapshots
- **Unique invoices:** `8461` (`335` appear in >=2 snapshots; `341` repeated observations; distribution `{1: 8126, 2: 329, 3: 6}`)
- **Unique scoped customers:** `621`
- **Bootstrap methodology:** `1,000` cluster bootstrap replicates (`seed = 42`) resampling unique `sourceDocumentId` clusters with replacement and retaining all snapshot observations per sampled invoice.

| Model | Horizon | Brier (95% CI) | ROC-AUC (95% CI) | ECE (95% CI) |
|---|---:|---|---|---|
| `historical_portfolio_clearance_rate` | 7d | 0.2316 [0.2289, 0.2344] | 0.5214 [0.5099, 0.5333] | 0.0111 [0.0019, 0.0215] |
| `historical_portfolio_clearance_rate` | 30d | 0.0838 [0.0790, 0.0887] | 0.5553 [0.5317, 0.5755] | 0.0219 [0.0155, 0.0285] |
| `historical_portfolio_clearance_rate` | 60d | 0.0285 [0.0253, 0.0323] | 0.5399 [0.5037, 0.5793] | 0.0036 [0.0009, 0.0070] |
| `outstanding_invoice_aging_baseline` | 7d | 0.2000 [0.1964, 0.2036] | 0.7125 [0.7013, 0.7225] | 0.0408 [0.0319, 0.0503] |
| `outstanding_invoice_aging_baseline` | 30d | 0.0701 [0.0667, 0.0734] | 0.8674 [0.8560, 0.8788] | 0.0259 [0.0215, 0.0320] |
| `outstanding_invoice_aging_baseline` | 60d | 0.0274 [0.0245, 0.0307] | 0.8284 [0.8105, 0.8449] | 0.0045 [0.0031, 0.0083] |
| `historical_customer_clearance_baseline` | 7d | 0.0915 [0.0875, 0.0953] | 0.9409 [0.9364, 0.9457] | 0.0237 [0.0196, 0.0308] |
| `historical_customer_clearance_baseline` | 30d | 0.0462 [0.0426, 0.0497] | 0.9396 [0.9297, 0.9489] | 0.0226 [0.0191, 0.0273] |
| `historical_customer_clearance_baseline` | 60d | 0.0157 [0.0133, 0.0181] | 0.9421 [0.9226, 0.9599] | 0.0047 [0.0034, 0.0078] |
| `censoring_aware_customer_clearance_baseline` | 7d | 0.0924 [0.0882, 0.0961] | 0.9407 [0.9361, 0.9453] | 0.0192 [0.0166, 0.0269] |
| `censoring_aware_customer_clearance_baseline` | 30d | 0.0472 [0.0437, 0.0507] | 0.9391 [0.9294, 0.9481] | 0.0232 [0.0200, 0.0281] |
| `censoring_aware_customer_clearance_baseline` | 60d | 0.0159 [0.0135, 0.0182] | 0.9426 [0.9249, 0.9597] | 0.0058 [0.0042, 0.0089] |
| `delayed_entry_customer_clearance_baseline` | 7d | 0.0879 [0.0839, 0.0916] | 0.9472 [0.9431, 0.9516] | 0.0138 [0.0114, 0.0217] |
| `delayed_entry_customer_clearance_baseline` | 30d | 0.0481 [0.0447, 0.0513] | 0.9354 [0.9262, 0.9444] | 0.0152 [0.0124, 0.0204] |
| `delayed_entry_customer_clearance_baseline` | 60d | 0.0191 [0.0167, 0.0220] | 0.9353 [0.9175, 0.9520] | 0.0030 [0.0025, 0.0068] |

## 4. Per-Snapshot Performance (Valid Snapshots)

| Snapshot T0 | Horizon | N | Obs Rate | Model | Pred Rate | Brier | LogLoss | AUC | ECE |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| `2019-06-30` | 7d | 1901 | 0.3593 | `historical_portfolio_clearance_rate` | 0.3556 | 0.2272 | 0.6449 | 0.5251 | 0.0064 |
| `2019-06-30` | 7d | 1901 | 0.3593 | `outstanding_invoice_aging_baseline` | 0.3638 | 0.1853 | 0.5433 | 0.7290 | 0.0185 |
| `2019-06-30` | 7d | 1901 | 0.3593 | `historical_customer_clearance_baseline` | 0.4252 | 0.1095 | 0.3430 | 0.9300 | 0.0713 |
| `2019-06-30` | 7d | 1901 | 0.3593 | `censoring_aware_customer_clearance_baseline` | 0.4188 | 0.1091 | 0.3409 | 0.9290 | 0.0640 |
| `2019-06-30` | 7d | 1901 | 0.3593 | `delayed_entry_customer_clearance_baseline` | 0.4270 | 0.1047 | 0.3272 | 0.9394 | 0.0677 |
| `2019-06-30` | 30d | 1901 | 0.8659 | `historical_portfolio_clearance_rate` | 0.8785 | 0.1130 | 0.3849 | 0.5481 | 0.0154 |
| `2019-06-30` | 30d | 1901 | 0.8659 | `outstanding_invoice_aging_baseline` | 0.8871 | 0.0826 | 0.2626 | 0.8725 | 0.0236 |
| `2019-06-30` | 30d | 1901 | 0.8659 | `historical_customer_clearance_baseline` | 0.8875 | 0.0466 | 0.1669 | 0.9536 | 0.0279 |
| `2019-06-30` | 30d | 1901 | 0.8659 | `censoring_aware_customer_clearance_baseline` | 0.8812 | 0.0468 | 0.1664 | 0.9514 | 0.0197 |
| `2019-06-30` | 30d | 1901 | 0.8659 | `delayed_entry_customer_clearance_baseline` | 0.8927 | 0.0513 | 0.1779 | 0.9498 | 0.0293 |
| `2019-06-30` | 60d | 1901 | 0.9516 | `historical_portfolio_clearance_rate` | 0.9644 | 0.0452 | 0.1901 | 0.5698 | 0.0128 |
| `2019-06-30` | 60d | 1901 | 0.9516 | `outstanding_invoice_aging_baseline` | 0.9671 | 0.0426 | 0.1548 | 0.8546 | 0.0174 |
| `2019-06-30` | 60d | 1901 | 0.9516 | `historical_customer_clearance_baseline` | 0.9579 | 0.0201 | 0.0862 | 0.9382 | 0.0137 |
| `2019-06-30` | 60d | 1901 | 0.9516 | `censoring_aware_customer_clearance_baseline` | 0.9522 | 0.0207 | 0.0886 | 0.9307 | 0.0108 |
| `2019-06-30` | 60d | 1901 | 0.9516 | `delayed_entry_customer_clearance_baseline` | 0.9664 | 0.0310 | 0.1182 | 0.9154 | 0.0230 |
| `2019-08-31` | 7d | 1852 | 0.3267 | `historical_portfolio_clearance_rate` | 0.3607 | 0.2187 | 0.6277 | 0.5248 | 0.0340 |
| `2019-08-31` | 7d | 1852 | 0.3267 | `outstanding_invoice_aging_baseline` | 0.3405 | 0.1825 | 0.5311 | 0.7209 | 0.0176 |
| `2019-08-31` | 7d | 1852 | 0.3267 | `historical_customer_clearance_baseline` | 0.3432 | 0.0740 | 0.2531 | 0.9557 | 0.0308 |
| `2019-08-31` | 7d | 1852 | 0.3267 | `censoring_aware_customer_clearance_baseline` | 0.3410 | 0.0746 | 0.2539 | 0.9555 | 0.0278 |
| `2019-08-31` | 7d | 1852 | 0.3267 | `delayed_entry_customer_clearance_baseline` | 0.3483 | 0.0714 | 0.2400 | 0.9616 | 0.0353 |
| `2019-08-31` | 30d | 1852 | 0.8763 | `historical_portfolio_clearance_rate` | 0.8806 | 0.1042 | 0.3619 | 0.5451 | 0.0062 |
| `2019-08-31` | 30d | 1852 | 0.8763 | `outstanding_invoice_aging_baseline` | 0.8724 | 0.0742 | 0.2359 | 0.8917 | 0.0154 |
| `2019-08-31` | 30d | 1852 | 0.8763 | `historical_customer_clearance_baseline` | 0.8566 | 0.0460 | 0.1636 | 0.9545 | 0.0283 |
| `2019-08-31` | 30d | 1852 | 0.8763 | `censoring_aware_customer_clearance_baseline` | 0.8540 | 0.0464 | 0.1649 | 0.9537 | 0.0249 |
| `2019-08-31` | 30d | 1852 | 0.8763 | `delayed_entry_customer_clearance_baseline` | 0.8690 | 0.0519 | 0.1774 | 0.9461 | 0.0242 |
| `2019-08-31` | 60d | 1852 | 0.9525 | `historical_portfolio_clearance_rate` | 0.9640 | 0.0448 | 0.1891 | 0.5434 | 0.0115 |
| `2019-08-31` | 60d | 1852 | 0.9525 | `outstanding_invoice_aging_baseline` | 0.9620 | 0.0413 | 0.1511 | 0.8337 | 0.0111 |
| `2019-08-31` | 60d | 1852 | 0.9525 | `historical_customer_clearance_baseline` | 0.9541 | 0.0203 | 0.0814 | 0.9528 | 0.0087 |
| `2019-08-31` | 60d | 1852 | 0.9525 | `censoring_aware_customer_clearance_baseline` | 0.9521 | 0.0202 | 0.0822 | 0.9493 | 0.0073 |
| `2019-08-31` | 60d | 1852 | 0.9525 | `delayed_entry_customer_clearance_baseline` | 0.9623 | 0.0265 | 0.0979 | 0.9472 | 0.0122 |
| `2019-10-31` | 7d | 1860 | 0.4097 | `historical_portfolio_clearance_rate` | 0.3577 | 0.2413 | 0.6746 | 0.5304 | 0.0536 |
| `2019-10-31` | 7d | 1860 | 0.4097 | `outstanding_invoice_aging_baseline` | 0.3377 | 0.2163 | 0.6084 | 0.6791 | 0.0869 |
| `2019-10-31` | 7d | 1860 | 0.4097 | `historical_customer_clearance_baseline` | 0.3650 | 0.0937 | 0.2974 | 0.9467 | 0.0511 |
| `2019-10-31` | 7d | 1860 | 0.4097 | `censoring_aware_customer_clearance_baseline` | 0.3619 | 0.0959 | 0.3025 | 0.9452 | 0.0549 |
| `2019-10-31` | 7d | 1860 | 0.4097 | `delayed_entry_customer_clearance_baseline` | 0.3681 | 0.0933 | 0.2951 | 0.9477 | 0.0481 |
| `2019-10-31` | 30d | 1860 | 0.9425 | `historical_portfolio_clearance_rate` | 0.8726 | 0.0584 | 0.2403 | 0.6012 | 0.0718 |
| `2019-10-31` | 30d | 1860 | 0.9425 | `outstanding_invoice_aging_baseline` | 0.8660 | 0.0655 | 0.2214 | 0.8242 | 0.0764 |
| `2019-10-31` | 30d | 1860 | 0.9425 | `historical_customer_clearance_baseline` | 0.9059 | 0.0409 | 0.1476 | 0.9078 | 0.0366 |
| `2019-10-31` | 30d | 1860 | 0.9425 | `censoring_aware_customer_clearance_baseline` | 0.9021 | 0.0435 | 0.1546 | 0.9017 | 0.0404 |
| `2019-10-31` | 30d | 1860 | 0.9425 | `delayed_entry_customer_clearance_baseline` | 0.8989 | 0.0451 | 0.1600 | 0.8974 | 0.0435 |
| `2019-10-31` | 60d | 1860 | 0.9995 | `historical_portfolio_clearance_rate` | 0.9624 | 0.0025 | 0.0405 | 0.4492 | 0.0371 |
| `2019-10-31` | 60d | 1860 | 0.9995 | `outstanding_invoice_aging_baseline` | 0.9601 | 0.0049 | 0.0434 | 0.8943 | 0.0394 |
| `2019-10-31` | 60d | 1860 | 0.9995 | `historical_customer_clearance_baseline` | 0.9821 | 0.0035 | 0.0216 | 0.9336 | 0.0173 |
| `2019-10-31` | 60d | 1860 | 0.9995 | `censoring_aware_customer_clearance_baseline` | 0.9807 | 0.0039 | 0.0234 | 0.9309 | 0.0188 |
| `2019-10-31` | 60d | 1860 | 0.9995 | `delayed_entry_customer_clearance_baseline` | 0.9792 | 0.0035 | 0.0244 | 0.9169 | 0.0203 |
| `2019-12-31` | 7d | 188 | 0.0053 | `historical_portfolio_clearance_rate` | 0.3847 | 0.1492 | 0.4882 | 0.5294 | 0.3794 |
| `2019-12-31` | 7d | 188 | 0.0053 | `outstanding_invoice_aging_baseline` | 0.2793 | 0.1103 | 0.3580 | 0.6952 | 0.2740 |
| `2019-12-31` | 7d | 188 | 0.0053 | `historical_customer_clearance_baseline` | 0.0254 | 0.0085 | 0.0426 | 0.8877 | 0.0201 |
| `2019-12-31` | 7d | 188 | 0.0053 | `censoring_aware_customer_clearance_baseline` | 0.0254 | 0.0085 | 0.0426 | 0.8877 | 0.0200 |
| `2019-12-31` | 7d | 188 | 0.0053 | `delayed_entry_customer_clearance_baseline` | 0.0269 | 0.0090 | 0.0445 | 0.8877 | 0.0216 |
| `2019-12-31` | 30d | 188 | 0.9574 | `historical_portfolio_clearance_rate` | 0.8980 | 0.0442 | 0.1995 | 0.6000 | 0.0594 |
| `2019-12-31` | 30d | 188 | 0.9574 | `outstanding_invoice_aging_baseline` | 0.8530 | 0.0743 | 0.2451 | 0.7306 | 0.1116 |
| `2019-12-31` | 30d | 188 | 0.9574 | `historical_customer_clearance_baseline` | 0.9641 | 0.0182 | 0.0933 | 0.8740 | 0.0166 |
| `2019-12-31` | 30d | 188 | 0.9574 | `censoring_aware_customer_clearance_baseline` | 0.9641 | 0.0182 | 0.0932 | 0.8740 | 0.0166 |
| `2019-12-31` | 30d | 188 | 0.9574 | `delayed_entry_customer_clearance_baseline` | 0.9659 | 0.0194 | 0.0936 | 0.8851 | 0.0196 |
| `2019-12-31` | 60d | 188 | 0.9894 | `historical_portfolio_clearance_rate` | 0.9719 | 0.0107 | 0.0643 | 0.7231 | 0.0174 |
| `2019-12-31` | 60d | 188 | 0.9894 | `outstanding_invoice_aging_baseline` | 0.9630 | 0.0125 | 0.0685 | 0.7473 | 0.0263 |
| `2019-12-31` | 60d | 188 | 0.9894 | `historical_customer_clearance_baseline` | 0.9951 | 0.0099 | 0.0406 | 0.9812 | 0.0058 |
| `2019-12-31` | 60d | 188 | 0.9894 | `censoring_aware_customer_clearance_baseline` | 0.9951 | 0.0099 | 0.0406 | 0.9812 | 0.0058 |
| `2019-12-31` | 60d | 188 | 0.9894 | `delayed_entry_customer_clearance_baseline` | 0.9945 | 0.0098 | 0.0380 | 0.9866 | 0.0052 |
| `2020-01-31` | 7d | 1365 | 0.4117 | `historical_portfolio_clearance_rate` | 0.3726 | 0.2417 | 0.6760 | 0.5244 | 0.0391 |
| `2020-01-31` | 7d | 1365 | 0.4117 | `outstanding_invoice_aging_baseline` | 0.3506 | 0.2136 | 0.5986 | 0.6896 | 0.0969 |
| `2020-01-31` | 7d | 1365 | 0.4117 | `historical_customer_clearance_baseline` | 0.3746 | 0.0834 | 0.2726 | 0.9527 | 0.0452 |
| `2020-01-31` | 7d | 1365 | 0.4117 | `censoring_aware_customer_clearance_baseline` | 0.3738 | 0.0838 | 0.2732 | 0.9526 | 0.0459 |
| `2020-01-31` | 7d | 1365 | 0.4117 | `delayed_entry_customer_clearance_baseline` | 0.3823 | 0.0800 | 0.2634 | 0.9566 | 0.0378 |
| `2020-01-31` | 30d | 1365 | 0.9363 | `historical_portfolio_clearance_rate` | 0.8951 | 0.0572 | 0.2320 | 0.6451 | 0.0510 |
| `2020-01-31` | 30d | 1365 | 0.9363 | `outstanding_invoice_aging_baseline` | 0.9045 | 0.0540 | 0.1813 | 0.8854 | 0.0417 |
| `2020-01-31` | 30d | 1365 | 0.9363 | `historical_customer_clearance_baseline` | 0.9127 | 0.0401 | 0.1424 | 0.9365 | 0.0269 |
| `2020-01-31` | 30d | 1365 | 0.9363 | `censoring_aware_customer_clearance_baseline` | 0.9120 | 0.0406 | 0.1434 | 0.9362 | 0.0271 |
| `2020-01-31` | 30d | 1365 | 0.9363 | `delayed_entry_customer_clearance_baseline` | 0.9131 | 0.0410 | 0.1407 | 0.9349 | 0.0255 |
| `2020-01-31` | 60d | 1365 | 0.9744 | `historical_portfolio_clearance_rate` | 0.9723 | 0.0248 | 0.1157 | 0.6524 | 0.0020 |
| `2020-01-31` | 60d | 1365 | 0.9744 | `outstanding_invoice_aging_baseline` | 0.9748 | 0.0240 | 0.0983 | 0.8411 | 0.0014 |
| `2020-01-31` | 60d | 1365 | 0.9744 | `historical_customer_clearance_baseline` | 0.9769 | 0.0137 | 0.0586 | 0.9478 | 0.0074 |
| `2020-01-31` | 60d | 1365 | 0.9744 | `censoring_aware_customer_clearance_baseline` | 0.9766 | 0.0139 | 0.0595 | 0.9467 | 0.0063 |
| `2020-01-31` | 60d | 1365 | 0.9744 | `delayed_entry_customer_clearance_baseline` | 0.9775 | 0.0145 | 0.0598 | 0.9436 | 0.0065 |
| `2020-02-26` | 7d | 1636 | 0.4095 | `historical_portfolio_clearance_rate` | 0.3715 | 0.2414 | 0.6755 | 0.5224 | 0.0380 |
| `2020-02-26` | 7d | 1636 | 0.4095 | `outstanding_invoice_aging_baseline` | 0.3331 | 0.2172 | 0.6172 | 0.6824 | 0.0925 |
| `2020-02-26` | 7d | 1636 | 0.4095 | `historical_customer_clearance_baseline` | 0.3339 | 0.1043 | 0.3365 | 0.9402 | 0.0784 |
| `2020-02-26` | 7d | 1636 | 0.4095 | `censoring_aware_customer_clearance_baseline` | 0.3320 | 0.1058 | 0.3405 | 0.9396 | 0.0797 |
| `2020-02-26` | 7d | 1636 | 0.4095 | `delayed_entry_customer_clearance_baseline` | 0.3442 | 0.0967 | 0.3035 | 0.9494 | 0.0653 |
| `2020-02-26` | 30d | 1636 | 0.9089 | `historical_portfolio_clearance_rate` | 0.8955 | 0.0822 | 0.3018 | 0.5551 | 0.0183 |
| `2020-02-26` | 30d | 1636 | 0.9089 | `outstanding_invoice_aging_baseline` | 0.8749 | 0.0691 | 0.2256 | 0.8681 | 0.0395 |
| `2020-02-26` | 30d | 1636 | 0.9089 | `historical_customer_clearance_baseline` | 0.8597 | 0.0601 | 0.2120 | 0.9368 | 0.0554 |
| `2020-02-26` | 30d | 1636 | 0.9089 | `censoring_aware_customer_clearance_baseline` | 0.8571 | 0.0616 | 0.2122 | 0.9397 | 0.0552 |
| `2020-02-26` | 30d | 1636 | 0.9089 | `delayed_entry_customer_clearance_baseline` | 0.8759 | 0.0526 | 0.1688 | 0.9391 | 0.0385 |
| `2020-02-26` | 60d | 1636 | 0.9737 | `historical_portfolio_clearance_rate` | 0.9724 | 0.0255 | 0.1202 | 0.5333 | 0.0013 |
| `2020-02-26` | 60d | 1636 | 0.9737 | `outstanding_invoice_aging_baseline` | 0.9680 | 0.0243 | 0.0987 | 0.8424 | 0.0064 |
| `2020-02-26` | 60d | 1636 | 0.9737 | `historical_customer_clearance_baseline` | 0.9646 | 0.0215 | 0.0790 | 0.9439 | 0.0113 |
| `2020-02-26` | 60d | 1636 | 0.9737 | `censoring_aware_customer_clearance_baseline` | 0.9637 | 0.0213 | 0.0793 | 0.9417 | 0.0123 |
| `2020-02-26` | 60d | 1636 | 0.9737 | `delayed_entry_customer_clearance_baseline` | 0.9715 | 0.0196 | 0.0722 | 0.9383 | 0.0088 |

## 5. Customer History Volume Comparison (Pooled Valid Snapshots)

| Horizon | History Bucket | N | Obs Rate | Model | Pred Rate | Brier | LogLoss | AUC | ECE |
|---:|---|---:|---:|---|---:|---:|---:|---:|---:|
| 7d | `0` | 131 | 0.2672 | `historical_portfolio_clearance_rate` | 0.3324 | 0.2036 | 0.5986 | 0.4909 | 0.0875 |
| 7d | `0` | 131 | 0.2672 | `outstanding_invoice_aging_baseline` | 0.3005 | 0.1630 | 0.5057 | 0.7365 | 0.0783 |
| 7d | `0` | 131 | 0.2672 | `historical_customer_clearance_baseline` | 0.3005 | 0.1630 | 0.5057 | 0.7365 | 0.0783 |
| 7d | `0` | 131 | 0.2672 | `censoring_aware_customer_clearance_baseline` | 0.3005 | 0.1630 | 0.5057 | 0.7365 | 0.0783 |
| 7d | `0` | 131 | 0.2672 | `delayed_entry_customer_clearance_baseline` | 0.3005 | 0.1630 | 0.5057 | 0.7365 | 0.0783 |
| 7d | `1-4` | 387 | 0.2455 | `historical_portfolio_clearance_rate` | 0.3196 | 0.1920 | 0.5702 | 0.5263 | 0.0874 |
| 7d | `1-4` | 387 | 0.2455 | `outstanding_invoice_aging_baseline` | 0.2478 | 0.1568 | 0.4690 | 0.7565 | 0.0332 |
| 7d | `1-4` | 387 | 0.2455 | `historical_customer_clearance_baseline` | 0.2456 | 0.1251 | 0.3900 | 0.8758 | 0.0755 |
| 7d | `1-4` | 387 | 0.2455 | `censoring_aware_customer_clearance_baseline` | 0.2451 | 0.1404 | 0.4302 | 0.8266 | 0.0402 |
| 7d | `1-4` | 387 | 0.2455 | `delayed_entry_customer_clearance_baseline` | 0.2455 | 0.1405 | 0.4307 | 0.8256 | 0.0411 |
| 7d | `5-19` | 782 | 0.2379 | `historical_portfolio_clearance_rate` | 0.3237 | 0.1834 | 0.5480 | 0.5500 | 0.0858 |
| 7d | `5-19` | 782 | 0.2379 | `outstanding_invoice_aging_baseline` | 0.2702 | 0.1492 | 0.4476 | 0.7670 | 0.0423 |
| 7d | `5-19` | 782 | 0.2379 | `historical_customer_clearance_baseline` | 0.2619 | 0.0914 | 0.3070 | 0.9176 | 0.0494 |
| 7d | `5-19` | 782 | 0.2379 | `censoring_aware_customer_clearance_baseline` | 0.2596 | 0.0911 | 0.3050 | 0.9190 | 0.0447 |
| 7d | `5-19` | 782 | 0.2379 | `delayed_entry_customer_clearance_baseline` | 0.2610 | 0.0908 | 0.3036 | 0.9193 | 0.0460 |
| 7d | `20+` | 7502 | 0.3955 | `historical_portfolio_clearance_rate` | 0.3703 | 0.2392 | 0.6712 | 0.5082 | 0.0257 |
| 7d | `20+` | 7502 | 0.3955 | `outstanding_invoice_aging_baseline` | 0.3572 | 0.2082 | 0.5924 | 0.6967 | 0.0494 |
| 7d | `20+` | 7502 | 0.3955 | `historical_customer_clearance_baseline` | 0.3793 | 0.0886 | 0.2862 | 0.9447 | 0.0226 |
| 7d | `20+` | 7502 | 0.3955 | `censoring_aware_customer_clearance_baseline` | 0.3761 | 0.0888 | 0.2863 | 0.9452 | 0.0221 |
| 7d | `20+` | 7502 | 0.3955 | `delayed_entry_customer_clearance_baseline` | 0.3856 | 0.0836 | 0.2679 | 0.9526 | 0.0204 |
| 30d | `0` | 131 | 0.7634 | `historical_portfolio_clearance_rate` | 0.8410 | 0.1902 | 0.5886 | 0.5415 | 0.1080 |
| 30d | `0` | 131 | 0.7634 | `outstanding_invoice_aging_baseline` | 0.7935 | 0.1503 | 0.4944 | 0.7781 | 0.0876 |
| 30d | `0` | 131 | 0.7634 | `historical_customer_clearance_baseline` | 0.7935 | 0.1503 | 0.4944 | 0.7781 | 0.0876 |
| 30d | `0` | 131 | 0.7634 | `censoring_aware_customer_clearance_baseline` | 0.7935 | 0.1503 | 0.4944 | 0.7781 | 0.0876 |
| 30d | `0` | 131 | 0.7634 | `delayed_entry_customer_clearance_baseline` | 0.7935 | 0.1503 | 0.4944 | 0.7781 | 0.0876 |
| 30d | `1-4` | 387 | 0.7804 | `historical_portfolio_clearance_rate` | 0.8292 | 0.1819 | 0.5666 | 0.4909 | 0.1079 |
| 30d | `1-4` | 387 | 0.7804 | `outstanding_invoice_aging_baseline` | 0.7715 | 0.1394 | 0.4160 | 0.7930 | 0.0355 |
| 30d | `1-4` | 387 | 0.7804 | `historical_customer_clearance_baseline` | 0.7691 | 0.1102 | 0.3537 | 0.8847 | 0.0772 |
| 30d | `1-4` | 387 | 0.7804 | `censoring_aware_customer_clearance_baseline` | 0.7644 | 0.1221 | 0.3781 | 0.8505 | 0.0406 |
| 30d | `1-4` | 387 | 0.7804 | `delayed_entry_customer_clearance_baseline` | 0.7645 | 0.1238 | 0.3800 | 0.8470 | 0.0375 |
| 30d | `5-19` | 782 | 0.7916 | `historical_portfolio_clearance_rate` | 0.8312 | 0.1620 | 0.5102 | 0.5782 | 0.0597 |
| 30d | `5-19` | 782 | 0.7916 | `outstanding_invoice_aging_baseline` | 0.7932 | 0.1184 | 0.3677 | 0.8394 | 0.0402 |
| 30d | `5-19` | 782 | 0.7916 | `historical_customer_clearance_baseline` | 0.7742 | 0.0692 | 0.2514 | 0.9333 | 0.0446 |
| 30d | `5-19` | 782 | 0.7916 | `censoring_aware_customer_clearance_baseline` | 0.7697 | 0.0688 | 0.2501 | 0.9337 | 0.0410 |
| 30d | `5-19` | 782 | 0.7916 | `delayed_entry_customer_clearance_baseline` | 0.7818 | 0.0753 | 0.2662 | 0.9264 | 0.0402 |
| 30d | `20+` | 7502 | 0.9259 | `historical_portfolio_clearance_rate` | 0.8929 | 0.0687 | 0.2668 | 0.5300 | 0.0354 |
| 30d | `20+` | 7502 | 0.9259 | `outstanding_invoice_aging_baseline` | 0.8953 | 0.0601 | 0.1996 | 0.8663 | 0.0322 |
| 30d | `20+` | 7502 | 0.9259 | `historical_customer_clearance_baseline` | 0.9044 | 0.0386 | 0.1407 | 0.9432 | 0.0236 |
| 30d | `20+` | 7502 | 0.9259 | `censoring_aware_customer_clearance_baseline` | 0.9013 | 0.0393 | 0.1417 | 0.9439 | 0.0246 |
| 30d | `20+` | 7502 | 0.9259 | `delayed_entry_customer_clearance_baseline` | 0.9102 | 0.0395 | 0.1373 | 0.9395 | 0.0164 |
| 60d | `0` | 131 | 0.9084 | `historical_portfolio_clearance_rate` | 0.9481 | 0.0841 | 0.3238 | 0.6320 | 0.0462 |
| 60d | `0` | 131 | 0.9084 | `outstanding_invoice_aging_baseline` | 0.9389 | 0.0783 | 0.2827 | 0.7349 | 0.0305 |
| 60d | `0` | 131 | 0.9084 | `historical_customer_clearance_baseline` | 0.9389 | 0.0783 | 0.2827 | 0.7349 | 0.0305 |
| 60d | `0` | 131 | 0.9084 | `censoring_aware_customer_clearance_baseline` | 0.9389 | 0.0783 | 0.2827 | 0.7349 | 0.0305 |
| 60d | `0` | 131 | 0.9084 | `delayed_entry_customer_clearance_baseline` | 0.9389 | 0.0783 | 0.2827 | 0.7349 | 0.0305 |
| 60d | `1-4` | 387 | 0.9276 | `historical_portfolio_clearance_rate` | 0.9470 | 0.0679 | 0.2713 | 0.5306 | 0.0354 |
| 60d | `1-4` | 387 | 0.9276 | `outstanding_invoice_aging_baseline` | 0.9340 | 0.0644 | 0.2344 | 0.7335 | 0.0245 |
| 60d | `1-4` | 387 | 0.9276 | `historical_customer_clearance_baseline` | 0.9332 | 0.0526 | 0.1974 | 0.8441 | 0.0214 |
| 60d | `1-4` | 387 | 0.9276 | `censoring_aware_customer_clearance_baseline` | 0.9325 | 0.0576 | 0.2159 | 0.7857 | 0.0251 |
| 60d | `1-4` | 387 | 0.9276 | `delayed_entry_customer_clearance_baseline` | 0.9326 | 0.0582 | 0.2161 | 0.7845 | 0.0267 |
| 60d | `5-19` | 782 | 0.9386 | `historical_portfolio_clearance_rate` | 0.9465 | 0.0567 | 0.2286 | 0.5384 | 0.0177 |
| 60d | `5-19` | 782 | 0.9386 | `outstanding_invoice_aging_baseline` | 0.9381 | 0.0532 | 0.1901 | 0.7944 | 0.0134 |
| 60d | `5-19` | 782 | 0.9386 | `historical_customer_clearance_baseline` | 0.9327 | 0.0366 | 0.1336 | 0.9209 | 0.0246 |
| 60d | `5-19` | 782 | 0.9386 | `censoring_aware_customer_clearance_baseline` | 0.9289 | 0.0364 | 0.1339 | 0.9181 | 0.0198 |
| 60d | `5-19` | 782 | 0.9386 | `delayed_entry_customer_clearance_baseline` | 0.9378 | 0.0399 | 0.1477 | 0.8967 | 0.0093 |
| 60d | `20+` | 7502 | 0.9769 | `historical_portfolio_clearance_rate` | 0.9702 | 0.0226 | 0.1103 | 0.5161 | 0.0067 |
| 60d | `20+` | 7502 | 0.9769 | `outstanding_invoice_aging_baseline` | 0.9708 | 0.0220 | 0.0916 | 0.8292 | 0.0061 |
| 60d | `20+` | 7502 | 0.9769 | `historical_customer_clearance_baseline` | 0.9731 | 0.0105 | 0.0472 | 0.9462 | 0.0042 |
| 60d | `20+` | 7502 | 0.9769 | `censoring_aware_customer_clearance_baseline` | 0.9709 | 0.0105 | 0.0477 | 0.9501 | 0.0065 |
| 60d | `20+` | 7502 | 0.9769 | `delayed_entry_customer_clearance_baseline` | 0.9776 | 0.0139 | 0.0563 | 0.9463 | 0.0036 |
