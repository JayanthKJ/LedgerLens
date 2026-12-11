"""Tests for approved read-only financial tools, intent routing, and Phase 2 forecasting adapter."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.chatbot.services.intent_service import classify_intent
from app.chatbot.tools.forecasting_tools import register_forecasting_provider
from app.chatbot.tools.registry import execute_approved_tool
from app.core.exceptions import ValidationAppError
from app.models import BankTransaction, Discrepancy, Document, FinancialRecord, Party, PaymentMatch


def _seed_org_financial_data(db: Session, *, org_id: UUID) -> dict[str, UUID]:
    buyer = Party(legal_name="ABC Manufacturing Pvt Ltd", normalized_name="ABC MANUFACTURING")
    seller = Party(legal_name="XYZ Components Pvt Ltd", normalized_name="XYZ COMPONENTS")
    db.add_all([buyer, seller])
    db.flush()

    doc_inv1 = Document(
        organization_id=org_id,
        original_filename="INV-1042.pdf",
        storage_path="/tmp/inv1042.pdf",
        mime_type="application/pdf",
        file_size_bytes=1000,
        sha256_checksum=uuid4().hex + uuid4().hex,
        document_type="invoice",
        processing_status="processed",
    )
    doc_inv2 = Document(
        organization_id=org_id,
        original_filename="INV-2001.pdf",
        storage_path="/tmp/inv2001.pdf",
        mime_type="application/pdf",
        file_size_bytes=1000,
        sha256_checksum=uuid4().hex + uuid4().hex,
        document_type="invoice",
        processing_status="processed",
    )
    doc_bank = Document(
        organization_id=org_id,
        original_filename="BANK-DEC.pdf",
        storage_path="/tmp/bank.pdf",
        mime_type="application/pdf",
        file_size_bytes=1000,
        sha256_checksum=uuid4().hex + uuid4().hex,
        document_type="bank_statement",
        processing_status="processed",
    )
    db.add_all([doc_inv1, doc_inv2, doc_bank])
    db.flush()

    inv_partial_overdue = FinancialRecord(
        document_id=doc_inv1.id,
        record_type="invoice",
        record_number="INV-1042",
        buyer_party_id=buyer.id,
        seller_party_id=seller.id,
        issue_date=date(2026, 11, 1),
        due_date=date(2026, 11, 15),
        currency="INR",
        total_amount=Decimal("100000.00"),
        extraction_status="extracted",
        extraction_data={"purchase_order_reference": "PO-2026-041"},
    )
    inv_settled_late = FinancialRecord(
        document_id=doc_inv2.id,
        record_type="invoice",
        record_number="INV-2001",
        buyer_party_id=buyer.id,
        seller_party_id=seller.id,
        issue_date=date(2026, 10, 1),
        due_date=date(2026, 10, 10),
        currency="INR",
        total_amount=Decimal("50000.00"),
        extraction_status="verified",
        extraction_data={},
    )
    db.add_all([inv_partial_overdue, inv_settled_late])
    db.flush()

    pay_conf = BankTransaction(
        document_id=doc_bank.id,
        external_reference="UTR-001",
        transaction_date=date(2026, 11, 10),
        amount=Decimal("30000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC Manufacturing Pvt Ltd",
        reference_text="INV-1042 PART PAYMENT",
        source_row_number=1,
    )
    pay_pending = BankTransaction(
        document_id=doc_bank.id,
        external_reference="UTR-002",
        transaction_date=date(2026, 11, 18),
        amount=Decimal("20000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC MFG",
        reference_text="BATCH 7781",
        source_row_number=2,
    )
    pay_settled_late = BankTransaction(
        document_id=doc_bank.id,
        external_reference="UTR-003",
        transaction_date=date(2026, 10, 22),
        amount=Decimal("50000.00"),
        currency="INR",
        direction="credit",
        sender_name="ABC Manufacturing Pvt Ltd",
        reference_text="INV-2001 FULL",
        source_row_number=3,
    )
    db.add_all([pay_conf, pay_pending, pay_settled_late])
    db.flush()

    db.add_all(
        [
            PaymentMatch(
                payment_id=pay_conf.id,
                invoice_record_id=inv_partial_overdue.id,
                allocated_amount=Decimal("30000.00"),
                confidence_score=Decimal("0.9900"),
                match_status="confirmed",
                match_reasons=["Exact invoice number matched in reference_text"],
            ),
            PaymentMatch(
                payment_id=pay_pending.id,
                invoice_record_id=inv_partial_overdue.id,
                allocated_amount=Decimal("20000.00"),
                confidence_score=Decimal("0.6200"),
                match_status="pending_review",
                match_reasons=["Ambiguous batch reference requires human confirmation"],
            ),
            PaymentMatch(
                payment_id=pay_settled_late.id,
                invoice_record_id=inv_settled_late.id,
                allocated_amount=Decimal("50000.00"),
                confidence_score=Decimal("0.9900"),
                match_status="confirmed",
                match_reasons=["Exact full settlement"],
            ),
            Discrepancy(
                related_record_id=inv_partial_overdue.id,
                related_payment_id=pay_pending.id,
                discrepancy_type="ambiguous_relationship",
                description="Payment UTR-002 lacks explicit invoice reference.",
                severity="medium",
                status="open",
            ),
        ]
    )
    db.commit()
    return {
        "inv1": inv_partial_overdue.id,
        "inv2": inv_settled_late.id,
        "buyer": buyer.id,
    }


def test_intent_classification_routing_decisions() -> None:
    c1 = classify_intent("What is the outstanding amount for INV-1042?")
    assert c1.intent == "invoice_lookup"
    assert c1.invoice_number == "INV-1042"
    assert c1.needs_structured_tools is True
    assert c1.needs_rag is False

    c2 = classify_intent("What payment terms are mentioned in INV-1042?")
    assert c2.intent == "document_question"
    assert c2.invoice_number == "INV-1042"
    assert c2.needs_rag is True

    c3 = classify_intent("Why was INV-1042 not reconciled?")
    assert c3.intent == "reconciliation_explanation"
    assert c3.needs_rag is True
    assert c3.needs_structured_tools is True

    c4 = classify_intent("Which invoices are currently overdue?")
    assert c4.intent == "overdue_invoice_query"
    assert c4.needs_rag is False

    c5 = classify_intent("How much money is expected to be collected in the next 30 days?")
    assert c5.intent == "forecast_query"
    assert c5.horizon_days == 30
    assert c5.needs_forecast is True


def test_financial_tools_and_forecasting_adapter(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify exact Decimal math reuse, partial/pending separation, customer delays, and forecast adapter."""
    org_a = uuid4()
    org_other = uuid4()

    with db_session_factory() as db:
        ids = _seed_org_financial_data(db, org_id=org_a)

        # 1. Invoice lookup reuses Decimal math: 100k - 30k confirmed = 70k confirmed outstanding (NOT 50k!)
        inv_res, inv_cits = execute_approved_tool(
            db,
            tool_name="get_invoice",
            raw_args={"invoice_number": "INV-1042", "as_of": "2026-12-01"},
            organization_id=org_a,
        )
        assert inv_res["found"] is True
        assert inv_res["invoice"]["confirmed_paid"] == "30000.00"
        assert inv_res["invoice"]["pending_payment"] == "20000.00"
        assert inv_res["invoice"]["confirmed_outstanding"] == "70000.00"
        assert inv_res["invoice"]["projected_outstanding_if_pending_approved"] == "50000.00"
        assert inv_res["invoice"]["is_overdue"] is True
        assert len(inv_cits) == 1

        # Cross-org lookup returns not found
        other_res, _ = execute_approved_tool(
            db,
            tool_name="get_invoice",
            raw_args={"invoice_number": "INV-1042"},
            organization_id=org_other,
        )
        assert other_res["found"] is False

        # 2. Overdue invoice list
        overdue_res, _ = execute_approved_tool(
            db,
            tool_name="list_overdue_invoices",
            raw_args={"as_of": "2026-12-01", "limit": 10},
            organization_id=org_a,
        )
        assert overdue_res["overdue_count"] == 1
        assert overdue_res["invoices"][0]["invoice_number"] == "INV-1042"
        assert overdue_res["overdue_totals_by_currency"]["INR"] == "70000.00"

        # 3. Payment history detects partial payments
        pay_res, _ = execute_approved_tool(
            db,
            tool_name="get_payment_history",
            raw_args={"invoice_number": "INV-1042"},
            organization_id=org_a,
        )
        assert pay_res["found"] is True
        assert pay_res["has_partial_payments"] is True
        assert pay_res["payment_count"] == 2

        # 4. Reconciliation result explains pending match and open discrepancy
        recon_res, _ = execute_approved_tool(
            db,
            tool_name="get_reconciliation_result",
            raw_args={"invoice_id": str(ids["inv1"])},
            organization_id=org_a,
        )
        assert recon_res["found"] is True
        assert len(recon_res["explanation_factors"]) >= 2

        # 5. Customer summary reports 12-day late settlement on INV-2001
        cust_res, _ = execute_approved_tool(
            db,
            tool_name="get_customer_payment_summary",
            raw_args={"customer_name": "ABC Manufacturing", "as_of": "2026-12-01"},
            organization_id=org_a,
        )
        assert cust_res["found"] is True
        assert cust_res["customer"]["average_payment_delay_days"] == 12.0
        assert cust_res["customer"]["overdue_open_invoices"] == 1

        # 6. Forecasting adapter reports unavailable truthfully when Phase 2 engine not installed
        fc_unavail, fc_cits = execute_approved_tool(
            db,
            tool_name="get_collection_forecast",
            raw_args={"horizon_days": 30, "as_of": "2026-12-01"},
            organization_id=org_a,
        )
        assert fc_unavail["available"] is False
        assert fc_cits == []

        # Registered Phase 2 forecasting provider works seamlessly
        class _StubForecast:
            def get_collection_forecast(self, _db, *, organization_id, horizon_days, as_of):
                return {
                    "as_of_date": as_of.isoformat(),
                    "horizon_days": horizon_days,
                    "expected_collections_by_currency": {"INR": "45000.00"},
                    "confidence_tier": "medium",
                    "model_version": "deterministic-v2",
                    "summary": "Expected INR 45,000.00 in 30 days.",
                }

        register_forecasting_provider(_StubForecast())
        try:
            fc_ok, fc_ok_cits = execute_approved_tool(
                db,
                tool_name="get_collection_forecast",
                raw_args={"horizon_days": 30, "as_of": "2026-12-01"},
                organization_id=org_a,
            )
            assert fc_ok["available"] is True
            assert fc_ok["expected_collections_by_currency"]["INR"] == "45000.00"
            assert fc_ok_cits[0].source_type == "forecast"
        finally:
            register_forecasting_provider(None)

        # 7. Unknown tool and invalid extra args rejected cleanly
        with pytest.raises(ValidationAppError):
            execute_approved_tool(db, tool_name="run_raw_sql", raw_args={}, organization_id=org_a)
        with pytest.raises(ValidationAppError):
            execute_approved_tool(
                db,
                tool_name="get_invoice",
                raw_args={"invoice_number": "INV-1042", "injected_sql": "DROP TABLE"},
                organization_id=org_a,
            )
