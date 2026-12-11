"""Read-only reconciliation explanation and discrepancy tools."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.chatbot.schemas import SourceItem
from app.chatbot.tools.invoice_tools import _load_scoped_invoices, _org_doc_filter, _summarize_invoice_row
from app.models import BankTransaction, Discrepancy, Document, FinancialRecord, PaymentMatch, TransactionLink


def get_reconciliation_result(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
    invoice_id: Optional[UUID] = None,
    invoice_number: Optional[str] = None,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """Explain reconciliation status, balances, candidate reasons, links, and open discrepancies."""
    if invoice_id is None and not (invoice_number and invoice_number.strip()):
        return {"found": False, "error": "Provide invoice_id or invoice_number."}, []

    as_of_date = datetime.now(timezone.utc).date()
    rows = _load_scoped_invoices(
        db,
        organization_id=organization_id,
        allow_unscoped=allow_unscoped,
        invoice_id=invoice_id,
        invoice_number=invoice_number,
    )
    if not rows:
        return {
            "found": False,
            "reason": "Invoice not found in your authorized organization records.",
        }, []

    inv = rows[0]
    summary, _ = _summarize_invoice_row(inv, as_of_date=as_of_date)
    inv_label = inv.record_number or str(inv.id)

    matches_payload: list[dict[str, Any]] = []
    payment_ids: list[UUID] = []
    citations: list[SourceItem] = [
        SourceItem(
            source_id=inv_label,
            source_type="reconciliation",
            label=f"Reconciliation Summary for {inv_label}",
            document_id=inv.document_id,
            chunk_id=None,
            excerpt=(
                f"status={inv.extraction_status}, confirmed_paid={summary['currency'] or ''} "
                f"{summary['confirmed_paid']}, pending_payment={summary['pending_payment']}, "
                f"confirmed_outstanding={summary['confirmed_outstanding']}"
            ).strip(),
            relevance_score=1.0,
        )
    ]

    for m in inv.payment_matches:
        pay = m.payment
        payment_ids.append(m.payment_id)
        pay_ref = pay.external_reference if (pay and pay.external_reference) else str(m.payment_id)
        matches_payload.append(
            {
                "match_id": str(m.id),
                "payment_id": str(m.payment_id),
                "external_reference": pay.external_reference if pay else None,
                "allocated_amount": str(m.allocated_amount),
                "currency": pay.currency.strip() if pay else summary["currency"],
                "match_status": m.match_status,
                "confidence_score": str(m.confidence_score) if m.confidence_score is not None else None,
                "match_reasons": list(m.match_reasons or []),
                "reference_text": pay.reference_text if pay else None,
            }
        )
        if pay is not None:
            citations.append(
                SourceItem(
                    source_id=pay_ref,
                    source_type="payment",
                    label=f"Match {pay_ref} ({m.match_status})",
                    document_id=pay.document_id,
                    chunk_id=None,
                    excerpt="; ".join(m.match_reasons or [f"match_status={m.match_status}"]),
                    relevance_score=1.0,
                )
            )

    disc_filters = [Discrepancy.related_record_id == inv.id]
    if payment_ids:
        disc_filters.append(Discrepancy.related_payment_id.in_(payment_ids))

    discrepancies = db.scalars(
        select(Discrepancy)
        .where(or_(*disc_filters))
        .order_by(Discrepancy.created_at.desc())
    ).all()

    disc_payload = [
        {
            "discrepancy_id": str(d.id),
            "discrepancy_type": d.discrepancy_type,
            "severity": d.severity,
            "status": d.status,
            "description": d.description,
        }
        for d in discrepancies
    ]

    links = db.scalars(
        select(TransactionLink)
        .options(
            selectinload(TransactionLink.source_record),
            selectinload(TransactionLink.target_record),
        )
        .where(
            or_(
                TransactionLink.source_record_id == inv.id,
                TransactionLink.target_record_id == inv.id,
            )
        )
    ).all()

    # Build deterministic human-readable explanation flags without fabricating causes.
    unreconciled_reasons: list[str] = []
    if summary["currency"] is None or summary["invoice_amount"] is None:
        unreconciled_reasons.append(
            "Invoice cannot enter reconciliation while currency or total_amount is null (requires extraction review)."
        )
    if not matches_payload:
        unreconciled_reasons.append(
            "No matching bank transactions have been linked to this invoice yet."
        )
    else:
        pending_count = sum(1 for m in matches_payload if m["match_status"] == "pending_review")
        rejected_count = sum(1 for m in matches_payload if m["match_status"] == "rejected")
        if pending_count > 0:
            unreconciled_reasons.append(
                f"{pending_count} payment match candidate(s) remain in 'pending_review' and await human approval."
            )
        if rejected_count > 0:
            unreconciled_reasons.append(f"{rejected_count} candidate match(es) were rejected.")
    for d in disc_payload:
        if d["status"] == "open":
            unreconciled_reasons.append(f"Open {d['discrepancy_type']} discrepancy: {d['description']}")

    return (
        {
            "found": True,
            "invoice_summary": summary,
            "payment_matches": matches_payload,
            "discrepancies": disc_payload,
            "links": [
                {
                    "relationship_type": lk.relationship_type,
                    "status": lk.status,
                    "confidence_score": str(lk.confidence_score) if lk.confidence_score is not None else None,
                    "match_reasons": list(lk.match_reasons or []),
                }
                for lk in links
            ],
            "explanation_factors": unreconciled_reasons,
        },
        citations,
    )


def list_open_discrepancies(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
    limit: int = 20,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """List open discrepancies strictly scoped to organization documents."""
    rec_doc = aliased(Document)
    pay_doc = aliased(Document)

    if allow_unscoped:
        org_clause = or_(
            rec_doc.organization_id == organization_id,
            pay_doc.organization_id == organization_id,
            rec_doc.organization_id.is_(None),
            pay_doc.organization_id.is_(None),
        )
    else:
        org_clause = or_(
            rec_doc.organization_id == organization_id,
            pay_doc.organization_id == organization_id,
        )

    stmt = (
        select(Discrepancy)
        .outerjoin(FinancialRecord, Discrepancy.related_record_id == FinancialRecord.id)
        .outerjoin(rec_doc, FinancialRecord.document_id == rec_doc.id)
        .outerjoin(BankTransaction, Discrepancy.related_payment_id == BankTransaction.id)
        .outerjoin(pay_doc, BankTransaction.document_id == pay_doc.id)
        .where(
            Discrepancy.status == "open",
            org_clause,
        )
        .order_by(Discrepancy.created_at.desc())
        .limit(max(1, min(limit, 50)))
    )
    rows = db.scalars(stmt).all()
    items = [
        {
            "id": str(d.id),
            "discrepancy_type": d.discrepancy_type,
            "severity": d.severity,
            "status": d.status,
            "description": d.description,
            "related_record_id": str(d.related_record_id) if d.related_record_id else None,
            "related_payment_id": str(d.related_payment_id) if d.related_payment_id else None,
        }
        for d in rows
    ]
    return {"open_discrepancies_count": len(items), "discrepancies": items}, []
