"""Read-only invoice, overdue receivable, and portfolio tools using LedgerLens Decimal math."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.chatbot.schemas import SourceItem
from app.models import BankTransaction, Discrepancy, Document, FinancialRecord, PaymentMatch, TransactionLink
from app.services.orchestration.mappers import orm_match_to_existing, orm_record_to_normalized
from app.services.reconciliation.balances import ZERO, calculate_invoice_balance

_MAX_LIMIT = 50


def _org_doc_filter(organization_id: UUID, allow_unscoped: bool):
    if allow_unscoped:
        return or_(Document.organization_id == organization_id, Document.organization_id.is_(None))
    return Document.organization_id == organization_id


def _load_scoped_invoices(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool,
    invoice_id: Optional[UUID] = None,
    invoice_number: Optional[str] = None,
) -> list[FinancialRecord]:
    stmt = (
        select(FinancialRecord)
        .join(Document, FinancialRecord.document_id == Document.id)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
            selectinload(FinancialRecord.document),
            selectinload(FinancialRecord.payment_matches).selectinload(PaymentMatch.payment),
        )
        .where(
            FinancialRecord.record_type == "invoice",
            _org_doc_filter(organization_id, allow_unscoped),
        )
        .order_by(FinancialRecord.issue_date.desc().nullslast(), FinancialRecord.created_at.desc())
    )
    if invoice_id is not None:
        stmt = stmt.where(FinancialRecord.id == invoice_id)
    if invoice_number is not None and invoice_number.strip():
        cleaned = invoice_number.strip()
        stmt = stmt.where(func.upper(FinancialRecord.record_number) == cleaned.upper())

    return list(db.scalars(stmt).all())


def _summarize_invoice_row(
    inv: FinancialRecord,
    *,
    as_of_date: date,
) -> tuple[dict[str, Any], Optional[Decimal]]:
    norm_inv = orm_record_to_normalized(inv)
    existing_matches = [
        orm_match_to_existing(m, currency=norm_inv.currency) for m in inv.payment_matches
    ]

    confirmed_paid: Optional[Decimal] = None
    pending_payment: Optional[Decimal] = None
    confirmed_outstanding: Optional[Decimal] = None
    projected_outstanding: Optional[Decimal] = None
    balance_note: Optional[str] = None

    if norm_inv.total_amount is not None and norm_inv.currency is not None:
        summary = calculate_invoice_balance(norm_inv, existing_matches)
        confirmed_paid = summary.confirmed_paid
        pending_payment = summary.pending_payment
        confirmed_outstanding = summary.confirmed_outstanding
        projected_outstanding = summary.projected_outstanding_if_pending_approved
    else:
        balance_note = "Invoice balance cannot be confirmed until missing currency or total_amount is resolved."

    is_overdue = bool(
        inv.due_date is not None
        and inv.due_date < as_of_date
        and (confirmed_outstanding is None or confirmed_outstanding > ZERO)
    )
    days_overdue = (as_of_date - inv.due_date).days if (is_overdue and inv.due_date is not None) else 0

    data = {
        "invoice_id": str(inv.id),
        "invoice_number": inv.record_number,
        "document_id": str(inv.document_id),
        "source_file": inv.document.original_filename if inv.document else None,
        "buyer_name": norm_inv.buyer_name,
        "seller_name": norm_inv.seller_name,
        "issue_date": inv.issue_date.isoformat() if inv.issue_date else None,
        "due_date": inv.due_date.isoformat() if inv.due_date else None,
        "currency": norm_inv.currency,
        "invoice_amount": str(norm_inv.total_amount) if norm_inv.total_amount is not None else None,
        "confirmed_paid": str(confirmed_paid) if confirmed_paid is not None else None,
        "pending_payment": str(pending_payment) if pending_payment is not None else None,
        "confirmed_outstanding": str(confirmed_outstanding) if confirmed_outstanding is not None else None,
        "projected_outstanding_if_pending_approved": (
            str(projected_outstanding) if projected_outstanding is not None else None
        ),
        "is_overdue": is_overdue,
        "days_overdue": days_overdue,
        "extraction_status": inv.extraction_status,
        "purchase_order_reference": norm_inv.extraction_data.get("purchase_order_reference"),
        "grn_reference": norm_inv.extraction_data.get("grn_reference"),
        "delivery_note_reference": norm_inv.extraction_data.get("delivery_note_reference"),
        "tax_amount": norm_inv.extraction_data.get("tax_amount"),
        "balance_note": balance_note,
    }
    return data, confirmed_outstanding


def get_invoice(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
    invoice_id: Optional[UUID] = None,
    invoice_number: Optional[str] = None,
    as_of: Optional[date] = None,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """Retrieve exact normalized details and Decimal balances for one scoped invoice."""
    if invoice_id is None and (not invoice_number or not invoice_number.strip()):
        return {"found": False, "error": "Provide invoice_id or invoice_number."}, []

    as_of_date = as_of or datetime.now(timezone.utc).date()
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
            "invoice_id": str(invoice_id) if invoice_id else None,
            "invoice_number": invoice_number,
            "reason": "Invoice not found in your authorized organization records.",
        }, []

    inv = rows[0]
    summary_data, _ = _summarize_invoice_row(inv, as_of_date=as_of_date)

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
    linked_records: list[dict[str, Any]] = []
    for link in links:
        other = link.target_record if link.source_record_id == inv.id else link.source_record
        if other is not None:
            linked_records.append(
                {
                    "relationship_type": link.relationship_type,
                    "status": link.status,
                    "record_id": str(other.id),
                    "record_type": other.record_type,
                    "record_number": other.record_number,
                    "document_id": str(other.document_id),
                }
            )
    summary_data["linked_records"] = linked_records

    label_num = inv.record_number or str(inv.id)
    curr = summary_data["currency"] or ""
    out_str = summary_data["confirmed_outstanding"] or "unavailable"
    excerpt = (
        f"Invoice {label_num}: total={curr} {summary_data['invoice_amount']}, "
        f"confirmed_paid={curr} {summary_data['confirmed_paid']}, "
        f"confirmed_outstanding={curr} {out_str}, status={inv.extraction_status}"
    ).strip()

    citations = [
        SourceItem(
            source_id=label_num,
            source_type="invoice",
            label=f"Invoice {label_num}",
            document_id=inv.document_id,
            chunk_id=None,
            excerpt=excerpt,
            relevance_score=1.0,
        )
    ]
    return {"found": True, "as_of_date": as_of_date.isoformat(), "invoice": summary_data}, citations


def list_overdue_invoices(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
    as_of: Optional[date] = None,
    limit: int = 20,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """List open invoices whose due_date precedes `as_of` within organization scope."""
    as_of_date = as_of or datetime.now(timezone.utc).date()
    capped_limit = max(1, min(limit, _MAX_LIMIT))

    rows = _load_scoped_invoices(
        db,
        organization_id=organization_id,
        allow_unscoped=allow_unscoped,
    )

    overdue_items: list[dict[str, Any]] = []
    totals_by_currency: dict[str, Decimal] = {}
    citations: list[SourceItem] = []

    for inv in rows:
        item, outstanding = _summarize_invoice_row(inv, as_of_date=as_of_date)
        if not item["is_overdue"]:
            continue
        overdue_items.append(item)
        if item["currency"] and outstanding is not None:
            curr = str(item["currency"])
            totals_by_currency[curr] = totals_by_currency.get(curr, ZERO) + outstanding

    overdue_items.sort(key=lambda x: (int(x["days_overdue"]), x["due_date"] or ""), reverse=True)
    trimmed = overdue_items[:capped_limit]

    for item in trimmed:
        num = item["invoice_number"] or item["invoice_id"]
        curr = item["currency"] or ""
        citations.append(
            SourceItem(
                source_id=num,
                source_type="invoice",
                label=f"Invoice {num}",
                document_id=UUID(item["document_id"]),
                chunk_id=None,
                excerpt=(
                    f"Overdue {item['days_overdue']} day(s) since {item['due_date']}; "
                    f"confirmed_outstanding={curr} {item['confirmed_outstanding']}"
                ).strip(),
                relevance_score=1.0,
            )
        )

    return (
        {
            "as_of_date": as_of_date.isoformat(),
            "overdue_count": len(overdue_items),
            "returned_count": len(trimmed),
            "overdue_totals_by_currency": {c: str(v.quantize(Decimal("0.01"))) for c, v in totals_by_currency.items()},
            "invoices": trimmed,
        },
        citations,
    )


def get_portfolio_receivables_summary(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
    currency: Optional[str] = None,
    as_of: Optional[date] = None,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """Aggregate organization-scoped confirmed, pending, and overdue receivables strictly by currency."""
    as_of_date = as_of or datetime.now(timezone.utc).date()
    rows = _load_scoped_invoices(
        db,
        organization_id=organization_id,
        allow_unscoped=allow_unscoped,
    )

    by_currency: dict[str, dict[str, Any]] = {}
    unpriced_count = 0
    citations: list[SourceItem] = []

    target_curr = currency.strip().upper() if currency else None

    for inv in rows:
        item, _ = _summarize_invoice_row(inv, as_of_date=as_of_date)
        curr = item["currency"]
        if curr is None or item["invoice_amount"] is None:
            unpriced_count += 1
            continue
        if target_curr and curr != target_curr:
            continue

        bucket = by_currency.setdefault(
            curr,
            {
                "currency": curr,
                "invoice_count": 0,
                "overdue_count": 0,
                "total_invoiced": ZERO,
                "total_confirmed_paid": ZERO,
                "total_confirmed_outstanding": ZERO,
                "pending_review_amount": ZERO,
            },
        )
        bucket["invoice_count"] += 1
        if item["is_overdue"]:
            bucket["overdue_count"] += 1
        bucket["total_invoiced"] += Decimal(item["invoice_amount"])
        bucket["total_confirmed_paid"] += Decimal(item["confirmed_paid"] or "0.00")
        bucket["total_confirmed_outstanding"] += Decimal(item["confirmed_outstanding"] or "0.00")
        bucket["pending_review_amount"] += Decimal(item["pending_payment"] or "0.00")

        if len(citations) < 10:
            num = item["invoice_number"] or item["invoice_id"]
            citations.append(
                SourceItem(
                    source_id=num,
                    source_type="invoice",
                    label=f"Invoice {num}",
                    document_id=UUID(item["document_id"]),
                    chunk_id=None,
                    excerpt=f"total={curr} {item['invoice_amount']}, confirmed_outstanding={curr} {item['confirmed_outstanding']}",
                    relevance_score=1.0,
                )
            )

    rec_doc = aliased(Document)
    pay_doc = aliased(Document)
    if allow_unscoped:
        disc_org_clause = or_(
            rec_doc.organization_id == organization_id,
            pay_doc.organization_id == organization_id,
            rec_doc.organization_id.is_(None),
            pay_doc.organization_id.is_(None),
        )
    else:
        disc_org_clause = or_(
            rec_doc.organization_id == organization_id,
            pay_doc.organization_id == organization_id,
        )

    open_discrepancies = int(
        db.scalar(
            select(func.count(Discrepancy.id))
            .outerjoin(FinancialRecord, Discrepancy.related_record_id == FinancialRecord.id)
            .outerjoin(rec_doc, FinancialRecord.document_id == rec_doc.id)
            .outerjoin(BankTransaction, Discrepancy.related_payment_id == BankTransaction.id)
            .outerjoin(pay_doc, BankTransaction.document_id == pay_doc.id)
            .where(
                Discrepancy.status == "open",
                disc_org_clause,
            )
        )
        or 0
    )

    serialized_breakdown = [
        {
            "currency": curr,
            "invoice_count": data["invoice_count"],
            "overdue_count": data["overdue_count"],
            "total_invoiced": str(data["total_invoiced"].quantize(Decimal("0.01"))),
            "total_confirmed_paid": str(data["total_confirmed_paid"].quantize(Decimal("0.01"))),
            "total_confirmed_outstanding": str(data["total_confirmed_outstanding"].quantize(Decimal("0.01"))),
            "pending_review_amount": str(data["pending_review_amount"].quantize(Decimal("0.01"))),
        }
        for curr, data in sorted(by_currency.items())
    ]

    return (
        {
            "as_of_date": as_of_date.isoformat(),
            "currency_breakdown": serialized_breakdown,
            "invoices_requiring_currency_or_amount_review": unpriced_count,
            "open_discrepancies": open_discrepancies,
        },
        citations,
    )
