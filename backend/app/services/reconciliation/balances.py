"""Authoritative Decimal balance calculations, allocation validation, and verification transitions."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, Sequence
from uuid import UUID

from app.services.extraction.schemas import NormalizedBankTransaction, NormalizedFinancialRecord

from .schemas import (
    ExistingPaymentMatch,
    InvoiceAdjustmentInput,
    InvoiceBalanceSummary,
    VerificationDecision,
    VerificationDecisionResult,
    VerificationEventPayload,
)

ZERO = Decimal("0.00")
_CONFIRMED_ADJ_STATUSES = frozenset({"verified", "confirmed"})


class ReconciliationError(Exception):
    """Base domain error for reconciliation allocation and state transitions."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AllocationLimitExceededError(ReconciliationError):
    """Raised when an allocation would exceed payment amount or invoice remaining payable."""

    def __init__(self, message: str) -> None:
        super().__init__("ALLOCATION_LIMIT_EXCEEDED", message)


class InvalidMatchStateError(ReconciliationError):
    """Raised when a verification or reversal state transition is invalid."""

    def __init__(self, message: str) -> None:
        super().__init__("INVALID_MATCH_STATE", message)


def _quantize(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"))


def confirmed_allocated_for_payment(
    payment_id: UUID,
    matches: Sequence[ExistingPaymentMatch],
) -> Decimal:
    """Return total confirmed allocated amount for a bank transaction (excluding reversed/rejected)."""
    total = sum(
        (m.allocated_amount for m in matches if m.payment_id == payment_id and m.match_status == "confirmed"),
        ZERO,
    )
    return _quantize(total)


def confirmed_allocated_for_invoice(
    invoice_record_id: UUID,
    matches: Sequence[ExistingPaymentMatch],
) -> Decimal:
    """Return total confirmed paid amount for an invoice (excluding reversed/rejected)."""
    total = sum(
        (
            m.allocated_amount
            for m in matches
            if m.invoice_record_id == invoice_record_id and m.match_status == "confirmed"
        ),
        ZERO,
    )
    return _quantize(total)


def pending_allocated_for_invoice(
    invoice_record_id: UUID,
    matches: Sequence[ExistingPaymentMatch],
) -> Decimal:
    """Return total pending_review allocated amount for an invoice."""
    total = sum(
        (
            m.allocated_amount
            for m in matches
            if m.invoice_record_id == invoice_record_id and m.match_status == "pending_review"
        ),
        ZERO,
    )
    return _quantize(total)


def summarize_confirmed_adjustments(
    invoice: NormalizedFinancialRecord,
    adjustments: Sequence[InvoiceAdjustmentInput] = (),
) -> dict[str, Decimal]:
    """Summarize confirmed adjustments for an invoice, enforcing strict currency matching."""
    if invoice.record_id is None:
        raise ReconciliationError("VALIDATION_ERROR", "Invoice record_id is required.")
    if invoice.currency is None:
        raise ReconciliationError("VALIDATION_ERROR", "Invoice currency must be known.")

    totals: dict[str, Decimal] = {
        "debit_note": ZERO,
        "credit_note": ZERO,
        "write_off": ZERO,
        "fee_waiver": ZERO,
        "fx_rounding": ZERO,
        "recovery_adjustment": ZERO,
    }
    for adj in adjustments:
        if adj.invoice_record_id != invoice.record_id:
            continue
        if adj.verification_status not in _CONFIRMED_ADJ_STATUSES:
            continue
        if adj.currency.strip().upper() != invoice.currency.strip().upper():
            raise ReconciliationError(
                "VALIDATION_ERROR",
                f"Currency mismatch between adjustment ({adj.currency}) and invoice ({invoice.currency}).",
            )
        totals[adj.adjustment_type] = _quantize(totals[adj.adjustment_type] + adj.adjustment_amount)

    if totals["recovery_adjustment"] > totals["write_off"]:
        raise ReconciliationError(
            "VALIDATION_ERROR",
            f"Recovery adjustments ({totals['recovery_adjustment']}) exceed total write-offs ({totals['write_off']}).",
        )
    return totals


def calculate_invoice_balance(
    invoice: NormalizedFinancialRecord,
    matches: Sequence[ExistingPaymentMatch],
    adjustments: Sequence[InvoiceAdjustmentInput] = (),
    *,
    allow_overpayment: bool = False,
    explicit_status: Optional[str] = None,
) -> InvoiceBalanceSummary:
    """Calculate authoritative invoice balances deterministically using Decimal.

    Formula & Accounting Convention:
        net_collectible = invoice_amount + debits - credits - fee_waivers - fx_rounding
          (fx_rounding is signed non-zero: positive reduces net_collectible, negative increases it)
        net_written_off = max(0.00, write_offs - recoveries)
          (recovery_adjustment reinstates written-off principal 1:1 with recovery cash allocation)
        net_payable     = net_collectible - net_written_off
        confirmed_outstanding = max(0.00, net_payable - confirmed_paid)
        overpayment_amount    = max(0.00, confirmed_paid - net_payable)
    """
    if invoice.record_id is None:
        raise ReconciliationError("VALIDATION_ERROR", "Invoice record_id is required.")
    if invoice.record_type != "invoice":
        raise ReconciliationError("VALIDATION_ERROR", "Balance summary requires an invoice record.")
    if invoice.total_amount is None or invoice.currency is None:
        raise ReconciliationError(
            "VALIDATION_ERROR",
            "Invoice total_amount and currency must be known to calculate balances.",
        )

    invoice_total = _quantize(invoice.total_amount)
    adj_totals = summarize_confirmed_adjustments(invoice, adjustments)
    net_collectible = _quantize(
        invoice_total
        + adj_totals["debit_note"]
        - adj_totals["credit_note"]
        - adj_totals["fee_waiver"]
        - adj_totals["fx_rounding"]
    )
    if net_collectible < ZERO:
        raise ReconciliationError(
            "VALIDATION_ERROR",
            f"Confirmed credits/waivers reduce net collectible below zero ({net_collectible}).",
        )

    net_written_off = _quantize(adj_totals["write_off"] - adj_totals["recovery_adjustment"])
    net_payable = _quantize(net_collectible - net_written_off)
    if net_payable < ZERO:
        raise ReconciliationError(
            "VALIDATION_ERROR",
            f"Confirmed write-offs ({net_written_off}) exceed net collectible amount ({net_collectible}).",
        )

    confirmed_paid = confirmed_allocated_for_invoice(invoice.record_id, matches)
    pending_payment = pending_allocated_for_invoice(invoice.record_id, matches)

    has_overpayment_flag = allow_overpayment or any(
        m.invoice_record_id == invoice.record_id and m.match_status == "confirmed" and m.is_overpayment
        for m in matches
    )

    if confirmed_paid > net_payable and not has_overpayment_flag:
        raise AllocationLimitExceededError(
            f"Confirmed allocations ({confirmed_paid}) exceed net invoice payable ({net_payable})."
        )

    overpayment_amount = _quantize(max(ZERO, confirmed_paid - net_payable))
    confirmed_outstanding = _quantize(max(ZERO, net_payable - confirmed_paid))
    projected_outstanding = _quantize(max(ZERO, net_payable - confirmed_paid - pending_payment))

    if explicit_status in {"disputed", "cancelled"} and overpayment_amount == ZERO and confirmed_outstanding > ZERO:
        derived_status = explicit_status
    elif net_written_off > ZERO and adj_totals["recovery_adjustment"] > ZERO and confirmed_paid > ZERO:
        derived_status = "partially_recovered"
    elif net_written_off > ZERO and confirmed_outstanding == ZERO:
        derived_status = "written_off"
    elif overpayment_amount > ZERO:
        derived_status = "overpaid"
    elif confirmed_outstanding == ZERO and net_payable >= ZERO and (confirmed_paid > ZERO or adj_totals["credit_note"] > ZERO):
        derived_status = "paid"
    elif confirmed_paid > ZERO:
        derived_status = "partially_paid"
    else:
        derived_status = explicit_status or "issued"

    return InvoiceBalanceSummary(
        invoice_record_id=invoice.record_id,
        invoice_number=invoice.record_number,
        invoice_amount=invoice_total,
        confirmed_paid=confirmed_paid,
        pending_payment=pending_payment,
        confirmed_outstanding=confirmed_outstanding,
        projected_outstanding_if_pending_approved=projected_outstanding,
        currency=invoice.currency,
        confirmed_debit_adjustments=adj_totals["debit_note"],
        confirmed_credit_adjustments=adj_totals["credit_note"],
        confirmed_write_offs=adj_totals["write_off"],
        confirmed_fee_waivers=adj_totals["fee_waiver"],
        confirmed_fx_rounding=adj_totals["fx_rounding"],
        confirmed_recoveries=adj_totals["recovery_adjustment"],
        net_payable_amount=net_payable,
        overpayment_amount=overpayment_amount,
        invoice_status=derived_status,
    )


def validate_allocation_limits(
    *,
    payment: NormalizedBankTransaction,
    invoice: NormalizedFinancialRecord,
    allocated_amount: Decimal,
    existing_matches: Sequence[ExistingPaymentMatch],
    adjustments: Sequence[InvoiceAdjustmentInput] = (),
    exclude_match_id: Optional[UUID] = None,
    allow_overpayment: bool = False,
) -> None:
    """Validate that confirming ``allocated_amount`` violates neither payment nor invoice caps."""
    if allocated_amount <= ZERO:
        raise AllocationLimitExceededError("Allocated amount must be greater than zero.")
    if payment.payment_id is None or invoice.record_id is None:
        raise ReconciliationError("VALIDATION_ERROR", "Payment and invoice UUIDs are required.")
    if invoice.record_type != "invoice":
        raise ReconciliationError("VALIDATION_ERROR", "Target record must be an invoice.")
    if payment.is_duplicate:
        raise AllocationLimitExceededError("Duplicate payment events cannot be confirmed or allocated.")
    if payment.direction == "debit":
        raise ReconciliationError("VALIDATION_ERROR", "Outgoing debit transactions cannot settle receivables.")
    if payment.amount is None or payment.currency is None:
        raise ReconciliationError("VALIDATION_ERROR", "Payment amount and currency must be known.")
    if invoice.total_amount is None or invoice.currency is None:
        raise ReconciliationError("VALIDATION_ERROR", "Invoice total_amount and currency must be known.")
    if payment.currency != invoice.currency:
        raise ReconciliationError(
            "VALIDATION_ERROR",
            f"Currency mismatch between payment ({payment.currency}) and invoice ({invoice.currency}).",
        )

    other_matches = [m for m in existing_matches if m.id != exclude_match_id]
    payment_used = confirmed_allocated_for_payment(payment.payment_id, other_matches)
    if _quantize(payment_used + allocated_amount) > _quantize(payment.amount):
        raise AllocationLimitExceededError(
            f"Allocating {allocated_amount} would exceed payment amount {payment.amount} "
            f"(already confirmed: {payment_used})."
        )

    adj_totals = summarize_confirmed_adjustments(invoice, adjustments)
    net_payable = _quantize(
        invoice.total_amount
        + adj_totals["debit_note"]
        - adj_totals["credit_note"]
        - adj_totals["fee_waiver"]
        - adj_totals["fx_rounding"]
        - (adj_totals["write_off"] - adj_totals["recovery_adjustment"])
    )
    invoice_paid = confirmed_allocated_for_invoice(invoice.record_id, other_matches)
    if not allow_overpayment and _quantize(invoice_paid + allocated_amount) > net_payable:
        raise AllocationLimitExceededError(
            f"Allocating {allocated_amount} would exceed invoice payable total {net_payable} "
            f"(already confirmed: {invoice_paid})."
        )


def apply_verification_decision(
    match: ExistingPaymentMatch,
    decision: VerificationDecision,
    *,
    payment: NormalizedBankTransaction,
    invoice: NormalizedFinancialRecord,
    all_matches: Sequence[ExistingPaymentMatch],
    adjustments: Sequence[InvoiceAdjustmentInput] = (),
    reviewer_name: Optional[str] = None,
    notes: Optional[str] = None,
    allow_overpayment: bool = False,
) -> VerificationDecisionResult:
    """Apply approval, rejection, or reversal with strict state and allocation checks.

    Repeating an identical decision is idempotent (``changed=False``).
    """
    target_map = {
        "approved": "confirmed",
        "rejected": "rejected",
        "reversed": "reversed",
    }
    target_status = target_map[decision]

    if match.match_status == target_status:
        summary = calculate_invoice_balance(
            invoice, all_matches, adjustments, allow_overpayment=allow_overpayment
        )
        return VerificationDecisionResult(
            updated_match=match,
            verification_event=None,
            balance_summary=summary,
            changed=False,
        )

    if decision in {"approved", "rejected"} and match.match_status != "pending_review":
        raise InvalidMatchStateError(
            f"Cannot transition match from '{match.match_status}' to '{target_status}'."
        )
    if decision == "reversed" and match.match_status != "confirmed":
        raise InvalidMatchStateError(
            f"Only confirmed allocations can be reversed; current status is '{match.match_status}'."
        )

    now = datetime.now(timezone.utc)
    if target_status == "confirmed":
        eff_overpay = allow_overpayment or match.is_overpayment
        validate_allocation_limits(
            payment=payment,
            invoice=invoice,
            allocated_amount=match.allocated_amount,
            existing_matches=all_matches,
            adjustments=adjustments,
            exclude_match_id=match.id,
            allow_overpayment=eff_overpay,
        )
        updated = match.model_copy(
            update={
                "match_status": "confirmed",
                "verified_at": now,
                "is_overpayment": eff_overpay,
            }
        )
    elif target_status == "reversed":
        updated = match.model_copy(
            update={
                "match_status": "reversed",
                "reversed_at": now,
                "reversal_reason": notes or "Payment reversed or refunded",
            }
        )
    else:
        updated = match.model_copy(update={"match_status": target_status})

    updated_all = [updated if m.id == match.id else m for m in all_matches]
    if not any(m.id == match.id for m in updated_all):
        updated_all.append(updated)

    summary = calculate_invoice_balance(
        invoice,
        updated_all,
        adjustments,
        allow_overpayment=allow_overpayment,
    )
    event = VerificationEventPayload(
        payment_match_id=match.id,
        decision=decision,
        reviewer_name=reviewer_name,
        notes=notes,
    )
    return VerificationDecisionResult(
        updated_match=updated,
        verification_event=event,
        balance_summary=summary,
        changed=True,
    )
