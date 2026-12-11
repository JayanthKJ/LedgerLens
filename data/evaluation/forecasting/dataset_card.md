# Dataset Card — HighRadius Accounts Receivable Invoice Dataset (`dataset.csv`)

## 1. Dataset Identification

| Attribute | Value | Epistemic Status |
|---|---|---|
| Local workspace path | `d:\ledgerlens\sample_data\dataset.csv` | Directly observed |
| External open copy observed | `c:\Users\jayan\Downloads\dataset.csv\dataset.csv` (byte-identical) | Directly observed |
| File size | `6,932,606` bytes (~6.61 MiB) | Directly observed |
| SHA-256 checksum | `139482BDC3325A734474D08F48CEEE71AB67C84B106F2A0C0FE9479D71BE8431` | Directly observed |
| MD5 checksum | `A72817B5BBB5D86C1408276BB85C9299` | Directly observed |
| Physical lines / encoding | `50,001` CRLF lines (1 header + `50,000` data rows), UTF-8 without BOM | Directly observed |
| Dimensions | `50,000` rows × `19` columns (`48,839` unique rows after exact deduplication) | Directly observed |
| Publicly associated identifier | HighRadius H2H B2B Accounts Receivable dataset (`H2HBABBA2708.csv` cohort format) | Supported by source documentation (public web records) |

## 2. Provenance and Licence

| Field | Finding | Status |
|---|---|---|
| Exact source URL | Not recorded in local files; public web searches associate `H2HBABBA2708` with HighRadius B2B FinTech internship/training datasets hosted across participant repositories and Kaggle mirrors. | `UNVERIFIED` |
| Contributor / author | HighRadius Corporation (corporate-academic / internship training dataset; `H2HBABBA2708` corresponds to an internship participant/cohort ID in public records). | Supported by source documentation |
| Original filename | Locally named `dataset.csv`; commonly distributed under cohort IDs such as `H2HBABBA2708.csv`. | Directly observed / Supported by source documentation |
| Acquisition date | `UNVERIFIED`. Local Downloads copy shows filesystem `CreationTime: 2022-05-17 10:39:22` and `LastWriteTime: 2026-12-10 20:08:29`; workspace copy shows `CreationTime: 2026-12-10 22:49:13` and `LastWriteTime: 2026-12-10 20:08:29`. | `UNVERIFIED` (local timestamps observed; original download provenance unverified) |
| Local modification evidence | `posting_date` (`M/D/YYYY`) and `clear_date` (`M/D/YYYY H:MM`) reflect spreadsheet/Excel date re-serialization, consistent with the `2026-12-10 20:08:29` `LastWriteTime` on both identical copies. | Inferred from file timestamps and format inspection |
| Published licence / usage terms | No licence file accompanies the CSV. Public HighRadius internship datasets are proprietary educational/challenge materials without an open-source (MIT/Apache/CC) licence. | `UNVERIFIED` |
| Redistribution / commercial use | Not cleared. Do **not** commit `sample_data/dataset.csv` to Git, redistribute it publicly, or ship it in commercial production artifacts. | `UNVERIFIED` (restricted by default) |

## 3. Structural Overview

- **Entity granularity:** B2B accounts-receivable invoice/accounting line items (`49,994` `RV` rows; `6` `X2` rows).
- **Companies (`business_code`):** 6 codes — `U001` (`45,359`), `CA02` (`3,917`), `U013` (`573`), `U002` (`135`), `U005` (`11`), `U007` (`5`).
- **Customers (`cust_number`):** `1,099` unique customer IDs (`48,579` 9-digit numeric IDs; `1,421` alphanumeric IDs). Customer names (`name_customer`, `4,197` unique strings) contain synthetic legal-suffix obfuscation (`11` uniformly distributed suffixes).
- **Currencies (`invoice_currency`):** `USD` (`46,081` rows; total `1,396,366,757.62`) and `CAD` (`3,919` rows; total `220,484,324.94`).
- **Temporal span (parsed dates):**
  - `posting_date`: `2018-12-30` to `2020-05-22`
  - `clear_date`: `2019-01-03` to `2020-05-22` (`40,000` rows populated, `10,000` empty)
  - `due_in_date`: `2018-12-24` to `2020-07-10`
- **Status partition:** Exactly `40,000` closed rows (`isOpen = 0`, `clear_date` present) all posted on or before `2020-02-27`, and `10,000` open rows (`isOpen = 1`, `clear_date` missing) all posted on or after `2020-02-27`.

## 4. Intended vs Unsupported Uses

- **Suitable (research/prototyping only, after deduplication & chronological splitting):**
  - Payment-timing / delay modelling (`clear_date - due_in_date` or `clear_date - posting_date`) on the `39,158` deduplicated cleared records using strictly causal features.
  - Benchmarking customer-level payment-latency features and survival/censored timing evaluation.
- **Unsuitable / Unsupported:**
  - Production commercial deployment (licence `UNVERIFIED`).
  - Partial-payment, instalment, bank-statement reconciliation, or cash-application matching (zero payment/bank/allocation fields exist).
  - Unambiguous invoice-amount vs open-balance forecasting (`total_open_amount` financial semantics remain `UNRESOLVED`).
  - Multi-currency portfolio aggregation without FX normalization (`USD` and `CAD` are distinct).
