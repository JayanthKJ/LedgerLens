"""Phase 2.4.1 strictly causal point-in-time receivables snapshot builder."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Discrepancy,
    FinancialRecord,
    InvoiceAdjustmentRecord,
    InvoiceStatusHistoryRecord,
    PaymentMatch,
)
from app.services.extraction.schemas import normalize_currency_code
from app.services.orchestration.mappers import (
    orm_adjustment_to_input,
    orm_match_to_existing,
    orm_record_to_normalized,
)
from app.services.reconciliation import (
    ReconciliationError,
    calculate_invoice_balance,
)
from app.services.reconciliation.schemas import ExistingPaymentMatch, InvoiceAdjustmentInput

from .schemas import ForecastingInvoiceRecord

ZERO = Decimal("0.00")


class PointInTimeInvoiceState(BaseModel):
    """Immutable snapshot of a single invoice and its causal financial state at ``snapshot_as_of``."""

    model_config = ConfigDict(frozen=True)

    invoice_record_id: UUID
    invoice_number: Optional[str] = None
    customer_party_id: Optional[UUID] = None
    customer_name: str
    seller_name: str
    snapshot_as_of: date
    currency: Optional[str] = None
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    invoice_age_days: Optional[int] = None
    days_past_due: Optional[int] = None
    is_eligible: bool
    exclusion_reason: Optional[str] = None
    original_amount: Optional[Decimal] = None
    net_collectible_amount: Optional[Decimal] = None
    confirmed_paid: Decimal = ZERO
    pending_payment: Decimal = ZERO
    confirmed_outstanding: Decimal = ZERO
    overpayment_amount: Decimal = ZERO
    invoice_status_at_cutoff: str = "issued"
    customer_prior_cleared_count: int = 0
    customer_prior_open_count: int = 0
    partial_payment_count: int = 0
    write_off_recovery_state: str = "none"
    adjustment_summary: dict[str, str] = Field(default_factory=dict)
    feature_metadata: dict[str, Any] = Field(default_factory=dict)
    cleared_date_as_of: Optional[date] = None


class PointInTimePortfolioSnapshot(BaseModel):
    """Complete causal receivables portfolio snapshot reconstructed at ``snapshot_as_of``."""

    model_config = ConfigDict(frozen=True)

    snapshot_as_of: date
    eligible_invoices: tuple[PointInTimeInvoiceState, ...]
    excluded_invoices: tuple[PointInTimeInvoiceState, ...]
    all_invoices: tuple[PointInTimeInvoiceState, ...]
    timing_history_records: tuple[ForecastingInvoiceRecord, ...]
    exclusion_counts: dict[str, int]
    currencies_present: tuple[str, ...]


def _effective_issue_date(
    issue_dt: Optional[date], created_at: datetime
) -> tuple[date, bool]:
    if issue_dt is not None:
        return issue_dt, False
    return created_at.date(), True


def _parse_iso_date(raw: Any) -> Optional[date]:
    if raw is None:
        return None
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    txt = str(raw).strip()
    if not txt:
        return None
    try:
        return datetime.fromisoformat(txt.replace("Z", "+00:00")).date()
    except ValueError:
        return date.fromisoformat(txt[:10])


def _reconstruct_normalized_record_as_of(
    inv: FinancialRecord,
    snapshot_as_of: date,
) -> tuple[Any, bool, Optional[UUID]]:
    """Reconstruct record fields at ``snapshot_as_of`` using ``extraction_data['corrections']`` when present."""
    norm = orm_record_to_normalized(inv)
    raw_extra = dict(inv.extraction_data or {})
    corrections = raw_extra.get("corrections")
    if not isinstance(corrections, list) or not corrections:
        return norm, False, inv.buyer_party_id

    future_entries: list[tuple[datetime, dict[str, Any]]] = []
    for entry in corrections:
        if not isinstance(entry, dict) or not entry.get("corrected_at"):
            continue
        try:
            corr_dt = datetime.fromisoformat(str(entry["corrected_at"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if corr_dt.date() > snapshot_as_of:
            future_entries.append((corr_dt, entry))

    if not future_entries:
        return norm, False, inv.buyer_party_id

    future_entries.sort(key=lambda item: item[0], reverse=True)
    patch: dict[str, Any] = {}
    rolled_back_fields: set[str] = set()
    for _, entry in future_entries:
        changes = entry.get("changes") or {}
        if not isinstance(changes, dict):
            continue
        for field, delta in changes.items():
            if not isinstance(delta, dict) or "before" not in delta:
                continue
            before = delta["before"]
            if field in {"issue_date", "due_date"}:
                patch[field] = _parse_iso_date(before)
            elif field == "total_amount":
                try:
                    patch[field] = Decimal(str(before)) if before is not None else None
                except (InvalidOperation, ValueError):
                    continue
            elif field in {"record_number", "currency", "buyer_name", "seller_name"}:
                patch[field] = str(before) if before is not None else None
            rolled_back_fields.add(field)

    if not rolled_back_fields:
        return norm, False, inv.buyer_party_id

    eff_buyer_party_id = None if "buyer_name" in rolled_back_fields else inv.buyer_party_id
    return norm.model_copy(update=patch), True, eff_buyer_party_id


def _reconstruct_match_as_of(
    match: PaymentMatch,
    *,
    snapshot_as_of: date,
) -> Optional[tuple[ExistingPaymentMatch, date]]:
    """Return point-in-time match status & effective payment date if visible on/before ``snapshot_as_of``."""
    pay = match.payment
    event_dt = pay.transaction_date if (pay is not None and pay.transaction_date is not None) else match.created_at.date()
    if event_dt > snapshot_as_of:
        return None

    # Replay verification_events up to snapshot_as_of when present to avoid future state leakage
    events_to_cutoff = [
        ev for ev in (match.verification_events or []) if ev.created_at.date() <= snapshot_as_of
    ]
    events_to_cutoff.sort(key=lambda e: e.created_at)

    eff_status: Optional[str] = None
    if events_to_cutoff:
        last_dec = events_to_cutoff[-1].decision
        eff_status = {"approved": "confirmed", "rejected": "rejected", "reversed": "reversed"}.get(last_dec)
    else:
        # Handle auto-confirmed or direct-seeded matches lacking VerificationEvent rows
        has_future_events = any(
            ev.created_at.date() > snapshot_as_of for ev in (match.verification_events or [])
        )
        if match.verified_at is not None and match.verified_at.date() <= snapshot_as_of:
            if match.reversed_at is not None and match.reversed_at.date() <= snapshot_as_of:
                eff_status = "reversed"
            else:
                eff_status = "confirmed"
        elif match.created_at.date() <= snapshot_as_of:
            if has_future_events and match.match_status != "confirmed":
                eff_status = "pending_review"
            elif match.verified_at is not None and match.verified_at.date() > snapshot_as_of:
                eff_status = "pending_review"
            elif match.match_status == "confirmed" and match.verified_at is None:
                eff_status = "confirmed"
            elif match.match_status == "reversed":
                if match.reversed_at is not None and match.reversed_at.date() > snapshot_as_of:
                    eff_status = "confirmed"
                else:
                    eff_status = "reversed"
            elif match.match_status in {"pending_review", "rejected", "unmatched"}:
                eff_status = match.match_status

    if eff_status is None:
        return None

    ex = orm_match_to_existing(match)
    if ex.match_status != eff_status:
        ex = ex.model_copy(update={"match_status": eff_status})
    return ex, event_dt


def _reconstruct_status_as_of(
    inv: FinancialRecord,
    snapshot_as_of: date,
) -> Optional[str]:
    hist = [
        h
        for h in (inv.status_history or [])
        if h.effective_at.date() <= snapshot_as_of
    ]
    if not hist:
        return inv.record_status
    hist.sort(key=lambda h: (h.effective_at, h.created_at))
    return hist[-1].status


def build_point_in_time_snapshot(
    db: Session,
    snapshot_as_of: date,
    *,
    currency_filter: Optional[str] = None,
) -> PointInTimePortfolioSnapshot:
    """Reconstruct authoritative receivables balances and timing history strictly as of ``snapshot_as_of``."""
    target_curr: Optional[str] = None
    if currency_filter is not None and currency_filter.strip():
        target_curr = normalize_currency_code(currency_filter)

    invoices = list(
        db.scalars(
            select(FinancialRecord)
            .execution_options(populate_existing=True)
            .options(
                selectinload(FinancialRecord.buyer_party),
                selectinload(FinancialRecord.seller_party),
                selectinload(FinancialRecord.document),
                selectinload(FinancialRecord.payment_matches).selectinload(PaymentMatch.payment),
                selectinload(FinancialRecord.payment_matches).selectinload(PaymentMatch.verification_events),
                selectinload(FinancialRecord.adjustments),
                selectinload(FinancialRecord.status_history),
            )
            .where(FinancialRecord.record_type == "invoice")
            .order_by(FinancialRecord.created_at.asc(), FinancialRecord.id.asc())
        ).all()
    )

    high_conflict_inv_ids: set[UUID] = set()
    open_discs = db.scalars(
        select(Discrepancy)
        .execution_options(populate_existing=True)
        .where(
            Discrepancy.severity == "high",
            Discrepancy.related_record_id.is_not(None),
        )
    ).all()
    for d in open_discs:
        if d.related_record_id is not None and d.created_at.date() <= snapshot_as_of:
            if (d.status == "open" and d.resolved_at is None) or (
                d.resolved_at is not None and d.resolved_at.date() > snapshot_as_of
            ):
                high_conflict_inv_ids.add(d.related_record_id)

    # First pass: determine causal balances and eligibility per visible invoice
    prelim: list[dict[str, Any]] = []
    for inv in invoices:
        norm_inv, rolled_back_corrections, eff_buyer_party_id = _reconstruct_normalized_record_as_of(
            inv, snapshot_as_of
        )
        eff_issue, used_created_fallback = _effective_issue_date(norm_inv.issue_date, inv.created_at)
        if eff_issue > snapshot_as_of:
            continue

        norm_curr = normalize_currency_code(norm_inv.currency) if norm_inv.currency else None
        if target_curr is not None and norm_curr != target_curr:
            continue

        customer_name = norm_inv.buyer_name or "Unknown Customer"
        seller_name = norm_inv.seller_name or "LedgerLens Seller"

        # Gather causal allocations & adjustments <= snapshot_as_of
        causal_matches_with_dates: list[tuple[ExistingPaymentMatch, date]] = []
        for m in inv.payment_matches:
            reconstructed = _reconstruct_match_as_of(m, snapshot_as_of=snapshot_as_of)
            if reconstructed is not None:
                causal_matches_with_dates.append(reconstructed)
        causal_matches = [m for m, _ in causal_matches_with_dates]

        causal_adjs: list[InvoiceAdjustmentInput] = [
            orm_adjustment_to_input(a)
            for a in inv.adjustments
            if a.effective_date <= snapshot_as_of and a.verification_status in {"verified", "confirmed"}
        ]
        explicit_status = _reconstruct_status_as_of(inv, snapshot_as_of)

        age_days = (snapshot_as_of - eff_issue).days
        dpd = (snapshot_as_of - norm_inv.due_date).days if norm_inv.due_date is not None else None
        partial_count = sum(1 for m in causal_matches if m.match_status == "confirmed")

        # Validate currency & basic amount completeness before balance calculation
        exclusion_reason: Optional[str] = None
        if inv.extraction_status == "failed" or inv.id in high_conflict_inv_ids:
            exclusion_reason = "unresolved_critical_conflict"
        elif norm_inv.total_amount is None or norm_inv.total_amount <= ZERO:
            exclusion_reason = "unverified_or_non_positive_amount"
        elif norm_curr is None:
            exclusion_reason = "missing_or_unsupported_currency"

        bal = None
        if exclusion_reason is None:
            try:
                has_overpay = any(
                    m.match_status == "confirmed" and m.is_overpayment for m in causal_matches
                )
                bal = calculate_invoice_balance(
                    norm_inv,
                    causal_matches,
                    causal_adjs,
                    allow_overpayment=has_overpay,
                    explicit_status=explicit_status,
                )
            except ReconciliationError:
                exclusion_reason = "unresolved_critical_conflict"

        cleared_date_as_of: Optional[date] = None
        net_written_off_val = (
            max(ZERO, bal.confirmed_write_offs - bal.confirmed_recoveries) if bal is not None else ZERO
        )
        if bal is not None and bal.confirmed_outstanding == ZERO and net_written_off_val == ZERO:
            conf_dates = sorted(
                dt for m, dt in causal_matches_with_dates if m.match_status == "confirmed"
            )
            if conf_dates:
                cleared_date_as_of = conf_dates[-1]

        if exclusion_reason is None and bal is not None:
            if norm_inv.due_date is None:
                exclusion_reason = "missing_due_date"
            elif bal.overpayment_amount > ZERO or bal.invoice_status == "overpaid":
                exclusion_reason = "overpaid_no_collectible_balance"
            elif bal.invoice_status in {"written_off", "cancelled"} or (
                bal.confirmed_write_offs > bal.confirmed_recoveries and bal.confirmed_outstanding == ZERO
            ):
                exclusion_reason = "written_off_or_cancelled"
            elif bal.confirmed_outstanding <= ZERO:
                exclusion_reason = "fully_settled"

        is_eligible = exclusion_reason is None and bal is not None and bal.confirmed_outstanding > ZERO
        wo_state = "none"
        if bal is not None and bal.confirmed_write_offs > ZERO:
            if bal.confirmed_recoveries > ZERO and bal.confirmed_recoveries < bal.confirmed_write_offs:
                wo_state = "partially_recovered"
            elif bal.confirmed_recoveries >= bal.confirmed_write_offs:
                wo_state = "fully_recovered"
            else:
                wo_state = "written_off"

        adj_summary = (
            {
                "debit_note": str(bal.confirmed_debit_adjustments),
                "credit_note": str(bal.confirmed_credit_adjustments),
                "fee_waiver": str(bal.confirmed_fee_waivers),
                "fx_rounding": str(bal.confirmed_fx_rounding),
                "write_off": str(bal.confirmed_write_offs),
                "recovery_adjustment": str(bal.confirmed_recoveries),
            }
            if bal is not None
            else {}
        )

        prelim.append(
            {
                "inv": inv,
                "norm_inv": norm_inv,
                "eff_buyer_party_id": eff_buyer_party_id,
                "rolled_back_corrections": rolled_back_corrections,
                "eff_issue": eff_issue,
                "used_created_fallback": used_created_fallback,
                "norm_curr": norm_curr,
                "customer_name": customer_name,
                "seller_name": seller_name,
                "age_days": age_days,
                "dpd": dpd,
                "partial_count": partial_count,
                "exclusion_reason": exclusion_reason,
                "is_eligible": is_eligible,
                "bal": bal,
                "wo_state": wo_state,
                "adj_summary": adj_summary,
                "cleared_date_as_of": cleared_date_as_of,
                "scope_key": (seller_name, str(eff_buyer_party_id or customer_name), norm_curr or "UNK"),
            }
        )

    # Second pass: compute strict leave-one-out customer prior counts as of snapshot_as_of
    by_scope: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in prelim:
        by_scope[row["scope_key"]].append(row)

    states: list[PointInTimeInvoiceState] = []
    timing_records: list[ForecastingInvoiceRecord] = []
    exclusion_counts: dict[str, int] = defaultdict(int)
    currencies: set[str] = set()

    for idx, row in enumerate(prelim):
        inv = row["inv"]
        norm_inv = row["norm_inv"]
        bal = row["bal"]
        scope = row["scope_key"]
        peers = by_scope[scope]
        prior_cleared = sum(
            1
            for p in peers
            if p["inv"].id != inv.id and p["cleared_date_as_of"] is not None
        )
        prior_open = sum(
            1
            for p in peers
            if p["inv"].id != inv.id and p["is_eligible"]
        )

        if row["norm_curr"]:
            currencies.add(row["norm_curr"])
        if row["exclusion_reason"]:
            exclusion_counts[row["exclusion_reason"]] += 1

        state = PointInTimeInvoiceState(
            invoice_record_id=inv.id,
            invoice_number=norm_inv.record_number,
            customer_party_id=row["eff_buyer_party_id"],
            customer_name=row["customer_name"],
            seller_name=row["seller_name"],
            snapshot_as_of=snapshot_as_of,
            currency=row["norm_curr"],
            issue_date=row["eff_issue"],
            due_date=norm_inv.due_date,
            invoice_age_days=row["age_days"],
            days_past_due=row["dpd"],
            is_eligible=row["is_eligible"],
            exclusion_reason=row["exclusion_reason"],
            original_amount=bal.invoice_amount if bal else norm_inv.total_amount,
            net_collectible_amount=bal.net_payable_amount if bal else None,
            confirmed_paid=bal.confirmed_paid if bal else ZERO,
            pending_payment=bal.pending_payment if bal else ZERO,
            confirmed_outstanding=bal.confirmed_outstanding if bal else ZERO,
            overpayment_amount=bal.overpayment_amount if bal else ZERO,
            invoice_status_at_cutoff=bal.invoice_status if bal else (inv.record_status or "unknown"),
            customer_prior_cleared_count=prior_cleared,
            customer_prior_open_count=prior_open,
            partial_payment_count=row["partial_count"],
            write_off_recovery_state=row["wo_state"],
            adjustment_summary=row["adj_summary"],
            feature_metadata={
                "used_created_at_issue_fallback": row["used_created_fallback"],
                "reconstructed_from_correction_history": row["rolled_back_corrections"],
                "extraction_status": norm_inv.extraction_status,
                "customer_scope_key": "|".join(scope),
            },
            cleared_date_as_of=row["cleared_date_as_of"],
        )
        states.append(state)

        # Build causal timing record for survival / aging estimators when valid dates & amount exist
        if (
            norm_inv.due_date is not None
            and row["norm_curr"] is not None
            and bal is not None
            and bal.invoice_amount > ZERO
            and row["exclusion_reason"] not in {"unresolved_critical_conflict", "written_off_or_cancelled"}
        ):
            # Only cleared or still-open collectible records contribute to survival risk set
            if row["cleared_date_as_of"] is not None or row["is_eligible"]:
                timing_records.append(
                    ForecastingInvoiceRecord(
                        businessId=row["seller_name"],
                        customerId=str(row["eff_buyer_party_id"] or row["customer_name"]),
                        customerName=row["customer_name"],
                        invoiceId=str(inv.id),
                        sourceDocumentId=str(inv.document_id),
                        documentType="RV",
                        currency=row["norm_curr"],
                        sourceAmount=bal.invoice_amount,
                        postingDate=row["eff_issue"],
                        documentCreatedDate=row["eff_issue"],
                        dueDate=norm_inv.due_date,
                        actualClearDate=row["cleared_date_as_of"],
                        paymentTermsCode="NET",
                        sourceDataset="canonical_pg_ledger",
                        sourceRowId=idx + 2,
                    )
                )

    eligible = tuple(s for s in states if s.is_eligible)
    excluded = tuple(s for s in states if not s.is_eligible)
    return PointInTimePortfolioSnapshot(
        snapshot_as_of=snapshot_as_of,
        eligible_invoices=eligible,
        excluded_invoices=excluded,
        all_invoices=tuple(states),
        timing_history_records=tuple(timing_records),
        exclusion_counts=dict(sorted(exclusion_counts.items())),
        currencies_present=tuple(sorted(currencies)),
    )
