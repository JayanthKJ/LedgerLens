"""Pydantic schemas for document management endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class DocumentUploadResponse(BaseModel):
    """Response for POST /api/v1/documents/upload."""

    document_id: UUID
    file_name: str
    document_type: str
    processing_status: str
    uploaded_at: datetime


class DocumentListItem(BaseModel):
    """Document summary item in GET /api/v1/documents."""

    id: UUID
    file_name: str
    document_type: str
    processing_status: str
    uploaded_at: datetime
    sha256_checksum: Optional[str] = None
    file_size_bytes: Optional[int] = None
    extraction_status: Optional[str] = None
    transaction_count: int = 0
    error_message: Optional[str] = None


class DocumentListResponse(BaseModel):
    """Paginated response for GET /api/v1/documents."""

    documents: list[DocumentListItem]
    total: int


class DocumentDetailResponse(BaseModel):
    """Response for GET /api/v1/documents/{document_id}."""

    id: UUID
    file_name: str
    document_type: str
    mime_type: str
    file_size_bytes: int
    processing_status: str
    record_ids: list[UUID] = Field(default_factory=list)
    error_message: Optional[str] = None
    sha256_checksum: Optional[str] = None
    uploaded_at: Optional[datetime] = None


class DocumentProcessResponse(BaseModel):
    """Response for POST /api/v1/documents/{document_id}/process."""

    document_id: UUID
    processing_status: str
    message: str


class DocumentExtractionResponse(BaseModel):
    """Response for GET /api/v1/documents/{document_id}/extraction."""

    document_id: Optional[str] = None
    document_type: str
    classification_confidence: Optional[float] = None
    classification_evidence: list[str] = Field(default_factory=list)
    candidate_types: list[dict[str, Any]] = Field(default_factory=list)
    extraction_status: str
    extracted_data: Optional[dict[str, Any]] = None
    extracted_fields: Optional[dict[str, Any]] = None
    field_evidence: list[dict[str, Any]] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)
    requires_review: bool = False
    warnings: list[str] = Field(default_factory=list)
    records: list[dict[str, Any]] = Field(default_factory=list)
    bank_transactions: list[dict[str, Any]] = Field(default_factory=list)
