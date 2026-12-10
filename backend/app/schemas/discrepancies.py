"""Pydantic schemas for discrepancy endpoints."""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field

from .common import MoneyNumber, OptionalMoneyNumber
from .records import SourceDocumentMeta


class DiscrepancyListItem(BaseModel):
    """Discrepancy summary item for GET /api/v1/discrepancies."""

    id: UUID
    discrepancy_type: str
    description: str
    severity: str
    status: str
    related_payment_id: Optional[UUID] = None
    related_record_id: Optional[UUID] = None


class DiscrepancyListResponse(BaseModel):
    """Paginated response for GET /api/v1/discrepancies."""

    discrepancies: list[DiscrepancyListItem]
    total: int


class DiscrepancyRelatedRecord(BaseModel):
    """Minimal related financial record details for discrepancy detail view."""

    id: UUID
    document_id: UUID
    record_type: str
    record_number: Optional[str] = None
    total_amount: OptionalMoneyNumber = None
    currency: Optional[str] = None
    issue_date: Optional[date] = None
    extraction_status: str


class DiscrepancyRelatedPayment(BaseModel):
    """Minimal related bank transaction details for discrepancy detail view."""

    id: UUID
    document_id: UUID
    external_reference: Optional[str] = None
    transaction_date: Optional[date] = None
    amount: MoneyNumber
    currency: str
    direction: str
    sender_name: Optional[str] = None
    receiver_name: Optional[str] = None
    reference_text: Optional[str] = None
    source_row_number: Optional[int] = None


class DiscrepancyDetailResponse(BaseModel):
    """Detailed response for GET /api/v1/discrepancies/{discrepancy_id}."""

    id: UUID
    discrepancy_type: str
    description: str
    severity: str
    status: str
    related_record_id: Optional[UUID] = None
    related_payment_id: Optional[UUID] = None
    related_record: Optional[DiscrepancyRelatedRecord] = None
    related_payment: Optional[DiscrepancyRelatedPayment] = None
    source_documents: list[SourceDocumentMeta] = Field(default_factory=list)
    created_at: datetime
    resolved_at: Optional[datetime] = None
