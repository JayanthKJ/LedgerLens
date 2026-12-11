"""Pydantic schemas for financial records and field correction endpoints."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from .common import OptionalMoneyNumber, ScoreNumber


class SourceDocumentMeta(BaseModel):
    """Safe source-document metadata without server filesystem paths."""

    id: UUID
    file_name: str
    document_type: str
    mime_type: str
    processing_status: str
    uploaded_at: datetime


class TransactionLinkItem(BaseModel):
    """Serialized transaction link matching API_CONTRACT.md §6."""

    id: UUID
    source_record_id: UUID
    target_record_id: UUID
    relationship_type: str
    confidence_score: ScoreNumber = None
    status: str
    match_reasons: list[str] = Field(default_factory=list)
    notes: Optional[str] = None


class RecordListItem(BaseModel):
    """Financial record summary item for GET /api/v1/records."""

    id: UUID
    document_id: UUID
    record_type: str
    record_number: Optional[str] = None
    party_name: Optional[str] = None
    total_amount: OptionalMoneyNumber = None
    currency: Optional[str] = None
    issue_date: Optional[date] = None
    extraction_status: str
    record_status: Optional[str] = None


class RecordListResponse(BaseModel):
    """Paginated response for GET /api/v1/records."""

    records: list[RecordListItem]
    total: int


class RecordDetailResponse(BaseModel):
    """Detailed response for GET /api/v1/records/{record_id}."""

    id: UUID
    document_id: UUID
    record_type: str
    record_number: Optional[str] = None
    buyer_name: Optional[str] = None
    seller_name: Optional[str] = None
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    currency: Optional[str] = None
    total_amount: OptionalMoneyNumber = None
    line_items: list[dict[str, Any]] = Field(default_factory=list)
    extraction_data: dict[str, Any] = Field(default_factory=dict)
    field_evidence: list[dict[str, Any]] = Field(default_factory=list)
    extraction_status: str
    record_status: Optional[str] = None
    source_document: SourceDocumentMeta
    links: list[TransactionLinkItem] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class FieldCorrectionRequest(BaseModel):
    """Request payload for human correction of extracted financial record fields."""

    corrections: dict[str, Any] = Field(min_length=1)
    reviewer_name: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = None
