# Data Quality Report — `sample_data/dataset.csv`

All statistics below were computed directly on the untouched raw CSV (`d:\ledgerlens\sample_data\dataset.csv`, `50,000` rows × `19` columns) using [profile_dataset.py](file:///d:/ledgerlens/data/evaluation/forecasting/profile_dataset.py) and saved in [profile_summary.json](file:///d:/ledgerlens/data/evaluation/forecasting/profile_summary.json). No rows or columns were removed during profiling.

## 1. Structural Integrity & Schema Hygiene

- **Row consistency:** All `50,000` data rows have exactly `19` comma-separated fields (`0` ragged rows).
- **Column-naming anomalies (Directly observed):**
  - `buisness_year` — misspelled (`buisness` instead of `business`).
  - `document type` — contains an embedded space instead of an underscore.
  - `document_create_date.1` — pandas-style `.1` duplicate-header suffix.
- **Constant / empty columns (Directly observed):**
  - `area_business`: `50,000 / 50,000` (`100.0%`) empty strings. Zero information content.
  - `posting_id`: `50,000 / 50,000` (`100.0%`) equal to `"1"`. Zero variance.

## 2. Column-by-Column Missingness & Cardinality

| # | Column | Raw Format / Observed Type | Non-Empty | Empty | Missing % | Unique Non-Empty | Notes |
|---:|---|---|---:|---:|---:|---:|---|
| 0 | `business_code` | String code | 50,000 | 0 | 0.00% | 6 | `U001` (90.72%), `CA02` (7.83%), `U013`, `U002`, `U005`, `U007` |
| 1 | `cust_number` | 9-digit string or alphanum | 50,000 | 0 | 0.00% | 1,099 | `48,579` 9-digit; `1,421` `CC*` alphanumeric; 0 leading zeros |
| 2 | `name_customer` | String | 50,000 | 0 | 0.00% | 4,197 | `4,607` rows have trailing whitespace; 11 synthetic suffixes |
| 3 | `clear_date` | `M/D/YYYY H:MM` | 40,000 | 10,000 | 20.00% | 403 | Always `0:00` time; missing iff `isOpen = 1` |
| 4 | `buisness_year` | 4-digit integer string | 50,000 | 0 | 0.00% | 2 | `2019` (`34,715`), `2020` (`15,285`) |
| 5 | `doc_id` | 10-digit integer string | 50,000 | 0 | 0.00% | 48,839 | `1,147` duplicated groups (`1,161` extra rows) |
| 6 | `posting_date` | `M/D/YYYY` | 50,000 | 0 | 0.00% | 506 | `2018-12-30` to `2020-05-22` |
| 7 | `document_create_date` | `YYYYMMDD` | 50,000 | 0 | 0.00% | 507 | `2018-12-26` to `2020-05-22` |
| 8 | `document_create_date.1` | `YYYYMMDD` | 50,000 | 0 | 0.00% | 506 | `2018-12-30` to `2020-05-22` |
| 9 | `due_in_date` | `YYYYMMDD` | 50,000 | 0 | 0.00% | 547 | `2018-12-24` to `2020-07-10` |
| 10 | `invoice_currency` | 3-letter ISO code | 50,000 | 0 | 0.00% | 2 | `USD` (`46,081`), `CAD` (`3,919`) |
| 11 | `document type` | 2-char code | 50,000 | 0 | 0.00% | 2 | `RV` (`49,994`), `X2` (`6`) |
| 12 | `posting_id` | Integer string | 50,000 | 0 | 0.00% | 1 | Constant `"1"` |
| 13 | `area_business` | Empty | 0 | 50,000 | 100.00% | 0 | Entirely empty |
| 14 | `total_open_amount` | Decimal string (0–2 dp) | 50,000 | 0 | 0.00% | 44,349 | Min `0.72`, median `17,609.01`, max `668,593.36` |
| 15 | `baseline_create_date` | `YYYYMMDD` | 50,000 | 0 | 0.00% | 506 | `2018-12-14` to `2020-05-22` |
| 16 | `cust_payment_terms` | 4-char code | 50,000 | 0 | 0.00% | 74 | Top: `NAA8` (`20,118`), `NAH4` (`13,585`), `CA10` (`3,800`) |
| 17 | `invoice_id` | 10-digit integer string | 49,994 | 6 | 0.012% | 48,833 | Missing exclusively on the 6 `X2` rows |
| 18 | `isOpen` | Binary string | 50,000 | 0 | 0.00% | 2 | `"0"` (`40,000`), `"1"` (`10,000`) |

## 3. Exact Duplicates & Identifier Quality

- **Exact full-row duplicates (Directly observed):**
  - `1,147` distinct rows appear more than once (`2,308` total rows involved), creating **`1,161` extra duplicate rows** (`2.322%` of the dataset).
  - Breakdown by `isOpen`: `833` duplicate groups in `isOpen = 0` (`842` extra rows) and `314` duplicate groups in `isOpen = 1` (`319` extra rows).
  - Duplicate rows are scattered across the file (row index gaps from `1` to `49,466`, median `14,344`), not contiguous.
- **Identifier duplicates (Directly observed):**
  - `doc_id` has `48,839` unique values (`1,147` duplicated groups, `1,161` extra rows).
  - Every single duplicated `doc_id` group (`1,147 / 1,147`) consists of **exact row clones across all 19 columns** (`0` groups with any differing field).
  - `invoice_id` equals `doc_id` on all `49,994` non-empty rows (`0` unequal pairs) and is empty exclusively on the `6` `document type = X2` rows (`doc_id` `9500000019`..`9500000133`).
- **Same customer + dates + amount, different `doc_id` (Directly observed):**
  - `217` composite groups share `(business_code, cust_number, posting_date, due_in_date, total_open_amount)` with distinct `doc_id`s (e.g., Walmart `200769623` recurring exact amounts `1897.50`, `1898.20`, `1328.25`). These are distinct invoice documents, **not** duplicates.
- **Deduplicated row counts reconciliation:**
  - Raw CSV: `50,000`
  - After removing exact full-row duplicates (`-1,161`): **`48,839`** (`39,158` closed + `9,681` open)
  - After also filtering `document type = X2` (`-6`): **`48,833`** (`39,152` closed `RV` + `9,681` open `RV`)

## 4. Customer Identity & Formatting Issues

- **`cust_number` formatting (Directly observed):**
  - `48,579` rows (`97.16%`) are 9-digit strings starting with `'1'` (`6,068`) or `'2'` (`42,511`). None have leading zeros (`0` leading-zero collisions under `lstrip('0')`; raw unique = `1,099`, normalized unique = `1,099`).
  - `1,421` rows (`2.84%`) use 15 alphanumeric IDs (`CCCA02`: `492`, `CCU013`: `609`, `CCU001`/`CCU002`: `177`, `CC3411`..`CC7455`: `143`).
  - `CCU013` is the sole customer spanning two `business_code`s and currencies: `U001`/`USD` (`606` rows) and `CA02`/`CAD` (`3` rows).
- **`name_customer` anonymization noise (Directly observed):**
  - `4,607` rows end with trailing whitespace (e.g., `"WAL-MAR "`, `"BEN E "`, `"THE  "`).
  - `770` of `1,099` customers (`70.06%`) have multiple `name_customer` strings. Across all `50,000` rows, the final token is distributed nearly uniformly (~4,456–4,651 each) across 11 suffixes: `""` (empty), `associates`, `co`, `corp`, `corporation`, `foundation`, `in`, `llc`, `systems`, `trust`, `us`.
- **Records per customer (`cust_number`):** Min `1`, p25 `1`, median `4`, p75 `13`, p90 `67.4`, p95 `144`, p99 `557.86`, max `12,268` (`200769623` / `WAL-MAR` alone accounts for `24.54%` of all rows).

## 5. Date Format & Fiscal-Year Anomalies

- **Mixed date serialization (Directly observed):**
  - `posting_date`: `50,000` rows in `M/D/YYYY` (`0` first-token values `> 12`; `29,639` second-token values `> 12`, proving US `M/D/YYYY` unambiguously).
  - `clear_date`: `40,000` rows in `M/D/YYYY H:MM` (always `0:00`, `0` first-token `> 12`, `24,385` second-token `> 12`), `10,000` empty.
  - `document_create_date`, `document_create_date.1`, `due_in_date`, `baseline_create_date`: all `50,000` rows in `YYYYMMDD`.
  - **Zero** unparseable or invalid calendar dates across all 6 columns (`300,000` date cells checked, `290,000` non-empty).
- **Fiscal-year vs calendar-year offset (Directly observed):**
  - `132` rows posted `2018-12-30` and `2018-12-31` carry `buisness_year = 2019`.
  - `190` rows posted `2019-12-29` through `2019-12-31` carry `buisness_year = 2020`.
- **Anomalous benchmark split on `2020-02-27` (Directly observed):**
  - All `39,997` rows before `2020-02-27` are `isOpen = 0`; on `2020-02-27`, `3` rows are `isOpen = 0` and `152` are `isOpen = 1`; all `9,848` rows after `2020-02-27` (through `2020-05-22`) are `isOpen = 1`.
  - Meanwhile, `1,551` closed rows (`posting_date <= 2020-02-27`) have `clear_date` after `2020-02-27` (through `2020-05-22`). Thus, the absence of any cleared invoices posted in March–May 2020 is a **benchmark train/test split artifact**, not natural aging.

## 6. Numeric Distributions & Outliers (`total_open_amount`)

- **Validity:** `50,000 / 50,000` valid positive decimals (`0` invalid, `0` zeros, `0` negatives). Decimal places: `0 dp` (`1,455`), `1 dp` (`6,080`), `2 dp` (`42,465`).
- **Overall distribution:** Mean `32,337.02`, SD (sample) `39,205.98`, median `17,609.01`, IQR `[4,928.31, 47,133.64]`, p99 `163,871.72`, min `0.72`, max `668,593.36`, sum `1,616,851,082.56` (mixed `USD` + `CAD`). Matches the owner's profiler reference (~32.3K mean, ~39.2K SD, ~17.6K median, 0.72 min, ~669K max).
- **Currency divergence:** `CAD` mean `56,260.35` (median `31,169.60`) vs `USD` mean `30,302.44` (median `17,023.37`).
- **Temporal & credit-term bounds (cleared rows):**
  - `clear_date - due_in_date`: min `-89` days, p1 `-19`, p5 `-7`, p25 `-3`, median `0`, p75 `+2`, p95 `+10`, p99 `+50`, max `+204` days (`mean = +0.84` days).
  - `clear_date - posting_date`: min `0` days (`0` negative values), median `15`, p90 `27`, p95 `42`, p99 `76`, max `205` days.
  - `due_in_date - baseline_create_date`: min `0` days (`700` rows, mostly `NAX2`), median `15`, p95 `35`, max `120` days.

## 7. Recommended Duplicate-Handling Policy

1. **Do not modify the raw CSV.** Apply deduplication deterministically in downstream staging/evaluation pipelines.
2. **Deduplicate exact 19-column row clones (`1,161` extra rows) keyed on full row / `(doc_id)`:** Because every duplicated `doc_id` in this dataset (`1,147 / 1,147` groups) is an identical clone across all 19 fields, keeping the first occurrence yields `48,839` unique records without losing any distinct accounting event.
3. **Never deduplicate by `(business_code, cust_number, posting_date, due_in_date, total_open_amount)`:** Doing so would wrongly delete `217` legitimate same-day recurring-amount invoices that carry distinct `doc_id` / `invoice_id` values.
4. **Never deduplicate or group by `name_customer`:** Anonymized suffixes fragment one customer (`cust_number`) across up to 11 names.
5. **Handle `document type = X2` (`6` rows) explicitly:** Keep them flagged in staging; evaluate forecasting pipelines both with `RV`-only (`48,833`) and all-unique (`48,839`) to confirm negligible impact (`6 / 39,158 = 0.015%` of closed rows).
