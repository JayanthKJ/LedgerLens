# LedgerLens Synthetic Dataset — Scenario Definitions (`LL-SYNTH-002`)

**Dataset ID:** `LL-SYNTH-002`  
**Evaluation As-Of Date:** `2026-12-10`  
**Scope:** 20 fictional B2B invoices (`INV-2601` to `INV-2620`), 1 duplicate invoice PDF, 3 bank statements (19 incoming bank transactions), and 4 supporting payment receipts / adjustment notices.

All entities, customer identifiers, addresses, tax identifiers, and bank UTR/EFT references are completely synthetic and inspired structurally by the 19-column ERP reference schema (`dataset.csv`) without copying any real customer data.

---

## Covered Reconciliation & Payment Behaviour Scenarios

| # | Scenario | Record / Payment IDs | Expected Outcome & Financial Mechanics |
|---|---|---|---|
| 1 | **Fully paid invoice** | `INV-2601`..`INV-2607`, `INV-2613`, `INV-2614`, `INV-2616`, `INV-2620` | Confirmed payments equal `original_amount`; `outstanding_amount = 0.00`; `isOpen = 0`. |
| 2 | **Invoice paid before due date** | `INV-2601` (-6d), `INV-2602` (-4d), `INV-2603` (-3d), `INV-2613` (-4d) | `clear_date < due_date`; negative `payment_delay_days` preserved for forecasting. |
| 3 | **Invoice paid exactly on due date** | `INV-2604` (0d), `INV-2605` (0d), `INV-2620` (0d) | `clear_date == due_date`; `payment_delay_days = 0`. Includes immediate term `NAX2` (`INV-2620`). |
| 4 | **Invoice paid after due date** | `INV-2606` (+13d), `INV-2607` (+19d), `INV-2614` (+25d), `INV-2616` (+3d) | `clear_date > due_date`; positive `payment_delay_days` preserved for late-payer profiling. |
| 5 | **Partially paid invoice** | `INV-2609` (`PAY-SYNTH-009`) | Original `USD 50,000.00`; confirmed paid `USD 20,000.00`; `outstanding_amount = 30,000.00`; `isOpen = 1`. Supported by `RCPT-2026-009.pdf`. |
| 6 | **Invoice with multiple partial payments** | `INV-2610` (`PAY-SYNTH-007`, `PAY-SYNTH-008`) | Two separate confirmed tranches (`USD 15,000.00` + `USD 12,000.00` = `USD 27,000.00`); `outstanding_amount = 9,000.00`; `isOpen = 1`. |
| 7 | **Overdue unpaid invoice** | `INV-2608` (`CUST-40309`) | Due `2026-11-20` (20 days overdue as of `2026-12-10`); `paid_amount = 0.00`; `outstanding_amount = 34,560.00`; `isOpen = 1`. |
| 8 | **Invoice not yet due** | `INV-2618` (due `2026-12-17`), `INV-2619` (due `2026-12-14`) | `due_date > 2026-12-10`; `outstanding_amount = original_amount`; `isOpen = 1`. |
| 9 | **New customer with no payment history** | `CUST-40744` (`Redstone Robotics Systems Inc.`, `INV-2618`) | Zero prior closed or open invoices; enables cold-start forecasting evaluation. |
| 10 | **Customer with inconsistent historical behaviour** | `CUST-40522` (`Prairie Grain & Feed Co.`, `INV-2613`..`INV-2615`) | Prior settlements span `-4` days early (`INV-2613`) and `+25` days late (`INV-2614`), plus ambiguous pending `INV-2615`. |
| 11 | **Duplicate invoice document** | `INV-2616.pdf` & `INV-2616-DUPLICATE.pdf` | Identical SHA-256 checksum; upload validation rejects duplicate file without duplicating financial records. |
| 12 | **Ambiguous customer / invoice reference** | `INV-2615` (`PAY-SYNTH-019`, `EFT-CA-261206-AMBIG`) | Abbreviated sender `PRAIRIE GRAIN` and reference `BATCH EFT-9044 Q4` omit invoice ID -> `pending_review` + `ambiguous_relationship`; confirmed paid stays `0.00`. |
| 13 | **Unmatched payment transaction** | `PAY-SYNTH-014` (`UTR-NS-261208-UNMATCH`) | Incoming `USD 8,450.00` from `Vanguard Aerospace Partners` (`MISC WIRE REF 99812`) matches no customer or invoice -> `unmatched` + `unmatched_payment`. |
| 14 | **Payment exceeding invoice outstanding amount** | `INV-2617` (`PAY-SYNTH-011` + `PAY-SYNTH-013`, `CN-2026-017.pdf`) | After `USD 10,000.00` confirmed deposit, `USD 9,440.00` remains; `PAY-SYNTH-013` (`USD 12,000.00`) exceeds remaining payable by `USD 2,560.00` -> `over_allocation_attempt` discrepancy and blocked from full allocation. |
| 15 | **One payment allocated across multiple invoices** | `PAY-SYNTH-012` (`UTR-NS-261204-SPLIT`, `RCPT-2026-011.pdf`) | Single `USD 25,000.00` wire explicitly splits `INV-2611: 14000, INV-2612: 11000` -> two `pending_review` split allocations awaiting verification. |

---

## Customer History Summary (Forecasting Readiness)

| Customer ID | Fictional Legal Name | Currency | Historical Settled Invoices | Delay Profile (Days vs Due Date) | Open Invoices |
|---|---|---|---:|---|---:|
| `CUST-40101` | Crestline Fabrication Inc. | USD | 4 | `-6`, `-4`, `-3`, `0` (early / immediate) | 0 |
| `CUST-40204` | Maplewood Timber & Millwork Ltd. | CAD | 2 | `0`, `0` (on-time payer) | 1 |
| `CUST-40309` | Harborview Cold Logistics LLC | USD | 2 | `+13`, `+19` (frequent late payer) | 1 (overdue) |
| `CUST-40415` | Summit Precision Tooling Corp. | USD | 0 (4 partial/split open) | Frequent partial & multi-invoice split payer | 4 |
| `CUST-40522` | Prairie Grain & Feed Co. | CAD | 2 | `-4`, `+25` (high variance / inconsistent) | 1 (ambiguous EFT) |
| `CUST-40630` | Beacon Maritime Engineering Ltd. | USD | 1 | `+3` (minimal history) | 1 (overpayment dispute) |
| `CUST-40744` | Redstone Robotics Systems Inc. | USD | 0 | No historical records (new customer) | 1 (not yet due) |
