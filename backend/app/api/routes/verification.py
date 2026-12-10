"""Human verification approve/reject routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.verification import VerificationActionRequest, VerificationActionResponse
from app.services.orchestration import verify_payment_match

router = APIRouter(prefix="/verification", tags=["Human Verification"])


@router.post("/{match_id}/approve", response_model=VerificationActionResponse)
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
    )


@router.post("/{match_id}/reject", response_model=VerificationActionResponse)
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
