"""Human verification approve/reject routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import error_responses
from app.schemas.verification import VerificationActionRequest, VerificationActionResponse
from app.services.orchestration import verify_payment_match

router = APIRouter(prefix="/verification", tags=["Human Verification"])


@router.post(
    "/{match_id}/approve",
    response_model=VerificationActionResponse,
    responses=error_responses(400, 404, 409, 422),
)
def approve_payment_match(
    match_id: UUID,
    payload: Optional[VerificationActionRequest] = Body(default=None),
    db: Session = Depends(get_db),
) -> VerificationActionResponse:
    """Approve a pending payment match inside a transaction and recalculate balances."""
    req = payload or VerificationActionRequest()
    return verify_payment_match(
        db,
        match_id=match_id,
        decision="approved",
        reviewer_name=req.reviewer_name,
        notes=req.notes,
        allow_overpayment=req.allow_overpayment,
    )


@router.post(
    "/{match_id}/reject",
    response_model=VerificationActionResponse,
    responses=error_responses(400, 404, 409, 422),
)
def reject_payment_match(
    match_id: UUID,
    payload: Optional[VerificationActionRequest] = Body(default=None),
    db: Session = Depends(get_db),
) -> VerificationActionResponse:
    """Reject a pending payment match inside a transaction without altering confirmed balances."""
    req = payload or VerificationActionRequest()
    return verify_payment_match(
        db,
        match_id=match_id,
        decision="rejected",
        reviewer_name=req.reviewer_name,
        notes=req.notes,
    )


@router.post(
    "/{match_id}/reverse",
    response_model=VerificationActionResponse,
    responses=error_responses(400, 404, 409, 422),
)
def reverse_confirmed_match(
    match_id: UUID,
    payload: Optional[VerificationActionRequest] = Body(default=None),
    db: Session = Depends(get_db),
) -> VerificationActionResponse:
    """Reverse or refund a confirmed payment allocation and restore invoice balance."""
    req = payload or VerificationActionRequest()
    return verify_payment_match(
        db,
        match_id=match_id,
        decision="reversed",
        reviewer_name=req.reviewer_name,
        notes=req.notes,
    )
