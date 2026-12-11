# LedgerLens Phase 2.2 — Synthetic Financial Event Generation

**Module:** [synthetic.py](file:///d:/ledgerlens/backend/app/services/forecasting/synthetic.py)  
**Runner & Summary:** [run_phase2_2_data_foundation.py](file:///d:/ledgerlens/data/evaluation/forecasting/run_phase2_2_data_foundation.py) → [phase2_2_validation_summary.json](file:///d:/ledgerlens/data/evaluation/forecasting/phase2_2_validation_summary.json)

---

## 1. Design Principles & Partition Isolation

1. **Deterministic Seeded Generation:** `SyntheticGeneratorConfig` uses an isolated `random.Random(seed)` instance (`seed = 20261211` default) so generated records never mutate global RNG state and reproduce identically across runs.
2. **Strict Partition Separation:** Every entity receives `origin = "SYNTHETIC"`, `dataset_partition = "synthetic_event_lab"`, and a specific `scenario_tag`. Real-world evaluation pipelines call `assert_no_synthetic_contamination(...)` so synthetic data never enters historical HighRadius metrics.
3. **Referential & Double-Entry Verification:** Every generated dataset returns a `CanonicalFinancialDataset`, automatically enforcing primary key uniqueness, FK existence, ISO currency alignment, chronologically ordered status histories, payment allocation caps, and exact per-invoice Decimal balance reconciliation.
4. **MVP Test Fixture Preservation:** Existing canonical QA fixtures (`LL-DEMO-001` and `LL-SYNTH-002-INR` under `sample_data/`) remain completely untouched.

---

## 2. Supported Scenarios (12 / 12 Implemented)

Using default configuration (`seed=20261211`, `start_date=2026-01-05`, `observation_cutoff=2026-10-31`, `currencies=("INR", "USD")`, `num_customers=12`), the generator produces **55 invoices**, **55 payment events**, **55 allocations**, **13 adjustments**, and **110 status history events**:

| # | Scenario Key | Default Invoices / Payments | Financial & Status Behaviour |
|---|---|---:|---|
| 1 | `fully_paid_single_payment` | `10` invoices / `10` payments | Settled in 1 payment within terms; `issued` → `paid`; `outstanding = 0.00`. |
| 2 | `multiple_partial_payments` | `6` invoices / `15` payments | 2–3 staggered partial instalments; alternates settled (`paid`) vs open residual (`partially_paid`). |
| 3 | `single_payment_split_across_invoices` | `8` invoices / `4` payments | 1 lump-sum payment (`remittance_advice`) allocated across 2 same-customer invoices (`sum(allocations) == payment`). |
| 4 | `late_payment` | `6` invoices / `6` payments | Paid `6–35` days after `due_date`; status `issued` → `paid`. |
| 5 | `overpayment` | `3` invoices / `3` payments | `+8%` excess cash explicitly flagged `is_overpayment=True`; `overpayment_amount > 0.00`, `status = overpaid`. |
| 6 | `unallocated_bank_transaction` | `0` invoices / `4` payments | Unreferenced incoming receipt (`verification_status = needs_review`) with `0` allocations (`unallocated == amount`). |
| 7 | `duplicate_payment` | `3` invoices / `6` payments | Original payment confirmed; duplicate import (`is_duplicate=True`, `duplicate_of_payment_id`) rejected (`allocation_status=rejected`), preventing double-credit. |
| 8 | `disputed_invoice` | `3` invoices / `0` payments | Transition `issued` → `disputed` before/at due date; open balance retained. |
| 9 | `credit_note_adjustment` | `4` invoices / `4` payments | `20%` `credit_note` adjustment reduces `net_collectible_amount`; customer settles exact net balance (`outstanding = 0.00`). |
| 10 | `written_off_invoice` | `3` invoices / `0` payments | Bad-debt `write_off` adjustment matches `original_amount`; `status = written_off`, `confirmed_outstanding = 0.00`. |
| 11 | `partial_recovery_after_writeoff` | `3` invoices / `3` payments | Initial `write_off`, followed chronologically by `recovery_adjustment` (`35%`) + confirmed `is_post_writeoff_recovery=True` allocation; `status = partially_recovered`, `net_written_off = 65%`. |
| 12 | `unpaid_right_censored` | `6` invoices / `0` payments | Late-window open invoices (`status = issued`) with zero payments by `2026-10-31`, preserving honest right-censoring. |

---

## 3. Multi-Currency Totals Verified (Default Seed `20261211`)

- **INR (`24` invoices):** Confirmed Paid `2,118,903.92`, Confirmed Outstanding `669,801.33`, Net Written-Off `327,900.25`, Overpayment `0.00`.
- **USD (`31` invoices):** Confirmed Paid `523,752.18`, Confirmed Outstanding `90,525.42`, Net Written-Off `42,550.50`, Overpayment `9,320.10`.
