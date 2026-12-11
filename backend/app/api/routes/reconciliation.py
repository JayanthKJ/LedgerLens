"""Payment reconciliation execution, match listing, and invoice balance summary routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.database import get_db
from app.schemas.common import error_responses
from app.schemas.payments import (
    ManualAllocationRequest,
    SplitAllocationRequest,
    SplitAllocationResponse,
)
from app.schemas.reconciliation import (
    InvoiceReconciliationResponse,
    PaymentMatchListResponse,
    ReconciliationRunRequest,
    ReconciliationRunResponse,
)
from app.schemas.verification import VerificationActionResponse
from app.services.orchestration import (
    create_manual_allocation,
    create_split_allocations,
    get_invoice_reconciliation_summary,
    list_payment_matches,
    run_reconciliation,
)

router = APIRouter(prefix="/reconciliation", tags=["Payment Reconciliation"])


@router.post(
    "/run",
    response_model=ReconciliationRunResponse,
    responses=error_responses(400, 404, 422),
)
def execute_reconciliation(
    payload: Optional[ReconciliationRunRequest] = Body(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ReconciliationRunResponse:
    """Run idempotent payment reconciliation across selected or all eligible records."""
    req = payload or ReconciliationRunRequest()
    return run_reconciliation(
        db,
        invoice_ids=req.invoice_ids,
        payment_ids=req.payment_ids,
        settings=settings,
    )


@router.get(
    "/matches",
    response_model=PaymentMatchListResponse,
    responses=error_responses(400, 422),
)
def get_payment_matches(
    status: Optional[str] = Query(
        default=None,
        description="Filter by match_status: pending_review, confirmed, rejected, unmatched, or reversed.",
    ),
    invoice_record_id: Optional[UUID] = Query(default=None),
    payment_id: Optional[UUID] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaymentMatchListResponse:
    """List candidate, confirmed, rejected, and reversed payment allocations."""
    return list_payment_matches(
        db,
        status_filter=status,
        invoice_record_id=invoice_record_id,
        payment_id=payment_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/invoices/{invoice_record_id}",
    response_model=InvoiceReconciliationResponse,
    responses=error_responses(400, 404, 422),
)
def get_invoice_reconciliation(
    invoice_record_id: UUID,
    db: Session = Depends(get_db),
) -> InvoiceReconciliationResponse:
    """Return authoritative confirmed/pending balances and adjustment totals for an invoice."""
    return get_invoice_reconciliation_summary(db, invoice_record_id)


@router.post(
    "/matches",
    response_model=VerificationActionResponse,
    status_code=201,
    responses=error_responses(400, 404, 409, 422),
)
def allocate_payment_manually(
    payload: ManualAllocationRequest,
    db: Session = Depends(get_db),
) -> VerificationActionResponse:
    """Create a manual (confirmed or pending_review) partial or flagged-overpayment allocation."""
    return create_manual_allocation(db, payload)


@router.post(
    "/payments/{payment_id}/split-allocations",
    response_model=SplitAllocationResponse,
    status_code=201,
    responses=error_responses(400, 404, 409, 422),
)
def allocate_payment_split(
    payment_id: UUID,
    payload: SplitAllocationRequest,
    db: Session = Depends(get_db),
) -> SplitAllocationResponse:
    """Atomically allocate one payment across multiple invoices inside one locked transaction."""
    return create_split_allocations(db, payment_id, payload)
