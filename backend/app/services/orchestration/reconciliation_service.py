"""Payment reconciliation, balance calculation, adjustments, and human verification orchestration."""

from __future__ import annotations

from decimal import Decimal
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
    InvoiceAdjustmentRecord,
    InvoiceStatusHistoryRecord,
    PaymentEvidenceLink,
    PaymentMatch,
    VerificationEvent,
    utc_now,
)
from app.models.enums import ADJUSTMENT_TYPES, ALLOCATION_METHODS, MATCH_STATUSES
from app.schemas.payments import (
    InvoiceAdjustmentCreateRequest,
    InvoiceAdjustmentItem,
    InvoiceAdjustmentListResponse,
    InvoiceHistoryResponse,
    InvoiceStatusHistoryItem,
    ManualAllocationRequest,
    PaymentAllocationSummary,
    PaymentEventItem,
    PaymentEventListResponse,
    PaymentEvidenceItem,
    SplitAllocationRequest,
    SplitAllocationResponse,
)
from app.schemas.reconciliation import (
    InvoiceReconciliationResponse,
    PaymentMatchItem,
    PaymentMatchListResponse,
    ReconciliationRunResponse,
)
from app.schemas.verification import VerificationActionResponse
from app.services.extraction.schemas import normalize_currency_code
from app.services.reconciliation import (
    InvalidMatchStateError,
    InvoiceBalanceSummary,
    ReconciliationConfig,
    VerificationDecision,
    apply_verification_decision,
    calculate_invoice_balance,
    confirmed_allocated_for_payment,
    reconcile_payments,
    validate_allocation_limits,
)

from .mappers import (
    orm_adjustment_to_input,
    orm_match_to_existing,
    orm_payment_to_normalized,
    orm_record_to_normalized,
)

ZERO = Decimal("0.00")


def _summary_to_response(summary: InvoiceBalanceSummary) -> InvoiceReconciliationResponse:
    return InvoiceReconciliationResponse(
        invoice_record_id=summary.invoice_record_id,
        invoice_number=summary.invoice_number,
        invoice_amount=summary.invoice_amount,
        confirmed_paid=summary.confirmed_paid,
        pending_payment=summary.pending_payment,
        confirmed_outstanding=summary.confirmed_outstanding,
        projected_outstanding_if_pending_approved=summary.projected_outstanding_if_pending_approved,
        currency=summary.currency,
        confirmed_debit_adjustments=summary.confirmed_debit_adjustments,
        confirmed_credit_adjustments=summary.confirmed_credit_adjustments,
        confirmed_write_offs=summary.confirmed_write_offs,
        confirmed_fee_waivers=summary.confirmed_fee_waivers,
        confirmed_fx_rounding=summary.confirmed_fx_rounding,
        confirmed_recoveries=summary.confirmed_recoveries,
        net_payable_amount=summary.net_payable_amount,
        overpayment_amount=summary.overpayment_amount,
        invoice_status=summary.invoice_status,
    )


def _sync_invoice_status(
    db: Session,
    invoice: FinancialRecord,
    matches: list[PaymentMatch],
    adjustments: list[InvoiceAdjustmentRecord],
    *,
    reason: str,
    source_document_id: Optional[UUID] = None,
    allow_overpayment: bool = False,
) -> InvoiceBalanceSummary:
    norm_invoice = orm_record_to_normalized(invoice)
    existing_matches = [orm_match_to_existing(m, currency=norm_invoice.currency) for m in matches]
    existing_adjs = [orm_adjustment_to_input(a) for a in adjustments]
    summary = calculate_invoice_balance(
        norm_invoice,
        existing_matches,
        existing_adjs,
        allow_overpayment=allow_overpayment,
        explicit_status=invoice.record_status,
    )
    if invoice.record_status != summary.invoice_status:
        invoice.record_status = summary.invoice_status
        db.add(
            InvoiceStatusHistoryRecord(
                invoice_record_id=invoice.id,
                source_document_id=source_document_id,
                status=summary.invoice_status,
                effective_at=utc_now(),
                verification_status="verified",
                reason=reason,
            )
        )
    return summary


