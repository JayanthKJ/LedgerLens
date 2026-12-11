# LedgerLens Phase 2.3 — API Contract Extensions

All existing `v1.0-mvp` routes and required response fields in [API_CONTRACT.md](file:///d:/ledgerlens/docs/API_CONTRACT.md) remain backwards-compatible. Phase 2.3 introduces the following endpoints and additive fields:

---

## 1. Payment Events Inspection

### `GET /api/v1/payments`
- **Query Params:** `event_role` (optional), `unmatched_only` (`bool = false`), `limit` (`1..200`), `offset` (`>= 0`).
- **Response `200`:** `PaymentEventListResponse`: `{ payments: PaymentEventItem[], total: int }`.
  Each `PaymentEventItem` returns `id`, `payment_id`, `document_id`, `source_file_name`, `external_reference`, `transaction_date`, `amount`, `allocated_amount`, `unallocated_amount`, `currency`, `direction`, `sender_name`, `receiver_name`, `reference_text`, `source_row_number`, `payment_method`, `verification_status`, `event_role`, `is_duplicate`, `duplicate_of_payment_id`, `allocations`, and `evidence_links`.

### `GET /api/v1/payments/{payment_id}`
- Returns detailed `PaymentEventItem` including all allocations and supporting receipt/statement documents.

---

## 2. Manual & Split Payment Allocation

### `POST /api/v1/reconciliation/matches` (`201 Created`)
- **Request:** `ManualAllocationRequest`:
  - `payment_id` (UUID), `invoice_record_id` (UUID), `allocated_amount` (`Decimal > 0`)
  - `allocation_method`: `exact_reference` | `manual_review` | `fuzzy_matched` | `remittance_advice`
  - `allow_overpayment`: `bool = false`
  - `reviewer_name`, `notes` (optional)
- **Errors:** `409 ALLOCATION_LIMIT_EXCEEDED` on unflagged overpayment, exceeded payment balance, or duplicate-flagged payment; `400 VALIDATION_ERROR` on currency mismatch or non-credit direction.

---

## 3. Allocation Reversal / Refund

### `POST /api/v1/verification/{match_id}/reverse` (`200 OK`)
- **Request:** `VerificationActionRequest` (`notes`, `reviewer_name`).
- **Behaviour:** Transitions a `confirmed` allocation to `reversed`, logs append-only `VerificationEvent(decision="reversed")` + `InvoiceStatusHistoryRecord`, and restores `confirmed_outstanding`.
- **Errors:** `409 INVALID_MATCH_STATE` if the allocation is not currently `confirmed` (except idempotent retry on already `reversed`).

---

## 4. Invoice Adjustments & Full Ledger History

### `GET /api/v1/records/{record_id}/adjustments` (`200 OK`)
- Returns `InvoiceAdjustmentListResponse` (`credit_note`, `debit_note`, `write_off`, `fee_waiver`, `fx_rounding`, `recovery_adjustment`).

### `POST /api/v1/records/{record_id}/adjustments` (`201 Created`)
- **Request:** `InvoiceAdjustmentCreateRequest` (`adjustment_type`, `adjustment_amount > 0`, `currency`, `effective_date`, `verification_status`, `reference_number`, `notes`, `source_document_id`).
- **Response:** Updated `InvoiceReconciliationResponse` reflecting adjustment impact on `net_payable_amount`, `confirmed_outstanding`, and `invoice_status`.

### `GET /api/v1/records/{record_id}/history` (`200 OK`)
- Returns `InvoiceHistoryResponse`: `{ balance_summary, allocations, adjustments, status_history }`.

---

## 5. Additive Fields on Existing Endpoints

- `GET /api/v1/reconciliation/invoices/{invoice_record_id}` & `GET /api/v1/reconciliation/matches` retain all MVP fields and add `confirmed_debit_adjustments`, `confirmed_credit_adjustments`, `confirmed_write_offs`, `confirmed_fee_waivers`, `confirmed_fx_rounding`, `confirmed_recoveries`, `net_payable_amount`, `overpayment_amount`, `invoice_status`, and allocation lifecycle metadata (`allocation_method`, `verified_at`, `reversed_at`, `reversal_reason`, `is_overpayment`).
