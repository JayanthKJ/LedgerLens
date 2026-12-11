# LedgerLens Phase 2.3 — Payment & Reconciliation Architecture

## 1. Document Classification & Typed Extraction

- **Supported Document Types:** `purchase_order`, `invoice`, `grn`, `bank_statement`, `delivery_note`, `payment_receipt`, `credit_note`, `debit_note`, `contract`, `other`.
- **Pipeline Isolation:**
  - `bank_statement` dispatches to `GeminiBankStatementPayload` → per-row `NormalizedBankTransaction`s (never creates `FinancialRecord` invoices).
  - `payment_receipt` dispatches to `GeminiPaymentAdvicePayload` → `NormalizedBankTransaction` with `event_role = "receipt_evidence"` and `records = []`.
  - `credit_note` / `debit_note` dispatch to `GeminiCreditNotePayload` / `GeminiDebitNotePayload` → `AdjustmentNoteExtractedData` mapped onto `InvoiceAdjustmentRecord` (never enters `financial_records` as an invoice).

---

## 2. Payment Event Recognition & Evidence Consolidation

Implemented in [document_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/document_service.py):

```text
Payment Receipt arrives first        Bank Statement arrives first
  │                                    │
  ▼                                    ▼
BankTransaction                      BankTransaction
(event_role='receipt_evidence')      (event_role='bank_settlement')
  │                                    │
  ├─ Matching Bank Statement ──────────┴─ Matching Payment Receipt ──┐
  │  arrives with same UTR               arrives with same UTR       │
  ▼                                                                  ▼
Promotes existing BankTransaction        Attaches PaymentEvidenceLink
to event_role='bank_settlement',         (evidence_type='payment_receipt')
preserves prior receipt evidence         to existing BankTransaction (0 extra rows)
& adds 'bank_statement_row' evidence
```

- **Receipt Caution Rule:** Unconfirmed `receipt_evidence` events never trigger `auto_confirm_exact_reference` in [matcher.py](file:///d:/ledgerlens/backend/app/services/reconciliation/matcher.py); they remain `pending_review` until corroborated by bank statement settlement or human approval.
- **Duplicate Guards:** Same-tier duplicate UTRs (`bank_settlement` → `bank_settlement`) are excluded from active allocation and flagged as `duplicate_document` high-severity discrepancies; duplicate-marked records (`is_duplicate=True`) are rejected by `validate_allocation_limits`.

---

## 3. Authoritative Deterministic Receivables Ledger

Implemented in [balances.py](file:///d:/ledgerlens/backend/app/services/reconciliation/balances.py) and synchronized in [reconciliation_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/reconciliation_service.py) & [dashboard_service.py](file:///d:/ledgerlens/backend/app/services/orchestration/dashboard_service.py):

```text
net_collectible = original_invoice_amount
                + confirmed_debit_adjustments
                - confirmed_credit_adjustments
                - confirmed_fee_waivers
                - confirmed_fx_rounding

net_written_off = max(0.00, confirmed_write_offs - confirmed_recoveries)
net_payable     = net_collectible - net_written_off
confirmed_outstanding = max(0.00, net_payable - confirmed_paid)
overpayment_amount    = max(0.00, confirmed_paid - net_payable)
```

- Only `match_status == "confirmed"` allocations reduce `confirmed_outstanding`.
- `pending_review`, `rejected`, `unmatched`, and `reversed` allocations never reduce confirmed paid balances.
- Reversing a confirmed allocation (`POST /api/v1/verification/{match_id}/reverse`) records an append-only `VerificationEvent(decision="reversed")`, transitions the match to `"reversed"`, updates `InvoiceStatusHistoryRecord`, and restores `confirmed_outstanding`.
- Unflagged overpayments remain blocked (`409 ALLOCATION_LIMIT_EXCEEDED`); explicit `allow_overpayment=True` allocations set `is_overpayment=True` and transition invoice status to `"overpaid"`.
