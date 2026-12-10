"""Financial records listing, detail, and field-correction routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.records import (
    FieldCorrectionRequest,
    RecordDetailResponse,
    RecordListResponse,
)
from app.services.orchestration import (
    apply_record_field_corrections,
    get_financial_record_detail,
    list_financial_records,
)

router = APIRouter(prefix="/records", tags=["Financial Records"])


@router.get("", response_model=RecordListResponse)
def list_records(
    record_type: Optional[str] = Query(default=None),
    party_name: Optional[str] = Query(default=None),
    document_id: Optional[UUID] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RecordListResponse:
    """List extracted financial records with filtering and pagination."""
    return list_financial_records(
        db,
        record_type=record_type,
        party_name=party_name,
        document_id=document_id,
        limit=limit,
        offset=offset,
    )


@router.get("/{record_id}", response_model=RecordDetailResponse)
def get_record(
    record_id: UUID,
    db: Session = Depends(get_db),
) -> RecordDetailResponse:
    """Retrieve normalized record details, source document metadata, and links."""
    return get_financial_record_detail(db, record_id)


@router.patch("/{record_id}", response_model=RecordDetailResponse)
def correct_record_fields(
    record_id: UUID,
    payload: FieldCorrectionRequest,
    db: Session = Depends(get_db),
) -> RecordDetailResponse:
    """Apply human corrections while preserving original AI extraction and field evidence."""
    return apply_record_field_corrections(db, record_id=record_id, payload=payload)