def run_reconciliation(
    db: Session,
    *,
    invoice_ids: Optional[list[UUID]] = None,
    payment_ids: Optional[list[UUID]] = None,
    settings: Settings,
) -> ReconciliationRunResponse:
    """Run idempotent payment reconciliation across selected invoices and payments."""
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

    adjustment_rows: list[InvoiceAdjustmentRecord] = []
    if sel_inv_ids:
        adjustment_rows = list(
            db.scalars(
                select(InvoiceAdjustmentRecord).where(
                    InvoiceAdjustmentRecord.invoice_record_id.in_(sel_inv_ids)
                )
            ).all()
        )

    norm_invoices = [orm_record_to_normalized(inv) for inv in selected_invoices]
    norm_payments = [orm_payment_to_normalized(pay) for pay in selected_payments]
    existing_matches = [orm_match_to_existing(m) for m in existing_match_rows]
    norm_adjustments = [orm_adjustment_to_input(a) for a in adjustment_rows]

    run_result = reconcile_payments(
        norm_invoices,
        norm_payments,
        existing_matches=existing_matches,
        adjustments=norm_adjustments,
        config=ReconciliationConfig(
            auto_confirm_exact_reference=settings.auto_confirm_exact_reference
        ),
    )

    existing_by_id = {m.id: m for m in existing_match_rows}
    existing_by_pair = {(m.payment_id, m.invoice_record_id): m for m in existing_match_rows}
    inv_by_id = {inv.id: inv for inv in selected_invoices}
    pay_by_id = {p.id: p for p in selected_payments}
    matches_by_inv: dict[UUID, list[PaymentMatch]] = {iid: [] for iid in sel_inv_ids}
    for m in existing_match_rows:
        matches_by_inv.setdefault(m.invoice_record_id, []).append(m)

    now = utc_now()
    touched_confirmed_invoices: set[UUID] = set()

    for cand in run_result.matches:
        match_row: Optional[PaymentMatch] = None
        if cand.existing_match_id is not None:
            match_row = existing_by_id.get(cand.existing_match_id)
        if match_row is None:
            match_row = existing_by_pair.get((cand.payment_id, cand.invoice_record_id))

        if match_row is not None:
            if match_row.match_status in {"confirmed", "rejected", "reversed"}:
                continue
            match_row.allocated_amount = cand.allocated_amount
            match_row.currency = cand.currency
            match_row.confidence_score = cand.confidence_score
            match_row.match_status = cand.match_status
            match_row.allocation_method = cand.allocation_method
            match_row.evidence_reference = cand.evidence_reference
            match_row.is_overpayment = cand.is_overpayment
            match_row.match_reasons = list(cand.match_reasons)
            match_row.verified_at = now if cand.match_status == "confirmed" else None
            match_row.updated_at = now
        else:
            new_match = PaymentMatch(
                payment_id=cand.payment_id,
                invoice_record_id=cand.invoice_record_id,
                allocated_amount=cand.allocated_amount,
                currency=cand.currency,
                confidence_score=cand.confidence_score,
                match_status=cand.match_status,
                allocation_method=cand.allocation_method,
                evidence_reference=cand.evidence_reference,
                is_overpayment=cand.is_overpayment,
                verified_at=now if cand.match_status == "confirmed" else None,
                match_reasons=list(cand.match_reasons),
            )
            db.add(new_match)
            existing_by_pair[(cand.payment_id, cand.invoice_record_id)] = new_match
            matches_by_inv.setdefault(cand.invoice_record_id, []).append(new_match)

        if cand.match_status == "confirmed":
            touched_confirmed_invoices.add(cand.invoice_record_id)
            pay_row = pay_by_id.get(cand.payment_id)
            if pay_row is not None:
                pay_row.verification_status = "confirmed"

    db.flush()
    for inv_id in touched_confirmed_invoices:
        inv_row = inv_by_id.get(inv_id)
        if inv_row is not None and inv_row.total_amount is not None and inv_row.currency is not None:
            inv_adjs = [a for a in adjustment_rows if a.invoice_record_id == inv_id]
            _sync_invoice_status(
                db,
                inv_row,
                matches_by_inv.get(inv_id, []),
                inv_adjs,
                reason="Confirmed payment allocation recorded during reconciliation run.",
            )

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
        for disc in stale_unmatched:
            disc.status = "resolved"
            disc.resolved_at = now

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
            m.currency.strip()
            if m.currency
            else (
                m.payment.currency.strip()
                if m.payment and m.payment.currency
                else (
                    m.invoice_record.currency.strip()
                    if m.invoice_record and m.invoice_record.currency
                    else ""
                )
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
                allocation_method=m.allocation_method,
                evidence_reference=m.evidence_reference,
                is_overpayment=bool(m.is_overpayment),
                verified_at=m.verified_at,
                reversed_at=m.reversed_at,
                reversal_reason=m.reversal_reason,
                match_reasons=list(m.match_reasons or []),
            )
        )

    return PaymentMatchListResponse(matches=items, total=int(total))


