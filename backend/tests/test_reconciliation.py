"""Tests for exact/fuzzy payment matching, 9 auto-confirm guards, split payments, and balances."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.services.extraction.schemas import NormalizedBankTransaction, NormalizedFinancialRecord
from app.services.reconciliation import (
    AllocationLimitExceededError,
    ExistingPaymentMatch,
    InvalidMatchStateError,
    ReconciliationConfig,
    apply_verification_decision,
    calculate_invoice_balance,
    reconcile_payments,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_RECON_PATH = REPO_ROOT / "sample_data" / "expected_outputs" / "expected_reconciliation.json"


def _canonical_invoice(number: str = "INV-1042", amount: str = "100000.00") -> NormalizedFinancialRecord:
    return NormalizedFinancialRecord(
        record_id=uuid4(),
        record_type="invoice",
        record_number=number,
        buyer_name="ABC Manufacturing Pvt Ltd",
        seller_name="XYZ Components Pvt Ltd",
        issue_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        currency="INR",
        total_amount=Decimal(amount),
    )


def _canonical_payments():
    p1 = NormalizedBankTransaction(
        payment_id=uuid4(),
        external_reference="UTR-DEMO-AX9-001",
        transaction_date=date(2026, 12, 3),
        amount=Decimal("30000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC Manufacturing Pvt Ltd",
        receiver_name="XYZ Components Pvt Ltd",
        reference_text="INV-1042 PART PAYMENT",
        source_row_number=1,
    )
    p2 = NormalizedBankTransaction(
        payment_id=uuid4(),
        external_reference="UTR-DEMO-AX9-002",
        transaction_date=date(2026, 12, 5),
        amount=Decimal("20000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC MFG",
        receiver_name="XYZ Components",
        reference_text="SETTLEMENT BATCH 7781",
        source_row_number=2,
    )
    return p1, p2


def test_canonical_reconciliation_approve_and_reject_match_oracle_tc01_to_tc04() -> None:
    expected = json.loads(EXPECTED_RECON_PATH.read_text(encoding="utf-8"))
    inv = _canonical_invoice()
    p1, p2 = _canonical_payments()

    run = reconcile_payments([inv], [p1, p2])
    assert run.matches_created == 2

    m1 = next(m for m in run.matches if m.payment_id == p1.payment_id)
    m2 = next(m for m in run.matches if m.payment_id == p2.payment_id)
    assert m1.match_status == "confirmed"
    assert m1.allocated_amount == Decimal("30000.00")
    assert m2.match_status == "pending_review"
    assert m2.allocated_amount == Decimal("20000.00")

    persisted = [
        ExistingPaymentMatch(
            id=uuid4(),
            payment_id=m.payment_id,
            invoice_record_id=m.invoice_record_id,
            allocated_amount=m.allocated_amount,
            currency=m.currency,
            confidence_score=m.confidence_score,
            match_status=m.match_status,
            match_reasons=m.match_reasons,
        )
        for m in run.matches
    ]

    before = calculate_invoice_balance(inv, persisted)
    assert before.confirmed_paid == Decimal(expected["before_review"]["confirmed_paid"])
    assert before.pending_payment == Decimal(expected["before_review"]["pending_payment"])
    assert before.confirmed_outstanding == Decimal(expected["before_review"]["confirmed_outstanding"])
    assert before.projected_outstanding_if_pending_approved == Decimal(
        expected["before_review"]["projected_outstanding_if_pending_approved"]
    )

    # TC-03: Approve pending payment 2.
    pending_match = persisted[1]
    approved = apply_verification_decision(
        pending_match,
        "approved",
        payment=p2,
        invoice=inv,
        all_matches=persisted,
        reviewer_name="Finance Lead",
        notes="Verified batch 7781",
    )
    assert approved.changed is True
    assert approved.balance_summary.confirmed_paid == Decimal(expected["after_approval"]["confirmed_paid"])
    assert approved.balance_summary.pending_payment == Decimal(expected["after_approval"]["pending_payment"])
    assert approved.balance_summary.confirmed_outstanding == Decimal(
        expected["after_approval"]["confirmed_outstanding"]
    )

    # Repeating identical approval is idempotent.
    repeat = apply_verification_decision(
        approved.updated_match,
        "approved",
        payment=p2,
        invoice=inv,
        all_matches=[persisted[0], approved.updated_match],
    )
    assert repeat.changed is False
    assert repeat.verification_event is None

    # TC-04: Reject pending payment 2 from fresh persisted state.
    rejected = apply_verification_decision(
        pending_match,
        "rejected",
        payment=p2,
        invoice=inv,
        all_matches=persisted,
        reviewer_name="Finance Lead",
        notes="Batch belongs to another order",
    )
    assert rejected.balance_summary.confirmed_paid == Decimal(expected["after_rejection"]["confirmed_paid"])
    assert rejected.balance_summary.confirmed_outstanding == Decimal(
        expected["after_rejection"]["confirmed_outstanding"]
    )

    with pytest.raises(InvalidMatchStateError):
        apply_verification_decision(
            rejected.updated_match,
            "approved",
            payment=p2,
            invoice=inv,
            all_matches=[persisted[0], rejected.updated_match],
        )


def test_auto_confirm_guards_require_reference_text_and_all_conditions() -> None:
    inv = _canonical_invoice()

    # Guard 1: Invoice number in external_reference ONLY (not reference_text) must NOT auto-confirm.
    tx_ext_only = NormalizedBankTransaction(
        payment_id=uuid4(),
        external_reference="INV-1042",
        transaction_date=date(2026, 12, 3),
        amount=Decimal("30000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC Manufacturing Pvt Ltd",
        reference_text="WIRE TRANSFER",
    )
    res_ext = reconcile_payments([inv], [tx_ext_only])
    assert res_ext.matches[0].match_status == "pending_review"

    # Guard 4: Incompatible payer must NOT auto-confirm even with exact reference_text.
    tx_bad_payer = NormalizedBankTransaction(
        payment_id=uuid4(),
        external_reference="UTR-002",
        transaction_date=date(2026, 12, 3),
        amount=Decimal("30000.00"),
        currency="INR",
        direction="credit",
        sender_name="Unrelated Traders Ltd",
        reference_text="INV-1042 PART PAYMENT",
    )
    res_payer = reconcile_payments([inv], [tx_bad_payer])
    assert res_payer.matches[0].match_status == "pending_review"

    # Guard 8: Conflicting second invoice token must NOT auto-confirm.
    tx_conflict = NormalizedBankTransaction(
        payment_id=uuid4(),
        external_reference="UTR-003",
        transaction_date=date(2026, 12, 3),
        amount=Decimal("30000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC Manufacturing Pvt Ltd",
        reference_text="INV-1042 AND INV-9999",
    )
    res_conflict = reconcile_payments([inv], [tx_conflict])
    assert res_conflict.matches[0].match_status == "pending_review"

    # Guard 9: Config toggle disables auto-confirm.
    p1, _ = _canonical_payments()
    res_disabled = reconcile_payments(
        [inv],
        [p1],
        config=ReconciliationConfig(auto_confirm_exact_reference=False),
    )
    assert res_disabled.matches[0].match_status == "pending_review"


def test_duplicate_utr_and_rerun_idempotency_tc06_tc12() -> None:
    inv = _canonical_invoice()
    p1, p2 = _canonical_payments()
    p1_dup = p1.model_copy(update={"payment_id": uuid4()})

    run = reconcile_payments([inv], [p1, p1_dup, p2])
    assert any(d.discrepancy_type == "duplicate_document" for d in run.discrepancies)
    assert len(run.matches) == 2

    existing = [
        ExistingPaymentMatch(
            id=uuid4(),
            payment_id=m.payment_id,
            invoice_record_id=m.invoice_record_id,
            allocated_amount=m.allocated_amount,
            currency=m.currency,
            confidence_score=m.confidence_score,
            match_status=m.match_status,
            match_reasons=m.match_reasons,
        )
        for m in run.matches
    ]

    rerun = reconcile_payments([inv], [p1, p2], existing_matches=existing)
    # Confirmed match is untouched; only pending_review match is revisited as update.
    assert rerun.matches_created == 0
    assert rerun.matches_updated == 1
    assert rerun.matches[0].existing_match_id == existing[1].id


def test_over_allocation_blocked_tc07_tc08() -> None:
    inv = _canonical_invoice(amount="50000.00")
    p1 = NormalizedBankTransaction(
        payment_id=uuid4(),
        external_reference="UTR-OVER-1",
        amount=Decimal("40000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC Manufacturing Pvt Ltd",
    )
    existing_confirmed = ExistingPaymentMatch(
        id=uuid4(),
        payment_id=p1.payment_id,  # type: ignore[arg-type]
        invoice_record_id=inv.record_id,  # type: ignore[arg-type]
        allocated_amount=Decimal("30000.00"),
        currency="INR",
        match_status="confirmed",
    )
    # TC-07: Approving 15000 more from the 40000 payment (already used 30000) exceeds payment amount.
    pending_over_payment = ExistingPaymentMatch(
        id=uuid4(),
        payment_id=p1.payment_id,  # type: ignore[arg-type]
        invoice_record_id=inv.record_id,  # type: ignore[arg-type]
        allocated_amount=Decimal("15000.00"),
        currency="INR",
        match_status="pending_review",
    )
    with pytest.raises(AllocationLimitExceededError):
        apply_verification_decision(
            pending_over_payment,
            "approved",
            payment=p1,
            invoice=inv,
            all_matches=[existing_confirmed, pending_over_payment],
        )

    # TC-08: Approving a second 30000 payment against a 50000 invoice exceeds invoice payable total.
    p2 = p1.model_copy(update={"payment_id": uuid4(), "external_reference": "UTR-OVER-2"})
    pending_over_invoice = ExistingPaymentMatch(
        id=uuid4(),
        payment_id=p2.payment_id,  # type: ignore[arg-type]
        invoice_record_id=inv.record_id,  # type: ignore[arg-type]
        allocated_amount=Decimal("30000.00"),
        currency="INR",
        match_status="pending_review",
    )
    with pytest.raises(AllocationLimitExceededError):
        apply_verification_decision(
            pending_over_invoice,
            "approved",
            payment=p2,
            invoice=inv,
            all_matches=[existing_confirmed, pending_over_invoice],
        )


def test_split_payment_supports_explicit_amounts_and_never_splits_arbitrarily() -> None:
    inv1 = _canonical_invoice(number="INV-1042", amount="60000.00")
    inv2 = _canonical_invoice(number="INV-1043", amount="40000.00")

    # Explicit per-invoice split amounts -> pending_review candidates.
    split_explicit = NormalizedBankTransaction(
        payment_id=uuid4(),
        external_reference="UTR-SPLIT-1",
        transaction_date=date(2026, 12, 6),
        amount=Decimal("50000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC Manufacturing Pvt Ltd",
        reference_text="INV-1042: 30000, INV-1043: 20000",
    )
    res_explicit = reconcile_payments([inv1, inv2], [split_explicit])
    assert len(res_explicit.matches) == 2
    assert all(m.match_status == "pending_review" for m in res_explicit.matches)
    assert {m.allocated_amount for m in res_explicit.matches} == {Decimal("30000.00"), Decimal("20000.00")}

    # Multiple open invoices with NO invoice reference -> never split equally or proportionally.
    ambiguous = NormalizedBankTransaction(
        payment_id=uuid4(),
        external_reference="UTR-AMBIG-1",
        transaction_date=date(2026, 12, 6),
        amount=Decimal("25000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC MFG",
        reference_text="GENERAL ACCOUNT PAYMENT",
    )
    res_ambig = reconcile_payments([inv1, inv2], [ambiguous])
    assert res_ambig.matches == []
    assert ambiguous.payment_id in res_ambig.unmatched_payment_ids
    assert any(d.discrepancy_type == "ambiguous_relationship" for d in res_ambig.discrepancies)
