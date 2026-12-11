"""Tests for Phase 2.2 canonical financial entities, constraints, and adapters."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

from app.services.extraction.schemas import (
    NormalizedBankTransaction,
    NormalizedFinancialRecord,
)
from app.services.forecasting import (
    CanonicalFinancialDataset,
    CanonicalIntegrityError,
    Invoice,
    InvoiceAdjustment,
    InvoiceStatusHistory,
    PaymentAllocation,
    PaymentEvent,
    ProvenanceContaminationError,
    assert_no_synthetic_contamination,
    compute_invoice_ledger_balance,
)
from app.services.reconciliation.schemas import ExistingPaymentMatch


def _inv(
    invoice_id: str = "INV-1",
    *,
    amount: str = "1000.00",
    currency: str = "INR",
    issue_date: date = date(2026, 6, 1),
    due_date: date = date(2026, 6, 30),
    origin: str = "OBSERVED",
    partition: str = "canonical_observed",
) -> Invoice:
    return Invoice(
        invoice_id=invoice_id,
        customer_id="CUST-1",
        seller_id="SELLER-1",
        issue_date=issue_date,
        due_date=due_date,
        original_amount=Decimal(amount),
        currency=currency,
        origin=origin,  # type: ignore[arg-type]
        dataset_partition=partition,  # type: ignore[arg-type]
    )


def _pay(
    payment_id: str = "PAY-1",
    *,
    amount: str = "1000.00",
    currency: str = "INR",
    tx_date: date = date(2026, 6, 15),
    is_duplicate: bool = False,
    duplicate_of: str | None = None,
) -> PaymentEvent:
    return PaymentEvent(
        payment_id=payment_id,
        transaction_date=tx_date,
        transaction_amount=Decimal(amount),
        currency=currency,
        payer_id="CUST-1",
        payee_id="SELLER-1",
        payment_method="neft",
        is_duplicate=is_duplicate,
        duplicate_of_payment_id=duplicate_of,
    )


def test_schema_validation_decimal_precision_and_currency_normalization() -> None:
    """Entities enforce Decimal quantization, ISO currency codes, and non-zero amounts."""
    inv = Invoice(
        invoice_id="INV-100",
        customer_id="CUST-100",
        issue_date=date(2026, 5, 1),
        due_date=date(2026, 5, 31),
        original_amount="1234.5",  # type: ignore[arg-type]
        currency="inr",
    )
    assert inv.original_amount == Decimal("1234.50")
    assert inv.currency == "INR"

    with pytest.raises(ValueError):
        Invoice(
            invoice_id="INV-BAD",
            customer_id="CUST-100",
            issue_date=date(2026, 5, 10),
            due_date=date(2026, 5, 5),
            original_amount=Decimal("100.00"),
            currency="INR",
        )

    with pytest.raises(ValueError):
        Invoice(
            invoice_id="INV-ZERO",
            customer_id="CUST-100",
            issue_date=date(2026, 5, 1),
            due_date=date(2026, 5, 10),
            original_amount=Decimal("0.00"),
            currency="INR",
        )


def test_foreign_key_duplicate_prevention_and_currency_compatibility() -> None:
    """CanonicalFinancialDataset blocks missing FKs, duplicate keys, and currency mismatches."""
    inv = _inv()
    pay = _pay()

    # Missing invoice FK
    with pytest.raises(CanonicalIntegrityError, match="missing invoice_id"):
        CanonicalFinancialDataset(
            dataset_id="D1",
            dataset_partition="canonical_observed",
            origin="OBSERVED",
            observation_cutoff=date(2026, 7, 1),
            invoices=(inv,),
            payment_events=(pay,),
            payment_allocations=(
                PaymentAllocation(
                    allocation_id="A1",
                    payment_id="PAY-1",
                    invoice_id="INV-MISSING",
                    allocated_amount=Decimal("500.00"),
                    currency="INR",
                    allocation_date=date(2026, 6, 15),
                    allocation_status="confirmed",
                ),
            ),
        )

    # Currency mismatch
    usd_pay = _pay("PAY-USD", currency="USD")
    with pytest.raises(CanonicalIntegrityError, match="Currency mismatch"):
        CanonicalFinancialDataset(
            dataset_id="D2",
            dataset_partition="canonical_observed",
            origin="OBSERVED",
            observation_cutoff=date(2026, 7, 1),
            invoices=(inv,),
            payment_events=(usd_pay,),
            payment_allocations=(
                PaymentAllocation(
                    allocation_id="A1",
                    payment_id="PAY-USD",
                    invoice_id="INV-1",
                    allocated_amount=Decimal("500.00"),
                    currency="INR",
                    allocation_date=date(2026, 6, 15),
                    allocation_status="confirmed",
                ),
            ),
        )

    # Duplicate active (payment_id, invoice_id) pair prevention
    with pytest.raises(CanonicalIntegrityError, match="Duplicate active allocation"):
        CanonicalFinancialDataset(
            dataset_id="D3",
            dataset_partition="canonical_observed",
            origin="OBSERVED",
            observation_cutoff=date(2026, 7, 1),
            invoices=(inv,),
            payment_events=(pay,),
            payment_allocations=(
                PaymentAllocation(
                    allocation_id="A1",
                    payment_id="PAY-1",
                    invoice_id="INV-1",
                    allocated_amount=Decimal("400.00"),
                    currency="INR",
                    allocation_date=date(2026, 6, 15),
                    allocation_status="confirmed",
                ),
                PaymentAllocation(
                    allocation_id="A2",
                    payment_id="PAY-1",
                    invoice_id="INV-1",
                    allocated_amount=Decimal("400.00"),
                    currency="INR",
                    allocation_date=date(2026, 6, 16),
                    allocation_status="confirmed",
                ),
            ),
        )


def test_allocation_caps_overpayment_partial_split_and_adjustments() -> None:
    """Validate payment caps, invoice balance caps, explicit overpayment, splits, credit notes, and recovery."""
    inv1 = _inv("INV-1", amount="1000.00")
    inv2 = _inv("INV-2", amount="600.00")
    # Payment of 900 trying to allocate 700 + 300 = 1000 exceeds payment amount
    pay_split = _pay("PAY-SPLIT", amount="900.00")
    with pytest.raises(CanonicalIntegrityError, match="exceed transaction_amount"):
        CanonicalFinancialDataset(
            dataset_id="D-CAP",
            dataset_partition="canonical_observed",
            origin="OBSERVED",
            observation_cutoff=date(2026, 7, 1),
            invoices=(inv1, inv2),
            payment_events=(pay_split,),
            payment_allocations=(
                PaymentAllocation(
                    allocation_id="A1",
                    payment_id="PAY-SPLIT",
                    invoice_id="INV-1",
                    allocated_amount=Decimal("700.00"),
                    currency="INR",
                    allocation_date=date(2026, 6, 15),
                    allocation_status="confirmed",
                ),
                PaymentAllocation(
                    allocation_id="A2",
                    payment_id="PAY-SPLIT",
                    invoice_id="INV-2",
                    allocated_amount=Decimal("300.00"),
                    currency="INR",
                    allocation_date=date(2026, 6, 15),
                    allocation_status="confirmed",
                ),
            ),
        )

    # Unflagged overpayment rejected
    pay_over = _pay("PAY-OVER", amount="1150.00")
    with pytest.raises(CanonicalIntegrityError, match="without an explicit overpayment flag"):
        CanonicalFinancialDataset(
            dataset_id="D-OVER-ERR",
            dataset_partition="canonical_observed",
            origin="OBSERVED",
            observation_cutoff=date(2026, 7, 1),
            invoices=(inv1,),
            payment_events=(pay_over,),
            payment_allocations=(
                PaymentAllocation(
                    allocation_id="A-OVER",
                    payment_id="PAY-OVER",
                    invoice_id="INV-1",
                    allocated_amount=Decimal("1150.00"),
                    currency="INR",
                    allocation_date=date(2026, 6, 15),
                    allocation_status="confirmed",
                    is_overpayment=False,
                ),
            ),
        )

    # Flagged overpayment succeeds and reconciles exact overpayment_amount
    ds_over = CanonicalFinancialDataset(
        dataset_id="D-OVER-OK",
        dataset_partition="canonical_observed",
        origin="OBSERVED",
        observation_cutoff=date(2026, 7, 1),
        invoices=(inv1,),
        payment_events=(pay_over,),
        payment_allocations=(
            PaymentAllocation(
                allocation_id="A-OVER",
                payment_id="PAY-OVER",
                invoice_id="INV-1",
                allocated_amount=Decimal("1150.00"),
                currency="INR",
                allocation_date=date(2026, 6, 15),
                allocation_status="confirmed",
                is_overpayment=True,
            ),
        ),
    )
    bal_over = ds_over.get_invoice_balance("INV-1")
    assert bal_over.confirmed_paid == Decimal("1150.00")
    assert bal_over.confirmed_outstanding == Decimal("0.00")
    assert bal_over.overpayment_amount == Decimal("150.00")

    # Write-off + partial recovery reconciliation
    inv_rec = _inv("INV-REC", amount="1000.00", issue_date=date(2026, 1, 1), due_date=date(2026, 1, 31))
    pay_rec = _pay("PAY-REC", amount="350.00", tx_date=date(2026, 5, 1))
    bal_rec = compute_invoice_ledger_balance(
        inv_rec,
        allocations=(
            PaymentAllocation(
                allocation_id="A-REC",
                payment_id="PAY-REC",
                invoice_id="INV-REC",
                allocated_amount=Decimal("350.00"),
                currency="INR",
                allocation_date=date(2026, 5, 1),
                allocation_status="confirmed",
                is_post_writeoff_recovery=True,
            ),
        ),
        adjustments=(
            InvoiceAdjustment(
                adjustment_id="ADJ-WO",
                invoice_id="INV-REC",
                adjustment_type="write_off",
                adjustment_amount=Decimal("1000.00"),
                currency="INR",
                effective_date=date(2026, 3, 20),
            ),
            InvoiceAdjustment(
                adjustment_id="ADJ-REC",
                invoice_id="INV-REC",
                adjustment_type="recovery_adjustment",
                adjustment_amount=Decimal("350.00"),
                currency="INR",
                effective_date=date(2026, 5, 1),
            ),
        ),
        payment_dates={"PAY-REC": date(2026, 5, 1)},
    )
    assert bal_rec.gross_write_off_amount == Decimal("1000.00")
    assert bal_rec.post_writeoff_recovery_adjustments == Decimal("350.00")
    assert bal_rec.net_written_off_amount == Decimal("650.00")
    assert bal_rec.confirmed_paid == Decimal("350.00")
    assert bal_rec.confirmed_outstanding == Decimal("0.00")


def test_chronology_provenance_separation_and_mvp_adapters() -> None:
    """Validate status/event chronology, provenance isolation guards, and MVP adapters."""
    inv = _inv("INV-CH", issue_date=date(2026, 6, 10), due_date=date(2026, 6, 25))
    with pytest.raises(CanonicalIntegrityError, match="Non-monotonic InvoiceStatusHistory"):
        CanonicalFinancialDataset(
            dataset_id="D-CHR",
            dataset_partition="canonical_observed",
            origin="OBSERVED",
            observation_cutoff=date(2026, 7, 1),
            invoices=(inv,),
            status_history=(
                InvoiceStatusHistory(
                    status_event_id="S1",
                    invoice_id="INV-CH",
                    status="disputed",
                    effective_at=datetime(2026, 6, 20, 12, 0, tzinfo=timezone.utc),
                ),
                InvoiceStatusHistory(
                    status_event_id="S2",
                    invoice_id="INV-CH",
                    status="issued",
                    effective_at=datetime(2026, 6, 15, 8, 0, tzinfo=timezone.utc),
                ),
            ),
        )

    synth_inv = _inv("INV-S", origin="SYNTHETIC", partition="synthetic_event_lab")
    with pytest.raises(ProvenanceContaminationError):
        CanonicalFinancialDataset(
            dataset_id="D-MIX",
            dataset_partition="canonical_observed",
            origin="OBSERVED",
            observation_cutoff=date(2026, 7, 1),
            invoices=(inv, synth_inv),
        )

    with pytest.raises(ProvenanceContaminationError):
        assert_no_synthetic_contamination([synth_inv], context="historical_eval")

    # MVP adapters work cleanly on existing schemas without duplication
    rec_uuid = uuid4()
    pay_uuid = uuid4()
    match_uuid = uuid4()
    norm_inv = NormalizedFinancialRecord(
        record_id=rec_uuid,
        record_type="invoice",
        record_number="INV-1042",
        buyer_name="ABC Manufacturing Pvt Ltd",
        seller_name="XYZ Components Pvt Ltd",
        issue_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        currency="INR",
        total_amount=Decimal("100000.00"),
        extraction_status="verified",
    )
    norm_tx = NormalizedBankTransaction(
        payment_id=pay_uuid,
        external_reference="UTR-DEMO-AX9-001",
        transaction_date=date(2026, 12, 3),
        amount=Decimal("30000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC Manufacturing Pvt Ltd",
        receiver_name="XYZ Components Pvt Ltd",
        reference_text="INV-1042",
        extraction_status="verified",
    )
    existing_match = ExistingPaymentMatch(
        id=match_uuid,
        payment_id=pay_uuid,
        invoice_record_id=rec_uuid,
        allocated_amount=Decimal("30000.00"),
        currency="INR",
        match_status="confirmed",
        match_reasons=["Exact invoice number"],
    )
    c_inv = Invoice.from_normalized_financial_record(norm_inv, customer_id="CUST-ABC", invoice_status="partially_paid")
    c_pay = PaymentEvent.from_normalized_bank_transaction(norm_tx, payer_id="CUST-ABC", payee_id="SELLER-XYZ")
    c_alloc = PaymentAllocation.from_existing_payment_match(
        existing_match, currency="INR", allocation_date=date(2026, 12, 3)
    )
    ds = CanonicalFinancialDataset(
        dataset_id="LL-DEMO-001",
        dataset_partition="canonical_observed",
        origin="OBSERVED",
        observation_cutoff=date(2026, 12, 10),
        invoices=(c_inv,),
        payment_events=(c_pay,),
        payment_allocations=(c_alloc,),
    )
    assert ds.get_invoice_balance(str(rec_uuid)).confirmed_outstanding == Decimal("70000.00")