def get_invoice_reconciliation_summary(
    db: Session,
    invoice_record_id: UUID,
) -> InvoiceReconciliationResponse:
    """Compute authoritative deterministic balance summary for an invoice strictly from PostgreSQL."""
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

    match_rows = list(
        db.scalars(
            select(PaymentMatch)
            .options(selectinload(PaymentMatch.payment))
            .where(PaymentMatch.invoice_record_id == invoice.id)
        ).all()
    )
    adj_rows = list(
        db.scalars(
            select(InvoiceAdjustmentRecord).where(
                InvoiceAdjustmentRecord.invoice_record_id == invoice.id
            )
        ).all()
    )

    norm_invoice = orm_record_to_normalized(invoice)
    existing_matches = [
        orm_match_to_existing(m, currency=norm_invoice.currency) for m in match_rows
    ]
    existing_adjs = [orm_adjustment_to_input(a) for a in adj_rows]
    summary = calculate_invoice_balance(
        norm_invoice,
        existing_matches,
        existing_adjs,
        explicit_status=invoice.record_status,
    )
    return _summary_to_response(summary)


def verify_payment_match(
    db: Session,
    *,
    match_id: UUID,
    decision: VerificationDecision,
    reviewer_name: Optional[str] = None,
    notes: Optional[str] = None,
    allow_overpayment: bool = False,
) -> VerificationActionResponse:
    """Approve, reject, or reverse a payment match inside a locked PostgreSQL transaction."""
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
    inv_adjustments = list(
        db.scalars(
            select(InvoiceAdjustmentRecord).where(
                InvoiceAdjustmentRecord.invoice_record_id == invoice.id
            )
        ).all()
    )

    norm_payment = orm_payment_to_normalized(payment)
    norm_invoice = orm_record_to_normalized(invoice)
    existing_all = [orm_match_to_existing(m) for m in related_matches]
    existing_target = next(m for m in existing_all if m.id == target_match.id)
    existing_adjs = [orm_adjustment_to_input(a) for a in inv_adjustments]

    result = apply_verification_decision(
        existing_target,
        decision,
        payment=norm_payment,
        invoice=norm_invoice,
        all_matches=existing_all,
        adjustments=existing_adjs,
        reviewer_name=reviewer_name,
        notes=notes,
        allow_overpayment=allow_overpayment,
    )

    if result.changed:
        now = utc_now()
        target_match.match_status = result.updated_match.match_status
        target_match.verified_at = result.updated_match.verified_at
        target_match.reversed_at = result.updated_match.reversed_at
        target_match.reversal_reason = result.updated_match.reversal_reason
        target_match.is_overpayment = result.updated_match.is_overpayment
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

        if result.updated_match.match_status == "confirmed":
            payment.verification_status = "confirmed"
        elif result.updated_match.match_status == "reversed":
            other_confirmed = any(
                m.id != target_match.id
                and m.payment_id == target_match.payment_id
                and m.match_status == "confirmed"
                for m in related_matches
            )
            if not other_confirmed:
                payment.verification_status = (
                    "pending_review" if payment.event_role == "receipt_evidence" else "verified"
                )

        inv_only_matches = [m for m in related_matches if m.invoice_record_id == invoice.id]
        _sync_invoice_status(
            db,
            invoice,
            inv_only_matches,
            inv_adjustments,
            reason=f"Payment match {target_match.id} {decision}.",
            allow_overpayment=allow_overpayment,
        )

        # Resolve open ambiguity/unmatched discrepancies only appropriately:
        # - On approval: resolve matched ambiguous_relationship / unmatched_payment.
        # - On rejection: resolve pair-specific ambiguity, and open unmatched_payment if payment is now unallocated.
        if decision == "approved":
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
        elif decision == "rejected":
            open_pair_discs = db.scalars(
                select(Discrepancy).where(
                    Discrepancy.status == "open",
                    Discrepancy.related_payment_id == target_match.payment_id,
                    Discrepancy.related_record_id == target_match.invoice_record_id,
                    Discrepancy.discrepancy_type == "ambiguous_relationship",
                )
            ).all()
            for disc in open_pair_discs:
                disc.status = "resolved"
                disc.resolved_at = now

            has_other_active = any(
                m.id != target_match.id
                and m.payment_id == target_match.payment_id
                and m.match_status in {"confirmed", "pending_review"}
                for m in related_matches
            )
            if not has_other_active and payment.direction == "credit":
                existing_unmatched = db.scalars(
                    select(Discrepancy).where(
                        Discrepancy.status == "open",
                        Discrepancy.related_payment_id == target_match.payment_id,
                        Discrepancy.discrepancy_type == "unmatched_payment",
                    )
                ).first()
                if existing_unmatched is None:
                    db.add(
                        Discrepancy(
                            related_record_id=None,
                            related_payment_id=target_match.payment_id,
                            discrepancy_type="unmatched_payment",
                            description=(
                                f"Candidate match for payment {payment.external_reference or payment.id} "
                                "was rejected; funds remain unallocated."
                            ),
                            severity="medium",
                            status="open",
                        )
                    )

        db.commit()

    return VerificationActionResponse(
        match_id=target_match.id,
        match_status=result.updated_match.match_status,
        invoice_record_id=result.balance_summary.invoice_record_id,
        updated_confirmed_outstanding=result.balance_summary.confirmed_outstanding,
        currency=result.balance_summary.currency,
    )


