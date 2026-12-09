"""Deterministic Decimal balance calculations, allocation validation, and verification transitions."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, Sequence
from uuid import UUID

from app.services.extraction.schemas import NormalizedBankTransaction, NormalizedFinancialRecord

from .schemas import (
    ExistingPaymentMatch,
    InvoiceBalanceSummary,
    VerificationDecision,
    VerificationDecisionResult,
    VerificationEventPayload,
)

ZERO = Decimal("0.00")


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
    """Raised when a verification state transition is invalid."""

    def __init__(self, message: str) -> None:
        super().__init__("INVALID_MATCH_STATE", message)


def _quantize(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"))


def confirmed_allocated_for_payment(
    payment_id: UUID,
    matches: Sequence[ExistingPaymentMatch],
) -> Decimal:
    """Return total confirmed allocated amount for a bank transaction."""
    total = sum(
        (m.allocated_amount for m in matches if m.payment_id == payment_id and m.match_status == "confirmed"),
        ZERO,
    )
    return _quantize(total)


def confirmed_allocated_for_invoice(
    invoice_record_id: UUID,
    matches: Sequence[ExistingPaymentMatch],
) -> Decimal:
    """Return total confirmed paid amount for an invoice."""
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


def calculate_invoice_balance(
    invoice: NormalizedFinancialRecord,
    matches: Sequence[ExistingPaymentMatch],
) -> InvoiceBalanceSummary:
    """Calculate confirmed and projected invoice balances deterministically using Decimal."""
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
    confirmed_paid = confirmed_allocated_for_invoice(invoice.record_id, matches)
    pending_payment = pending_allocated_for_invoice(invoice.record_id, matches)
    confirmed_outstanding = _quantize(invoice_total - confirmed_paid)
    projected_outstanding = _quantize(invoice_total - confirmed_paid - pending_payment)

    if confirmed_outstanding < ZERO:
        raise AllocationLimitExceededError(
            f"Confirmed allocations ({confirmed_paid}) exceed invoice total ({invoice_total})."
        )

    return InvoiceBalanceSummary(
        invoice_record_id=invoice.record_id,
        invoice_number=invoice.record_number,
        invoice_amount=invoice_total,
        confirmed_paid=confirmed_paid,
        pending_payment=pending_payment,
        confirmed_outstanding=confirmed_outstanding,
        projected_outstanding_if_pending_approved=projected_outstanding,
        currency=invoice.currency,
    )


def validate_allocation_limits(
    *,
    payment: NormalizedBankTransaction,
    invoice: NormalizedFinancialRecord,
    allocated_amount: Decimal,
    existing_matches: Sequence[ExistingPaymentMatch],
    exclude_match_id: Optional[UUID] = None,
) -> None:
    """Validate that confirming `allocated_amount` violates neither payment nor invoice caps."""
    if allocated_amount <= ZERO:
        raise AllocationLimitExceededError("Allocated amount must be greater than zero.")
    if payment.payment_id is None or invoice.record_id is None:
        raise ReconciliationError("VALIDATION_ERROR", "Payment and invoice UUIDs are required.")
    if invoice.record_type != "invoice":
        raise ReconciliationError("VALIDATION_ERROR", "Target record must be an invoice.")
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

    invoice_paid = confirmed_allocated_for_invoice(invoice.record_id, other_matches)
    if _quantize(invoice_paid + allocated_amount) > _quantize(invoice.total_amount):
        raise AllocationLimitExceededError(
            f"Allocating {allocated_amount} would exceed invoice payable total {invoice.total_amount} "
            f"(already confirmed: {invoice_paid})."
        )


def apply_verification_decision(
    match: ExistingPaymentMatch,
    decision: VerificationDecision,
    *,
    payment: NormalizedBankTransaction,
    invoice: NormalizedFinancialRecord,
    all_matches: Sequence[ExistingPaymentMatch],
    reviewer_name: Optional[str] = None,
    notes: Optional[str] = None,
) -> VerificationDecisionResult:
    """Apply a human approval or rejection with strict state and allocation checks.

    Repeating an identical decision is idempotent (`changed=False`, no duplicate allocation).
    """
    target_status = "confirmed" if decision == "approved" else "rejected"

    if match.match_status == target_status:
        summary = calculate_invoice_balance(invoice, all_matches)
        return VerificationDecisionResult(
            updated_match=match,
            verification_event=None,
            balance_summary=summary,
            changed=False,
        )

    if match.match_status != "pending_review":
        raise InvalidMatchStateError(
            f"Cannot transition match from '{match.match_status}' to '{target_status}'."
        )

    if target_status == "confirmed":
        validate_allocation_limits(
            payment=payment,
            invoice=invoice,
            allocated_amount=match.allocated_amount,
            existing_matches=all_matches,
            exclude_match_id=match.id,
        )

    updated = match.model_copy(update={"match_status": target_status})
    updated_all = [updated if m.id == match.id else m for m in all_matches]
    if not any(m.id == match.id for m in updated_all):
        updated_all.append(updated)

    summary = calculate_invoice_balance(invoice, updated_all)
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
