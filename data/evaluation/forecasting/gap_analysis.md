# Forecasting Gap Analysis & Data Strategy

Assessment of `sample_data/dataset.csv` against LedgerLens Phase 2 forecasting capabilities, using the five standard readiness classifications:
- **Directly supported**
- **Supported after transformation**
- **Conditionally supported**
- **Requires additional data**
- **Not verifiable**

---

## 1. Capability Assessment Matrix

### 1.1 Payment Timing

| Capability | Classification | Evidence & Rationale |
|---|---|---|
| Payment delay (`clear_date - due_in_date`) | **Supported after transformation** | Directly computable on `40,000` raw (`39,158` deduplicated) cleared rows after parsing `M/D/YYYY H:MM` and `YYYYMMDD`. Observed range: `-89` to `+204` days (median `0`, mean `+0.84` days). |
| Customer historical payment behaviour | **Supported after transformation** | `1,099` unique `cust_number`s; `99.49%` of open rows (`9,949/10,000`) and `99.00%` of closed 2020 rows (`5,044/5,095`) belong to customers with prior history. Must group by `cust_number` (not `name_customer`) and compute strictly causal point-in-time aggregates (`clear_date <= T_0`). |
| Early / on-time / late payment patterns | **Supported after transformation** | On `40,000` raw cleared rows: `14,786` early (`< 0d`, `36.97%`), `8,450` on-time (`= 0d`, `21.13%`), `16,764` late (`> 0d`, `41.91%`). |
| Payment probability within 7 / 30 / 60 days | **Conditionally supported** | Directly observable on the `39,158` deduplicated cleared rows (after due date: `<=7d` = `37,306/40,000` (`93.27%`), `<=30d` = `39,117` (`97.79%`), `<=60d` = `39,775` (`99.44%`); after posting: `<=7d` = `1,341`, `<=30d` = `36,472`, `<=60d` = `38,852`). **Condition:** cannot evaluate on the `10,000` `isOpen = 1` rows because of the `2020-02-27` benchmark holdout artifact; rolling-origin evaluation on pre-`2020-02-27` cohorts must treat post-cutoff clearances as right-censored. |
| Time-to-payment distribution (`clear_date - posting_date`) | **Supported after transformation** | Non-negative across all `40,000` cleared rows (`min = 0`, `p25 = 12`, `median = 15`, `p75 = 17`, `p95 = 42`, `max = 205` days). |

### 1.2 Collection Amount

| Capability | Classification | Evidence & Rationale |
|---|---|---|
| Original invoice amount availability | **Not verifiable** | `total_open_amount` is non-zero for cleared invoices (falsifying snapshot balance), but no authoritative data dictionary or line-item/gross-invoice table confirms whether prior credits/partial payments were already netted out. |
| Outstanding balance availability | **Requires additional data** | Cleared invoices (`isOpen = 0`) still display full positive `total_open_amount` (`mean = 32,065.03`), and open invoices have no payment-history table. Confirmed paid vs confirmed outstanding cannot be computed as in `DATA_SCHEMA.md` Section 6. |
| Amount semantics for open and closed records | **Not verifiable** | Distributions of `total_open_amount` across `isOpen = 0` and `isOpen = 1` are nearly identical (`r = 0.0139`), leaving original amount vs pre-clearing balance `UNRESOLVED`. |
| Currency consistency | **Supported after transformation** | Two currencies (`USD`: `46,081`; `CAD`: `3,919`), with `CAD` mean (`56,260.35`) nearly double `USD` (`30,302.44`). Requires strict currency partitioning or historical daily FX rate tables (absent from CSV). |
| Honest evaluation of expected collection amount | **Requires additional data** | Without realized cash-received amounts, partial-payment events, bad-debt write-offs, or FX rates, predicting expected collected cash amount cannot be ground-truthed honestly on this CSV alone. |

### 1.3 Advanced Collection Behaviour

| Capability | Classification | Evidence & Rationale |
|---|---|---|
| Partial payments | **Requires additional data** | Zero rows represent sub-invoice payment events; each `doc_id` appears at most once (except exact 19-column clones). |
| Multiple payment events | **Requires additional data** | Only one scalar `clear_date` exists per cleared row; no multi-payment history exists. |
| Instalment amounts | **Requires additional data** | No payment-schedule or instalment-amount columns exist. |
| Payment allocations | **Requires additional data** | No `payment_matches` or invoice-to-payment allocation amounts exist (cannot distinguish 1:1 vs N:M settlement). |
| Bank transaction references | **Requires additional data** | No UTRs, wire/ACH IDs, `reference_text`, or bank statement rows exist. |
| Invoice-to-payment mapping | **Requires additional data** | Impossible without a `bank_transactions` + `payment_matches` dataset. |

---

## 2. Recommended Public / Synthetic / Canonical Data Strategy

1. **Preserve strict isolation and licence hygiene:** Keep `sample_data/dataset.csv` untracked in Git (`.gitignore` / local-only evaluation) given its `UNVERIFIED` licence. Never ship HighRadius data in production or public repos.
2. **Use HighRadius CSV solely for payment-timing research (with caveats):**
   - Use the `39,158` deduplicated cleared `isOpen = 0` records (`39,152` `RV` + sensitivity check on `6` `X2`) strictly to prototype **payment-timing / survival models** (`P(clear within H days)` and quantile delay predictions) under chronological rolling-origin backtesting.
   - Do **not** benchmark collection-amount recovery or partial-payment reconciliation on this CSV.
3. **Extend LedgerLens's canonical synthetic generator (`LL-DEMO-001`):**
   - Generate licensable, versioned synthetic datasets aligned with [DATA_SCHEMA.md](file:///d:/ledgerlens/docs/DATA_SCHEMA.md) that explicitly include:
     - `financial_records` (invoices with true `total_amount`, `issue_date`, `due_date`, `currency`, `cust_payment_terms`)
     - `bank_transactions` (multiple partial payments, lump-sum batch settlements across multiple invoices, UTR `external_reference`, noisy `reference_text`, credit memos/short-pays, and bank fees)
     - `payment_matches` (confirmed & pending allocations, explicit ground-truth cash received per date)
     - Multi-currency scenarios (`INR`, `USD`, `CAD`) with synthetic daily FX rates and right-censored open invoices as of a true observation cutoff `T_obs`.
4. **Supplementary data required before Phase 2 production forecasting:**
   - Verified `original_invoice_amount`, `amount_paid_to_date`, `remaining_open_balance`, `credit_memo_adjustments`, historical FX table, and actual `bank_transactions` timestamps/amounts from LedgerLens's own reconciliation pipeline.
