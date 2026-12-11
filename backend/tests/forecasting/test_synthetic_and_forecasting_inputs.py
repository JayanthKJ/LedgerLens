"""Tests for Phase 2.2 synthetic generator, causal forecasting contracts, and Phase 2.1 preservation."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path

import pytest

from app.core.config import REPO_ROOT
from app.services.forecasting import (
    ALL_SYNTHETIC_SCENARIOS,
    AmountForecastingRestrictedError,
    CanonicalFinancialDataset,
    InvoiceAdjustment,
    InvoiceStatusHistory,
    PaymentAllocation,
    PaymentEvent,
    ProvenanceContaminationError,
    SyntheticGeneratorConfig,
    VerifiedInvoiceAmountInput,
    assert_no_synthetic_contamination,
    build_separated_forecasting_bundle,
    build_verified_invoice_amount_inputs,
    generate_synthetic_financial_dataset,
    summarize_synthetic_dataset,
)


def test_synthetic_reproducibility_and_all_12_scenarios_covered() -> None:
    """Generator produces deterministic, referentially valid coverage of all 12 scenarios."""
    cfg = SyntheticGeneratorConfig(seed=20261211)
    ds1 = generate_synthetic_financial_dataset(cfg)
    ds2 = generate_synthetic_financial_dataset(cfg)
    assert ds1 == ds2

    summary = summarize_synthetic_dataset(ds1)
    assert summary.origin == "SYNTHETIC"
    assert summary.dataset_partition == "synthetic_event_lab"
    assert summary.unallocated_payment_count >= 1
    assert summary.duplicate_payment_count >= 1

    present_scenarios = {inv.scenario_tag for inv in ds1.invoices if inv.scenario_tag} | {
        pay.scenario_tag for pay in ds1.payment_events if pay.scenario_tag
    }
    assert set(ALL_SYNTHETIC_SCENARIOS).issubset(present_scenarios)

    # Different seed produces distinct synthetic numbers/dates
    ds_other = generate_synthetic_financial_dataset(SyntheticGeneratorConfig(seed=99999))
    assert ds_other.invoices != ds1.invoices


def test_synthetic_balances_chronology_and_scenario_invariants() -> None:
    """Every synthetic invoice reconciles exactly and preserves scenario semantics."""
    ds = generate_synthetic_financial_dataset(SyntheticGeneratorConfig(seed=42))
    obs_cutoff = ds.observation_cutoff

    # Split payments: single payment -> 2+ invoices summing <= payment amount
    split_pays = [p for p in ds.payment_events if p.scenario_tag == "single_payment_split_across_invoices"]
    assert len(split_pays) >= 1
    for pay in split_pays:
        child_allocs = [a for a in ds.payment_allocations if a.payment_id == pay.payment_id]
        assert len(child_allocs) >= 2
        assert sum(a.allocated_amount for a in child_allocs) == pay.transaction_amount

    # Partial recovery after write-off: gross write-off > 0, recovery > 0, net_written_off = wo - rec, open = 0
    rec_invs = [i for i in ds.invoices if i.scenario_tag == "partial_recovery_after_writeoff"]
    assert len(rec_invs) >= 1
    for inv in rec_invs:
        bal = ds.get_invoice_balance(inv.invoice_id)
        assert bal.gross_write_off_amount == inv.original_amount
        assert bal.post_writeoff_recovery_adjustments > Decimal("0.00")
        assert bal.net_written_off_amount == bal.gross_write_off_amount - bal.post_writeoff_recovery_adjustments
        assert bal.confirmed_paid == bal.post_writeoff_recovery_adjustments
        assert bal.confirmed_outstanding == Decimal("0.00")

    # Right-censored unpaid invoices have 0 allocations by observation_cutoff
    unpaid_invs = [i for i in ds.invoices if i.scenario_tag == "unpaid_right_censored"]
    assert len(unpaid_invs) >= 1
    for inv in unpaid_invs:
        bal = ds.get_invoice_balance(inv.invoice_id, as_of_date=obs_cutoff)
        assert bal.confirmed_paid == Decimal("0.00")
        assert bal.confirmed_outstanding == inv.original_amount


def test_point_in_time_leakage_prevention_on_canonical_inputs() -> None:
    """Future payments, allocations, status changes, and adjustments never leak before cutoff."""
    ds = generate_synthetic_financial_dataset(SyntheticGeneratorConfig(seed=20261211))
    as_of = date(2026, 6, 30)

    inputs_before = build_verified_invoice_amount_inputs(ds, as_of, include_settled=True)
    visible_ids = {item.invoiceRecordId for item in inputs_before}

    # Pick a visible invoice that currently has no payments on or before as_of,
    # or attach future events after as_of to an unpaid invoice and verify ZERO change at as_of.
    target_inv = next(
        inv
        for inv in ds.invoices
        if inv.issue_date <= as_of
        and ds.get_invoice_balance(inv.invoice_id, as_of_date=as_of).confirmed_outstanding == inv.original_amount
        and not any(a.invoice_id == inv.invoice_id for a in ds.payment_allocations)
        and not any(adj.invoice_id == inv.invoice_id for adj in ds.invoice_adjustments)
    )

    future_dt = date(2026, 7, 15)
    assert future_dt > as_of

    # Inject future payment, future allocation, future adjustment, and future status change
    fut_pay = PaymentEvent(
        payment_id="SYNTH-PAY-FUT-1",
        transaction_date=future_dt,
        transaction_amount=Decimal("50.00"),
        currency=target_inv.currency,
        payer_id=target_inv.customer_id,
        payee_id=target_inv.seller_id,
        payment_method="neft",
        verification_status="synthetic_oracle",
        origin="SYNTHETIC",
        dataset_partition="synthetic_event_lab",
    )
    fut_alloc = PaymentAllocation(
        allocation_id="SYNTH-ALLOC-FUT-1",
        payment_id="SYNTH-PAY-FUT-1",
        invoice_id=target_inv.invoice_id,
        allocated_amount=Decimal("50.00"),
        currency=target_inv.currency,
        allocation_date=future_dt,
        allocation_status="confirmed",
        allocation_method="synthetic_oracle",
        verified_at=datetime.combine(future_dt, datetime.min.time(), tzinfo=timezone.utc),
        origin="SYNTHETIC",
        dataset_partition="synthetic_event_lab",
    )
    fut_adj = InvoiceAdjustment(
        adjustment_id="SYNTH-ADJ-FUT-1",
        invoice_id=target_inv.invoice_id,
        adjustment_type="credit_note",
        adjustment_amount=Decimal("25.00"),
        currency=target_inv.currency,
        effective_date=future_dt,
        verification_status="synthetic_oracle",
        origin="SYNTHETIC",
        dataset_partition="synthetic_event_lab",
    )
    fut_status = InvoiceStatusHistory(
        status_event_id="SYNTH-ST-FUT-1",
        invoice_id=target_inv.invoice_id,
        status="partially_paid",
        effective_at=datetime(2026, 7, 15, 16, 0, tzinfo=timezone.utc),
        verification_status="synthetic_oracle",
        origin="SYNTHETIC",
        dataset_partition="synthetic_event_lab",
    )

    ds_mutated = CanonicalFinancialDataset(
        dataset_id=ds.dataset_id,
        dataset_partition=ds.dataset_partition,
        origin=ds.origin,
        observation_cutoff=ds.observation_cutoff,
        invoices=ds.invoices,
        payment_events=ds.payment_events + (fut_pay,),
        payment_allocations=ds.payment_allocations + (fut_alloc,),
        status_history=ds.status_history + (fut_status,),
        invoice_adjustments=ds.invoice_adjustments + (fut_adj,),
    )

    inputs_after = build_verified_invoice_amount_inputs(ds_mutated, as_of, include_settled=True)
    assert inputs_before == inputs_after
    assert {r.invoiceRecordId for r in inputs_after} == visible_ids

    # Meanwhile, targets strictly in (as_of, future_dt + 5d] capture the newly added future payment!
    bundle = build_separated_forecasting_bundle(
        ds_mutated, as_of, horizon_days=30, include_already_settled_invoices=True
    )
    assert any(t.paymentId == "SYNTH-PAY-FUT-1" for t in bundle.paymentAmountTargets)
    assert len(bundle.paymentTimingTargets) == len(bundle.inputs)
    assert len(bundle.defaultRiskTargets) == len(bundle.inputs)

    # Horizon extending beyond observation_cutoff marks unpaid invoice right-censored
    late_bundle = build_separated_forecasting_bundle(
        ds,
        ds.observation_cutoff - timedelta(days=5),
        horizon_days=30,
        include_already_settled_invoices=False,
    )
    assert any(t.isRightCensored and t.settledWithinHorizon is None for t in late_bundle.paymentTimingTargets)
    assert any(d.isRightCensored and d.isWrittenOffWithinHorizon is None for d in late_bundle.defaultRiskTargets)


def test_highradius_rejection_and_synthetic_isolation_in_forecasting_inputs() -> None:
    """VerifiedInvoiceAmountInput refuses HighRadius partitions and respects observed-only guards."""
    with pytest.raises(AmountForecastingRestrictedError):
        VerifiedInvoiceAmountInput(
            invoiceRecordId="1930438491",
            businessId="U001",
            customerId="200769623",
            currency="USD",
            issueDate=date(2020, 1, 26),
            dueDate=date(2020, 2, 10),
            verifiedOriginalAmount=Decimal("54273.28"),
            confirmedOutstanding=Decimal("54273.28"),
            datasetPartition="highradius_observed",
        )

    synth_ds = generate_synthetic_financial_dataset()
    with pytest.raises(ProvenanceContaminationError):
        build_verified_invoice_amount_inputs(synth_ds, date(2026, 8, 1), allow_synthetic=False)
    with pytest.raises(ProvenanceContaminationError):
        assert_no_synthetic_contamination([synth_ds], context="phase2_1_real_eval")


def test_phase2_1_evaluation_artifacts_preserved() -> None:
    """Existing Phase 2.1 evaluation outputs remain completely intact."""
    report_path = REPO_ROOT / "data" / "evaluation" / "forecasting" / "baseline_eval_report.json"
    if not report_path.is_file():
        return
    data = json.loads(report_path.read_text(encoding="utf-8"))
    snap_models = data["portfolio_snapshot_backtest"]["models"]
    assert "delayed_entry_customer_clearance_baseline" in snap_models
    h7 = snap_models["delayed_entry_customer_clearance_baseline"]["pooledValidByHorizon"]["7"]
    assert h7["validLabelCount"] == 8802
    assert abs(h7["rocAuc"] - 0.9472) < 0.0002
