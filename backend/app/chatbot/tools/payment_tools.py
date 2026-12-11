"""Read-only payment history and unmatched bank transaction tools."""

from __future__ import annotations

from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.chatbot.schemas import SourceItem
from app.chatbot.tools.invoice_tools import _org_doc_filter
from app.models import BankTransaction, Document, FinancialRecord, Party, PaymentMatch
from app.services.reconciliation.balances import ZERO


def get_payment_history(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
    invoice_id: Optional[UUID] = None,
    invoice_number: Optional[str] = None,
    customer_name: Optional[str] = None,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """Retrieve confirmed, pending_review, and rejected payments for an invoice or customer."""
    if invoice_id is None and not (invoice_number and invoice_number.strip()) and not (customer_name and customer_name.strip()):
        return {"found": False, "error": "Provide invoice_id, invoice_number, or customer_name."}, []

    inv_stmt = (
        select(FinancialRecord)
        .join(Document, FinancialRecord.document_id == Document.id)
        .outerjoin(Party, FinancialRecord.buyer_party_id == Party.id)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.payment_matches)
            .selectinload(PaymentMatch.payment)
            .selectinload(BankTransaction.document),
            selectinload(FinancialRecord.payment_matches).selectinload(PaymentMatch.verification_events),
        )
        .where(
            FinancialRecord.record_type == "invoice",
            _org_doc_filter(organization_id, allow_unscoped),
        )
    )
    if invoice_id is not None:
        inv_stmt = inv_stmt.where(FinancialRecord.id == invoice_id)
    if invoice_number and invoice_number.strip():
        inv_stmt = inv_stmt.where(func.upper(FinancialRecord.record_number) == invoice_number.strip().upper())
    if customer_name and customer_name.strip():
        pattern = f"%{customer_name.strip()}%"
        inv_stmt = inv_stmt.where(
            or_(
                Party.legal_name.ilike(pattern),
                Party.normalized_name.ilike(pattern),
            )
        )

    invoices = list(db.scalars(inv_stmt).all())
    if not invoices:
        return {
            "found": False,
            "reason": "No authorized invoices matched the payment history query.",
        }, []

    history_entries: list[dict[str, Any]] = []
    citations: list[SourceItem] = []

    for inv in invoices:
        inv_label = inv.record_number or str(inv.id)
        for match in inv.payment_matches:
            pay = match.payment
            if pay is None:
                continue
            src_doc = pay.document
            pay_ref = pay.external_reference or str(pay.id)
            history_entries.append(
                {
                    "invoice_id": str(inv.id),
                    "invoice_number": inv.record_number,
                    "payment_id": str(pay.id),
                    "external_reference": pay.external_reference,
                    "transaction_date": pay.transaction_date.isoformat() if pay.transaction_date else None,
                    "payment_amount": str(pay.amount),
                    "allocated_amount": str(match.allocated_amount),
                    "currency": pay.currency.strip(),
                    "direction": pay.direction,
                    "sender_name": pay.sender_name,
                    "reference_text": pay.reference_text,
                    "match_status": match.match_status,
                    "confidence_score": str(match.confidence_score) if match.confidence_score is not None else None,
                    "match_reasons": list(match.match_reasons or []),
                    "verification_events": [
                        {
                            "decision": ve.decision,
                            "reviewer_name": ve.reviewer_name,
                            "notes": ve.notes,
                            "created_at": ve.created_at.isoformat(),
                        }
                        for ve in match.verification_events
                    ],
                    "source_document_id": str(pay.document_id),
                    "source_file": src_doc.original_filename if src_doc else None,
                    "source_row_number": pay.source_row_number,
                }
            )
            citations.append(
                SourceItem(
                    source_id=pay_ref,
                    source_type="payment",
                    label=f"Payment {pay_ref}",
                    document_id=pay.document_id,
                    chunk_id=None,
                    excerpt=(
                        f"{pay.currency.strip()} {match.allocated_amount} ({match.match_status}) "
                        f"against {inv_label} on {pay.transaction_date or 'unknown date'}"
                    ),
                    relevance_score=1.0,
                )
            )

    partial_invoices = [
        inv.record_number or str(inv.id)
        for inv in invoices
        if inv.total_amount is not None
        and any(m.match_status == "confirmed" for m in inv.payment_matches)
        and sum(
            (m.allocated_amount for m in inv.payment_matches if m.match_status == "confirmed"),
            ZERO,
        )
        < inv.total_amount
    ]

    return (
        {
            "found": True,
            "invoice_count": len(invoices),
            "payment_count": len(history_entries),
            "has_partial_payments": len(partial_invoices) > 0
            or any(
                m.match_status == "confirmed" and inv.total_amount and m.allocated_amount < inv.total_amount
                for inv in invoices
                for m in inv.payment_matches
            ),
            "partial_payment_invoices": partial_invoices,
            "payments": history_entries,
        },
        citations,
    )


def list_unmatched_payments(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
    limit: int = 20,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """Return bank transactions in organization scope that have no confirmed or pending allocation."""
    txs = db.scalars(
        select(BankTransaction)
        .join(Document, BankTransaction.document_id == Document.id)
        .options(
            selectinload(BankTransaction.payment_matches),
            selectinload(BankTransaction.document),
        )
        .where(_org_doc_filter(organization_id, allow_unscoped))
        .order_by(BankTransaction.transaction_date.desc().nullslast())
    ).all()

    unmatched: list[dict[str, Any]] = []
    citations: list[SourceItem] = []

    for tx in txs:
        active_statuses = {m.match_status for m in tx.payment_matches}
        if active_statuses.intersection({"confirmed", "pending_review"}):
            continue
        pay_ref = tx.external_reference or str(tx.id)
        entry = {
            "payment_id": str(tx.id),
            "external_reference": tx.external_reference,
            "transaction_date": tx.transaction_date.isoformat() if tx.transaction_date else None,
            "amount": str(tx.amount),
            "currency": tx.currency.strip(),
            "direction": tx.direction,
            "sender_name": tx.sender_name,
            "reference_text": tx.reference_text,
            "source_document_id": str(tx.document_id),
            "source_file": tx.document.original_filename if tx.document else None,
            "source_row_number": tx.source_row_number,
        }
        unmatched.append(entry)
        if len(citations) < limit:
            citations.append(
                SourceItem(
                    source_id=pay_ref,
                    source_type="payment",
                    label=f"Unmatched Payment {pay_ref}",
                    document_id=tx.document_id,
                    chunk_id=None,
                    excerpt=f"{tx.currency.strip()} {tx.amount} from {tx.sender_name or 'unknown'} ({tx.reference_text or 'no reference'})",
                    relevance_score=1.0,
                )
            )
        if len(unmatched) >= limit:
            break

    return {"unmatched_count": len(unmatched), "payments": unmatched}, citations
