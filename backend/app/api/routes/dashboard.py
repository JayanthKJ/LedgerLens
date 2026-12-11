"""Dashboard aggregation and invoice transaction timeline routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import error_responses
from app.schemas.dashboard import DashboardSummaryResponse, TransactionTimelineResponse
from app.services.orchestration import get_dashboard_summary, get_invoice_timeline

router = APIRouter(tags=["Dashboard & Timeline"])


@router.get(
    "/dashboard/summary",
    response_model=DashboardSummaryResponse,
    responses=error_responses(400, 422),
)
def dashboard_summary(
    currency: Optional[str] = Query(default=None, min_length=3, max_length=3),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Return receivables dashboard metrics computed directly from PostgreSQL."""
    return get_dashboard_summary(db, currency_filter=currency)


@router.get(
    "/transactions/{invoice_record_id}/timeline",
    response_model=TransactionTimelineResponse,
    responses=error_responses(400, 404, 422),
)
def invoice_timeline(
    invoice_record_id: UUID,
    db: Session = Depends(get_db),
) -> TransactionTimelineResponse:
    """Return chronological source-linked event timeline for an invoice."""
    return get_invoice_timeline(db, invoice_record_id)