def _persist_manual_allocation_leg(
    db: Session,
    *,
    payment: BankTransaction,
    invoice: FinancialRecord,
    allocated_amount: Decimal,
    allocation_method: str,
    target_status: str,
    allow_overpayment: bool,
    reviewer_name: Optional[str],
    notes: Optional[str],
    related_matches: list[PaymentMatch],
    inv_adjustments: list[InvoiceAdjustmentRecord],
    now,
) -> VerificationActionResponse:
    """Validate caps, upsert match leg, record audit history if confirmed, and return summary."""
    existing_pair = next(
        (m for m in related_matches if m.payment_id == payment.id and m.invoice_record_id == invoice.id),
        None,
    )
    if existing_pair is not None and existing_pair.match_status == "confirmed":
        raise InvalidMatchStateError(
            f"An active confirmed allocation already exists for payment {payment.id} and invoice {invoice.id}."
        )

    norm_payment = orm_payment_to_normalized(payment)
    norm_invoice = orm_record_to_normalized(invoice)
    existing_all = [orm_match_to_existing(m) for m in related_matches]
    existing_adjs = [orm_adjustment_to_input(a) for a in inv_adjustments]

    alloc_amt = allocated_amount.quantize(Decimal("0.01"))
    validate_allocation_limits(
        payment=norm_payment,
        invoice=norm_invoice,
        allocated_amount=alloc_amt,
        existing_matches=existing_all,
        adjustments=existing_adjs,
        exclude_match_id=existing_pair.id if existing_pair else None,
        allow_overpayment=allow_overpayment,
    )

    is_confirm = target_status == "confirmed"
    reason_msg = notes or f"Manual allocation ({allocation_method})"
    if existing_pair is not None:
        match_row = existing_pair
        match_row.allocated_amount = alloc_amt
        match_row.currency = norm_invoice.currency
        match_row.confidence_score = Decimal("1.0000") if is_confirm else Decimal("0.9000")
        match_row.match_status = target_status
        match_row.allocation_method = allocation_method
        match_row.evidence_reference = reason_msg
        match_row.verified_at = now if is_confirm else None
        match_row.reversed_at = None
        match_row.reversal_reason = None
        match_row.is_overpayment = allow_overpayment
        match_row.match_reasons = [reason_msg]
        match_row.updated_at = now
    else:
        match_row = PaymentMatch(
            payment_id=payment.id,
            invoice_record_id=invoice.id,
            allocated_amount=alloc_amt,
            currency=norm_invoice.currency,
            confidence_score=Decimal("1.0000") if is_confirm else Decimal("0.9000"),
            match_status=target_status,
            allocation_method=allocation_method,
            evidence_reference=reason_msg,
            verified_at=now if is_confirm else None,
            is_overpayment=allow_overpayment,
            match_reasons=[reason_msg],
        )
        db.add(match_row)
        db.flush()
        related_matches.append(match_row)

    inv_only_matches = [m for m in related_matches if m.invoice_record_id == invoice.id]
    if is_confirm:
        payment.verification_status = "confirmed"
        db.add(
            VerificationEvent(
                payment_match_id=match_row.id,
                decision="approved",
                reviewer_name=reviewer_name,
                notes=reason_msg,
            )
        )
        summary = _sync_invoice_status(
            db,
            invoice,
            inv_only_matches,
            inv_adjustments,
            reason=reason_msg,
            allow_overpayment=allow_overpayment,
        )
        open_discs = db.scalars(
            select(Discrepancy).where(
                Discrepancy.status == "open",
                Discrepancy.related_payment_id == payment.id,
                Discrepancy.discrepancy_type.in_(["unmatched_payment", "ambiguous_relationship"]),
            )
        ).all()
        for disc in open_discs:
            disc.status = "resolved"
            disc.resolved_at = now
    else:
        has_overpay = allow_overpayment or any(
            m.match_status == "confirmed" and m.is_overpayment for m in inv_only_matches
        )
        summary = calculate_invoice_balance(
            norm_invoice,
            [orm_match_to_existing(m, currency=norm_invoice.currency) for m in inv_only_matches],
            existing_adjs,
            allow_overpayment=has_overpay,
            explicit_status=invoice.record_status,
        )

    return VerificationActionResponse(
        match_id=match_row.id,
        match_status=match_row.match_status,
        invoice_record_id=summary.invoice_record_id,
        updated_confirmed_outstanding=summary.confirmed_outstanding,
        currency=summary.currency,
    )


