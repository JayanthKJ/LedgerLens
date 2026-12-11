"""Pydantic schemas for payment reconciliation, balance calculation, and verification."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

MatchStatus = Literal["pending_review", "confirmed", "rejected", "unmatched", "reversed"]
VerificationDecision = Literal["approved", "rejected", "reversed"]
AllocationMethod = Literal["exact_reference", "manual_review", "fuzzy_matched", "remittance_advice"]
AdjustmentType = Literal[
    "credit_note",
    "debit_note",
    "write_off",
    "fee_waiver",
    "fx_rounding",
    "recovery_adjustment",
]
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


class InvoiceAdjustmentInput(BaseModel):
    """Persisted or candidate adjustment applied to an invoice receivable balance."""

    id: Optional[UUID] = None
    invoice_record_id: UUID
    adjustment_type: AdjustmentType
    adjustment_amount: Decimal
    currency: str
    effective_date: date
    verification_status: str = "verified"
    reference_number: Optional[str] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def _validate_signed_amount(self) -> "InvoiceAdjustmentInput":
        if self.adjustment_type == "fx_rounding":
            if self.adjustment_amount == Decimal("0"):
                raise ValueError("fx_rounding adjustment_amount must be non-zero.")
        elif self.adjustment_amount <= Decimal("0"):
            raise ValueError(f"{self.adjustment_type} adjustment_amount must be > 0.")
        return self


class ExistingPaymentMatch(BaseModel):
    """Persisted payment_matches row passed into reconciliation/balance functions."""

    id: UUID
    payment_id: UUID
    invoice_record_id: UUID
    allocated_amount: Decimal = Field(gt=Decimal("0"))
    currency: Optional[str] = None
    confidence_score: Optional[Decimal] = Field(default=None, ge=Decimal("0"), le=Decimal("1"))
    match_status: MatchStatus
    allocation_method: AllocationMethod = "exact_reference"
    evidence_reference: Optional[str] = None
    is_overpayment: bool = False
    verified_at: Optional[datetime] = None
    reversed_at: Optional[datetime] = None
    reversal_reason: Optional[str] = None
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
    allocation_method: AllocationMethod = "exact_reference"
    evidence_reference: Optional[str] = None
    is_overpayment: bool = False
    match_reasons: list[str] = Field(default_factory=list)


class ReconciliationDiscrepancy(BaseModel):
    """Discrepancy discovered during reconciliation."""

    related_record_id: Optional[UUID] = None
    related_payment_id: Optional[UUID] = None
    discrepancy_type: DiscrepancyType
    description: str
    severity: DiscrepancySeverity = "medium"


class InvoiceBalanceSummary(BaseModel):
    """Authoritative deterministic invoice balance summary."""

    invoice_record_id: UUID
    invoice_number: Optional[str] = None
    invoice_amount: Decimal
    confirmed_paid: Decimal
    pending_payment: Decimal
    confirmed_outstanding: Decimal
    projected_outstanding_if_pending_approved: Decimal
    currency: str
    confirmed_debit_adjustments: Decimal = Decimal("0.00")
    confirmed_credit_adjustments: Decimal = Decimal("0.00")
    confirmed_write_offs: Decimal = Decimal("0.00")
    confirmed_fee_waivers: Decimal = Decimal("0.00")
    confirmed_fx_rounding: Decimal = Decimal("0.00")
    confirmed_recoveries: Decimal = Decimal("0.00")
    net_payable_amount: Optional[Decimal] = None
    overpayment_amount: Decimal = Decimal("0.00")
    invoice_status: str = "issued"


class VerificationEventPayload(BaseModel):
    """Append-only verification event payload for verification_events table."""

    payment_match_id: UUID
    decision: VerificationDecision
    reviewer_name: Optional[str] = None
    notes: Optional[str] = None


class VerificationDecisionResult(BaseModel):
    """Result of applying an approval, rejection, or reversal to a payment match."""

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
