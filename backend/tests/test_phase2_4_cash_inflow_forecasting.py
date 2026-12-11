"""Comprehensive Phase 2.4 tests for causal snapshots, cash-inflow engine, persistence, backtesting, and APIs."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.models import (
    BankTransaction,
    Discrepancy,
    Document,
    FinancialRecord,
    ForecastEvaluation,
    ForecastInvoiceSnapshot,
    ForecastRun,
    ForecastTimeBucket,
    InvoiceAdjustmentRecord,
    Party,
    PaymentMatch,
    VerificationEvent,
)
from app.services.forecasting import (
    AGING_BASELINE_NAME,
    DUE_DATE_BASELINE_NAME,
    INFLOW_MODEL_NAME,
    build_point_in_time_snapshot,
    generate_cash_inflow_forecast,
    run_cash_inflow_backtest,
)


def _utc_dt(d: date, hour: int = 12) -> datetime:
    return datetime(d.year, d.month, d.day, hour, 0, 0, tzinfo=timezone.utc)


def _seed_doc(db: Session, suffix: str, doc_type: str = "invoice") -> Document:
    doc = Document(
        original_filename=f"{doc_type}-{suffix}.pdf",
        storage_path=f"/tmp/{doc_type}-{suffix}.pdf",
        mime_type="application/pdf",
        file_size_bytes=512,
        sha256_checksum=f"{uuid4().hex}{uuid4().hex}"[:64],
        document_type=doc_type,
        processing_status="processed",
    )
    db.add(doc)
    db.flush()
    return doc


def _seed_party(db: Session, name: str) -> Party:
    party = Party(legal_name=name, normalized_name=name.upper())
    db.add(party)
    db.flush()
    return party


def _seed_invoice(
    db: Session,
    *,
    buyer: Party,
    seller: Optional[Party],
    number: str,
    currency: Optional[str],
    amount: Optional[Decimal],
    issue_date: Optional[date],
    due_date: Optional[date],
    record_status: str = "extracted",
    record_type: str = "invoice",
) -> FinancialRecord:
    doc = _seed_doc(db, number, "invoice" if record_type == "invoice" else record_type)
    rec = FinancialRecord(
        document_id=doc.id,
        record_type=record_type,
        record_number=number,
        buyer_party_id=buyer.id,
        seller_party_id=seller.id if seller else None,
        issue_date=issue_date,
        due_date=due_date,
        currency=currency,
        total_amount=amount,
        extraction_status="extracted",
        record_status=record_status,
        extraction_data={"seeded": True},
        created_at=_utc_dt(issue_date or date(2026, 1, 1), 9),
    )
    db.add(rec)
    db.flush()
    return rec


def _seed_confirmed_payment(
    db: Session,
    *,
    inv: FinancialRecord,
    amount: Decimal,
    tx_date: date,
    match_status: str = "confirmed",
    reversed_at: Optional[datetime] = None,
    decision: Optional[str] = "approved",
    is_overpayment: bool = False,
) -> tuple[BankTransaction, PaymentMatch]:
    doc = _seed_doc(db, f"pay-{uuid4().hex[:8]}", "bank_statement")
    pay = BankTransaction(
        document_id=doc.id,
        external_reference=f"UTR-{uuid4().hex[:10].upper()}",
        transaction_date=tx_date,
        amount=amount,
        currency=inv.currency or "INR",
        direction="credit",
        verification_status="verified",
        created_at=_utc_dt(tx_date, 10),
    )
    db.add(pay)
    db.flush()

    m = PaymentMatch(
        payment_id=pay.id,
        invoice_record_id=inv.id,
        allocated_amount=amount,
        currency=inv.currency or "INR",
        match_status=match_status,
        allocation_method="manual_review",
        is_overpayment=is_overpayment,
        verified_at=_utc_dt(tx_date, 14) if match_status in {"confirmed", "reversed"} else None,
        reversed_at=reversed_at,
        created_at=_utc_dt(tx_date, 11),
    )
    db.add(m)
    db.flush()

    if decision is not None:
        ev = VerificationEvent(
            payment_match_id=m.id,
            decision=decision,
            reviewer_name="auditor",
            created_at=_utc_dt(tx_date, 14),
        )
        db.add(ev)
        if match_status == "reversed" and reversed_at is not None:
            db.add(
                VerificationEvent(
                    payment_match_id=m.id,
                    decision="reversed",
                    reviewer_name="auditor",
                    created_at=reversed_at,
                )
            )
        db.flush()
    return pay, m


def test_phase2_4_migration_tables_present(pg_engine: Engine) -> None:
    """Verify Alembic 0004 tables exist alongside all Phase 1–2.3 tables."""
    inspector = inspect(pg_engine)
    table_names = set(inspector.get_table_names())
    assert {
        "forecast_runs",
        "forecast_invoice_snapshots",
        "forecast_time_buckets",
        "forecast_evaluations",
    }.issubset(table_names)


def test_phase2_4_openapi_endpoints_registered(api_client: TestClient) -> None:
    """Verify FastAPI OpenAPI spec exposes all 8 Phase 2.4 forecasting endpoints."""
    spec = api_client.app.openapi()
    actual_ops = {
        (method.upper(), path)
        for path, methods in spec["paths"].items()
        for method in methods
        if method.lower() in {"get", "post", "patch", "put", "delete"}
    }
    expected_forecasting_ops = {
        ("POST", "/api/v1/forecasting/runs"),
        ("GET", "/api/v1/forecasting/runs"),
        ("GET", "/api/v1/forecasting/runs/{run_id}"),
        ("GET", "/api/v1/forecasting/runs/{run_id}/buckets"),
        ("GET", "/api/v1/forecasting/runs/{run_id}/invoices"),
        ("GET", "/api/v1/forecasting/runs/{run_id}/customers"),
        ("POST", "/api/v1/forecasting/backtest"),
        ("GET", "/api/v1/forecasting/evaluations"),
        ("GET", "/api/v1/forecasting/metadata"),
    }
    assert expected_forecasting_ops.issubset(actual_ops)


def test_snapshot_point_in_time_leakage_prevention_and_reproducibility(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Events after snapshot_as_of (payments, reversals, adjustments, later invoices) must not leak."""
    cutoff = date(2026, 3, 1)
    with db_session_factory() as db:
        buyer = _seed_party(db, "Acme Retail Ltd")
        seller = _seed_party(db, "LedgerLens Corp")

        inv_open = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-P24-001",
            currency="INR",
            amount=Decimal("1000.00"),
            issue_date=date(2026, 2, 1),
            due_date=date(2026, 3, 15),
        )
        # Future invoice posted AFTER cutoff must not appear in snapshot at cutoff
        _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-P24-FUTURE",
            currency="INR",
            amount=Decimal("5000.00"),
            issue_date=date(2026, 3, 5),
            due_date=date(2026, 4, 5),
        )
        # Prior partial payment before cutoff
        _seed_confirmed_payment(
            db, inv=inv_open, amount=Decimal("250.00"), tx_date=date(2026, 2, 20)
        )
        db.commit()

        snap_before = build_point_in_time_snapshot(db, cutoff)
        assert [s.invoice_number for s in snap_before.eligible_invoices] == ["INV-P24-001"]
        assert snap_before.eligible_invoices[0].confirmed_paid == Decimal("250.00")
        assert snap_before.eligible_invoices[0].confirmed_outstanding == Decimal("750.00")

        # Now mutate ledger AFTER cutoff: settle invoice, add adjustment, reverse nothing before cutoff
        _seed_confirmed_payment(
            db, inv=inv_open, amount=Decimal("750.00"), tx_date=date(2026, 3, 10)
        )
        db.add(
            InvoiceAdjustmentRecord(
                invoice_record_id=inv_open.id,
                adjustment_type="credit_note",
                adjustment_amount=Decimal("100.00"),
                currency="INR",
                effective_date=date(2026, 3, 12),
                verification_status="verified",
            )
        )
        db.commit()

        # Recomputing historical snapshot at cutoff must match bit-for-bit!
        snap_after = build_point_in_time_snapshot(db, cutoff)
        assert snap_after == snap_before

        # Whereas snapshot at 2026-03-15 sees settlement & future invoice
        snap_later = build_point_in_time_snapshot(db, date(2026, 3, 15))
        nums = {s.invoice_number for s in snap_later.eligible_invoices}
        assert "INV-P24-FUTURE" in nums
        assert "INV-P24-001" not in nums  # settled by 2026-03-10


