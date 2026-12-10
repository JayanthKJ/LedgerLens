"""Payment reconciliation execution, match listing, and invoice balance summary routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.database import get_db
from app.schemas.reconciliation import (
    InvoiceReconciliationResponse,
    PaymentMatchListResponse,
    ReconciliationRunRequest,
    ReconciliationRunResponse,
)
from app.services.orchestration import (
    get_invoice_reconciliation_summary,
    list_payment_matches,
    run_reconciliation,
)

router = APIRouter(prefix="/reconciliation", tags=["Payment Reconciliation"])


@router.post("/run", response_model=ReconciliationRunResponse)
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


@router.get("/matches", response_model=PaymentMatchListResponse)
def get_payment_matches(
    status: Optional[str] = Query(default=None),
    invoice_record_id: Optional[UUID] = Query(default=None),
    payment_id: Optional[UUID] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaymentMatchListResponse:
    """List candidate, confirmed, and rejected payment matches."""
    return list_payment_matches(
        db,
        status_filter=status,
        invoice_record_id=invoice_record_id,
        payment_id=payment_id,
        limit=limit,
        offset=offset,
    )


@router.get("/invoices/{invoice_record_id}", response_model=InvoiceReconciliationResponse)
def get_invoice_reconciliation(
    invoice_record_id: UUID,
    db: Session = Depends(get_db),
) -> InvoiceReconciliationResponse:
    """Return confirmed and pending payment balances for an invoice."""
    return get_invoice_reconciliation_summary(db, invoice_record_id)
