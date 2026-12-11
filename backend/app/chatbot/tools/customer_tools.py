"""Read-only customer payment behaviour, historical delay, and risk indicator tools."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.chatbot.schemas import SourceItem
from app.chatbot.tools.invoice_tools import _org_doc_filter, _summarize_invoice_row
from app.models import Document, FinancialRecord, Party, PaymentMatch
from app.services.reconciliation.balances import ZERO
from app.services.record_linking.party_matching import parties_match


def _compute_customer_stats(
    buyer: Party,
    invoices: list[FinancialRecord],
    *,
    as_of_date: date,
) -> tuple[dict[str, Any], list[SourceItem]]:
    delays_days: list[int] = []
    late_count = 0
    partial_count = 0
    overdue_open_count = 0
    settled_count = 0
    outstanding_by_currency: dict[str, Decimal] = {}
    confirmed_paid_by_currency: dict[str, Decimal] = {}
    citations: list[SourceItem] = []

    for inv in invoices:
        item, outstanding = _summarize_invoice_row(inv, as_of_date=as_of_date)
        curr = item["currency"]
        if curr:
            confirmed_paid_by_currency[curr] = confirmed_paid_by_currency.get(curr, ZERO) + Decimal(
                item["confirmed_paid"] or "0.00"
            )
            if outstanding is not None:
                outstanding_by_currency[curr] = outstanding_by_currency.get(curr, ZERO) + outstanding

        if item["is_overdue"]:
            overdue_open_count += 1

        confirmed_matches = [m for m in inv.payment_matches if m.match_status == "confirmed"]
        if outstanding == ZERO and confirmed_matches:
            settled_count += 1
        elif confirmed_matches and outstanding is not None and outstanding > ZERO:
            partial_count += 1

        if len(confirmed_matches) > 1:
            partial_count = max(partial_count, 1)

        if inv.due_date is not None and confirmed_matches and outstanding == ZERO:
            tx_dates = [
                m.payment.transaction_date
                for m in confirmed_matches
                if m.payment is not None and m.payment.transaction_date is not None
            ]
            if tx_dates:
                clear_date = max(tx_dates)
                delay = (clear_date - inv.due_date).days
                delays_days.append(delay)
                if delay > 0:
                    late_count += 1

        if len(citations) < 5:
            num = item["invoice_number"] or item["invoice_id"]
            citations.append(
                SourceItem(
                    source_id=num,
                    source_type="invoice",
                    label=f"Customer Invoice {num}",
                    document_id=UUID(item["document_id"]),
                    chunk_id=None,
                    excerpt=(
                        f"{buyer.legal_name}: {curr or ''} {item['invoice_amount']}, "
                        f"confirmed_outstanding={item['confirmed_outstanding']}, overdue={item['is_overdue']}"
                    ).strip(),
                    relevance_score=1.0,
                )
            )

    avg_delay: Optional[float] = (
        round(sum(delays_days) / len(delays_days), 2) if delays_days else None
    )
    max_delay: Optional[int] = max(delays_days) if delays_days else None

    risk_signals: list[str] = []
    if overdue_open_count > 0:
        risk_signals.append(f"{overdue_open_count} overdue unpaid invoice(s)")
    if late_count > 0:
        risk_signals.append(f"{late_count} historically late settlement(s)")
    if partial_count > 0:
        risk_signals.append(f"{partial_count} invoice(s) settled via partial payments")
    if not delays_days and not confirmed_matches_exist(invoices):
        risk_signals.append("No confirmed historical settlements on record")

    cust_summary = {
        "customer_id": str(buyer.id),
        "customer_name": buyer.legal_name,
        "historical_metric_note": "Values reflect observed historical settlements only (not forecast probabilities).",
        "total_invoices": len(invoices),
        "settled_invoices": settled_count,
        "partially_paid_invoices": partial_count,
        "overdue_open_invoices": overdue_open_count,
        "observed_settlement_delays_days": delays_days,
        "average_payment_delay_days": avg_delay,
        "max_payment_delay_days": max_delay,
        "confirmed_paid_by_currency": {c: str(v.quantize(Decimal("0.01"))) for c, v in confirmed_paid_by_currency.items()},
        "confirmed_outstanding_by_currency": {
            c: str(v.quantize(Decimal("0.01"))) for c, v in outstanding_by_currency.items()
        },
        "risk_indicators": risk_signals,
    }
    citations.insert(
        0,
        SourceItem(
            source_id=str(buyer.id),
            source_type="customer",
            label=f"Customer {buyer.legal_name}",
            document_id=invoices[0].document_id if invoices else None,
            chunk_id=None,
            excerpt=(
                f"{len(invoices)} invoice(s), {overdue_open_count} overdue, "
                f"avg_delay_days={avg_delay}"
            ),
            relevance_score=1.0,
        ),
    )
    return cust_summary, citations


def confirmed_matches_exist(invoices: list[FinancialRecord]) -> bool:
    return any(m.match_status == "confirmed" for inv in invoices for m in inv.payment_matches)


def get_customer_payment_summary(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
    customer_id: Optional[UUID] = None,
    customer_name: Optional[str] = None,
    period_days: Optional[int] = None,
    as_of: Optional[date] = None,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """Summarize historical customer payments, partial settlements, and risk evidence."""
    if customer_id is None and not (customer_name and customer_name.strip()):
        return {"found": False, "error": "Provide customer_id or customer_name."}, []

    as_of_date = as_of or datetime.now(timezone.utc).date()

    stmt = (
        select(FinancialRecord)
        .join(Document, FinancialRecord.document_id == Document.id)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.document),
            selectinload(FinancialRecord.payment_matches).selectinload(PaymentMatch.payment),
        )
        .where(
            FinancialRecord.record_type == "invoice",
            FinancialRecord.buyer_party_id.is_not(None),
            _org_doc_filter(organization_id, allow_unscoped),
        )
    )
    if period_days is not None and period_days > 0:
        cutoff = as_of_date - timedelta(days=period_days)
        stmt = stmt.where(FinancialRecord.issue_date >= cutoff)

    all_invoices = list(db.scalars(stmt).all())
    matched_buyer: Optional[Party] = None
    buyer_invoices: list[FinancialRecord] = []

    for inv in all_invoices:
        buyer = inv.buyer_party
        if buyer is None:
            continue
        if customer_id is not None and buyer.id == customer_id:
            matched_buyer = buyer
            buyer_invoices.append(inv)
        elif customer_name:
            ok, _ = parties_match(buyer.legal_name, customer_name.strip(), threshold=72.0)
            if ok or customer_name.strip().lower() in buyer.legal_name.lower():
                if matched_buyer is None:
                    matched_buyer = buyer
                if buyer.id == matched_buyer.id:
                    buyer_invoices.append(inv)

    if matched_buyer is None or not buyer_invoices:
        return {
            "found": False,
            "customer_id": str(customer_id) if customer_id else None,
            "customer_name": customer_name,
            "reason": "No customer invoices found within your organization's records.",
        }, []

    summary, citations = _compute_customer_stats(matched_buyer, buyer_invoices, as_of_date=as_of_date)
    return {"found": True, "as_of_date": as_of_date.isoformat(), "customer": summary}, citations


def list_customer_payment_delays(
    db: Session,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
    as_of: Optional[date] = None,
    limit: int = 10,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """Rank customers inside organization scope by observed payment delays and overdue exposure."""
    as_of_date = as_of or datetime.now(timezone.utc).date()
    invoices = list(
        db.scalars(
            select(FinancialRecord)
            .join(Document, FinancialRecord.document_id == Document.id)
            .options(
                selectinload(FinancialRecord.buyer_party),
                selectinload(FinancialRecord.document),
                selectinload(FinancialRecord.payment_matches).selectinload(PaymentMatch.payment),
            )
            .where(
                FinancialRecord.record_type == "invoice",
                FinancialRecord.buyer_party_id.is_not(None),
                _org_doc_filter(organization_id, allow_unscoped),
            )
        ).all()
    )

    grouped: dict[UUID, tuple[Party, list[FinancialRecord]]] = {}
    for inv in invoices:
        if inv.buyer_party is None:
            continue
        party_id = inv.buyer_party.id
        if party_id not in grouped:
            grouped[party_id] = (inv.buyer_party, [])
        grouped[party_id][1].append(inv)

    summaries: list[dict[str, Any]] = []
    citations: list[SourceItem] = []
    for party, inv_list in grouped.values():
        stats, cits = _compute_customer_stats(party, inv_list, as_of_date=as_of_date)
        summaries.append(stats)
        if cits and len(citations) < limit:
            citations.append(cits[0])

    summaries.sort(
        key=lambda s: (
            s["average_payment_delay_days"] if s["average_payment_delay_days"] is not None else -9999.0,
            s["overdue_open_invoices"],
        ),
        reverse=True,
    )
    return {
        "as_of_date": as_of_date.isoformat(),
        "customer_count": len(summaries[:limit]),
        "customers": summaries[:limit],
    }, citations