def create_manual_allocation(
    db: Session,
    req: ManualAllocationRequest,
) -> VerificationActionResponse:
    """Manually allocate (confirmed or pending_review) a partial, split, or flagged-overpayment allocation."""
    if req.allocation_method not in ALLOCATION_METHODS:
        raise ValidationAppError(f"Unsupported allocation_method '{req.allocation_method}'.")

    payment = db.scalars(
        select(BankTransaction)
        .options(selectinload(BankTransaction.document))
        .where(BankTransaction.id == req.payment_id)
        .with_for_update()
    ).first()
    if payment is None:
        raise RecordNotFoundError("Bank transaction was not found.")

    invoice = db.scalars(
        select(FinancialRecord)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
            selectinload(FinancialRecord.document),
        )
        .where(FinancialRecord.id == req.invoice_record_id)
        .with_for_update()
    ).first()
    if invoice is None:
        raise RecordNotFoundError("Invoice record was not found.")

    related_matches = list(
        db.scalars(
            select(PaymentMatch)
            .options(selectinload(PaymentMatch.payment))
            .where(
                or_(
                    PaymentMatch.payment_id == req.payment_id,
                    PaymentMatch.invoice_record_id == req.invoice_record_id,
                )
            )
            .with_for_update()
        ).all()
    )
    inv_adjustments = list(
        db.scalars(
            select(InvoiceAdjustmentRecord).where(
                InvoiceAdjustmentRecord.invoice_record_id == invoice.id
            )
        ).all()
    )

    now = utc_now()
    resp = _persist_manual_allocation_leg(
        db,
        payment=payment,
        invoice=invoice,
        allocated_amount=req.allocated_amount,
        allocation_method=req.allocation_method,
        target_status=req.match_status,
        allow_overpayment=req.allow_overpayment,
        reviewer_name=req.reviewer_name,
        notes=req.notes,
        related_matches=related_matches,
        inv_adjustments=inv_adjustments,
        now=now,
    )
    db.commit()
    return resp


