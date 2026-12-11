"""Record link suggestion and confirmation/rejection routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import error_responses
from app.schemas.links import LinkReviewRequest, LinkSuggestionsResponse
from app.schemas.records import TransactionLinkItem
from app.services.orchestration import list_link_suggestions, review_transaction_link

router = APIRouter(prefix="/links", tags=["Record Links"])


@router.get(
    "/suggestions",
    response_model=LinkSuggestionsResponse,
    responses=error_responses(400, 422),
)
def get_link_suggestions(
    record_id: Optional[UUID] = Query(default=None),
    relationship_type: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    refresh: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> LinkSuggestionsResponse:
    """List suggested and reviewed links between POs, invoices, GRNs, and delivery notes."""
    rows = list_link_suggestions(
        db,
        record_id=record_id,
        relationship_type=relationship_type,
        status_filter=status,
        refresh=refresh,
    )
    return LinkSuggestionsResponse(
        links=[
            TransactionLinkItem(
                id=row.id,
                source_record_id=row.source_record_id,
                target_record_id=row.target_record_id,
                relationship_type=row.relationship_type,
                confidence_score=row.confidence_score,
                status=row.status,
                match_reasons=list(row.match_reasons or []),
                notes=row.notes,
            )
            for row in rows
        ]
    )


@router.patch(
    "/{link_id}",
    response_model=TransactionLinkItem,
    responses=error_responses(400, 404, 409, 422),
)
def update_link_status(
    link_id: UUID,
    payload: LinkReviewRequest,
    db: Session = Depends(get_db),
) -> TransactionLinkItem:
    """Confirm or reject a suggested record link."""
    link = review_transaction_link(
        db,
        link_id=link_id,
        new_status=payload.status,
        notes=payload.notes,
    )
    return TransactionLinkItem(
        id=link.id,
        source_record_id=link.source_record_id,
        target_record_id=link.target_record_id,
        relationship_type=link.relationship_type,
        confidence_score=link.confidence_score,
        status=link.status,
        match_reasons=list(link.match_reasons or []),
        notes=link.notes,
    )
