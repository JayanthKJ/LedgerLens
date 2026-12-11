"""Payment matching engine with exact-reference auto-confirm, fuzzy ranking, and split support."""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Optional, Sequence
from uuid import UUID

from app.services.extraction.schemas import (
    NormalizedBankTransaction,
    NormalizedFinancialRecord,
    parse_money_value,
)
from app.services.record_linking.party_matching import parties_match

from .balances import (
    ZERO,
    confirmed_allocated_for_invoice,
    confirmed_allocated_for_payment,
    summarize_confirmed_adjustments,
)
from .schemas import (
    AllocationMethod,
    ExistingPaymentMatch,
    InvoiceAdjustmentInput,
    PaymentMatchCandidate,
    ReconciliationConfig,
    ReconciliationDiscrepancy,
    ReconciliationRunResult,
)

_GENERIC_INV_TOKEN_RE = re.compile(r"(?<![A-Z0-9])INV[-_/]?\d+(?![A-Z0-9])", re.IGNORECASE)


def _require_invoice_id(invoice: NormalizedFinancialRecord) -> UUID:
    if invoice.record_id is None:
        raise ValueError(
            f"Invoice {invoice.record_number or '(unknown)'} is missing record_id; UUID required."
        )
    return invoice.record_id


def _require_payment_id(payment: NormalizedBankTransaction) -> UUID:
    if payment.payment_id is None:
        raise ValueError(
            f"Payment {payment.external_reference or '(unknown)'} is missing payment_id; UUID required."
        )
    return payment.payment_id


def _find_exact_invoice_mentions(
    reference_text: Optional[str],
    invoices: Sequence[NormalizedFinancialRecord],
) -> tuple[list[NormalizedFinancialRecord], list[str]]:
    """Return known invoices whose exact record_number appears in reference_text, plus unknown INV tokens."""
    if not reference_text or not reference_text.strip():
        return [], []

    upper_ref = reference_text.upper()
    matched: list[NormalizedFinancialRecord] = []
    matched_tokens: set[str] = set()

    for inv in invoices:
        if not inv.record_number:
            continue
        rec_num = inv.record_number.strip().upper()
        pattern = re.compile(rf"(?<![A-Z0-9]){re.escape(rec_num)}(?![A-Z0-9])")
        if pattern.search(upper_ref):
            matched.append(inv)
            matched_tokens.add(re.sub(r"[^A-Z0-9]", "", rec_num))

    unknown_inv_tokens: list[str] = []
    for m in _GENERIC_INV_TOKEN_RE.finditer(upper_ref):
        norm_tok = re.sub(r"[^A-Z0-9]", "", m.group(0))
        if norm_tok not in matched_tokens:
            unknown_inv_tokens.append(m.group(0))

    return matched, unknown_inv_tokens


def _extract_explicit_split_amounts(
    reference_text: str,
    matched_invoices: Sequence[NormalizedFinancialRecord],
) -> Optional[dict[UUID, Decimal]]:
    """Extract explicit per-invoice amounts only when each named invoice has an explicit amount nearby."""
    parsed: dict[UUID, Decimal] = {}
    for inv in matched_invoices:
        if not inv.record_number:
            return None
        inv_id = _require_invoice_id(inv)
        rec_num = re.escape(inv.record_number.strip())
        # Matches patterns like "INV-1042: 30000", "INV-1042 INR 30,000.00", "INV-1042 (30000)".
        pattern = re.compile(
            rf"(?<![A-Z0-9]){rec_num}(?![A-Z0-9])\s*[:=\-(]?\s*(?:INR|USD|EUR|GBP|Rs\.?|₹|\$)?\s*([0-9][0-9,]*(?:\.\d{{1,2}})?)",
            re.IGNORECASE,
        )
        m = pattern.search(reference_text)
        if not m:
            return None
        amount = parse_money_value(m.group(1))
        if amount is None or amount <= ZERO:
            return None
        parsed[inv_id] = amount
    return parsed if len(parsed) == len(matched_invoices) else None


def _date_score(
    payment: NormalizedBankTransaction,
    invoice: NormalizedFinancialRecord,
    config: ReconciliationConfig,
) -> tuple[Decimal, Optional[str]]:
    if payment.transaction_date is None or invoice.issue_date is None:
        return Decimal("0.0000"), None
    delta = (payment.transaction_date - invoice.issue_date).days
    if -config.max_days_before_invoice <= delta <= config.max_days_after_invoice:
        if delta >= 0:
            return Decimal("0.1000"), "Payment date is on or after invoice issue date"
        return Decimal("0.0400"), "Payment date is within pre-invoice tolerance window"
    return Decimal("0.0000"), None


