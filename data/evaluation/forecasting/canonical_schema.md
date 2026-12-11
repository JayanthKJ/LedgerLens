# LedgerLens Phase 2.2 — Canonical Schema Documentation

**Scope:** Additive canonical AR ledger & payment-event domain implemented in [canonical.py](file:///d:/ledgerlens/backend/app/services/forecasting/canonical.py).  
**Relationship to Frozen MVP:** Reuses conventions and adapters from [DATA_SCHEMA.md](file:///d:/ledgerlens/docs/DATA_SCHEMA.md) (`v1.0-mvp`, frozen) and `app/services/extraction/schemas.py` + `app/services/reconciliation/schemas.py` without modifying existing PostgreSQL tables, Alembic migrations, or production API contracts.

---

## 1. Contract Audit: Reused MVP Definitions vs New Additions

| Canonical Requirement | Existing MVP Coverage | Gap Addressed in Phase 2.2 (`canonical.py`) |
|---|---|---|
| Normalized invoice record | `FinancialRecord` (`record_type='invoice'`), `NormalizedFinancialRecord` | Added explicit `customer_id`, `invoice_status`, provenance (`OBSERVED`/`DERIVED`/`SYNTHETIC`), and partition isolation; bridged via `Invoice.from_normalized_financial_record()`. |
| Payment / bank receipt | `BankTransaction`, `NormalizedBankTransaction` | Added `payer_id`, `payee_id`, `payment_method`, `verification_status`, and duplicate linkage (`is_duplicate`, `duplicate_of_payment_id`); bridged via `PaymentEvent.from_normalized_bank_transaction()`. |
| Payment allocation | `PaymentMatch`, `ExistingPaymentMatch` | Added `allocation_date`, `allocation_method`, `evidence_reference`, `verified_at`, `is_overpayment`, and `is_post_writeoff_recovery`; bridged via `PaymentAllocation.from_existing_payment_match()`. |
| Status history | `VerificationEvent` (only match approve/reject) | Added append-only `InvoiceStatusHistory` tracking full invoice lifecycle (`issued` → `partially_paid` → `paid` / `overpaid` / `disputed` / `written_off` → `partially_recovered`). |
| Adjustments | Absent in MVP (`RECORD_TYPES` omits credit memos/write-offs) | Added `InvoiceAdjustment` (`credit_note`, `debit_note`, `write_off`, `fee_waiver`, `fx_rounding`, `recovery_adjustment`). |

---

## 2. Entity Relationship Graph

```text
Invoice (PK: invoice_id)
  ├──< PaymentAllocation (PK: allocation_id; FK: invoice_id, payment_id) >── PaymentEvent (PK: payment_id)
  ├──< InvoiceStatusHistory (PK: status_event_id; FK: invoice_id)             └── duplicate_of_payment_id ─┐
  └──< InvoiceAdjustment (PK: adjustment_id; FK: invoice_id)                 (self-FK -> PaymentEvent) <──┘
```

All monetary amounts use quantized `Decimal` (`NUMERIC(14,2)`, scale `0.01`). All currencies use uppercase 3-letter ISO codes validated via `normalize_currency_code`.

---

## 3. Canonical Entities & Constraints

### 3.1 `Invoice`
- **Primary Key:** `invoice_id` (`str`, non-empty)
- **Key Fields:** `customer_id` (`str`), `issue_date` (`date`), `due_date` (`date`), `original_amount` (`Decimal > 0.00`), `currency` (`CHAR(3)`), `invoice_status` (`issued`, `partially_paid`, `paid`, `overpaid`, `disputed`, `written_off`, `partially_recovered`, `cancelled`)
- **Optional Links & Metadata:** `seller_id`, `invoice_number`, `source_record_id` (`UUID`), `source_document_id`, `payment_terms_code`, `verification_status`, `origin`, `dataset_partition`, `scenario_tag`
- **Constraints:** `due_date >= issue_date`; `original_amount > 0.00`; `SYNTHETIC` origin iff `dataset_partition == 'synthetic_event_lab'`.

### 3.2 `PaymentEvent`
- **Primary Key:** `payment_id` (`str`, non-empty)
- **Foreign Keys:** optional self-FK `duplicate_of_payment_id -> PaymentEvent.payment_id`
- **Key Fields:** `transaction_date` (`date`), `transaction_amount` (`Decimal > 0.00`), `currency` (`CHAR(3)`), `payment_reference`, `external_reference`, `payer_id`, `payee_id`, `payment_method` (`ach`, `wire`, `neft`, `rtgs`, `imps`, `check`, `card`, `cash`, `other`, `unknown`), `source_document_id`, `verification_status`, `direction` (`credit`, `debit`, `unknown`), `is_duplicate`
- **Constraints:** `transaction_amount > 0.00`; `is_duplicate=True` requires non-null `duplicate_of_payment_id != payment_id`. Unallocated transactions simply have zero confirmed `PaymentAllocation` rows.

### 3.3 `PaymentAllocation`
- **Primary Key:** `allocation_id` (`str`, non-empty)
- **Foreign Keys:** `payment_id -> PaymentEvent.payment_id`, `invoice_id -> Invoice.invoice_id`
- **Uniqueness Constraint:** At most one active (`pending_review` or `confirmed`) allocation per `(payment_id, invoice_id)` pair (`uq_payment_matches_payment_invoice` aligned).
- **Key Fields:** `allocated_amount` (`Decimal > 0.00`), `currency` (`CHAR(3)`), `allocation_date` (`date`), `allocation_status` (`pending_review`, `confirmed`, `rejected`, `unmatched`, `reversed`), `allocation_method` (`exact_reference`, `manual_review`, `fuzzy_matched`, `remittance_advice`, `synthetic_oracle`), `evidence_reference`, `verified_at` (`TIMESTAMPTZ` UTC), `is_overpayment` (`bool`), `is_post_writeoff_recovery` (`bool`)
- **Constraints:**
  - `allocation.currency == payment.currency == invoice.currency`
  - `allocation_date >= payment.transaction_date`
  - If `verified_at` present, `verified_at.date() >= payment.transaction_date`
  - Duplicate-flagged payments (`payment.is_duplicate == True`) cannot hold `confirmed` allocations.
  - Per payment: `sum(confirmed allocated_amount) <= payment.transaction_amount`.
  - Per invoice: `sum(confirmed allocated_amount) <= net_payable_obligation` unless an allocation carries `is_overpayment=True`.

### 3.4 `InvoiceStatusHistory`
- **Primary Key:** `status_event_id` (`str`, non-empty)
- **Foreign Key:** `invoice_id -> Invoice.invoice_id`
- **Uniqueness & Ordering:** Non-decreasing `effective_at` per invoice; no duplicate `(invoice_id, status, effective_at)` pairs.
- **Key Fields:** `status` (`InvoiceStatus`), `effective_at` (`TIMESTAMPTZ` UTC), `source_document_id`, `verification_status`, `reason`
- **Constraint:** `effective_at.date() >= invoice.issue_date`.

### 3.5 `InvoiceAdjustment`
- **Primary Key:** `adjustment_id` (`str`, non-empty)
- **Foreign Key:** `invoice_id -> Invoice.invoice_id`
- **Key Fields:** `adjustment_type` (`credit_note`, `debit_note`, `write_off`, `fee_waiver`, `fx_rounding`, `recovery_adjustment`), `adjustment_amount` (`Decimal > 0.00`), `currency` (`CHAR(3)`), `effective_date` (`date`), `source_document_id`, `verification_status`, `notes`
- **Constraints:** `adjustment.currency == invoice.currency`; `effective_date >= invoice.issue_date`; verified `recovery_adjustment` sum `<= write_off` sum.

---

## 4. Exact Double-Entry Balance Reconciliation Formula

Implemented in `compute_invoice_ledger_balance(..., as_of_date=...)`:

```text
net_collectible_amount =
    original_amount
  + debit_adjustments
  - credit_adjustments
  - fee_waiver_adjustments
  - fx_rounding_adjustments

net_written_off_amount = max(0.00, gross_write_off_amount - post_writeoff_recovery_adjustments)
net_payable_obligation = net_collectible_amount - net_written_off_amount
overpayment_amount     = max(0.00, confirmed_paid - net_payable_obligation)
confirmed_outstanding  = max(0.00, net_payable_obligation - confirmed_paid)
projected_outstanding_if_pending_approved = max(0.00, net_payable_obligation - confirmed_paid - pending_payment)
```

For any point-in-time cutoff `as_of_date`, only verified adjustments (`effective_date <= as_of_date`) and allocations (`payment.transaction_date <= as_of_date`) enter the calculation.
