"""Payment event inspection routes (transactions, allocations, and receipt evidence)."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import error_responses
from app.schemas.payments import PaymentEventItem, PaymentEventListResponse
from app.services.orchestration import get_payment_event_detail, list_payment_events

router = APIRouter(prefix="/payments", tags=["Payments"])


@router.get(
    "",
    response_model=PaymentEventListResponse,
    responses=error_responses(400, 422),
)
def get_payments(
    event_role: Optional[str] = Query(
        default=None,
        description="Filter by event_role: bank_settlement, receipt_evidence, reversal_or_refund, or duplicate_ignored.",
    ),
    unmatched_only: bool = Query(
        default=False,
        description="When true, return only payments with unallocated_amount > 0.",
    ),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaymentEventListResponse:
    """List persisted payment events with allocations and supporting document evidence."""
    return list_payment_events(
        db,
        event_role=event_role,
        unmatched_only=unmatched_only,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{payment_id}",
    response_model=PaymentEventItem,
    responses=error_responses(404, 422),
)
def get_payment_detail(
    payment_id: UUID,
    db: Session = Depends(get_db),
) -> PaymentEventItem:
    """Retrieve one persisted payment event, its allocations, and linked evidence."""
    return get_payment_event_detail(db, payment_id)