def test_eligibility_rules_adjustments_reversals_writeoff_recovery_and_conflicts(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify ledger math, pending exclusion, reversal restoration, write-off + recovery, and exclusion reasons."""
    cutoff = date(2026, 4, 1)
    with db_session_factory() as db:
        buyer = _seed_party(db, "Beta Logistics")
        seller = _seed_party(db, "VendorCo")

        # 1. Eligible with debit (+200), credit (-100), waiver (-50), confirmed pay (300), pending (150), reversed (100)
        # net_collectible = 1000 + 200 - 100 - 50 = 1050; confirmed_paid = 300 => outstanding = 750
        inv_complex = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-COMPLEX",
            currency="INR",
            amount=Decimal("1000.00"),
            issue_date=date(2026, 3, 1),
            due_date=date(2026, 4, 10),
        )
        for adj_type, amt in [("debit_note", "200.00"), ("credit_note", "100.00"), ("fee_waiver", "50.00")]:
            db.add(
                InvoiceAdjustmentRecord(
                    invoice_record_id=inv_complex.id,
                    adjustment_type=adj_type,
                    adjustment_amount=Decimal(amt),
                    currency="INR",
                    effective_date=date(2026, 3, 15),
                    verification_status="verified",
                )
            )
        _seed_confirmed_payment(db, inv=inv_complex, amount=Decimal("300.00"), tx_date=date(2026, 3, 20))
        _seed_confirmed_payment(
            db,
            inv=inv_complex,
            amount=Decimal("150.00"),
            tx_date=date(2026, 3, 25),
            match_status="pending_review",
            decision=None,
        )
        _seed_confirmed_payment(
            db,
            inv=inv_complex,
            amount=Decimal("100.00"),
            tx_date=date(2026, 3, 22),
            match_status="reversed",
            reversed_at=_utc_dt(date(2026, 3, 28)),
        )

        # 2. Overpaid invoice -> excluded ("settled_or_overpaid")
        inv_over = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-OVERPAID",
            currency="INR",
            amount=Decimal("500.00"),
            issue_date=date(2026, 3, 1),
            due_date=date(2026, 4, 10),
        )
        _seed_confirmed_payment(
            db, inv=inv_over, amount=Decimal("600.00"), tx_date=date(2026, 3, 20), is_overpayment=True
        )

        # 3. Full write-off without recovery -> excluded ("written_off_no_reinstatement")
        inv_wo = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-WO",
            currency="INR",
            amount=Decimal("400.00"),
            issue_date=date(2026, 3, 1),
            due_date=date(2026, 4, 10),
        )
        db.add(
            InvoiceAdjustmentRecord(
                invoice_record_id=inv_wo.id,
                adjustment_type="write_off",
                adjustment_amount=Decimal("400.00"),
                currency="INR",
                effective_date=date(2026, 3, 25),
                verification_status="verified",
            )
        )

        # 4. Write-off with partial recovery -> eligible for reinstated unpaid balance (400 - (400 - 150) = 150)
        inv_recov = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-RECOV",
            currency="INR",
            amount=Decimal("400.00"),
            issue_date=date(2026, 3, 1),
            due_date=date(2026, 4, 10),
        )
        db.add(
            InvoiceAdjustmentRecord(
                invoice_record_id=inv_recov.id,
                adjustment_type="write_off",
                adjustment_amount=Decimal("400.00"),
                currency="INR",
                effective_date=date(2026, 3, 20),
                verification_status="verified",
            )
        )
        db.add(
            InvoiceAdjustmentRecord(
                invoice_record_id=inv_recov.id,
                adjustment_type="recovery_adjustment",
                adjustment_amount=Decimal("150.00"),
                currency="INR",
                effective_date=date(2026, 3, 29),
                verification_status="verified",
            )
        )

        # 5. Critical open conflict -> excluded ("unresolved_critical_conflict")
        inv_conflict = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-CONFLICT",
            currency="INR",
            amount=Decimal("900.00"),
            issue_date=date(2026, 3, 1),
            due_date=date(2026, 4, 10),
        )
        db.add(
            Discrepancy(
                related_record_id=inv_conflict.id,
                discrepancy_type="duplicate_document",
                description="Critical unresolved duplicate conflict",
                severity="high",
                status="open",
                created_at=_utc_dt(date(2026, 3, 18)),
            )
        )

        # 6. Missing due_date, missing currency, and non-invoice (PO)
        _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-NO-DUE",
            currency="INR",
            amount=Decimal("200.00"),
            issue_date=date(2026, 3, 1),
            due_date=None,
        )
        _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-NO-CURR",
            currency=None,
            amount=Decimal("200.00"),
            issue_date=date(2026, 3, 1),
            due_date=date(2026, 4, 10),
        )
        _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="PO-IGNORE",
            currency="INR",
            amount=Decimal("999.00"),
            issue_date=date(2026, 3, 1),
            due_date=date(2026, 4, 10),
            record_type="purchase_order",
        )
        db.commit()

        snap = build_point_in_time_snapshot(db, cutoff)
        elig_map = {s.invoice_number: s for s in snap.eligible_invoices}
        excl_map = {s.invoice_number: s for s in snap.excluded_invoices}

        assert set(elig_map.keys()) == {"INV-COMPLEX", "INV-RECOV"}
        assert elig_map["INV-COMPLEX"].net_collectible_amount == Decimal("1050.00")
        assert elig_map["INV-COMPLEX"].confirmed_paid == Decimal("300.00")
        assert elig_map["INV-COMPLEX"].pending_payment == Decimal("150.00")
        assert elig_map["INV-COMPLEX"].confirmed_outstanding == Decimal("750.00")
        assert elig_map["INV-RECOV"].confirmed_outstanding == Decimal("150.00")
        assert elig_map["INV-RECOV"].write_off_recovery_state == "partially_recovered"

        assert excl_map["INV-OVERPAID"].exclusion_reason == "overpaid_no_collectible_balance"
        assert excl_map["INV-OVERPAID"].overpayment_amount == Decimal("100.00")
        assert excl_map["INV-WO"].exclusion_reason == "written_off_or_cancelled"
        assert excl_map["INV-CONFLICT"].exclusion_reason == "unresolved_critical_conflict"
        assert excl_map["INV-NO-DUE"].exclusion_reason == "missing_due_date"
        assert excl_map["INV-NO-CURR"].exclusion_reason == "missing_or_unsupported_currency"
        assert "PO-IGNORE" not in elig_map and "PO-IGNORE" not in excl_map


def test_currency_isolation_monotonicity_reconciliation_and_scenarios(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify multi-currency separation, monotonic F(t), exact bucket sums, and conservative <= expected <= optimistic."""
    cutoff = date(2026, 5, 1)
    with db_session_factory() as db:
        buyer_in = _seed_party(db, "Mumbai Distributors")
        buyer_us = _seed_party(db, "Austin Imports LLC")
        seller = _seed_party(db, "LedgerLens Corp")

        # Seed 22 historical cleared INR invoices so calibrated uncertainty + KM are active (>= 20 cleared)
        for i in range(22):
            iss = date(2026, 1, 1) + timedelta(days=i)
            due = iss + timedelta(days=30)
            pay_dt = due + timedelta(days=(i % 15) - 3)  # delays -3 .. +11 days
            hist_inv = _seed_invoice(
                db,
                buyer=buyer_in if i % 2 == 0 else buyer_us,
                seller=seller,
                number=f"HIST-{i:03d}",
                currency="INR",
                amount=Decimal("1000.00"),
                issue_date=iss,
                due_date=due,
            )
            _seed_confirmed_payment(db, inv=hist_inv, amount=Decimal("1000.00"), tx_date=pay_dt)

        # Open INR invoice and open USD invoice at cutoff
        _seed_invoice(
            db,
            buyer=buyer_in,
            seller=seller,
            number="OPEN-INR-1",
            currency="INR",
            amount=Decimal("1234.56"),
            issue_date=date(2026, 4, 1),
            due_date=date(2026, 5, 10),
        )
        _seed_invoice(
            db,
            buyer=buyer_us,
            seller=seller,
            number="OPEN-USD-1",
            currency="USD",
            amount=Decimal("500.00"),
            issue_date=date(2026, 4, 10),
            due_date=date(2026, 5, 20),
        )
        db.commit()

        snap = build_point_in_time_snapshot(db, cutoff)
        fc_cons = generate_cash_inflow_forecast(snap, horizon_days=60, scenario="conservative")
        fc_exp = generate_cash_inflow_forecast(snap, horizon_days=60, scenario="expected")
        fc_opt = generate_cash_inflow_forecast(snap, horizon_days=60, scenario="optimistic")

        assert fc_exp.data_sufficiency == "sufficient_customer_history"
        assert fc_exp.uncertainty_calibrated is False
        assert fc_exp.model_metadata["scenario_method"] == "empirical_delay_iqr_sensitivity"
        assert {cs.currency for cs in fc_exp.currency_summaries} == {"INR", "USD"}

        for curr in ("INR", "USD"):
            c_summary = next(cs for cs in fc_cons.currency_summaries if cs.currency == curr)
            e_summary = next(cs for cs in fc_exp.currency_summaries if cs.currency == curr)
            o_summary = next(cs for cs in fc_opt.currency_summaries if cs.currency == curr)
            assert c_summary.expected_inflow_horizon <= e_summary.expected_inflow_horizon <= o_summary.expected_inflow_horizon

            daily_sum = sum(
                (b.expected_inflow for b in fc_exp.daily_buckets if b.currency == curr),
                Decimal("0.00"),
            )
            weekly_sum = sum(
                (b.expected_inflow for b in fc_exp.weekly_buckets if b.currency == curr),
                Decimal("0.00"),
            )
            monthly_sum = sum(
                (b.expected_inflow for b in fc_exp.monthly_buckets if b.currency == curr),
                Decimal("0.00"),
            )
            assert daily_sum == e_summary.expected_inflow_horizon
            assert weekly_sum == e_summary.expected_inflow_horizon
            assert monthly_sum == e_summary.expected_inflow_horizon
            assert e_summary.expected_inflow_horizon <= e_summary.total_confirmed_outstanding

        # Verify monotonicity & bounds per eligible invoice
        for contrib in fc_exp.invoice_contributions:
            if not contrib.snapshot.is_eligible:
                continue
            probs = [contrib.daily_cumulative_probabilities[d] for d in sorted(contrib.daily_cumulative_probabilities)]
            assert all(Decimal("0") <= p <= Decimal("1") for p in probs)
            assert probs == sorted(probs)
            assert all(v >= Decimal("0.00") for v in contrib.daily_expected_inflows.values())


def test_forecast_api_idempotency_immutability_and_backtesting(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Test forecast persistence, idempotent replay, immutability, backtesting with right-censoring, and error responses."""
    cutoff = date(2026, 3, 1)
    obs_cutoff = date(2026, 4, 15)  # 45 days after 2026-03-01 -> 60d and 90d horizons must be censored!

    with db_session_factory() as db:
        buyer = _seed_party(db, "Gamma Enterprises")
        seller = _seed_party(db, "LedgerLens Corp")
        inv1 = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="BT-INV-1",
            currency="USD",
            amount=Decimal("800.00"),
            issue_date=date(2026, 2, 1),
            due_date=date(2026, 3, 5),
        )
        inv2 = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="BT-INV-2",
            currency="USD",
            amount=Decimal("200.00"),
            issue_date=date(2026, 2, 5),
            due_date=date(2026, 3, 20),
        )
        # Settled at cutoff+10 (inside 14d, 30d)
        _seed_confirmed_payment(db, inv=inv1, amount=Decimal("800.00"), tx_date=date(2026, 3, 11))
        # Settled at cutoff+25 (inside 30d)
        _seed_confirmed_payment(db, inv=inv2, amount=Decimal("200.00"), tx_date=date(2026, 3, 26))
        db.commit()

    # 1. Metadata endpoint
    meta_resp = api_client.get(f"/api/v1/forecasting/metadata?snapshot_as_of={cutoff.isoformat()}")
    assert meta_resp.status_code == 200
    meta = meta_resp.json()
    assert meta["model_name"] == INFLOW_MODEL_NAME
    assert meta["scope"] == "receivables_cash_inflow_only"
    assert meta["current_eligible_invoice_count"] == 2
    assert meta["current_data_sufficiency"] == "insufficient_history"

    # 2. Generate run (first time -> idempotent_replay=False)
    create_payload = {
        "snapshot_as_of": cutoff.isoformat(),
        "horizon_days": 90,
        "scenario": "expected",
        "currency_filter": "usd",
    }
    r1 = api_client.post("/api/v1/forecasting/runs", json=create_payload)
    assert r1.status_code == 201
    d1 = r1.json()
    assert d1["idempotent_replay"] is False
    run_id = d1["run"]["id"]
    assert d1["run"]["eligible_invoice_count"] == 2
    assert d1["run"]["currency_summaries"][0]["total_confirmed_outstanding"] == 1000.0

    # 3. Generate same run again -> idempotent_replay=True, exact same run UUID
    r2 = api_client.post("/api/v1/forecasting/runs", json=create_payload)
    assert r2.status_code == 201
    d2 = r2.json()
    assert d2["idempotent_replay"] is True
    assert d2["run"]["id"] == run_id

    # 4. Retrieve list, detail, buckets, invoices, customers
    assert api_client.get("/api/v1/forecasting/runs").json()["total"] == 1
    assert api_client.get(f"/api/v1/forecasting/runs/{run_id}").status_code == 200
    b_resp = api_client.get(f"/api/v1/forecasting/runs/{run_id}/buckets?granularity=monthly&currency=USD")
    assert b_resp.status_code == 200 and b_resp.json()["total"] >= 1
    inv_resp = api_client.get(f"/api/v1/forecasting/runs/{run_id}/invoices?eligible_only=true")
    assert inv_resp.status_code == 200 and inv_resp.json()["total"] == 2
    cust_resp = api_client.get(f"/api/v1/forecasting/runs/{run_id}/customers")
    assert cust_resp.status_code == 200 and cust_resp.json()["items"][0]["total_confirmed_outstanding"] == 1000.0

    # 5. Backtest across 7, 14, 30, 60, 90 days -> 60d and 90d must be flagged insufficiently_observed
    bt_resp = api_client.post(
        "/api/v1/forecasting/backtest",
        json={
            "cutoff_dates": [cutoff.isoformat()],
            "observation_cutoff": obs_cutoff.isoformat(),
            "horizons": [7, 14, 30, 60, 90],
            "currency_filter": "USD",
        },
    )
    assert bt_resp.status_code == 201
    bt_items = bt_resp.json()["items"]
    main_by_h = {row["horizon_days"]: row for row in bt_items if row["model_name"] == INFLOW_MODEL_NAME}
    assert set(main_by_h.keys()) == {7, 14, 30, 60, 90}
    assert main_by_h[7]["evaluation_status"] == "evaluated"
    assert main_by_h[7]["actual_collected_amount"] == 0.0
    assert main_by_h[14]["actual_collected_amount"] == 800.0
    assert main_by_h[30]["actual_collected_amount"] == 1000.0
    assert main_by_h[60]["evaluation_status"] == "insufficiently_observed"
    assert main_by_h[60]["mae"] is None
    assert main_by_h[90]["evaluation_status"] == "insufficiently_observed"

    # Baseline comparisons also persisted
    ev_resp = api_client.get(f"/api/v1/forecasting/evaluations?model_name={DUE_DATE_BASELINE_NAME}")
    assert ev_resp.status_code == 200 and ev_resp.json()["total"] == 5
    ev_ag = api_client.get(f"/api/v1/forecasting/evaluations?model_name={AGING_BASELINE_NAME}")
    assert ev_ag.status_code == 200 and ev_ag.json()["total"] == 5

    # 6. Error responses: 404 unknown run, 422 invalid scenario/horizon
    assert api_client.get(f"/api/v1/forecasting/runs/{uuid4()}").status_code == 404
    assert api_client.post("/api/v1/forecasting/runs", json={"scenario": "invalid"}).status_code == 422
    assert api_client.get(f"/api/v1/forecasting/runs/{run_id}/buckets?currency=XX").status_code == 422


def test_post_cutoff_discrepancy_resolution_pending_approval_and_patch_corrections_do_not_leak(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify causal replay for post-cutoff discrepancy resolution, pending->approved match, and PATCH corrections."""
    cutoff = date(2026, 3, 1)
    with db_session_factory() as db:
        buyer = _seed_party(db, "Delta Co")
        seller = _seed_party(db, "Seller Co")

        # 1. Invoice with high discrepancy resolved AFTER cutoff
        inv_disc = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-DISC-LATE",
            currency="USD",
            amount=Decimal("600.00"),
            issue_date=date(2026, 2, 10),
            due_date=date(2026, 3, 20),
        )
        db.add(
            Discrepancy(
                related_record_id=inv_disc.id,
                discrepancy_type="amount_mismatch",
                description="Resolved after cutoff",
                severity="high",
                status="resolved",
                created_at=_utc_dt(date(2026, 2, 20)),
                resolved_at=_utc_dt(date(2026, 3, 10)),
            )
        )

        # 2. Invoice with pre-cutoff pending_review match approved AFTER cutoff + PATCH correction AFTER cutoff
        inv_patch = _seed_invoice(
            db,
            buyer=buyer,
            seller=seller,
            number="INV-PATCH-LATE",
            currency="USD",
            amount=Decimal("500.00"),
            issue_date=date(2026, 2, 10),
            due_date=date(2026, 3, 25),
        )
        # Match created before cutoff (pending_review), verified after cutoff with no pre-cutoff event
        doc_pay = _seed_doc(db, "pay-late-app", "bank_statement")
        pay = BankTransaction(
            document_id=doc_pay.id,
            external_reference="UTR-LATE-APP-1",
            transaction_date=date(2026, 2, 25),
            amount=Decimal("200.00"),
            currency="USD",
            direction="credit",
            verification_status="verified",
            created_at=_utc_dt(date(2026, 2, 25)),
        )
        db.add(pay)
        db.flush()
        match = PaymentMatch(
            payment_id=pay.id,
            invoice_record_id=inv_patch.id,
            allocated_amount=Decimal("200.00"),
            currency="USD",
            match_status="confirmed",
            allocation_method="manual_review",
            verified_at=_utc_dt(date(2026, 3, 8)),
            created_at=_utc_dt(date(2026, 2, 26)),
        )
        db.add(match)
        db.commit()
        inv_patch_id = inv_patch.id

    # Apply human field correction via PATCH /api/v1/records/{id} today (> cutoff)
    patch_resp = api_client.patch(
        f"/api/v1/records/{inv_patch_id}",
        json={
            "corrections": {"total_amount": "750.00", "due_date": "2026-04-15"},
            "reviewer_name": "auditor",
        },
    )
    assert patch_resp.status_code == 200

    with db_session_factory() as db:
        snap_cutoff = build_point_in_time_snapshot(db, cutoff)
        elig = {s.invoice_number: s for s in snap_cutoff.eligible_invoices}
        excl = {s.invoice_number: s for s in snap_cutoff.excluded_invoices}

        # Discrepancy was still open on 2026-03-01
        assert excl["INV-DISC-LATE"].exclusion_reason == "unresolved_critical_conflict"

        # INV-PATCH-LATE must see original amount 500.00, original due_date 2026-03-25,
        # confirmed_paid 0.00, and pending_payment 200.00 at cutoff!
        st = elig["INV-PATCH-LATE"]
        assert st.original_amount == Decimal("500.00")
        assert st.due_date == date(2026, 3, 25)
        assert st.confirmed_paid == Decimal("0.00")
        assert st.pending_payment == Decimal("200.00")
        assert st.confirmed_outstanding == Decimal("500.00")
        assert st.feature_metadata["reconstructed_from_correction_history"] is True


def test_optimistic_aging_grid_beyond_horizon_and_uncalibrated_scenario_containment(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify optimistic aging fallback extends cleanly past horizon_days and backtest distinguishes containment."""
    cutoff = date(2026, 4, 1)
    obs_cutoff = date(2026, 7, 15)
    with db_session_factory() as db:
        buyer_hist = _seed_party(db, "Regular Payer")
        buyer_cold = _seed_party(db, "New Buyer Fallback")
        seller = _seed_party(db, "Seller Co")

        for i in range(21):
            iss = date(2026, 1, 1) + timedelta(days=i)
            due = iss + timedelta(days=30)
            pay_dt = due + timedelta(days=(i % 12) + 2)
            h_inv = _seed_invoice(
                db,
                buyer=buyer_hist,
                seller=seller,
                number=f"OPT-H-{i:02d}",
                currency="USD",
                amount=Decimal("100.00"),
                issue_date=iss,
                due_date=due,
            )
            _seed_confirmed_payment(db, inv=h_inv, amount=Decimal("100.00"), tx_date=pay_dt)

        open_cold = _seed_invoice(
            db,
            buyer=buyer_cold,
            seller=seller,
            number="OPT-COLD-1",
            currency="USD",
            amount=Decimal("400.00"),
            issue_date=date(2026, 3, 15),
            due_date=date(2026, 4, 15),
        )
        _seed_confirmed_payment(db, inv=open_cold, amount=Decimal("400.00"), tx_date=date(2026, 4, 20))
        db.commit()

        snap = build_point_in_time_snapshot(db, cutoff)
        fc_exp = generate_cash_inflow_forecast(snap, horizon_days=90, scenario="expected")
        fc_opt = generate_cash_inflow_forecast(snap, horizon_days=90, scenario="optimistic")

        c_exp = next(c for c in fc_exp.invoice_contributions if c.snapshot.is_eligible)
        c_opt = next(c for c in fc_opt.invoice_contributions if c.snapshot.is_eligible)
        assert c_opt.probability_source == "portfolio_aging_fallback"
        assert c_opt.cumulative_probability_horizon >= c_exp.cumulative_probability_horizon
        assert c_opt.cumulative_probability_horizon > Decimal("0.500000")

        bt = run_cash_inflow_backtest(
            db, cutoff_dates=[cutoff], observation_cutoff=obs_cutoff, horizons=(30, 90), currency_filter="USD"
        )
        main_30 = next(r for r in bt.records if r.model_name == INFLOW_MODEL_NAME and r.horizon_days == 30)
        assert main_30.uncertainty_calibrated is False
        assert main_30.interval_coverage is None
        assert "scenario_band_containment_rate" in main_30.metrics_detail
