"""Pydantic schemas for payment reconciliation, balance calculation, and verification."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

MatchStatus = Literal["pending_review", "confirmed", "rejected", "unmatched"]
VerificationDecision = Literal["approved", "rejected"]
DiscrepancyType = Literal[
    "unmatched_payment",
    "missing_document",
    "amount_mismatch",
    "duplicate_document",
    "ambiguous_relationship",
    "over_allocation_attempt",
]
DiscrepancySeverity = Literal["low", "medium", "high"]


class ReconciliationConfig(BaseModel):
    """Configurable rules and thresholds for payment reconciliation."""

    auto_confirm_exact_reference: bool = True
    fuzzy_party_threshold: float = Field(default=80.0, ge=0.0, le=100.0)
    min_candidate_score: Decimal = Field(default=Decimal("0.4500"), ge=Decimal("0"), le=Decimal("1"))
    max_days_before_invoice: int = Field(default=30, ge=0)
    max_days_after_invoice: int = Field(default=180, ge=0)


class ExistingPaymentMatch(BaseModel):
    """Persisted payment_matches row passed into reconciliation/balance functions."""

    id: UUID
    payment_id: UUID
    invoice_record_id: UUID
    allocated_amount: Decimal = Field(gt=Decimal("0"))
    currency: Optional[str] = None
    confidence_score: Optional[Decimal] = Field(default=None, ge=Decimal("0"), le=Decimal("1"))
    match_status: MatchStatus
    match_reasons: list[str] = Field(default_factory=list)


class PaymentMatchCandidate(BaseModel):
    """Proposed or updated payment-to-invoice match matching DATA_SCHEMA.md payment_matches."""

    existing_match_id: Optional[UUID] = None
    payment_id: UUID
    invoice_record_id: UUID
    allocated_amount: Decimal = Field(gt=Decimal("0"))
    currency: str
    confidence_score: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    match_status: MatchStatus
    match_reasons: list[str] = Field(default_factory=list)


class ReconciliationDiscrepancy(BaseModel):
    """Discrepancy discovered during reconciliation."""

    related_record_id: Optional[UUID] = None
    related_payment_id: Optional[UUID] = None
    discrepancy_type: DiscrepancyType
    description: str
    severity: DiscrepancySeverity = "medium"


class InvoiceBalanceSummary(BaseModel):
    """Deterministic invoice balance summary matching API_CONTRACT.md §7.3."""

    invoice_record_id: UUID
    invoice_number: Optional[str] = None
    invoice_amount: Decimal
    confirmed_paid: Decimal
    pending_payment: Decimal
    confirmed_outstanding: Decimal
    projected_outstanding_if_pending_approved: Decimal
    currency: str


class VerificationEventPayload(BaseModel):
    """Append-only verification event payload for verification_events table."""

    payment_match_id: UUID
    decision: VerificationDecision
    reviewer_name: Optional[str] = None
    notes: Optional[str] = None


class VerificationDecisionResult(BaseModel):
    """Result of applying an approval or rejection to a payment match."""

    updated_match: ExistingPaymentMatch
    verification_event: Optional[VerificationEventPayload] = None
    balance_summary: InvoiceBalanceSummary
    changed: bool = True


class ReconciliationRunResult(BaseModel):
    """Output of reconcile_payments() matching API_CONTRACT.md §7.1."""

    status: Literal["completed"] = "completed"
    matches: list[PaymentMatchCandidate] = Field(default_factory=list)
    discrepancies: list[ReconciliationDiscrepancy] = Field(default_factory=list)
    unmatched_payment_ids: list[UUID] = Field(default_factory=list)
    matches_created: int = 0
    matches_updated: int = 0
    unmatched_payments: int = 0