def create_split_allocations(
    db: Session,
    payment_id: UUID,
    req: SplitAllocationRequest,
) -> SplitAllocationResponse:
    """Atomically allocate one payment across multiple invoices inside a single locked transaction."""
    if req.allocation_method not in ALLOCATION_METHODS:
        raise ValidationAppError(f"Unsupported allocation_method '{req.allocation_method}'.")

    target_inv_ids = [leg.invoice_record_id for leg in req.allocations]
    if len(set(target_inv_ids)) != len(target_inv_ids):
        raise ValidationAppError("Split allocation cannot contain duplicate invoice_record_id entries.")

    payment = db.scalars(
        select(BankTransaction)
        .options(selectinload(BankTransaction.document))
        .where(BankTransaction.id == payment_id)
        .with_for_update()
    ).first()
    if payment is None:
        raise RecordNotFoundError("Bank transaction was not found.")

    invoices = list(
        db.scalars(
            select(FinancialRecord)
            .options(
                selectinload(FinancialRecord.buyer_party),
                selectinload(FinancialRecord.seller_party),
                selectinload(FinancialRecord.document),
            )
            .where(FinancialRecord.id.in_(target_inv_ids))
            .with_for_update()
        ).all()
    )
    inv_by_id = {inv.id: inv for inv in invoices}
    missing = [str(uid) for uid in target_inv_ids if uid not in inv_by_id]
    if missing:
        raise RecordNotFoundError(f"Invoice record(s) not found: {', '.join(missing)}.")

    related_matches = list(
        db.scalars(
            select(PaymentMatch)
            .options(selectinload(PaymentMatch.payment))
            .where(
                or_(
                    PaymentMatch.payment_id == payment_id,
                    PaymentMatch.invoice_record_id.in_(target_inv_ids),
                )
            )
            .with_for_update()
        ).all()
    )
    all_adjs = list(
        db.scalars(
            select(InvoiceAdjustmentRecord).where(
                InvoiceAdjustmentRecord.invoice_record_id.in_(target_inv_ids)
            )
        ).all()
    )
    adjs_by_inv: dict[UUID, list[InvoiceAdjustmentRecord]] = {uid: [] for uid in target_inv_ids}
    for adj in all_adjs:
        adjs_by_inv.setdefault(adj.invoice_record_id, []).append(adj)

    # For pending_review split drafts, also verify combined proposed + confirmed never exceeds payment amount.
    if req.match_status == "pending_review":
        curr_pay_used = confirmed_allocated_for_payment(
            payment.id,
            [orm_match_to_existing(m) for m in related_matches],
        )
        proposed_sum = sum((leg.allocated_amount.quantize(Decimal("0.01")) for leg in req.allocations), ZERO)
        if (curr_pay_used + proposed_sum).quantize(Decimal("0.01")) > payment.amount.quantize(Decimal("0.01")):
            from app.services.reconciliation import AllocationLimitExceededError

            raise AllocationLimitExceededError(
                f"Combined split allocations ({proposed_sum}) plus already confirmed ({curr_pay_used}) "
                f"exceed payment amount ({payment.amount})."
            )

    now = utc_now()
    leg_responses: list[VerificationActionResponse] = []
    for leg in req.allocations:
        inv = inv_by_id[leg.invoice_record_id]
        leg_resp = _persist_manual_allocation_leg(
            db,
            payment=payment,
            invoice=inv,
            allocated_amount=leg.allocated_amount,
            allocation_method=req.allocation_method,
            target_status=req.match_status,
            allow_overpayment=leg.allow_overpayment,
            reviewer_name=req.reviewer_name,
            notes=req.notes,
            related_matches=related_matches,
            inv_adjustments=adjs_by_inv.get(inv.id, []),
            now=now,
        )
        leg_responses.append(leg_resp)

    db.commit()

    pay_curr = payment.currency.strip()
    confirmed_pay = confirmed_allocated_for_payment(
        payment.id,
        [orm_match_to_existing(m, currency=pay_curr) for m in related_matches if m.payment_id == payment.id],
    )
    unallocated_pay = max(ZERO, (payment.amount - confirmed_pay).quantize(Decimal("0.01")))
    return SplitAllocationResponse(
        payment_id=payment.id,
        match_status=req.match_status,
        allocations=leg_responses,
        payment_allocated_amount=confirmed_pay,
        payment_unallocated_amount=unallocated_pay,
        currency=pay_curr,
    )


def _payment_orm_to_event_item(tx: BankTransaction) -> PaymentEventItem:
    curr = tx.currency.strip()
    existing_matches = [orm_match_to_existing(m, currency=curr) for m in tx.payment_matches]
    allocated = confirmed_allocated_for_payment(tx.id, existing_matches)
    unallocated = (tx.amount - allocated).quantize(Decimal("0.01"))
    if unallocated < ZERO:
        unallocated = ZERO

    alloc_items = [
        PaymentAllocationSummary(
            match_id=m.id,
            invoice_record_id=m.invoice_record_id,
            invoice_number=m.invoice_record.record_number if m.invoice_record else None,
            allocated_amount=m.allocated_amount,
            currency=(m.currency or curr).strip(),
            match_status=m.match_status,
            allocation_method=m.allocation_method,
            evidence_reference=m.evidence_reference,
            is_overpayment=bool(m.is_overpayment),
            verified_at=m.verified_at,
            reversed_at=m.reversed_at,
            reversal_reason=m.reversal_reason,
        )
        for m in sorted(tx.payment_matches, key=lambda item: item.created_at)
    ]

    ev_items = [
        PaymentEvidenceItem(
            id=ev.id,
            supporting_document_id=ev.supporting_document_id,
            file_name=ev.supporting_document.original_filename if ev.supporting_document else None,
            document_type=ev.supporting_document.document_type if ev.supporting_document else None,
            evidence_type=ev.evidence_type,
            external_reference=ev.external_reference,
            reported_amount=ev.reported_amount,
            currency=ev.currency.strip() if ev.currency else None,
            transaction_date=ev.transaction_date,
            notes=ev.notes,
            created_at=ev.created_at,
        )
        for ev in sorted(tx.evidence_links, key=lambda item: item.created_at)
    ]

    return PaymentEventItem(
        id=tx.id,
        payment_id=tx.id,
        document_id=tx.document_id,
        source_file_name=tx.document.original_filename if tx.document else None,
        external_reference=tx.external_reference,
        transaction_date=tx.transaction_date,
        amount=tx.amount,
        allocated_amount=allocated,
        unallocated_amount=unallocated,
        currency=curr,
        direction=tx.direction,
        sender_name=tx.sender_name,
        receiver_name=tx.receiver_name,
        reference_text=tx.reference_text,
        source_row_number=tx.source_row_number,
        payment_method=tx.payment_method,
        verification_status=tx.verification_status,
        event_role=tx.event_role,
        is_duplicate=bool(tx.is_duplicate),
        duplicate_of_payment_id=tx.duplicate_of_payment_id,
        allocations=alloc_items,
        evidence_links=ev_items,
        created_at=tx.created_at,
    )


