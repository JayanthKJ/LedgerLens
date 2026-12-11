"""Discrepancy listing and detail routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import error_responses
from app.schemas.discrepancies import DiscrepancyDetailResponse, DiscrepancyListResponse
from app.services.orchestration import get_discrepancy_detail, list_discrepancies

router = APIRouter(prefix="/discrepancies", tags=["Discrepancies"])


@router.get(
    "",
    response_model=DiscrepancyListResponse,
    responses=error_responses(400, 422),
)
def list_all_discrepancies(
    status: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    discrepancy_type: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DiscrepancyListResponse:
    """List persisted discrepancies with optional filters and pagination."""
    return list_discrepancies(
        db,
        status_filter=status,
        severity=severity,
        discrepancy_type=discrepancy_type,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{discrepancy_id}",
    response_model=DiscrepancyDetailResponse,
    responses=error_responses(404, 422),
)
def get_discrepancy(
    discrepancy_id: UUID,
    db: Session = Depends(get_db),
) -> DiscrepancyDetailResponse:
    """Retrieve discrepancy details, related records/payments, and source documents."""
    return get_discrepancy_detail(db, discrepancy_id)
