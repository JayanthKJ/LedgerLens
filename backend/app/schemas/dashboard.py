"""Pydantic schemas for dashboard summary and transaction timeline endpoints."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field

from .common import MoneyNumber


class CurrencyDashboardSummary(BaseModel):
    """Per-currency receivables aggregation (never adds unlike currencies)."""

    currency: str
    total_invoiced: MoneyNumber
    total_confirmed_paid: MoneyNumber
    total_confirmed_outstanding: MoneyNumber
    pending_review_amount: MoneyNumber
    total_overpayment: MoneyNumber = Decimal("0.00")


class DashboardSummaryResponse(BaseModel):
    """Response for GET /api/v1/dashboard/summary."""

    total_invoiced: MoneyNumber
    total_confirmed_paid: MoneyNumber
    total_confirmed_outstanding: MoneyNumber
    pending_review_amount: MoneyNumber
    total_overpayment: MoneyNumber = Decimal("0.00")
    open_discrepancies: int
    currency: Optional[str] = None
    currency_breakdown: list[CurrencyDashboardSummary] = Field(default_factory=list)


class TimelineEventItem(BaseModel):
    """Chronological event item in GET /api/v1/transactions/{invoice_record_id}/timeline."""

    event_type: str
    event_date: date
    description: str
    source_document_id: Optional[UUID] = None


class TransactionTimelineResponse(BaseModel):
    """Response for GET /api/v1/transactions/{invoice_record_id}/timeline."""

    invoice_record_id: UUID
    invoice_number: Optional[str] = None
    events: list[TimelineEventItem] = Field(default_factory=list)
