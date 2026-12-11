"""Dashboard aggregation and invoice transaction timeline services."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import RecordNotFoundError, ValidationAppError
from app.models import (
    BankTransaction,
    Discrepancy,
    FinancialRecord,
    InvoiceAdjustmentRecord,
    PaymentMatch,
    TransactionLink,
    VerificationEvent,
)
from app.schemas.dashboard import (
    CurrencyDashboardSummary,
    DashboardSummaryResponse,
    TimelineEventItem,
    TransactionTimelineResponse,
)
from app.services.extraction.schemas import normalize_currency_code
from app.services.reconciliation import calculate_invoice_balance

from .mappers import (
    orm_adjustment_to_input,
    orm_match_to_existing,
    orm_record_to_normalized,
)

ZERO = Decimal("0.00")


def _q(val: Optional[Decimal]) -> Decimal:
    if val is None:
        return ZERO
    return Decimal(val).quantize(Decimal("0.01"))


def get_dashboard_summary(
    db: Session,
    *,
    currency_filter: Optional[str] = None,
) -> DashboardSummaryResponse:
    """Compute receivables dashboard aggregations per invoice via authoritative balance math."""
    invoices = list(
        db.scalars(
            select(FinancialRecord)
            .options(
                selectinload(FinancialRecord.buyer_party),
                selectinload(FinancialRecord.seller_party),
                selectinload(FinancialRecord.document),
                selectinload(FinancialRecord.payment_matches).selectinload(PaymentMatch.payment),
                selectinload(FinancialRecord.adjustments),
            )
            .where(
                FinancialRecord.record_type == "invoice",
                FinancialRecord.currency.is_not(None),
                FinancialRecord.total_amount.is_not(None),
            )
        ).all()
    )

    open_discrepancies = int(
        db.scalar(select(func.count(Discrepancy.id)).where(Discrepancy.status == "open")) or 0
    )

    by_currency: dict[str, dict[str, Decimal]] = {}
    for inv in invoices:
        norm_inv = orm_record_to_normalized(inv)
        assert norm_inv.currency is not None
        curr = norm_inv.currency.strip().upper()
        bucket = by_currency.setdefault(
            curr,
            {
                "invoiced": ZERO,
                "confirmed": ZERO,
                "pending": ZERO,
                "outstanding": ZERO,
                "overpayment": ZERO,
            },
        )
        matches = [orm_match_to_existing(m, currency=curr) for m in inv.payment_matches]
        adjustments = [orm_adjustment_to_input(a) for a in inv.adjustments]
        has_overpay = any(m.match_status == "confirmed" and m.is_overpayment for m in matches)
        bal = calculate_invoice_balance(
            norm_inv,
            matches,
            adjustments,
            allow_overpayment=has_overpay,
            explicit_status=inv.record_status,
        )
        bucket["invoiced"] = _q(bucket["invoiced"] + bal.invoice_amount)
        bucket["confirmed"] = _q(bucket["confirmed"] + bal.confirmed_paid)
        bucket["pending"] = _q(bucket["pending"] + bal.pending_payment)
        bucket["outstanding"] = _q(bucket["outstanding"] + bal.confirmed_outstanding)
        bucket["overpayment"] = _q(bucket["overpayment"] + bal.overpayment_amount)

    breakdown: list[CurrencyDashboardSummary] = []
    for curr in sorted(by_currency.keys()):
        data = by_currency[curr]
        breakdown.append(
            CurrencyDashboardSummary(
                currency=curr,
                total_invoiced=data["invoiced"],
                total_confirmed_paid=data["confirmed"],
                total_confirmed_outstanding=data["outstanding"],
                pending_review_amount=data["pending"],
                total_overpayment=data["overpayment"],
            )
        )

    if currency_filter is not None and currency_filter.strip():
        try:
            target_curr = normalize_currency_code(currency_filter)
        except ValueError as exc:
            raise ValidationAppError(str(exc)) from exc
        assert target_curr is not None
        selected = next((b for b in breakdown if b.currency == target_curr), None)
        if selected is None:
            return DashboardSummaryResponse(
                total_invoiced=ZERO,
                total_confirmed_paid=ZERO,
                total_confirmed_outstanding=ZERO,
                pending_review_amount=ZERO,
                total_overpayment=ZERO,
                open_discrepancies=open_discrepancies,
                currency=target_curr,
                currency_breakdown=breakdown,
            )
        return DashboardSummaryResponse(
            total_invoiced=selected.total_invoiced,
            total_confirmed_paid=selected.total_confirmed_paid,
            total_confirmed_outstanding=selected.total_confirmed_outstanding,
            pending_review_amount=selected.pending_review_amount,
            total_overpayment=selected.total_overpayment,
            open_discrepancies=open_discrepancies,
            currency=selected.currency,
            currency_breakdown=breakdown,
        )

    if not breakdown:
        return DashboardSummaryResponse(
            total_invoiced=ZERO,
            total_confirmed_paid=ZERO,
            total_confirmed_outstanding=ZERO,
            pending_review_amount=ZERO,
            total_overpayment=ZERO,
            open_discrepancies=open_discrepancies,
            currency=None,
            currency_breakdown=[],
        )

    primary = max(breakdown, key=lambda b: (b.total_invoiced, b.currency))
    return DashboardSummaryResponse(
        total_invoiced=primary.total_invoiced,
        total_confirmed_paid=primary.total_confirmed_paid,
        total_confirmed_outstanding=primary.total_confirmed_outstanding,
        pending_review_amount=primary.pending_review_amount,
        total_overpayment=primary.total_overpayment,
        open_discrepancies=open_discrepancies,
        currency=primary.currency,
        currency_breakdown=breakdown,
    )


def get_invoice_timeline(db: Session, invoice_record_id: UUID) -> TransactionTimelineResponse:
    """Build chronological source-linked timeline for an invoice without direct GRN-to-invoice links."""
    invoice = db.scalars(
        select(FinancialRecord).where(FinancialRecord.id == invoice_record_id)
    ).first()
    if invoice is None:
        raise RecordNotFoundError("The requested invoice record was not found.")
    if invoice.record_type != "invoice":
        raise ValidationAppError("Transaction timeline requires an invoice financial record.")

    # (sort_date, sort_rank, TimelineEventItem)
    raw_events: list[tuple[date, int, TimelineEventItem]] = []

    # 1. PO links (po_to_invoice) -> target is invoice.
    po_links = db.scalars(
        select(TransactionLink)
        .options(selectinload(TransactionLink.source_record))
        .where(
            TransactionLink.target_record_id == invoice.id,
            TransactionLink.relationship_type == "po_to_invoice",
            TransactionLink.status != "rejected",
        )
    ).all()

    po_ids: list[UUID] = []
    for link in po_links:
        po = link.source_record
        if po is None:
            continue
        po_ids.append(po.id)
        ev_date = po.issue_date or po.created_at.date()
        raw_events.append(
            (
                ev_date,
                10,
                TimelineEventItem(
                    event_type="purchase_order_created",
                    event_date=ev_date,
                    description=f"Purchase order {po.record_number or po.id} created.",
                    source_document_id=po.document_id,
                ),
            )
        )

    # 2. GRN links traversed strictly through shared PO (po_to_grn).
    if po_ids:
        grn_links = db.scalars(
            select(TransactionLink)
            .options(selectinload(TransactionLink.target_record))
            .where(
                TransactionLink.source_record_id.in_(po_ids),
                TransactionLink.relationship_type == "po_to_grn",
                TransactionLink.status != "rejected",
            )
        ).all()
        seen_grns: set[UUID] = set()
        for link in grn_links:
            grn = link.target_record
            if grn is None or grn.id in seen_grns:
                continue
            seen_grns.add(grn.id)
            ev_date = grn.issue_date or grn.created_at.date()
            raw_events.append(
                (
                    ev_date,
                    20,
                    TimelineEventItem(
                        event_type="goods_received",
                        event_date=ev_date,
                        description=f"Goods receipt note {grn.record_number or grn.id} recorded.",
                        source_document_id=grn.document_id,
                    ),
                )
            )

    # 3. Invoice created event.
    inv_date = invoice.issue_date or invoice.created_at.date()
    raw_events.append(
        (
            inv_date,
            30,
            TimelineEventItem(
                event_type="invoice_created",
                event_date=inv_date,
                description=f"Invoice {invoice.record_number or invoice.id} issued.",
                source_document_id=invoice.document_id,
            ),
        )
    )

    # 4. Delivery note links (invoice_to_delivery).
    delivery_links = db.scalars(
        select(TransactionLink)
        .options(selectinload(TransactionLink.target_record))
        .where(
            TransactionLink.source_record_id == invoice.id,
            TransactionLink.relationship_type == "invoice_to_delivery",
            TransactionLink.status != "rejected",
        )
    ).all()
    for link in delivery_links:
        dn = link.target_record
        if dn is None:
            continue
        ev_date = dn.issue_date or dn.created_at.date()
        raw_events.append(
            (
                ev_date,
                25,
                TimelineEventItem(
                    event_type="delivery_recorded",
                    event_date=ev_date,
                    description=f"Delivery note {dn.record_number or dn.id} recorded.",
                    source_document_id=dn.document_id,
                ),
            )
        )

    # 5. Payment matches and verification events.
    matches = db.scalars(
        select(PaymentMatch)
        .options(
            selectinload(PaymentMatch.payment),
            selectinload(PaymentMatch.verification_events),
        )
        .where(PaymentMatch.invoice_record_id == invoice.id)
    ).all()

    payment_ids: list[UUID] = []
    for match in matches:
        pay: Optional[BankTransaction] = match.payment
        if pay is None:
            continue
        payment_ids.append(pay.id)
        pay_date = pay.transaction_date or match.created_at.date()
        curr = pay.currency.strip()
        amt_fmt = f"{match.allocated_amount:,.2f}"
        ref_label = pay.external_reference or str(pay.id)

        if match.match_status == "confirmed":
            ev_type = "payment_received"
            desc = f"{curr} {amt_fmt} payment confirmed ({ref_label})."
            rank = 40
        elif match.match_status == "pending_review":
            ev_type = "payment_pending_review"
            desc = f"{curr} {amt_fmt} payment pending verification ({ref_label})."
            rank = 45
        elif match.match_status == "rejected":
            ev_type = "payment_rejected"
            desc = f"{curr} {amt_fmt} candidate payment rejected ({ref_label})."
            rank = 46
        elif match.match_status == "reversed":
            ev_type = "payment_reversed"
            desc = f"{curr} {amt_fmt} payment allocation reversed ({ref_label})."
            rank = 46
        else:
            ev_type = "payment_unmatched"
            desc = f"{curr} {amt_fmt} payment unmatched ({ref_label})."
            rank = 47

        raw_events.append(
            (
                pay_date,
                rank,
                TimelineEventItem(
                    event_type=ev_type,
                    event_date=pay_date,
                    description=desc,
                    source_document_id=pay.document_id,
                ),
            )
        )

        for ve in match.verification_events:
            ve_date = ve.created_at.date()
            raw_events.append(
                (
                    ve_date,
                    50,
                    TimelineEventItem(
                        event_type=f"verification_{ve.decision}",
                        event_date=ve_date,
                        description=(
                            f"Payment match ({ref_label}) {ve.decision}"
                            + (f" by {ve.reviewer_name}" if ve.reviewer_name else "")
                            + (f": {ve.notes}" if ve.notes else ".")
                        ),
                        source_document_id=pay.document_id,
                    ),
                )
            )

    # 5b. Invoice adjustments (credit notes, debit notes, write-offs, waivers, recoveries).
    adjustments = db.scalars(
        select(InvoiceAdjustmentRecord).where(
            InvoiceAdjustmentRecord.invoice_record_id == invoice.id
        )
    ).all()
    for adj in adjustments:
        raw_events.append(
            (
                adj.effective_date,
                55,
                TimelineEventItem(
                    event_type=f"adjustment_{adj.adjustment_type}",
                    event_date=adj.effective_date,
                    description=(
                        f"{adj.adjustment_type.replace('_', ' ').title()} of "
                        f"{adj.currency.strip()} {adj.adjustment_amount:,.2f} recorded"
                        + (f" ({adj.reference_number})" if adj.reference_number else "")
                        + f" [{adj.verification_status}]."
                    ),
                    source_document_id=adj.source_document_id or invoice.document_id,
                ),
            )
        )

    # 6. Related discrepancies.
    disc_filters = [Discrepancy.related_record_id == invoice.id]
    if payment_ids:
        disc_filters.append(Discrepancy.related_payment_id.in_(payment_ids))

    discrepancies = db.scalars(
        select(Discrepancy)
        .options(
            selectinload(Discrepancy.related_record),
            selectinload(Discrepancy.related_payment),
        )
        .where(or_(*disc_filters))
    ).all()

    for disc in discrepancies:
        disc_date = disc.created_at.date()
        src_doc_id = None
        if disc.related_payment is not None:
            src_doc_id = disc.related_payment.document_id
        elif disc.related_record is not None:
            src_doc_id = disc.related_record.document_id
        desc_text = disc.description
        if disc.status != "open":
            desc_text = f"{disc.description} [{disc.status}]"
        raw_events.append(
            (
                disc_date,
                60,
                TimelineEventItem(
                    event_type="discrepancy_flagged",
                    event_date=disc_date,
                    description=desc_text,
                    source_document_id=src_doc_id,
                ),
            )
        )

    raw_events.sort(key=lambda item: (item[0], item[1], item[2].description))
    return TransactionTimelineResponse(
        invoice_record_id=invoice.id,
        invoice_number=invoice.record_number,
        events=[item[2] for item in raw_events],
    )
