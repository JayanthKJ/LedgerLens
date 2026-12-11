"""Financial records listing, detail, and field-correction routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import error_responses
from app.schemas.payments import (
    InvoiceAdjustmentCreateRequest,
    InvoiceAdjustmentListResponse,
    InvoiceHistoryResponse,
)
from app.schemas.reconciliation import InvoiceReconciliationResponse
from app.schemas.records import (
    FieldCorrectionRequest,
    RecordDetailResponse,
    RecordListResponse,
)
from app.services.orchestration import (
    add_invoice_adjustment,
    apply_record_field_corrections,
    get_financial_record_detail,
    get_invoice_history,
    list_financial_records,
    list_invoice_adjustments,
)

router = APIRouter(prefix="/records", tags=["Financial Records"])


@router.get(
    "",
    response_model=RecordListResponse,
    responses=error_responses(400, 422),
)
def list_records(
    record_type: Optional[str] = Query(
        default=None,
        description="Filter by record_type: purchase_order, invoice, grn, or delivery_note.",
    ),
    party_name: Optional[str] = Query(default=None, description="Case-insensitive buyer/seller filter."),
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


@router.get(
    "/{record_id}",
    response_model=RecordDetailResponse,
    responses=error_responses(404, 422),
)
def get_record(
    record_id: UUID,
    db: Session = Depends(get_db),
) -> RecordDetailResponse:
    """Retrieve normalized record details, source document metadata, and links."""
    return get_financial_record_detail(db, record_id)


@router.patch(
    "/{record_id}",
    response_model=RecordDetailResponse,
    responses=error_responses(400, 404, 422),
)
def correct_record_fields(
    record_id: UUID,
    payload: FieldCorrectionRequest,
    db: Session = Depends(get_db),
) -> RecordDetailResponse:
    """Apply human corrections while preserving original AI extraction and field evidence."""
    return apply_record_field_corrections(db, record_id=record_id, payload=payload)


@router.get(
    "/{record_id}/adjustments",
    response_model=InvoiceAdjustmentListResponse,
    responses=error_responses(404, 422),
)
def get_record_adjustments(
    record_id: UUID,
    db: Session = Depends(get_db),
) -> InvoiceAdjustmentListResponse:
    """List credit notes, debit notes, write-offs, waivers, FX rounding, and recovery adjustments."""
    return list_invoice_adjustments(db, record_id)


@router.post(
    "/{record_id}/adjustments",
    response_model=InvoiceReconciliationResponse,
    status_code=201,
    responses=error_responses(400, 404, 409, 422),
)
def create_record_adjustment(
    record_id: UUID,
    payload: InvoiceAdjustmentCreateRequest,
    db: Session = Depends(get_db),
) -> InvoiceReconciliationResponse:
    """Apply a verified adjustment to an invoice and recompute its outstanding balance."""
    return add_invoice_adjustment(db, record_id, payload)


@router.get(
    "/{record_id}/history",
    response_model=InvoiceHistoryResponse,
    responses=error_responses(400, 404, 422),
)
def get_record_history(
    record_id: UUID,
    db: Session = Depends(get_db),
) -> InvoiceHistoryResponse:
    """Return full invoice balance, payment allocations, adjustments, and lifecycle history."""
    return get_invoice_history(db, record_id)