def list_payment_events(
    db: Session,
    *,
    event_role: Optional[str] = None,
    unmatched_only: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> PaymentEventListResponse:
    """List persisted payment events with allocations and supporting document evidence."""
    filters = []
    if event_role is not None:
        filters.append(BankTransaction.event_role == event_role)

    rows = list(
        db.scalars(
            select(BankTransaction)
            .options(
                selectinload(BankTransaction.document),
                selectinload(BankTransaction.payment_matches).selectinload(PaymentMatch.invoice_record),
                selectinload(BankTransaction.evidence_links).selectinload(PaymentEvidenceLink.supporting_document),
            )
            .where(*filters)
            .order_by(BankTransaction.transaction_date.asc(), BankTransaction.created_at.asc())
        ).all()
    )
    items = [_payment_orm_to_event_item(row) for row in rows]
    if unmatched_only:
        items = [it for it in items if it.unallocated_amount > ZERO]

    total = len(items)
    sliced = items[offset : offset + limit]
    return PaymentEventListResponse(payments=sliced, total=total)


def get_payment_event_detail(db: Session, payment_id: UUID) -> PaymentEventItem:
    """Retrieve a single payment event with allocations and supporting document evidence."""
    row = db.scalars(
        select(BankTransaction)
        .options(
            selectinload(BankTransaction.document),
            selectinload(BankTransaction.payment_matches).selectinload(PaymentMatch.invoice_record),
            selectinload(BankTransaction.evidence_links).selectinload(PaymentEvidenceLink.supporting_document),
        )
        .where(BankTransaction.id == payment_id)
    ).first()
    if row is None:
        raise RecordNotFoundError("The requested payment event was not found.")
    return _payment_orm_to_event_item(row)


def add_invoice_adjustment(
    db: Session,
    invoice_record_id: UUID,
    req: InvoiceAdjustmentCreateRequest,
) -> InvoiceReconciliationResponse:
    """Persist an adjustment (credit note, debit note, write-off, waiver, recovery) and recalculate balance."""
    if req.adjustment_type not in ADJUSTMENT_TYPES:
        raise ValidationAppError(f"Unsupported adjustment_type '{req.adjustment_type}'.")

    invoice = db.scalars(
        select(FinancialRecord)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
            selectinload(FinancialRecord.document),
        )
        .where(FinancialRecord.id == invoice_record_id)
        .with_for_update()
    ).first()
    if invoice is None:
        raise RecordNotFoundError("The requested invoice record was not found.")
    if invoice.record_type != "invoice":
        raise ValidationAppError("Adjustments can only be applied to invoice records.")

    try:
        curr = normalize_currency_code(req.currency)
    except ValueError as exc:
        raise ValidationAppError(str(exc)) from exc
    if curr is None:
        raise ValidationAppError("Adjustment currency must be a valid 3-letter ISO code.")
    if invoice.currency and invoice.currency.strip().upper() != curr:
        raise ValidationAppError(
            f"Currency mismatch between adjustment ({curr}) and invoice ({invoice.currency.strip()})."
        )

    matches = list(
        db.scalars(
            select(PaymentMatch)
            .options(selectinload(PaymentMatch.payment))
            .where(PaymentMatch.invoice_record_id == invoice.id)
            .with_for_update()
        ).all()
    )
    adjustments = list(
        db.scalars(
            select(InvoiceAdjustmentRecord)
            .where(InvoiceAdjustmentRecord.invoice_record_id == invoice.id)
            .with_for_update()
        ).all()
    )

    new_adj = InvoiceAdjustmentRecord(
        invoice_record_id=invoice.id,
        source_document_id=req.source_document_id,
        adjustment_type=req.adjustment_type,
        adjustment_amount=req.adjustment_amount.quantize(Decimal("0.01")),
        currency=curr,
        effective_date=req.effective_date,
        verification_status=req.verification_status,
        reference_number=req.reference_number,
        notes=req.notes,
    )
    db.add(new_adj)
    db.flush()
    adjustments.append(new_adj)

    summary = _sync_invoice_status(
        db,
        invoice,
        matches,
        adjustments,
        reason=f"{req.adjustment_type} ({curr} {new_adj.adjustment_amount}) applied.",
        source_document_id=req.source_document_id,
    )
    db.commit()
    return _summary_to_response(summary)


