# Field Semantics Investigation — `sample_data/dataset.csv`

Each conclusion below explicitly separates **Directly observed from the CSV**, **Supported by source documentation**, **Inferred from statistical analysis**, and **Still unresolved**.

---

## 1. Summary of All 19 Columns

| Column | Confirmed / Inferred Role | Epistemic Status |
|---|---|---|
| `business_code` | Internal company / subsidiary code (`U001`, `CA02`, `U013`, `U002`, `U005`, `U007`); maps nearly 1:1 to currency (`CA02`->`CAD`, `U001/2/5/7`->`USD`, `U013` mixed `571 USD / 2 CAD`). | Directly observed / Supported by source docs |
| `cust_number` | Canonical customer/buyer identifier (`1,099` unique). Only `CCU013` spans two `business_code`s (`U001` & `CA02`). | Directly observed |
| `name_customer` | Obfuscated customer name (`4,197` unique); truncated prefix + randomly assigned legal suffix (`11` uniform suffixes). Not a reliable entity key. | Directly observed / Inferred from uniform suffix distribution |
| `clear_date` | Invoice clearing/settlement date (`0:00` time). Present iff `isOpen = 0` (`40,000`); empty iff `isOpen = 1` (`10,000`). | Directly observed / Supported by source docs |
| `buisness_year` | Fiscal/accounting year (`2019` or `2020`). Transitions at late December (`2018-12-30` -> `2019`; `2019-12-29` -> `2020`). | Directly observed |
| `doc_id` | Primary accounting document number (`48,839` unique). `19...`/`29...` for `RV`, `95...` for `X2`. | Directly observed |
| `posting_date` | Accounting posting date (`M/D/YYYY`). Never occurs after `clear_date` (`clear_date - posting_date >= 0` on all 40,000 cleared rows). | Directly observed |
| `document_create_date` | Raw document entry/creation date (`YYYYMMDD`); precedes or follows `posting_date` by `-60` to `+23` days (usually `-1` to `+1`). | Directly observed |
| `document_create_date.1` | Normalized/posting-aligned date (`YYYYMMDD`). **Equals `posting_date` on 100% of `RV` rows (`49,994`)** and equals `baseline_create_date` on all `6` `X2` rows. | Directly observed |
| `due_in_date` | Calculated payment due date (`YYYYMMDD`); equals `baseline_create_date + terms_days` for standard terms. | Directly observed / Inferred |
| `invoice_currency` | Transaction currency (`USD` 92.16%, `CAD` 7.84%). | Directly observed |
| `document type` | Accounting document type (`RV`: `49,994` billing/invoice transfers; `X2`: `6` non-invoice / adjustment items with blank `invoice_id`). | Directly observed / Supported by SAP FI conventions |
| `posting_id` | Constant `"1"` across all `50,000` rows (likely SAP posting-key/line counter artifact). | Directly observed |
| `area_business` | 100% empty (`50,000` empty strings). Unusable. | Directly observed |
| `total_open_amount` | Monetary magnitude (`0.72` to `668,593.36`). Exact accounting definition (original billed amount vs pre-clearing open balance) is **UNRESOLVED**. | **Unresolved** (see Section 2) |
| `baseline_create_date` | Baseline date for net-due calculation (`YYYYMMDD`); equals `posting_date` on `44,446` (`88.89%`) rows. | Directly observed |
| `cust_payment_terms` | 4-character ERP payment-terms key (`74` unique codes, e.g. `NAA8` = 15d, `CA10` = 10d, `NAD1` = 20d, `NAGD` = 65d). | Directly observed |
| `invoice_id` | Billing/invoice reference (`48,833` unique). Identical to `doc_id` on all `49,994` `RV` rows; empty on all `6` `X2` rows. | Directly observed |
| `isOpen` | Binary status flag (`0` = cleared, `1` = open). **100% redundant** with `clear_date == ""`. | Directly observed |

---

## 2. Deep Investigation: `total_open_amount` (Highest-Priority Question)

### 2.1 Candidate Hypotheses
We tested four candidate financial meanings for `total_open_amount`:
- **Hypothesis A:** Original invoice amount.
- **Hypothesis B:** Outstanding unpaid amount at extraction/snapshot time (`>= 2020-05-22`).
- **Hypothesis C:** Outstanding amount at clearing time (just prior to final clearing).
- **Hypothesis D:** Another accounting quantity (e.g., line-item open AR amount `WRBTR` before clearing, or net receivable after unrecorded credit memos).

### 2.2 Empirical Evidence (Directly Observed from CSV)

