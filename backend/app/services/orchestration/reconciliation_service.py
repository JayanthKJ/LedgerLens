"""Payment reconciliation, balance calculation, and human verification orchestration."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.exceptions import MatchNotFoundError, RecordNotFoundError, ValidationAppError
from app.models import (
    BankTransaction,
    Discrepancy,
    FinancialRecord,
    PaymentMatch,
    VerificationEvent,
    utc_now,
)
from app.models.enums import MATCH_STATUSES
from app.schemas.reconciliation import (
    InvoiceReconciliationResponse,
    PaymentMatchItem,
    PaymentMatchListResponse,
    ReconciliationRunResponse,
)
from app.schemas.verification import VerificationActionResponse
from app.services.reconciliation import (
    ReconciliationConfig,
    VerificationDecision,
    apply_verification_decision,
    calculate_invoice_balance,
    reconcile_payments,
)

from .mappers import (
    orm_match_to_existing,
    orm_payment_to_normalized,
    orm_record_to_normalized,
)


def run_reconciliation(
    db: Session,
    *,
    invoice_ids: Optional[list[UUID]] = None,
    payment_ids: Optional[list[UUID]] = None,
    settings: Settings,
) -> ReconciliationRunResponse:
    """Run deterministic reconciliation across selected invoices and payments."""
    if invoice_ids is not None and len(invoice_ids) == 0:
        selected_invoices: list[FinancialRecord] = []
    elif invoice_ids is not None:
        unique_inv_ids = list(dict.fromkeys(invoice_ids))
        selected_invoices = list(
            db.scalars(
                select(FinancialRecord)
                .options(
                    selectinload(FinancialRecord.buyer_party),
                    selectinload(FinancialRecord.seller_party),
                    selectinload(FinancialRecord.document),
                )
                .where(FinancialRecord.id.in_(unique_inv_ids))
                .with_for_update()
            ).all()
        )
        found_inv_ids = {inv.id for inv in selected_invoices}
        missing_inv = [str(uid) for uid in unique_inv_ids if uid not in found_inv_ids]
        if missing_inv:
            raise RecordNotFoundError(
                f"Invoice record(s) not found: {', '.join(missing_inv)}."
            )
        non_invoices = [str(inv.id) for inv in selected_invoices if inv.record_type != "invoice"]
        if non_invoices:
            raise ValidationAppError(
                f"Reconciliation invoice_ids must reference invoice records; invalid: {', '.join(non_invoices)}."
            )
    else:
        selected_invoices = list(
            db.scalars(
                select(FinancialRecord)
                .options(
                    selectinload(FinancialRecord.buyer_party),
                    selectinload(FinancialRecord.seller_party),
                    selectinload(FinancialRecord.document),
                )
                .where(FinancialRecord.record_type == "invoice")
                .order_by(FinancialRecord.created_at.asc())
                .with_for_update()
            ).all()
        )

    if payment_ids is not None and len(payment_ids) == 0:
        selected_payments: list[BankTransaction] = []
    elif payment_ids is not None:
        unique_pay_ids = list(dict.fromkeys(payment_ids))
        selected_payments = list(
            db.scalars(
                select(BankTransaction)
                .options(selectinload(BankTransaction.document))
                .where(BankTransaction.id.in_(unique_pay_ids))
                .with_for_update()
            ).all()
        )
        found_pay_ids = {pay.id for pay in selected_payments}
        missing_pay = [str(uid) for uid in unique_pay_ids if uid not in found_pay_ids]
        if missing_pay:
            raise RecordNotFoundError(
                f"Bank transaction(s) not found: {', '.join(missing_pay)}."
            )
    else:
        selected_payments = list(
            db.scalars(
                select(BankTransaction)
                .options(selectinload(BankTransaction.document))
                .order_by(BankTransaction.transaction_date.asc(), BankTransaction.created_at.asc())
                .with_for_update()
            ).all()
        )

    sel_inv_ids = [inv.id for inv in selected_invoices]
    sel_pay_ids = [pay.id for pay in selected_payments]

    existing_match_rows: list[PaymentMatch] = []
    if sel_inv_ids or sel_pay_ids:
        match_filters = []
        if sel_inv_ids:
            match_filters.append(PaymentMatch.invoice_record_id.in_(sel_inv_ids))
        if sel_pay_ids:
            match_filters.append(PaymentMatch.payment_id.in_(sel_pay_ids))
        existing_match_rows = list(
            db.scalars(
                select(PaymentMatch)
                .options(
                    selectinload(PaymentMatch.payment),
                    selectinload(PaymentMatch.invoice_record),
                )
                .where(or_(*match_filters))
                .with_for_update()
            ).all()
        )

    norm_invoices = [orm_record_to_normalized(inv) for inv in selected_invoices]
    norm_payments = [orm_payment_to_normalized(pay) for pay in selected_payments]
    existing_matches = [orm_match_to_existing(m) for m in existing_match_rows]

    run_result = reconcile_payments(
        norm_invoices,
        norm_payments,
        existing_matches=existing_matches,
        config=ReconciliationConfig(
            auto_confirm_exact_reference=settings.auto_confirm_exact_reference
        ),
    )

    existing_by_id = {m.id: m for m in existing_match_rows}
    existing_by_pair = {(m.payment_id, m.invoice_record_id): m for m in existing_match_rows}

    for cand in run_result.matches:
        match_row: Optional[PaymentMatch] = None
        if cand.existing_match_id is not None:
            match_row = existing_by_id.get(cand.existing_match_id)
        if match_row is None:
            match_row = existing_by_pair.get((cand.payment_id, cand.invoice_record_id))

        if match_row is not None:
            if match_row.match_status in {"confirmed", "rejected"}:
                continue
            match_row.allocated_amount = cand.allocated_amount
            match_row.confidence_score = cand.confidence_score
            match_row.match_status = cand.match_status
            match_row.match_reasons = list(cand.match_reasons)
            match_row.updated_at = utc_now()
        else:
            new_match = PaymentMatch(
                payment_id=cand.payment_id,
                invoice_record_id=cand.invoice_record_id,
                allocated_amount=cand.allocated_amount,
                confidence_score=cand.confidence_score,
                match_status=cand.match_status,
                match_reasons=list(cand.match_reasons),
            )
            db.add(new_match)
            existing_by_pair[(cand.payment_id, cand.invoice_record_id)] = new_match

    # Resolve stale unmatched_payment discrepancies for payments matched in this run.
    matched_payment_ids = {cand.payment_id for cand in run_result.matches}
    unmatched_set = set(run_result.unmatched_payment_ids)
    for m in existing_match_rows:
        if m.match_status in {"confirmed", "pending_review"} and m.payment_id not in unmatched_set:
            matched_payment_ids.add(m.payment_id)
    if matched_payment_ids:
        stale_unmatched = db.scalars(
            select(Discrepancy).where(
                Discrepancy.status == "open",
                Discrepancy.discrepancy_type == "unmatched_payment",
                Discrepancy.related_payment_id.in_(list(matched_payment_ids)),
            )
        ).all()
        now = utc_now()
        for disc in stale_unmatched:
            disc.status = "resolved"
            disc.resolved_at = now

    # Persist reconciliation discrepancies idempotently.
    open_discrepancies = db.scalars(
        select(Discrepancy).where(Discrepancy.status == "open")
    ).all()
    open_keys = {
        (d.discrepancy_type, d.related_record_id, d.related_payment_id, d.description)
        for d in open_discrepancies
    }
    for disc in run_result.discrepancies:
        key = (
            disc.discrepancy_type,
            disc.related_record_id,
            disc.related_payment_id,
            disc.description,
        )
        if key not in open_keys:
            db.add(
                Discrepancy(
                    related_record_id=disc.related_record_id,
                    related_payment_id=disc.related_payment_id,
                    discrepancy_type=disc.discrepancy_type,
                    description=disc.description,
                    severity=disc.severity,
                    status="open",
                )
            )
            open_keys.add(key)

    db.commit()

    return ReconciliationRunResponse(
        status="completed",
        matches_created=run_result.matches_created,
        matches_updated=run_result.matches_updated,
        unmatched_payments=run_result.unmatched_payments,
    )


def list_payment_matches(
    db: Session,
    *,
    status_filter: Optional[str] = None,
    invoice_record_id: Optional[UUID] = None,
    payment_id: Optional[UUID] = None,
    limit: int = 50,
    offset: int = 0,
) -> PaymentMatchListResponse:
    """List persisted payment matches with filtering and pagination."""
    if status_filter is not None and status_filter not in MATCH_STATUSES:
        raise ValidationAppError(
            f"Unsupported match status '{status_filter}'. Allowed: {', '.join(MATCH_STATUSES)}."
        )

    filters = []
    if status_filter is not None:
        filters.append(PaymentMatch.match_status == status_filter)
    if invoice_record_id is not None:
        filters.append(PaymentMatch.invoice_record_id == invoice_record_id)
    if payment_id is not None:
        filters.append(PaymentMatch.payment_id == payment_id)

    total = db.scalar(select(func.count(PaymentMatch.id)).where(*filters)) or 0
    rows = db.scalars(
        select(PaymentMatch)
        .options(
            selectinload(PaymentMatch.payment),
            selectinload(PaymentMatch.invoice_record),
        )
        .where(*filters)
        .order_by(PaymentMatch.created_at.asc())
        .offset(offset)
        .limit(limit)
    ).all()

    items: list[PaymentMatchItem] = []
    for m in rows:
        currency = (
            m.payment.currency.strip()
            if m.payment and m.payment.currency
            else (
                m.invoice_record.currency.strip()
                if m.invoice_record and m.invoice_record.currency
                else ""
            )
        )
        items.append(
            PaymentMatchItem(
                id=m.id,
                payment_id=m.payment_id,
                invoice_record_id=m.invoice_record_id,
                allocated_amount=m.allocated_amount,
                currency=currency,
                confidence_score=m.confidence_score,
                match_status=m.match_status,
                match_reasons=list(m.match_reasons or []),
            )
        )

    return PaymentMatchListResponse(matches=items, total=int(total))


def get_invoice_reconciliation_summary(
    db: Session,
    invoice_record_id: UUID,
) -> InvoiceReconciliationResponse:
    """Compute deterministic balance summary for an invoice strictly from PostgreSQL."""
    invoice = db.scalars(
        select(FinancialRecord)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
            selectinload(FinancialRecord.document),
        )
        .where(FinancialRecord.id == invoice_record_id)
    ).first()
    if invoice is None:
        raise RecordNotFoundError("The requested invoice record was not found.")
    if invoice.record_type != "invoice":
        raise ValidationAppError("Balance summary requires an invoice financial record.")

    match_rows = db.scalars(
        select(PaymentMatch)
        .options(selectinload(PaymentMatch.payment))
        .where(PaymentMatch.invoice_record_id == invoice.id)
    ).all()

    norm_invoice = orm_record_to_normalized(invoice)
    existing_matches = [
        orm_match_to_existing(m, currency=norm_invoice.currency) for m in match_rows
    ]
    summary = calculate_invoice_balance(norm_invoice, existing_matches)

    return InvoiceReconciliationResponse(
        invoice_record_id=summary.invoice_record_id,
        invoice_number=summary.invoice_number,
        invoice_amount=summary.invoice_amount,
        confirmed_paid=summary.confirmed_paid,
        pending_payment=summary.pending_payment,
        confirmed_outstanding=summary.confirmed_outstanding,
        projected_outstanding_if_pending_approved=summary.projected_outstanding_if_pending_approved,
        currency=summary.currency,
    )


def verify_payment_match(
    db: Session,
    *,
    match_id: UUID,
    decision: VerificationDecision,
    reviewer_name: Optional[str] = None,
    notes: Optional[str] = None,
) -> VerificationActionResponse:
    """Approve or reject a payment match inside a locked PostgreSQL transaction."""
    target_match = db.scalars(
        select(PaymentMatch).where(PaymentMatch.id == match_id).with_for_update()
    ).first()
    if target_match is None:
        raise MatchNotFoundError()

    payment = db.scalars(
        select(BankTransaction)
        .options(selectinload(BankTransaction.document))
        .where(BankTransaction.id == target_match.payment_id)
        .with_for_update()
    ).first()
    if payment is None:
        raise RecordNotFoundError("Associated bank transaction was not found.")

    invoice = db.scalars(
        select(FinancialRecord)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
            selectinload(FinancialRecord.document),
        )
        .where(FinancialRecord.id == target_match.invoice_record_id)
        .with_for_update()
    ).first()
    if invoice is None:
        raise RecordNotFoundError("Associated invoice record was not found.")

    related_matches = list(
        db.scalars(
            select(PaymentMatch)
            .options(selectinload(PaymentMatch.payment))
            .where(
                or_(
                    PaymentMatch.payment_id == target_match.payment_id,
                    PaymentMatch.invoice_record_id == target_match.invoice_record_id,
                )
            )
            .with_for_update()
        ).all()
    )

    norm_payment = orm_payment_to_normalized(payment)
    norm_invoice = orm_record_to_normalized(invoice)
    existing_all = [orm_match_to_existing(m) for m in related_matches]
    existing_target = next(m for m in existing_all if m.id == target_match.id)

    result = apply_verification_decision(
        existing_target,
        decision,
        payment=norm_payment,
        invoice=norm_invoice,
        all_matches=existing_all,
        reviewer_name=reviewer_name,
        notes=notes,
    )

    if result.changed:
        now = utc_now()
        target_match.match_status = result.updated_match.match_status
        target_match.updated_at = now

        if result.verification_event is not None:
            db.add(
                VerificationEvent(
                    payment_match_id=result.verification_event.payment_match_id,
                    decision=result.verification_event.decision,
                    reviewer_name=result.verification_event.reviewer_name,
                    notes=result.verification_event.notes,
                )
            )

        # Resolve open ambiguity/unmatched discrepancies linked to this verified payment.
        remaining_pending_for_payment = any(
            m.id != target_match.id
            and m.payment_id == target_match.payment_id
            and m.match_status == "pending_review"
            for m in related_matches
        )
        payment_disc_filters = [Discrepancy.related_record_id == target_match.invoice_record_id]
        if not remaining_pending_for_payment:
            payment_disc_filters.append(Discrepancy.related_record_id.is_(None))

        open_payment_discs = db.scalars(
            select(Discrepancy).where(
                Discrepancy.status == "open",
                Discrepancy.related_payment_id == target_match.payment_id,
                Discrepancy.discrepancy_type.in_(["ambiguous_relationship", "unmatched_payment"]),
                or_(*payment_disc_filters),
            )
        ).all()
        for disc in open_payment_discs:
            disc.status = "resolved"
            disc.resolved_at = now

        db.commit()

    return VerificationActionResponse(
        match_id=target_match.id,
        match_status=result.updated_match.match_status,
        invoice_record_id=result.balance_summary.invoice_record_id,
        updated_confirmed_outstanding=result.balance_summary.confirmed_outstanding,
        currency=result.balance_summary.currency,
    )
