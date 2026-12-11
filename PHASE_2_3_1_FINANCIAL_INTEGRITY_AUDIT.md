# LedgerLens Phase 2.3.1 — Financial Integrity & End-to-End Verification Audit

**Audit Date:** 2026-12-11  
**Baseline Audited:** Merged `HEAD` (`20b63d4`) + restored Phase 2.3 working set (`stash@{0}: phase2.3-local-wip`) + targeted Phase 2.3.1 correctness fixes  
**Backend Verification:** `d:\ledgerlens\.venv\Scripts\python.exe -m pytest -v` → **97 passed, 0 failed, 0 skipped** (`25.58s`, against embedded **PostgreSQL 16.2** via `pgserver`)  
**Frontend Verification:** `npx tsc -b --noEmit` (exit code `0`), `npm run lint` (`oxlint`: **0 errors**, 26 warnings across 35 files), `npm run build` (`vite build`: clean in `615ms`)

---

## 1. Executive Summary & Git State Discovery

At the start of this audit, `HEAD` (`20b63d4`, merging `origin/main` frontend updates at `21:52`) contained **zero** Phase 2.3 backend, Alembic `0003`, test, or UI changes—all Phase 2.3 work was sitting unapplied in `git stash@{0}` (`phase2.3-local-wip`), while orphaned `.pyc` bytecode remained in `__pycache__/`. After user approval, Phase 2.3 was restored onto `main`, two small merge conflicts in [BankTransactions.tsx](file:///d:/ledgerlens/frontend/src/pages/BankTransactions.tsx) and [ReconciliationWorkspace.tsx](file:///d:/ledgerlens/frontend/src/pages/ReconciliationWorkspace.tsx) were resolved preserving `origin/main` UI enhancements, and the resulting implementation was audited end-to-end.

The audit identified **three Critical/High-priority accounting & deduplication defects**, **three secondary consistency defects**, and **three frontend functional gaps**. Smallest targeted fixes and regression tests were applied for all backend/reporting/UI bugs without altering Phase 2.1 forecasting, Phase 2.2 canonical contracts, or existing API compatibility.

---

## 2. Summary Classification of Findings

| Classification | Component / File | Summary & Resolution Status |
|---|---|---|
| **Critical correctness defect** *(Fixed + Tested)* | [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py), [dashboard.py](file:///d:/ledgerlens/backend/app/schemas/dashboard.py) | Portfolio `get_dashboard_summary()` previously subtracted global `SUM(confirmed)` from `SUM(invoiced + adj_net)`. A \$150 overpayment on Invoice A silently reduced Invoice B's reported `total_confirmed_outstanding` (e.g., from \$500 to \$350) and dropped unapplied overpayment credit from financial summaries. **Fixed** by aggregating per invoice via `calculate_invoice_balance()` and exposing `total_overpayment` in `CurrencyDashboardSummary` and `DashboardSummaryResponse`. |
| **Critical correctness defect** *(Fixed + Tested)* | [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py) | Receipt-to-bank deduplication keyed solely on normalized UTR (`external_reference`) without checking conflicting direction, conflicting payer/payee, or multiple candidate matches, and silently overwrote prior receipt amount/currency upon bank statement arrival even when values conflicted. **Fixed** with full conflict inspection (`amount`, `currency`, `direction`, payer/payee via `parties_match`, multi-candidate ambiguity, and missing-UTR candidate check), keeping conflicting/ambiguous rows separate as `needs_review` with open discrepancies instead of merging or overwriting. |
| **High-priority defect** *(Fixed + Tested)* | [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py), [models.py](file:///d:/ledgerlens/backend/app/models/models.py), [20261211_0003](file:///d:/ledgerlens/backend/migrations/versions/20261211_0003_phase2_3_payment_ledger_persistence.py), [payments.py](file:///d:/ledgerlens/backend/app/schemas/payments.py), [reconciliation/schemas.py](file:///d:/ledgerlens/backend/app/services/reconciliation/schemas.py) | `fx_rounding` previously enforced `adjustment_amount > 0` across schemas and DB `CHECK` constraints and only subtracted `- fx_rounding`, preventing signed positive/negative FX rounding adjustments. **Fixed** to allow signed non-zero (`!= 0`) `fx_rounding` while keeping `> 0` strict on all other adjustment types. |
| **High-priority defect** *(Fixed + Tested)* | [interface.py](file:///d:/ledgerlens/backend/app/services/reporting/interface.py) | PDF report context builder (`build_invoice_report_context`) called `calculate_invoice_balance(norm_invoice, existing_matches)` without loading `InvoiceAdjustmentRecord` rows, omitting credit/debit notes, write-offs, waivers, FX rounding, and recoveries from report balances. **Fixed** by passing persisted adjustments into `calculate_invoice_balance()`. |
| **High-priority defect** *(Fixed + Tested)* | [reconciliation_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/reconciliation_service.py), [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py) | (1) Reversing the sole confirmed allocation on a payment left `BankTransaction.verification_status == "confirmed"`. **Fixed** to reset `verification_status` back to `"verified"` (or `"pending_review"` for `receipt_evidence`) when no confirmed allocations remain. (2) Rejecting a candidate match closed `ambiguous_relationship` without opening `unmatched_payment` for remaining unallocated credit funds. **Fixed**. (3) Standalone `recovery_adjustment` with `confirmed_paid == 0` prematurely marked status `partially_recovered`. **Fixed** to require `confirmed_paid > 0`. |
| **High-priority defect** *(Fixed)* | [BankTransactions.tsx](file:///d:/ledgerlens/frontend/src/pages/BankTransactions.tsx), [OverviewDashboard.tsx](file:///d:/ledgerlens/frontend/src/pages/OverviewDashboard.tsx) | `BankTransactions.tsx` indexed `payment_matches` via `new Map(matches.map(m => [m.payment_id, m]))`, silently dropping earlier legs of 1-to-N split payments in KPI cards, filters, and inspector status. **Fixed** by grouping `matchesByPaymentId: Map<string, PaymentMatchItem[]>`; updated `OverviewDashboard.tsx` to display `total_overpayment` credit when non-zero. |
| **Functional gap** *(Open — Documented)* | [ReconciliationWorkspace.tsx](file:///d:/ledgerlens/frontend/src/pages/ReconciliationWorkspace.tsx), [apiProvider.ts](file:///d:/ledgerlens/frontend/src/services/apiProvider.ts) | Backend supports `POST /api/v1/reconciliation/matches` (manual/split/overpayment allocation) and `POST /api/v1/records/{id}/adjustments` (`write_off`, `fee_waiver`, `fx_rounding`, `recovery_adjustment`, credit/debit notes), but the frontend lacks interactive browser forms/modals to trigger manual allocations, multi-invoice split allocations, or adjustment creation. Approve, Reject, and Reverse Confirmed Allocation exist in UI. |
| **Verified behaviour** | Authoritative ledger, lifecycle, PG16 migrations & locking | Exact `Decimal` precision, overpayment caps, idempotent approvals/reversals, append-only `VerificationEvent` & `InvoiceStatusHistoryRecord`, Alembic `base -> head` & `0002 -> 0003` upgrades, PostgreSQL `CHECK`/`FK`/`UNIQUE` constraints, and `SELECT ... FOR UPDATE` concurrent allocation locking all verified across 97 passing tests. |
| **External verification limitation** | Chrome DevTools UI E2E & Standalone Postgres / Live Gemini | Live Chrome DevTools interactive UI session failed to attach (`Could not find DevToolsActivePort ... (ENOENT)`). Managed external PostgreSQL server and live Gemini LLM credentials were not invoked in this offline audit (embedded PostgreSQL 16.2 `pgserver` and `MockGeminiClient` were used). |

---

## 3. Section-by-Section Audit Details

### 3.1 Authoritative Balance Calculation & Worked Convention ([balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py))

Authoritative invoice math (synchronized across [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py), [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py), [reconciliation_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/reconciliation_service.py), [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py), and [interface.py](file:///d:/ledgerlens/backend/app/services/reporting/interface.py)) follows one unambiguous `Decimal(0.01)` convention:

$$\text{net\_collectible} = \text{original\_amount} + \text{debit\_note} - \text{credit\_note} - \text{fee\_waiver} - \text{fx\_rounding}$$
$$\text{net\_written\_off} = \max(0.00,\ \text{write\_off} - \text{recovery\_adjustment}), \quad 0 \le \text{recovery\_adjustment} \le \text{write\_off}$$
$$\text{net\_payable} = \text{net\_collectible} - \text{net\_written\_off}$$
$$\text{confirmed\_outstanding} = \max(0.00,\ \text{net\_payable} - \text{confirmed\_paid}), \quad \text{overpayment\_amount} = \max(0.00,\ \text{confirmed\_paid} - \text{net\_payable})$$

**Sign & Post-Write-Off Recovery Conventions:**
1. **`fx_rounding` (signed non-zero):** Positive values reduce `net_collectible` (rounding write-down/loss); negative values increase `net_collectible` via `- (-delta) = +delta` (rounding gain).
2. **`recovery_adjustment` (no double deduction):** `recovery_adjustment` **reinstates** previously written-off principal onto `net_payable` (`- (write_off - recovery_adjustment) = - write_off + recovery_adjustment`), 1:1 with the incoming cash `PaymentMatch`. Consequently, when the customer pays \$120 toward a previously written-off invoice and both `recovery_adjustment = 120.00` and confirmed `PaymentMatch = 120.00` are recorded, `net_payable` increases by `+120.00` and `confirmed_paid` reduces it by `-120.00`—netting cleanly without deducting recovery twice.

**Worked Example** (automated in [test_phase2_3_1_integrity.py](file:///d:/ledgerlens/backend/tests/test_phase2_3_1_integrity.py#L105-L202)):
- Original invoice: `USD 1000.00`
- Confirmed adjustments: `+100.00` (`debit_note`), `-150.00` (`credit_note`), `-25.00` (`fee_waiver`), signed `fx_rounding` (`-10.50` + `+5.50` = `-5.00`, netting `+5.00` to `net_collectible`) → `net_collectible = 930.00`.
- Bad debt `write_off = 400.00`, followed by `recovery_adjustment = 120.00` → `net_written_off = 280.00` → `net_payable = 650.00`.
- Confirmed `PaymentMatch = 320.00` (`120.00` recovery + `200.00` cash) → `confirmed_outstanding = 330.00`, `overpayment_amount = 0.00`, `invoice_status = "partially_recovered"`.

### 3.2 Overpayment Accounting

- Unflagged allocations exceeding `net_payable` raise `AllocationLimitExceededError` (`409 ALLOCATION_LIMIT_EXCEEDED`).
- Explicitly flagged overpayments (`allow_overpayment=True`) persist `PaymentMatch.is_overpayment=True`, clamp `confirmed_outstanding = 0.00`, record `overpayment_amount = confirmed_paid - net_payable`, and transition status to `"overpaid"`.
- After fixing [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py), an overpaid invoice (`USD 1000.00` invoiced, `USD 1150.00` confirmed paid) contributes `0.00` to `total_confirmed_outstanding` and `150.00` to `total_overpayment`, leaving a second open `USD 500.00` invoice untouched at `total_confirmed_outstanding = 500.00` ([test_dashboard_overpayment_not_offsetting_other_invoices_and_visible](file:///d:/ledgerlens/backend/tests/test_phase2_3_1_integrity.py#L254-L315)).

### 3.3 Receipt & Bank Transaction Deduplication Matrix

Verified in [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py) and tested across all 8 conditions in [test_phase2_3_payment_integration.py](file:///d:/ledgerlens/backend/tests/test_phase2_3_payment_integration.py) & [test_phase2_3_1_integrity.py](file:///d:/ledgerlens/backend/tests/test_phase2_3_1_integrity.py#L318-L485):

| Scenario | Verified System Behaviour |
|---|---|
| Same UTR, same amount/currency/direction/party (Statement -> Receipt OR Receipt -> Statement) | Links both documents onto one `BankTransaction` via `PaymentEvidenceLink`; promotes `receipt_evidence` -> `bank_settlement` cleanly without double-counting. |
| Same UTR, different amount | Kept separate as `needs_review`; prior settled row stays untouched; opens high-severity `amount_mismatch` discrepancy. |
| Same UTR, different currency | Kept separate as `needs_review`; opens high-severity `amount_mismatch` discrepancy. |
| Same UTR, conflicting direction (`credit` vs `debit`) | Kept separate as `needs_review`; opens high-severity `ambiguous_relationship` discrepancy. |
| Same UTR, different payer/payee (`parties_match < 80%`) | Kept separate as `needs_review`; opens high-severity `ambiguous_relationship` discrepancy. |
| Missing UTR (`external_reference IS NULL`) | Never silently merged; if amount, currency, and `<=5d` date resemble an existing payment, flagged `needs_review` + `ambiguous_relationship`. |
| Multiple candidate matches for same UTR | Never picks first silently; persisted separately as `needs_review` + high-severity `ambiguous_relationship`. |
| Duplicate identical bank statement rows | Second row skipped (`unpersisted_items`) and flagged with high-severity `duplicate_document` discrepancy (`TC-06`). |

### 3.4 Payment Lifecycle & Reversals

- `pending_review` allocations contribute only to `pending_payment` and `projected_outstanding_if_pending_approved`, never reducing `confirmed_outstanding`.
- Approvals and reversals execute inside row-locked transactions (`with_for_update()`), emit append-only `VerificationEvent` and `InvoiceStatusHistoryRecord` entries, and are idempotent on retries (`changed=False` without duplicate events).
- Outgoing debits (`direction == "debit"`) are assigned `event_role = "reversal_or_refund"` and blocked from settling positive receivable balances.
- Rejected or reversed `(payment_id, invoice_record_id)` pairs are never auto-recreated by subsequent `run_reconciliation()` passes.
- `is_duplicate=True` payments cannot be allocated even manually (`409 ALLOCATION_LIMIT_EXCEEDED`).

### 3.5 PostgreSQL Database Verification

Verified against real embedded **PostgreSQL 16.2 (`x86_64-pc-mingw64`)** (`pgserver`):
- **Fresh & Incremental Migrations:** `alembic downgrade base -> upgrade head` (`20261210_0001` -> `20261211_0002` -> `20261211_0003`) and incremental `20261211_0002 -> head` both succeed cleanly ([test_migrations_and_models.py](file:///d:/ledgerlens/backend/tests/test_migrations_and_models.py), [test_phase2_3_1_integrity.py](file:///d:/ledgerlens/backend/tests/test_phase2_3_1_integrity.py#L488-L580)).
- **Constraints & Rollback:** Verified `NUMERIC(14,2)` precision, `UNIQUE (payment_id, invoice_record_id)` and `(payment_id, supporting_document_id)`, FK cascades, signed `fx_rounding` non-zero check vs strict `> 0` check on other adjustments, and clean SQLAlchemy session rollback on `IntegrityError`.
- **Cross-Session Persistence & Concurrent Allocations:** Two parallel threads executing `create_manual_allocation()` against the same `INR 1000.00` invoice (`INR 700.00` each, `allow_overpayment=False`) synchronize via `SELECT ... FOR UPDATE`: exactly one confirms (`outstanding = 300.00`) and the second raises `AllocationLimitExceededError`, preventing over-allocation under concurrency.
- **Idempotent Reprocessing:** Repeated SHA-256 uploads return `409 DUPLICATE_DOCUMENT`; repeated `POST /reconciliation/run` and `POST /verification/{id}/reverse` calls create zero duplicate matches or events.

### 3.6 End-to-End Workflow & Frontend Interaction Audit

- **API + DB 12-Step E2E Workflow:** Steps 1–12 (invoice upload/creation -> payment receipt upload & non-invoice check -> bank statement upload -> evidence linking & dedup -> reconciliation/allocation -> confirmation -> updated balance -> second split/partial payment -> allocation reversal -> restored balance & audit trail) pass end-to-end in [test_phase2_3_payment_integration.py](file:///d:/ledgerlens/backend/tests/test_phase2_3_payment_integration.py#L240-L475).
- **Frontend Verification & Missing Browser Actions:**
  - `npx tsc -b --noEmit`, `oxlint` (`0` errors), and `vite build` pass after resolving the `stash@{0}` merge conflicts and fixing the [BankTransactions.tsx](file:///d:/ledgerlens/frontend/src/pages/BankTransactions.tsx) split-leg `Map` overwrite bug.
  - **Missing Browser Actions (Functional Gaps):**
    1. No UI form/modal to invoke `POST /api/v1/reconciliation/matches` for manual allocation confirmation, **split allocation across multiple invoices**, or flagged overpayment assignment (currently only auto-suggested/fuzzy `Approve Match` / `Reject Match` and `Reverse Confirmed Allocation` exist in [ReconciliationWorkspace.tsx](file:///d:/ledgerlens/frontend/src/pages/ReconciliationWorkspace.tsx)).
    2. No UI form/modal to invoke `POST /api/v1/records/{id}/adjustments` (manual `write_off`, `fee_waiver`, `fx_rounding`, `recovery_adjustment`, or manual credit/debit note entry).
    3. `apiProvider.ts` exposes `approveMatch`, `rejectMatch`, `reverseMatch`, and `getInvoiceHistory`, but does not yet expose `createManualAllocation` or `addInvoiceAdjustment`.
  - Live interactive browser verification could not attach to Chrome (`DevToolsActivePort (ENOENT)`).

---

## 4. Final Freeze Recommendation

**Recommendation: DO NOT FREEZE `main` IMMEDIATELY — Ready for Backend Ledger Freeze once 3 release actions are completed:**

1. **Commit/Land Restored Phase 2.3 + Phase 2.3.1 Working Tree:** All Phase 2.3 + Phase 2.3.1 changes currently sit uncommitted on `main` (never auto-committed by this audit). Review `git diff`, test cleanly, and commit intentionally (replacing the old `stash@{0}` WIP state).
2. **Verify Live External Environments:** Run `alembic upgrade head` against the target managed PostgreSQL instance and run a live browser E2E smoke test with Chrome DevTools enabled (plus live Gemini key extraction validation if PDF OCR/LLM accuracy sign-off is required).
3. **Decide UI Scope Boundary for Manual/Split Allocation & Adjustments:** Either accept API-only support for `POST /api/v1/reconciliation/matches` (manual/split allocation) and `POST /api/v1/records/{id}/adjustments` (`write_off` / `fee_waiver` / `fx_rounding` / `recovery_adjustment`) as deferred to Phase 2.4, or add the two missing UI modals in [ReconciliationWorkspace.tsx](file:///d:/ledgerlens/frontend/src/pages/ReconciliationWorkspace.tsx) before freezing the user-facing Phase 2.3 release.

**Backend Financial Core Assessment:** Subject to committing the verified patchset and completing external PostgreSQL/browser checks, the Phase 2.3.1 deterministic receivables ledger, deduplication guards, reversal/audit lifecycle, and database constraints pass all 97 backend tests against PostgreSQL 16.2 with zero open correctness defects.
