# Forecasting Feature Dictionary — `sample_data/dataset.csv`

All features below are audited strictly for **payment-timing forecasting** at invoice posting/forecast time (`t_forecast >= posting_date`), assuming deduplication (`48,839` rows) and strict anti-leakage discipline.

## 1. Raw Column Audit

| Raw Column | Role Classification | Action & Leakage Assessment |
|---|---|---|
| `business_code` | **Usable feature at posting time** | Categorical (6 levels: `U001`, `CA02`, `U013`, `U002`, `U005`, `U007`). Safe at posting time. |
| `cust_number` | **Identifier / entity grouping key** | Canonical buyer key (`1,099` unique). Use for strictly causal historical aggregations; strip whitespace (do **not** use `name_customer`). |
| `name_customer` | **Noisy / obfuscated label (Drop from model)** | Synthetically suffixed (`11` random suffixes across `770` customers). Adds spurious cardinality without true entity signal. |
| `clear_date` | **TARGET / OUTCOME (FORBIDDEN as feature)** | Defines payment timing (`clear_date - due_in_date`, `clear_date - posting_date`). Never include as an input feature. Historical customer lags may ONLY use rows whose `clear_date <= t_forecast`. |
| `isOpen` | **DIRECT TARGET LEAKAGE (FORBIDDEN)** | `100%` deterministic inverse of `clear_date` availability (`isOpen == "1"` iff `clear_date == ""`). Must NEVER be used as a feature. |
| `buisness_year` | **Usable with caution (Weak / redundant)** | Fiscal year (`2019`/`2020`). Redundant with `posting_date`; causes year-level extrapolation risk in chronological test sets (2020 unseen in 2019-only training). Prefer cyclical calendar features from `posting_date`. |
| `doc_id` | **Identifier (FORBIDDEN as numeric feature)** | Monotonic sequence ID (`19...` / `29...` / `95...`) encodes chronological order and entity/currency (`CA02` vs `U001`). Use only as unique key for deduplication. |
| `invoice_id` | **Identifier (FORBIDDEN as numeric feature)** | Identical to `doc_id` on `RV` rows; null on `6` `X2` rows. Do not feed numerically. |
| `posting_date` | **Anchor timestamp / calendar feature source** | Parse `M/D/YYYY` -> `DATE`. Safe anchor date for feature computation (`posting_date <= t_forecast`). |
| `document_create_date` | **Usable after transformation** | Parse `YYYYMMDD` -> `DATE`. Safe if `document_create_date <= posting_date`; watch out for rare cases where `document_create_date > posting_date` (`3,259` rows where `document_create_date.1 - document_create_date < 0`—verify origin before using lag). |
| `document_create_date.1` | **Redundant (Drop)** | Identical to `posting_date` on `100%` of `RV` rows (`49,994`) and `baseline_create_date` on `X2` rows. |
| `due_in_date` | **Usable after transformation** | Parse `YYYYMMDD` -> `DATE`. Known at invoice creation; safe for credit-term and due-day calendar features. |
| `baseline_create_date` | **Usable after transformation** | Parse `YYYYMMDD` -> `DATE`. Safe at posting time (note: slightly after `posting_date` on some rows, e.g., `+1`/`+2` days; derive terms from `due_in_date - baseline_create_date`). |
| `invoice_currency` | **Usable feature at posting time** | Binary (`USD`, `CAD`). Safe; also partition currency amounts or model currency-specific effects. |
| `document type` | **Filter / metadata (`RV` vs `X2`)** | `RV` (`49,994`) vs `X2` (`6`). Run sensitivity checks; do not rely on `X2` as a learned category with `n = 6`. |
| `posting_id` | **Constant (Drop)** | Always `"1"`. Zero variance. |
| `area_business` | **Empty (Drop)** | `100%` missing. |
| `total_open_amount` | **Usable after transformation (with unresolved-semantics caveat)** | Parse as `Decimal` / `log1p(amount)` within currency. Safe at posting time *only* under the working assumption that it reflects initial open-item magnitude; mark financial meaning `UNRESOLVED` in all downstream metadata. |
| `cust_payment_terms` | **Usable feature at posting time** | 4-char code (`74` unique; group rare terms `< 20` rows into `OTHER`). Safe at posting time. |

---

## 2. Recommended Leakage-Safe Derived Features

### 2.1 Invoice & Contract Features (Static as of `posting_date`)
- `credit_term_days = (due_in_date - baseline_create_date).days` (`min = 0`, `median = 15`, `max = 120`)
- `posting_to_due_days = (due_in_date - posting_date).days`
- `baseline_offset_days = (baseline_create_date - posting_date).days`
- `log_amount_by_currency`: `log1p(total_open_amount)` paired with `invoice_currency` (never merge `USD` and `CAD` raw scales blindly).
- Calendar features on `posting_date` and `due_in_date`: `day_of_week`, `day_of_month`, `is_month_end`, `is_weekend_due`.

### 2.2 Strictly Causal Customer History Features (As of Forecast Origin `T_0`)
For any invoice evaluated at forecast anchor `t_anchor` (e.g., `posting_date` for newly issued invoices, or rolling snapshot date `T_0` for portfolio aging), historical aggregates for `cust_number` MUST filter strictly to prior invoices `j` satisfying:
$$\text{clear\_date}_j \le t_{\text{anchor}} \quad (\text{or } < t_{\text{anchor}})$$
1. `cust_prior_cleared_count`: count of customer invoices with `clear_date <= t_anchor` (plus smoothed/hierarchical fallback to `business_code` + `cust_payment_terms` for cold-start customers).
2. `cust_prior_open_count_at_anchor`: count of customer invoices with `posting_date <= t_anchor` and (`clear_date IS NULL` or `clear_date > t_anchor`) — strictly observable at `t_anchor` without future knowledge!
3. `cust_hist_delay_mean`, `cust_hist_delay_median`, `cust_hist_delay_p90`, `cust_hist_delay_std`: computed exclusively over `clear_date <= t_anchor`.
4. `cust_hist_late_rate`: share of prior cleared invoices (`clear_date <= t_anchor`) with `clear_date > due_in_date`.
5. `cust_recent_30d_delay_mean`: EWMA or trailing-30/90-day delay computed strictly from clearances `<= t_anchor`.

### 2.3 Strictly Forbidden Leakage Patterns
- **Target-encoding / customer averages across the full dataset** (uses future clearances to predict past invoices).
- **Including `isOpen` or `clear_date` features** (direct outcome leakage).
- **Using `doc_id` numeric value** as a continuous feature (leaks chronological order across time splits).
- **Random train/test splits** (allows exact duplicates `1,161` and same-week customer payments to cross train/test boundaries).
