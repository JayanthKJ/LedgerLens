"""Pydantic schemas for Phase 2.3 payment events, evidence links, adjustments, and history."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from .common import MoneyNumber, OptionalMoneyNumber
from .reconciliation import InvoiceReconciliationResponse
from .verification import VerificationActionResponse

AdjustmentType = Literal[
    "credit_note",
    "debit_note",
    "write_off",
    "fee_waiver",
    "fx_rounding",
    "recovery_adjustment",
]
AllocationMethod = Literal[
    "exact_reference",
    "manual_review",
    "fuzzy_matched",
    "remittance_advice",
]


class PaymentEvidenceItem(BaseModel):
    """Supporting receipt or statement row document linked to a PaymentEvent."""

    id: UUID
    supporting_document_id: UUID
    file_name: Optional[str] = None
    document_type: Optional[str] = None
    evidence_type: str
    external_reference: Optional[str] = None
    reported_amount: OptionalMoneyNumber = None
    currency: Optional[str] = None
    transaction_date: Optional[date] = None
    notes: Optional[str] = None
    created_at: datetime


class PaymentAllocationSummary(BaseModel):
    """Allocation row summarized under a PaymentEvent."""

    match_id: UUID
    invoice_record_id: UUID
    invoice_number: Optional[str] = None
    allocated_amount: MoneyNumber
    currency: str
    match_status: str
    allocation_method: str
    evidence_reference: Optional[str] = None
    is_overpayment: bool = False
    verified_at: Optional[datetime] = None
    reversed_at: Optional[datetime] = None
    reversal_reason: Optional[str] = None


class PaymentEventItem(BaseModel):
    """Persisted BankTransaction enriched with Phase 2.3 payment lifecycle & evidence."""

    id: UUID
    payment_id: UUID
    document_id: UUID
    source_file_name: Optional[str] = None
    external_reference: Optional[str] = None
    transaction_date: Optional[date] = None
    amount: MoneyNumber
    allocated_amount: MoneyNumber
    unallocated_amount: MoneyNumber
    currency: str
    direction: str
    sender_name: Optional[str] = None
    receiver_name: Optional[str] = None
    reference_text: Optional[str] = None
    source_row_number: Optional[int] = None
    payment_method: str
    verification_status: str
    event_role: str
    is_duplicate: bool = False
    duplicate_of_payment_id: Optional[UUID] = None
    allocations: list[PaymentAllocationSummary] = Field(default_factory=list)
    evidence_links: list[PaymentEvidenceItem] = Field(default_factory=list)
    created_at: datetime


class PaymentEventListResponse(BaseModel):
    """Paginated listing of persisted payment events."""

    payments: list[PaymentEventItem]
    total: int


class ManualAllocationRequest(BaseModel):
    """Request to manually allocate (partial, split, or flagged overpayment) a payment to an invoice."""

    payment_id: UUID
    invoice_record_id: UUID
    allocated_amount: Decimal = Field(gt=Decimal("0"))
    allocation_method: AllocationMethod = "manual_review"
    match_status: Literal["confirmed", "pending_review"] = "confirmed"
    allow_overpayment: bool = False
    reviewer_name: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = None


class SplitAllocationLeg(BaseModel):
    """Single invoice leg inside an atomic multi-invoice split allocation request."""

    invoice_record_id: UUID
    allocated_amount: Decimal = Field(gt=Decimal("0"))
    allow_overpayment: bool = False


class SplitAllocationRequest(BaseModel):
    """Atomic multi-invoice split allocation request for a single payment."""

    allocations: list[SplitAllocationLeg] = Field(min_length=1)
    allocation_method: AllocationMethod = "manual_review"
    match_status: Literal["confirmed", "pending_review"] = "confirmed"
    reviewer_name: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = None


class SplitAllocationResponse(BaseModel):
    """Response returned after atomically persisting split allocations for a payment."""

    payment_id: UUID
    match_status: str
    allocations: list[VerificationActionResponse] = Field(default_factory=list)
    payment_allocated_amount: MoneyNumber
    payment_unallocated_amount: MoneyNumber
    currency: str


class InvoiceAdjustmentCreateRequest(BaseModel):
    """Request to record a credit note, debit note, write-off, waiver, FX rounding, or recovery adjustment."""

    adjustment_type: AdjustmentType
    adjustment_amount: Decimal
    currency: str = Field(min_length=3, max_length=3)
    effective_date: date
    verification_status: Literal["extracted", "needs_review", "pending_review", "verified", "confirmed", "rejected"] = "verified"
    reference_number: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = None
    source_document_id: Optional[UUID] = None

    @model_validator(mode="after")
    def _validate_adjustment_amount(self) -> "InvoiceAdjustmentCreateRequest":
        if self.adjustment_type == "fx_rounding":
            if self.adjustment_amount == Decimal("0"):
                raise ValueError("fx_rounding adjustment_amount must be non-zero.")
        elif self.adjustment_amount <= Decimal("0"):
            raise ValueError(f"{self.adjustment_type} adjustment_amount must be strictly positive.")
        return self


class InvoiceAdjustmentItem(BaseModel):
    """Persisted invoice adjustment response item."""

    id: UUID
    invoice_record_id: UUID
    source_document_id: Optional[UUID] = None
    adjustment_type: str
    adjustment_amount: MoneyNumber
    currency: str
    effective_date: date
    verification_status: str
    reference_number: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime


class InvoiceAdjustmentListResponse(BaseModel):
    """List of adjustments applied to an invoice."""

    invoice_record_id: UUID
    adjustments: list[InvoiceAdjustmentItem]
    total: int


class InvoiceStatusHistoryItem(BaseModel):
    """Invoice lifecycle state transition entry."""

    id: UUID
    invoice_record_id: UUID
    source_document_id: Optional[UUID] = None
    status: str
    effective_at: datetime
    verification_status: str
    reason: Optional[str] = None
    created_at: datetime


class InvoiceHistoryResponse(BaseModel):
    """Full invoice ledger state, payment allocations, adjustments, and status transitions."""

    balance_summary: InvoiceReconciliationResponse
    allocations: list[PaymentAllocationSummary] = Field(default_factory=list)
    adjustments: list[InvoiceAdjustmentItem] = Field(default_factory=list)
    status_history: list[InvoiceStatusHistoryItem] = Field(default_factory=list)
