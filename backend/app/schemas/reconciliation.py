"""Pydantic schemas for payment reconciliation endpoints."""

from __future__ import annotations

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
    """Payment match item matching API_CONTRACT.md §7.2."""

    id: UUID
    payment_id: UUID
    invoice_record_id: UUID
    allocated_amount: MoneyNumber
    currency: str
    confidence_score: ScoreNumber = None
    match_status: str
    match_reasons: list[str] = Field(default_factory=list)


class PaymentMatchListResponse(BaseModel):
    """Paginated response for GET /api/v1/reconciliation/matches."""

    matches: list[PaymentMatchItem]
    total: int


class InvoiceReconciliationResponse(BaseModel):
    """Invoice balance summary matching API_CONTRACT.md §7.3."""

    invoice_record_id: UUID
    invoice_number: Optional[str] = None
    invoice_amount: MoneyNumber
    confirmed_paid: MoneyNumber
    pending_payment: MoneyNumber
    confirmed_outstanding: MoneyNumber
    projected_outstanding_if_pending_approved: MoneyNumber
    currency: str