def reconcile_payments(
    invoices: Sequence[NormalizedFinancialRecord],
    payments: Sequence[NormalizedBankTransaction],
    *,
    existing_matches: Optional[Sequence[ExistingPaymentMatch]] = None,
    adjustments: Optional[Sequence[InvoiceAdjustmentInput]] = None,
    config: Optional[ReconciliationConfig] = None,
) -> ReconciliationRunResult:
    """Reconcile bank transactions against invoices with deterministic safety and explainable scoring."""
    cfg = config or ReconciliationConfig()
    existing = list(existing_matches or ())

    existing_by_pair: dict[tuple[UUID, UUID], ExistingPaymentMatch] = {
        (m.payment_id, m.invoice_record_id): m for m in existing
    }

    # Filter invoices: only reconciliation-ready invoices participate; flag incomplete ones.
    discrepancies: list[ReconciliationDiscrepancy] = []
    eligible_invoices: list[NormalizedFinancialRecord] = []
    for rec in invoices:
        if rec.record_type != "invoice":
            continue
        inv_id = _require_invoice_id(rec)
        if not rec.is_reconciliation_ready:
            discrepancies.append(
                ReconciliationDiscrepancy(
                    related_record_id=inv_id,
                    discrepancy_type="missing_document",
                    description=(
                        f"Invoice {rec.record_number or inv_id} is missing required currency or amount "
                        "and cannot enter reconciliation."
                    ),
                    severity="medium",
                )
            )
            continue
        eligible_invoices.append(rec)

    # Track live confirmed allocations across this run so sequential confirmations never over-allocate.
    confirmed_invoice_paid: dict[UUID, Decimal] = {
        _require_invoice_id(inv): confirmed_allocated_for_invoice(_require_invoice_id(inv), existing)
        for inv in eligible_invoices
    }
    confirmed_payment_used: dict[UUID, Decimal] = {
        _require_payment_id(p): confirmed_allocated_for_payment(_require_payment_id(p), existing)
        for p in payments
    }

    all_adjustments = list(adjustments or ())
    net_payable_by_invoice: dict[UUID, Decimal] = {}
    for inv in eligible_invoices:
        inv_id = _require_invoice_id(inv)
        assert inv.total_amount is not None
        adj_totals = summarize_confirmed_adjustments(inv, all_adjustments)
        net_payable_by_invoice[inv_id] = (
            inv.total_amount
            + adj_totals["debit_note"]
            - adj_totals["credit_note"]
            - adj_totals["fee_waiver"]
            - adj_totals["fx_rounding"]
            - (adj_totals["write_off"] - adj_totals["recovery_adjustment"])
        ).quantize(Decimal("0.01"))

    seen_external_refs: dict[str, UUID] = {}
    output_matches: list[PaymentMatchCandidate] = []
    unmatched_payment_ids: list[UUID] = []
    created = 0
    updated = 0

    def _remaining_invoice(inv: NormalizedFinancialRecord) -> Decimal:
        inv_id = _require_invoice_id(inv)
        return (net_payable_by_invoice[inv_id] - confirmed_invoice_paid[inv_id]).quantize(Decimal("0.01"))

    def _record_match(
        *,
        payment_id: UUID,
        invoice: NormalizedFinancialRecord,
        allocated_amount: Decimal,
        confidence_score: Decimal,
        match_status: str,
        match_reasons: list[str],
        allocation_method: AllocationMethod = "exact_reference",
    ) -> None:
        nonlocal created, updated
        inv_id = _require_invoice_id(invoice)
        assert invoice.currency is not None

        prior = existing_by_pair.get((payment_id, inv_id))
        if prior and prior.match_status in {"confirmed", "rejected", "reversed"}:
            return

        if match_status == "confirmed":
            confirmed_invoice_paid[inv_id] = (confirmed_invoice_paid[inv_id] + allocated_amount).quantize(
                Decimal("0.01")
            )
            confirmed_payment_used[payment_id] = (confirmed_payment_used[payment_id] + allocated_amount).quantize(
                Decimal("0.01")
            )

        output_matches.append(
            PaymentMatchCandidate(
                existing_match_id=prior.id if prior else None,
                payment_id=payment_id,
                invoice_record_id=inv_id,
                allocated_amount=allocated_amount.quantize(Decimal("0.01")),
                currency=invoice.currency,
                confidence_score=confidence_score.quantize(Decimal("0.0001")),
                match_status=match_status,  # type: ignore[arg-type]
                allocation_method=allocation_method,
                evidence_reference=match_reasons[0] if match_reasons else None,
                match_reasons=match_reasons,
            )
        )
        if prior:
            updated += 1
        else:
            created += 1

    for payment in payments:
        pay_id = _require_payment_id(payment)

        if payment.is_duplicate or payment.event_role == "duplicate_ignored":
            discrepancies.append(
                ReconciliationDiscrepancy(
                    related_payment_id=pay_id,
                    discrepancy_type="duplicate_document",
                    description="Duplicate payment event excluded from reconciliation.",
                    severity="high",
                )
            )
            continue

        # 1. Duplicate external_reference prevention (TC-05 / TC-06).
        ext_ref_norm = (
            re.sub(r"\s+", "", payment.external_reference.strip().upper())
            if payment.external_reference
            else None
        )
        if ext_ref_norm:
            if ext_ref_norm in seen_external_refs:
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        related_payment_id=pay_id,
                        discrepancy_type="duplicate_document",
                        description=(
                            f"Duplicate bank transaction external_reference '{payment.external_reference}' "
                            "detected; skipped to prevent double-counting."
                        ),
                        severity="high",
                    )
                )
                continue
            seen_external_refs[ext_ref_norm] = pay_id

        # 2. Readiness and direction checks.
        if not payment.is_reconciliation_ready or payment.amount is None or payment.currency is None:
            discrepancies.append(
                ReconciliationDiscrepancy(
                    related_payment_id=pay_id,
                    discrepancy_type="unmatched_payment",
                    description="Bank transaction has unreadable amount or currency.",
                    severity="medium",
                )
            )
            unmatched_payment_ids.append(pay_id)
            continue

        if payment.direction == "debit":
            discrepancies.append(
                ReconciliationDiscrepancy(
                    related_payment_id=pay_id,
                    discrepancy_type="unmatched_payment",
                    description="Outgoing debit transaction excluded from incoming receivables matching.",
                    severity="low",
                )
            )
            unmatched_payment_ids.append(pay_id)
            continue

        available_payment = (payment.amount - confirmed_payment_used[pay_id]).quantize(Decimal("0.01"))
        if available_payment <= ZERO:
            continue

        # 3. Search ONLY payment.reference_text for invoice numbers (never external_reference).
        matched_invoices, unknown_tokens = _find_exact_invoice_mentions(
            payment.reference_text, eligible_invoices
        )

        # 3a. Single invoice exact reference in reference_text.
        if len(matched_invoices) == 1:
            inv = matched_invoices[0]
            inv_id = _require_invoice_id(inv)
            rem_inv = _remaining_invoice(inv)

            reasons: list[str] = [f"Exact invoice number {inv.record_number} found in bank reference_text"]
            failed_preconditions: list[str] = []

            if payment.direction != "credit":
                failed_preconditions.append(f"Transaction direction is '{payment.direction}', expected 'credit'")
            if payment.currency != inv.currency:
                failed_preconditions.append(
                    f"Currency mismatch ({payment.currency} vs {inv.currency})"
                )
            payer_ok, payer_sim = parties_match(
                payment.sender_name, inv.buyer_name, threshold=cfg.fuzzy_party_threshold
            )
            if payer_ok:
                reasons.append(f"Payer '{payment.sender_name}' is compatible with buyer '{inv.buyer_name}'")
            else:
                failed_preconditions.append(
                    f"Payer '{payment.sender_name}' could not be confirmed against buyer '{inv.buyer_name}' (similarity={payer_sim:.0f}%)"
                )

            if unknown_tokens:
                failed_preconditions.append(
                    f"Conflicting or unrecognized invoice reference(s) in narration: {', '.join(unknown_tokens)}"
                )

            if rem_inv <= ZERO:
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        related_record_id=inv_id,
                        related_payment_id=pay_id,
                        discrepancy_type="over_allocation_attempt",
                        description=(
                            f"Payment {payment.external_reference or pay_id} references {inv.record_number}, "
                            "which already has zero remaining balance."
                        ),
                        severity="high",
                    )
                )
                unmatched_payment_ids.append(pay_id)
                continue

            if available_payment > rem_inv:
                failed_preconditions.append(
                    f"Payment amount ({available_payment}) exceeds remaining invoice balance ({rem_inv})"
                )
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        related_record_id=inv_id,
                        related_payment_id=pay_id,
                        discrepancy_type="over_allocation_attempt",
                        description=(
                            f"Payment {payment.external_reference or pay_id} ({payment.currency} {available_payment}) "
                            f"exceeds remaining balance ({inv.currency} {rem_inv}) on {inv.record_number}."
                        ),
                        severity="high",
                    )
                )

            proposed_alloc = min(available_payment, rem_inv)
            if not cfg.auto_confirm_exact_reference:
                failed_preconditions.append("Exact-reference auto-confirm rule is disabled by configuration")
            if payment.event_role == "receipt_evidence":
                failed_preconditions.append(
                    "Extracted from payment receipt only; awaiting bank statement confirmation or human approval"
                )

            prior = existing_by_pair.get((pay_id, inv_id))
            if prior and prior.match_status in {"rejected", "reversed"}:
                # Respect prior human rejection or reversal; do not re-create.
                unmatched_payment_ids.append(pay_id)
                continue

            if not failed_preconditions:
                _record_match(
                    payment_id=pay_id,
                    invoice=inv,
                    allocated_amount=proposed_alloc,
                    confidence_score=Decimal("0.9900"),
                    match_status="confirmed",
                    match_reasons=reasons,
                )
            else:
                # Only propose if currency matches; never propose cross-currency allocation.
                if payment.currency == inv.currency:
                    _record_match(
                        payment_id=pay_id,
                        invoice=inv,
                        allocated_amount=proposed_alloc,
                        confidence_score=Decimal("0.7800"),
                        match_status="pending_review",
                        match_reasons=reasons + failed_preconditions,
                    )
                else:
                    discrepancies.append(
                        ReconciliationDiscrepancy(
                            related_record_id=inv_id,
                            related_payment_id=pay_id,
                            discrepancy_type="amount_mismatch",
                            description="; ".join(failed_preconditions),
                            severity="high",
                        )
                    )
                    unmatched_payment_ids.append(pay_id)
            continue

        # 3b. Split payment referencing multiple invoices in reference_text.
        if len(matched_invoices) >= 2:
            compatible = [
                inv
                for inv in matched_invoices
                if inv.currency == payment.currency
                and _remaining_invoice(inv) > ZERO
                and parties_match(
                    payment.sender_name, inv.buyer_name, threshold=cfg.fuzzy_party_threshold
                )[0]
            ]
            if len(compatible) != len(matched_invoices) or payment.direction != "credit" or unknown_tokens:
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        related_payment_id=pay_id,
                        discrepancy_type="ambiguous_relationship",
                        description=(
                            "Payment references multiple invoices with mismatched currency, payer, "
                            "direction, or unknown tokens; requires manual allocation."
                        ),
                        severity="medium",
                    )
                )
                unmatched_payment_ids.append(pay_id)
                continue

            explicit_amounts = _extract_explicit_split_amounts(payment.reference_text or "", compatible)
            if explicit_amounts is not None:
                total_explicit = sum(explicit_amounts.values(), ZERO)
                valid_caps = total_explicit <= available_payment and all(
                    explicit_amounts[_require_invoice_id(inv)] <= _remaining_invoice(inv)
                    for inv in compatible
                )
                if valid_caps:
                    for inv in compatible:
                        inv_id = _require_invoice_id(inv)
                        _record_match(
                            payment_id=pay_id,
                            invoice=inv,
                            allocated_amount=explicit_amounts[inv_id],
                            confidence_score=Decimal("0.8800"),
                            match_status="pending_review",
                            allocation_method="remittance_advice",
                            match_reasons=[
                                f"Split payment references {inv.record_number} with explicit amount {explicit_amounts[inv_id]}",
                                "Multi-invoice split allocation queued for human verification",
                            ],
                        )
                    continue
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        related_payment_id=pay_id,
                        discrepancy_type="over_allocation_attempt",
                        description="Explicit split-payment amounts exceed payment amount or remaining invoice balances.",
                        severity="high",
                    )
                )
                unmatched_payment_ids.append(pay_id)
                continue

            # No explicit per-invoice amounts: only propose if payment equals exact sum of remaining balances.
            sum_remaining = sum((_remaining_invoice(inv) for inv in compatible), ZERO)
            if sum_remaining == available_payment:
                for inv in compatible:
                    rem_inv = _remaining_invoice(inv)
                    _record_match(
                        payment_id=pay_id,
                        invoice=inv,
                        allocated_amount=rem_inv,
                        confidence_score=Decimal("0.8200"),
                        match_status="pending_review",
                        match_reasons=[
                            f"Split payment references {inv.record_number} and total equals combined remaining balances",
                            "Individual invoice allocation amounts are not explicit; human review required",
                        ],
                    )
                continue

            discrepancies.append(
                ReconciliationDiscrepancy(
                    related_payment_id=pay_id,
                    discrepancy_type="ambiguous_relationship",
                    description=(
                        "Payment references multiple invoices without explicit per-invoice amounts "
                        "and does not equal their combined remaining balance."
                    ),
                    severity="medium",
                )
            )
            unmatched_payment_ids.append(pay_id)
            continue

        # 4. No exact invoice reference in reference_text -> fuzzy/context candidate matching.
        if payment.direction != "credit":
            discrepancies.append(
                ReconciliationDiscrepancy(
                    related_payment_id=pay_id,
                    discrepancy_type="unmatched_payment",
                    description="No invoice reference found and payment direction is unknown.",
                    severity="medium",
                )
            )
            unmatched_payment_ids.append(pay_id)
            continue

        scored_candidates: list[tuple[Decimal, NormalizedFinancialRecord, list[str]]] = []
        for inv in eligible_invoices:
            if inv.currency != payment.currency:
                continue
            rem_inv = _remaining_invoice(inv)
            if rem_inv <= ZERO or available_payment > rem_inv:
                continue

            payer_ok, payer_sim = parties_match(
                payment.sender_name, inv.buyer_name, threshold=cfg.fuzzy_party_threshold
            )
            if not payer_ok:
                continue

            score = Decimal("0.0000")
            reasons: list[str] = []

            # Payer similarity contributes up to 0.45.
            score += (Decimal(str(payer_sim)) / Decimal("100")) * Decimal("0.45")
            reasons.append(
                f"Payer name '{payment.sender_name}' is consistent with invoice buyer '{inv.buyer_name}'"
            )

            if payment.receiver_name and inv.seller_name:
                recv_ok, _ = parties_match(
                    payment.receiver_name, inv.seller_name, threshold=cfg.fuzzy_party_threshold
                )
                if recv_ok:
                    score += Decimal("0.1000")
                    reasons.append("Receiver name is consistent with invoice seller")

            date_pts, date_reason = _date_score(payment, inv, cfg)
            score += date_pts
            if date_reason:
                reasons.append(date_reason)

            if available_payment == rem_inv:
                score += Decimal("0.1500")
                reasons.append("Payment amount equals remaining invoice balance")
            else:
                reasons.append("Payment amount fits within remaining invoice balance as partial payment")

            reasons.append("No invoice identifier appears in the bank reference")
            score = min(score, Decimal("0.8500")).quantize(Decimal("0.0001"))
            if score >= cfg.min_candidate_score:
                scored_candidates.append((score, inv, reasons))

        if len(scored_candidates) == 1:
            score, inv, reasons = scored_candidates[0]
            inv_id = _require_invoice_id(inv)
            prior = existing_by_pair.get((pay_id, inv_id))
            if prior and prior.match_status in {"rejected", "reversed"}:
                unmatched_payment_ids.append(pay_id)
                continue

            _record_match(
                payment_id=pay_id,
                invoice=inv,
                allocated_amount=available_payment,
                confidence_score=score,
                match_status="pending_review",
                allocation_method="fuzzy_matched",
                match_reasons=reasons,
            )
            discrepancies.append(
                ReconciliationDiscrepancy(
                    related_record_id=inv_id,
                    related_payment_id=pay_id,
                    discrepancy_type="ambiguous_relationship",
                    description="Payment reference does not identify an invoice.",
                    severity="medium",
                )
            )
        elif len(scored_candidates) > 1:
            # Never distribute across multiple open invoices without evidence.
            candidate_nums = ", ".join(c[1].record_number or str(c[1].record_id) for c in scored_candidates)
            discrepancies.append(
                ReconciliationDiscrepancy(
                    related_payment_id=pay_id,
                    discrepancy_type="ambiguous_relationship",
                    description=(
                        f"Payment has no invoice reference and matches multiple open invoices ({candidate_nums}); "
                        "human selection required."
                    ),
                    severity="medium",
                )
            )
            unmatched_payment_ids.append(pay_id)
        else:
            discrepancies.append(
                ReconciliationDiscrepancy(
                    related_payment_id=pay_id,
                    discrepancy_type="unmatched_payment",
                    description=(
                        f"No compatible open invoice found for payment "
                        f"{payment.external_reference or pay_id}."
                    ),
                    severity="medium",
                )
            )
            unmatched_payment_ids.append(pay_id)

    return ReconciliationRunResult(
        matches=output_matches,
        discrepancies=discrepancies,
        unmatched_payment_ids=unmatched_payment_ids,
        matches_created=created,
        matches_updated=updated,
        unmatched_payments=len(unmatched_payment_ids),
    )
