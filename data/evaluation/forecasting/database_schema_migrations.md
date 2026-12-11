# LedgerLens Phase 2.3 — Database Schema & Alembic Migration Documentation

**Migration:** [20261211_0003_phase2_3_payment_ledger_persistence.py](file:///d:/ledgerlens/backend/migrations/versions/20261211_0003_phase2_3_payment_ledger_persistence.py) (`down_revision = "20261211_0002"`)  
**ORM Registry:** [models.py](file:///d:/ledgerlens/backend/app/models/models.py) & [enums.py](file:///d:/ledgerlens/backend/app/models/enums.py)  
**Verified Roundtrip:** Tested `command.downgrade("base")` → `command.upgrade("head")` against real PostgreSQL (`pgserver`).

---

## 1. Additive Extensions to Existing MVP Tables

Rather than creating duplicate competing tables, MVP entities were extended backwards-compatibly:

- **`documents` & `document_extractions`:** Updated `document_type_valid` check constraint to permit `'credit_note'` and `'debit_note'`.
- **`financial_records`:** Added `record_status` (`VARCHAR(30)`, indexed, nullable) storing the derived lifecycle state (`issued`, `partially_paid`, `paid`, `overpaid`, `disputed`, `written_off`, `partially_recovered`, `cancelled`).
- **`bank_transactions` (LedgerLens `PaymentEvent` store):** Added `payment_method`, `verification_status`, `event_role` (`bank_settlement`, `receipt_evidence`, `reversal_or_refund`, `duplicate_ignored`), `payer_party_id` (FK `parties.id`), `payee_party_id` (FK `parties.id`), `is_duplicate`, `duplicate_of_payment_id` (self-FK `bank_transactions.id`) with SQL `CHECK` constraints.
- **`payment_matches` (LedgerLens `PaymentAllocation` store):** Updated `match_status_valid` to permit `'reversed'`; added `currency` (`CHAR(3)`), `allocation_method` (`exact_reference`, `manual_review`, `fuzzy_matched`, `remittance_advice`), `evidence_reference`, `verified_at`, `reversed_at`, `reversal_reason`, `is_overpayment`.
- **`verification_events`:** Updated `decision_valid` constraint to permit `'reversed'`.

---

## 2. New Persistence Tables Added

1. **`payment_evidence_links`:**
   - PK: `id` (`UUID`); FKs: `payment_id -> bank_transactions.id` (`CASCADE`), `supporting_document_id -> documents.id` (`CASCADE`).
   - Constraint: `UniqueConstraint("payment_id", "supporting_document_id", name="uq_payment_evidence_doc")`, `reported_amount > 0` when present, controlled `evidence_type` (`payment_receipt`, `bank_statement_row`, `remittance_advice`).
2. **`invoice_adjustments`:**
   - PK: `id` (`UUID`); FKs: `invoice_record_id -> financial_records.id` (`CASCADE`), `source_document_id -> documents.id` (`SET NULL`).
   - Constraint: `adjustment_amount > 0`, controlled `adjustment_type` (`credit_note`, `debit_note`, `write_off`, `fee_waiver`, `fx_rounding`, `recovery_adjustment`), controlled `verification_status`.
3. **`invoice_status_history`:**
   - PK: `id` (`UUID`); FKs: `invoice_record_id -> financial_records.id` (`CASCADE`), `source_document_id -> documents.id` (`SET NULL`).
   - Append-only record of invoice status transitions (`status_valid`, `verification_status_valid`), indexed on `(invoice_record_id, effective_at, status)`.