1. **Cleared vs Open comparison (`isOpen = 0` vs `isOpen = 1`, and `clear_date` present vs missing):**
   Because `isOpen = 0` is 100% equivalent to `clear_date` present (`40,000` rows), both stratifications yield identical numbers:
   - **Cleared (`isOpen = 0`, n = 40,000):** `0` zeros, `0` negatives, min `0.79`, p25 `4,702.53`, median `17,283.50`, mean `32,065.03`, SD `39,531.09`, p75 `46,543.03`, p95 `110,905.16`, p99 `165,897.88`, max `668,593.36`.
   - **Open (`isOpen = 1`, n = 10,000):** `0` zeros, `0` negatives, min `0.72`, p25 `5,749.65`, median `19,344.80`, mean `33,424.97`, SD `37,860.01`, p75 `49,134.97`, p95 `110,325.29`, p99 `155,701.14`, max `653,644.80`.
   - **Range cross-tabulation (`isOpen = 0` vs `isOpen = 1`):**
     - `(0, 100)`: `559` (`1.40%`) vs `136` (`1.36%`)
     - `[100, 1k)`: `3,955` (`9.89%`) vs `836` (`8.36%`)
     - `[1k, 10k)`: `9,689` (`24.22%`) vs `2,363` (`23.63%`)
     - `[10k, 50k)`: `16,702` (`41.76%`) vs `4,219` (`42.19%`)
     - `[50k, 100k)`: `6,523` (`16.31%`) vs `1,770` (`17.70%`)
     - `>= 100k`: `2,572` (`6.43%`) vs `676` (`6.76%`)
2. **Repeated invoice/document identifiers:**
   - All `1,147` duplicated `doc_id` / `invoice_id` groups (`1,161` extra rows) have **identical** `total_open_amount` and identical values across all 19 columns (`0` cases of differing amounts on the same `doc_id`).
3. **Currency & business-code differences:**
   - `USD` (n = 46,081): mean `30,302.44`, median `17,023.37`, max `668,593.36`.
   - `CAD` (n = 3,919): mean `56,260.35`, median `31,169.60`, max `432,154.68`.
   - `X2` documents (n = 6, all `CA02`/`CAD`): mean `4,446.50`, median `3,461.90`, min `216.80`, max `12,636.00`.
4. **Customer-level & recurring amounts:**
   - Top customers show stable recurring order/invoice values (e.g., `200769623` / `WAL-MAR` has `103` distinct-`doc_id` occurrences of `1897.5`, `98` of `1898.2`, `97` of `471.56`).
   - Top-10 largest values (`430,623.33` to `668,593.36`) belong to large wholesale/food customers (`CALIFO`, `SIMPLO`, `DECA`, `LOB`, `SO`), and smallest values (`0.72` to `5.68`) appear across both open and cleared rows.
5. **Correlations with `total_open_amount`:**
   - `isOpen`: `r = 0.013875` (virtually zero)
   - `buisness_year`: `r = 0.002743`
   - `credit_term_days`: `r = -0.091328`
   - `payment_delay_due_days` (closed rows): `r = 0.006564`
   - `time_to_clear_posting_days` (closed rows): `r = -0.038775`
   - `doc_id` overall: `r = 0.16846` — **Simpson's paradox artifact** caused by `CA02` (`doc_id` ~`2.96e9` and larger `CAD` amounts vs `U001` `1.93e9`); within `U001` alone, `r = 0.024445`.

### 2.3 Verdict on `total_open_amount`
- **Hypothesis B (outstanding balance at extraction snapshot) is FALSIFIED** (Directly observed): All `40,000` cleared invoices (`isOpen = 0`, `clear_date` populated) carry positive amounts (`min = 0.79`, `0` zeros) with a near-identical distribution to open rows.
- **Hypothesis A (original invoice amount / initial AR open-item amount) vs Hypothesis C/D (open amount prior to final clearing, possibly after unrecorded partial payments or adjustments):**
  - Public HighRadius internship documentation loosely refers to `total_open_amount` as "open amount" or "invoice amount" without an authoritative ERP data dictionary distinguishing SAP `BSEG-WRBTR` (original AR line-item posting amount, which remains populated in cleared-item archive `BSAD` after full clearing) from an intermediate pre-clearing open balance.
  - Because this CSV contains **no payment amount, no clearing document (`AUGBL`), no original invoice gross total, and no partial-payment / credit-memo history**, statistical analysis alone cannot eliminate prior partial settlements or residual adjustments.
  - **Classification:** **`UNRESOLVED`**. Preserve the column name `total_open_amount` verbatim; do **not** label it `original_invoice_amount` or `confirmed_outstanding` without external verification.

---

## 3. Deep Investigation: `document_create_date` vs `document_create_date.1`

- **Null / missing mismatches:** `0` (`50,000` non-empty in both).
- **Exact row-level equality (Directly observed):**
  - Equal: `21,232` rows (`42.464%`).
  - Differing: `28,768` rows (`57.536%`).
- **Day-difference distribution (`document_create_date.1 - document_create_date`):**
  - Range: `-60` days to `+23` days.
  - Key counts: `-2` (`209`), `-1` (`3,050`, `6.10%`), `0` (`21,232`, `42.46%`), `+1` (`14,427`, `28.85%`), `+2` (`6,516`, `13.03%`), `+3` (`1,593`), `+4` (`1,144`), `+5` (`599`), `+6` (`435`), `+7` (`252`).
  - It is **not** a uniform 1-day offset: `+1` is the largest non-zero bucket (`50.15%` of differing rows), followed by `+2` (`22.65%` of differing rows) and `-1` (`10.60%` of differing rows).
