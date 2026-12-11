"""PDF evidence report route integrating with Team Member 4's reporting interface."""

from __future__ import annotations

import re
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_pdf_report_renderer
from app.database import get_db
from app.schemas.common import error_responses
from app.services.reporting import (
    InvoiceReportContext,
    InvoiceReportRenderer,
    build_invoice_report_context,
)

router = APIRouter(prefix="/reports", tags=["Reports"])


def _safe_report_filename(invoice_number: str | None, invoice_id: UUID) -> str:
    label = invoice_number or str(invoice_id)
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-") or str(invoice_id)
    return f"LedgerLens-Invoice-Report-{cleaned}.pdf"


@router.get(
    "/invoices/{invoice_record_id}/context",
    response_model=InvoiceReportContext,
    responses=error_responses(400, 404, 422),
)
def get_invoice_report_context(
    invoice_record_id: UUID,
    db: Session = Depends(get_db),
) -> InvoiceReportContext:
    """Return the verified PostgreSQL report context payload used to render the PDF report."""
    return build_invoice_report_context(db, invoice_record_id)


@router.get(
    "/invoices/{invoice_record_id}/pdf",
    responses={
        200: {"content": {"application/pdf": {}}},
        **error_responses(400, 404, 422, 501),
    },
)
def download_invoice_pdf_report(
    invoice_record_id: UUID,
    db: Session = Depends(get_db),
    renderer: InvoiceReportRenderer = Depends(get_pdf_report_renderer),
) -> Response:
    """Assemble PostgreSQL evidence context and stream the rendered invoice PDF report."""
    context = build_invoice_report_context(db, invoice_record_id)
    pdf_bytes = renderer.render_invoice_report_pdf(context)
    filename = _safe_report_filename(context.invoice_number, invoice_record_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
