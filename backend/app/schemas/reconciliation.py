"""Pydantic schemas for payment reconciliation endpoints."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from .common import MoneyNumber, ScoreNumber


class ReconciliationRunRequest(BaseModel):
    """Request for POST /api/v1/reconciliation/run."""

    invoice_ids: Optional[list[UUID]] = None
    payment_ids: Optional[list[UUID]] = None


class ReconciliationRunResponse(BaseModel):
    """Response for POST /api/v1/reconciliation/run."""

    status: Literal["completed"] = "completed"
    matches_created: int
    matches_updated: int
    unmatched_payments: int


class PaymentMatchItem(BaseModel):
    """Payment match item matching API_CONTRACT.md §7.2 + Phase 2.3 lifecycle metadata."""

    id: UUID
    payment_id: UUID
    invoice_record_id: UUID
    allocated_amount: MoneyNumber
    currency: str
    confidence_score: ScoreNumber = None
    match_status: str
    allocation_method: str = "exact_reference"
    evidence_reference: Optional[str] = None
    is_overpayment: bool = False
    verified_at: Optional[datetime] = None
    reversed_at: Optional[datetime] = None
    reversal_reason: Optional[str] = None
    match_reasons: list[str] = Field(default_factory=list)


class PaymentMatchListResponse(BaseModel):
    """Paginated response for GET /api/v1/reconciliation/matches."""

    matches: list[PaymentMatchItem]
    total: int


class InvoiceReconciliationResponse(BaseModel):
    """Invoice balance summary matching API_CONTRACT.md §7.3 + Phase 2.3 adjustments."""

    invoice_record_id: UUID
    invoice_number: Optional[str] = None
    invoice_amount: MoneyNumber
    confirmed_paid: MoneyNumber
    pending_payment: MoneyNumber
    confirmed_outstanding: MoneyNumber
    projected_outstanding_if_pending_approved: MoneyNumber
    currency: str
    confirmed_debit_adjustments: MoneyNumber = Decimal("0.00")
    confirmed_credit_adjustments: MoneyNumber = Decimal("0.00")
    confirmed_write_offs: MoneyNumber = Decimal("0.00")
    confirmed_fee_waivers: MoneyNumber = Decimal("0.00")
    confirmed_fx_rounding: MoneyNumber = Decimal("0.00")
    confirmed_recoveries: MoneyNumber = Decimal("0.00")
    net_payable_amount: Optional[MoneyNumber] = None
    overpayment_amount: MoneyNumber = Decimal("0.00")
    invoice_status: str = "issued"
