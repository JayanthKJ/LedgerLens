"""Pydantic schemas for human verification endpoints."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field

from .common import MoneyNumber


class VerificationActionRequest(BaseModel):
    """Request for POST /api/v1/verification/{match_id}/approve, /reject, or /reverse."""

    notes: Optional[str] = None
    reviewer_name: Optional[str] = Field(default=None, max_length=120)
    allow_overpayment: bool = False


class VerificationActionResponse(BaseModel):
    """Response for approve/reject verification endpoints."""

    match_id: UUID
    match_status: str
    invoice_record_id: UUID
    updated_confirmed_outstanding: MoneyNumber
    currency: str