def list_invoice_adjustments(db: Session, invoice_record_id: UUID) -> InvoiceAdjustmentListResponse:
    """List adjustments applied to an invoice."""
    invoice = db.get(FinancialRecord, invoice_record_id)
    if invoice is None:
        raise RecordNotFoundError("The requested invoice record was not found.")
    rows = list(
        db.scalars(
            select(InvoiceAdjustmentRecord)
            .where(InvoiceAdjustmentRecord.invoice_record_id == invoice_record_id)
            .order_by(InvoiceAdjustmentRecord.effective_date.asc(), InvoiceAdjustmentRecord.created_at.asc())
        ).all()
    )
    return InvoiceAdjustmentListResponse(
        invoice_record_id=invoice_record_id,
        adjustments=[
            InvoiceAdjustmentItem(
                id=a.id,
                invoice_record_id=a.invoice_record_id,
                source_document_id=a.source_document_id,
                adjustment_type=a.adjustment_type,
                adjustment_amount=a.adjustment_amount,
                currency=a.currency.strip(),
                effective_date=a.effective_date,
                verification_status=a.verification_status,
                reference_number=a.reference_number,
                notes=a.notes,
                created_at=a.created_at,
            )
            for a in rows
        ],
        total=len(rows),
    )


def get_invoice_history(db: Session, invoice_record_id: UUID) -> InvoiceHistoryResponse:
    """Return authoritative balance summary, payment allocations, adjustments, and status history."""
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
        raise ValidationAppError("History requires an invoice financial record.")

    match_rows = list(
        db.scalars(
            select(PaymentMatch)
            .options(selectinload(PaymentMatch.payment))
            .where(PaymentMatch.invoice_record_id == invoice.id)
            .order_by(PaymentMatch.created_at.asc())
        ).all()
    )
    adj_rows = list(
        db.scalars(
            select(InvoiceAdjustmentRecord)
            .where(InvoiceAdjustmentRecord.invoice_record_id == invoice.id)
            .order_by(InvoiceAdjustmentRecord.effective_date.asc(), InvoiceAdjustmentRecord.created_at.asc())
        ).all()
    )
    st_rows = list(
        db.scalars(
            select(InvoiceStatusHistoryRecord)
            .where(InvoiceStatusHistoryRecord.invoice_record_id == invoice.id)
            .order_by(InvoiceStatusHistoryRecord.effective_at.asc(), InvoiceStatusHistoryRecord.created_at.asc())
        ).all()
    )

    norm_invoice = orm_record_to_normalized(invoice)
    curr = norm_invoice.currency or ""
    summary = calculate_invoice_balance(
        norm_invoice,
        [orm_match_to_existing(m, currency=curr or None) for m in match_rows],
        [orm_adjustment_to_input(a) for a in adj_rows],
        explicit_status=invoice.record_status,
    )

    allocs = [
        PaymentAllocationSummary(
            match_id=m.id,
            invoice_record_id=m.invoice_record_id,
            invoice_number=invoice.record_number,
            allocated_amount=m.allocated_amount,
            currency=(m.currency or (m.payment.currency if m.payment else curr)).strip(),
            match_status=m.match_status,
            allocation_method=m.allocation_method,
            evidence_reference=m.evidence_reference,
            is_overpayment=bool(m.is_overpayment),
            verified_at=m.verified_at,
            reversed_at=m.reversed_at,
            reversal_reason=m.reversal_reason,
        )
        for m in match_rows
    ]
    adjs = [
        InvoiceAdjustmentItem(
            id=a.id,
            invoice_record_id=a.invoice_record_id,
            source_document_id=a.source_document_id,
            adjustment_type=a.adjustment_type,
            adjustment_amount=a.adjustment_amount,
            currency=a.currency.strip(),
            effective_date=a.effective_date,
            verification_status=a.verification_status,
            reference_number=a.reference_number,
            notes=a.notes,
            created_at=a.created_at,
        )
        for a in adj_rows
    ]
    history = [
        InvoiceStatusHistoryItem(
            id=s.id,
            invoice_record_id=s.invoice_record_id,
            source_document_id=s.source_document_id,
            status=s.status,
            effective_at=s.effective_at,
            verification_status=s.verification_status,
            reason=s.reason,
            created_at=s.created_at,
        )
        for s in st_rows
    ]

    return InvoiceHistoryResponse(
        balance_summary=_summary_to_response(summary),
        allocations=allocs,
        adjustments=adjs,
        status_history=history,
    )