- **Structural identity discovered (Directly observed):**
  - On **all `49,994` `RV` rows (`100.00%`)**, `document_create_date.1 == posting_date` (matching `posting_date` in `YYYYMMDD` format).
  - On **all `6` `X2` rows (`100.00%`)**, `document_create_date == posting_date` (`20190329`), while `document_create_date.1 == baseline_create_date` (`20190128`..`20190314`).
  - Across all `50,000` rows, `0` rows have neither column equal to `posting_date`.
- **Correlation of difference rate with `business_code` and `document type` (Directly observed):**
  - `CA02`: `202 / 3,917` (`5.16%`) differ — much lower lag between creation and posting than US entities.
  - `U001`: `28,007 / 45,359` (`61.75%`) differ.
  - `U013`: `429 / 573` (`74.87%`), `U002`: `120 / 135` (`88.89%`), `U005`: `10 / 11` (`90.91%`), `U007`: `0 / 5` (`0.00%`).
  - `RV`: `28,762 / 49,994` (`57.53%`); `X2`: `6 / 6` (`100.00%`).
  - `isOpen`: `0` (`57.30%`) vs `1` (`58.50%`) — virtually independent of open/closed status.
- **Conclusion:** `document_create_date.1` is **not** an independent document-creation date for standard `RV` invoices — it is a `YYYYMMDD`-formatted duplicate of `posting_date` (`49,994 / 49,994`), whereas `document_create_date` is the true creation date (e.g., `20200125` vs posting `20200126`). Do not discard `document_create_date`; `document_create_date.1` is redundant with `posting_date` on `RV` rows.

---

## 4. Identifiers, Relationships, Status Matrix & Cutoff

### 4.1 Identifier Semantics
- `doc_id` vs `invoice_id`: Identical on all `49,994` `RV` rows; `invoice_id` is empty exclusively on the `6` `X2` rows (`doc_id` `9500000019`–`9500000133`).
- `posting_id`: Constant `"1"` (`50,000 / 50,000`); never differentiates multiple postings per invoice.
- `business_code`: Distinguishes 6 internal company/entity codes (`U001`, `CA02`, `U013`, `U002`, `U005`, `U007`). `CA02` is exclusively `CAD`; `U001/U002/U005/U007` are exclusively `USD`; `U013` has `571 USD` and `2 CAD`. Only `CCU013` transacts across two `business_code`s (`U001` and `CA02`), which means `business_code` functions as seller-side company code rather than buyer legal entity.

### 4.2 Status Matrix (`isOpen` × `clear_date` × `document type`)

| `isOpen` | `clear_date` | `document type` | Row Count | Share | Sample Line & Key Values |
|---|---|---|---:|---:|---|
| `0` | Present | `RV` | 39,994 | 79.988% | Line 2: `U001`, `200769623`, `1/26/2020`, `2/11/2020 0:00`, `doc_id=invoice_id=1930438491` |
| `0` | Present | `X2` | 6 | 0.012% | Line 5097: `CA02`, `140106054`, `3/29/2019`, `5/31/2019 0:00`, `doc_id=9500000107`, `invoice_id=""` |
| `0` | Missing | Any | 0 | 0.000% | — |
| `1` | Present | Any | 0 | 0.000% | — |
| `1` | Missing | `RV` | 10,000 | 20.000% | Line 5: `CA02`, `140105686`, `3/30/2020`, `clear_date=""`, `doc_id=invoice_id=2960623488` |
| `1` | Missing | `X2` | 0 | 0.000% | — |

- **Redundancy conclusion (Directly observed):** `isOpen` is **100% deterministic / redundant** with `clear_date` availability (`isOpen == "1"` iff `clear_date == ""`). They must never be used as independent features; both leak clearing outcome.
- **`X2` handling:** The `6` `X2` rows (`CA02`, `CAD`, `posting_date = 3/29/2019`, `doc_id = 9500000...`, missing `invoice_id`, `baseline_create_date` Jan–Mar 2019 before `posting_date`) behave as migrated/adjustment AR items rather than standard billing invoices. Keep them flagged rather than silently deleting them; run sensitivity checks with and without `X2` in modelling.

### 4.3 Observation Cutoff & Sampling Split (Directly Observed)
- **Maximum observed event date:** **`2020-05-22`** across `posting_date`, `document_create_date`, `document_create_date.1`, `baseline_create_date`, and `clear_date` (e.g., `clear_date` has 21 rows in May 2020 up to `5/22/2020`; `posting_date` tapers after `5/12/2020` to `5/22/2020`).
- **Benchmark split artifact at `2020-02-27`:** Closed rows (`40,000`) end mid-day `2020-02-27` (`3` closed, `152` open on that date), while `1,551` of those pre-Feb-27 rows cleared between `2020-02-28` and `2020-05-22`. Meanwhile, `0` of the `9,848` rows posted after `2020-02-27` have `clear_date` populated—even though `9,593` of all open rows have `due_in_date <= 2020-05-22`. Thus `2020-05-22` is the extraction horizon, while `isOpen = 1` represents an artificially held-out unlabelled split starting mid-day `2020-02-27`.
