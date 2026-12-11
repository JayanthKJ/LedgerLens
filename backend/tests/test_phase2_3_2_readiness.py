"""Phase 2.3.2 API readiness, OpenAPI contract, schema alignment, and atomic split-allocation tests."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.models import (
    BankTransaction,
    Document,
    FinancialRecord,
    PaymentMatch,
    VerificationEvent,
)


def test_openapi_schema_exposes_all_32_operations_and_error_envelopes() -> None:
    """Verify OpenAPI generation includes every implemented route, ErrorEnvelope, and multipart schema."""
    app = create_app(Settings(app_env="development"))
    spec = app.openapi()

    expected_operations = {
        ("GET", "/api/v1/health"),
        ("GET", "/api/v1/health/ready"),
        ("POST", "/api/v1/documents/upload"),
        ("GET", "/api/v1/documents"),
        ("GET", "/api/v1/documents/{document_id}"),
        ("GET", "/api/v1/documents/{document_id}/file"),
        ("POST", "/api/v1/documents/{document_id}/process"),
        ("GET", "/api/v1/documents/{document_id}/extraction"),
        ("GET", "/api/v1/records"),
        ("GET", "/api/v1/records/{record_id}"),
        ("PATCH", "/api/v1/records/{record_id}"),
        ("GET", "/api/v1/records/{record_id}/adjustments"),
        ("POST", "/api/v1/records/{record_id}/adjustments"),
        ("GET", "/api/v1/records/{record_id}/history"),
        ("GET", "/api/v1/payments"),
        ("GET", "/api/v1/payments/{payment_id}"),
        ("GET", "/api/v1/links/suggestions"),
        ("PATCH", "/api/v1/links/{link_id}"),
        ("POST", "/api/v1/reconciliation/run"),
        ("GET", "/api/v1/reconciliation/matches"),
        ("GET", "/api/v1/reconciliation/invoices/{invoice_record_id}"),
        ("POST", "/api/v1/reconciliation/matches"),
        ("POST", "/api/v1/reconciliation/payments/{payment_id}/split-allocations"),
        ("POST", "/api/v1/verification/{match_id}/approve"),
        ("POST", "/api/v1/verification/{match_id}/reject"),
        ("POST", "/api/v1/verification/{match_id}/reverse"),
        ("GET", "/api/v1/discrepancies"),
        ("GET", "/api/v1/discrepancies/{discrepancy_id}"),
        ("GET", "/api/v1/dashboard/summary"),
        ("GET", "/api/v1/transactions/{invoice_record_id}/timeline"),
        ("GET", "/api/v1/reports/invoices/{invoice_record_id}/context"),
        ("GET", "/api/v1/reports/invoices/{invoice_record_id}/pdf"),
    }

    actual_operations = {
        (method.upper(), path)
        for path, methods in spec["paths"].items()
        for method in methods
        if method.lower() in {"get", "post", "patch", "put", "delete"}
    }
    assert expected_operations.issubset(actual_operations)
    assert "ErrorEnvelope" in spec["components"]["schemas"]

    upload_ct = spec["paths"]["/api/v1/documents/upload"]["post"]["requestBody"]["content"]
    assert "multipart/form-data" in upload_ct


def test_document_record_compatibility_fields_and_corrected_fields_population(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify DocumentDetailResponse metadata, record_status, and corrected_fields on PATCH /records."""
    with db_session_factory() as db:
        doc = Document(
            original_filename="INV-COMP.pdf",
            storage_path="/tmp/inv-comp.pdf",
            mime_type="application/pdf",
            file_size_bytes=512,
            sha256_checksum="a1" * 32,
            document_type="invoice",
            processing_status="processed",
        )
        db.add(doc)
        db.flush()
        inv = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-COMP-1",
            currency="INR",
            total_amount=Decimal("2000.00"),
            extraction_status="needs_review",
            record_status="issued",
            extraction_data={},
        )
        po = FinancialRecord(
            document_id=doc.id,
            record_type="purchase_order",
            record_number="PO-COMP-1",
            currency="INR",
            total_amount=Decimal("2000.00"),
            extraction_status="extracted",
            record_status=None,
            extraction_data={},
        )
        db.add_all([inv, po])
        db.commit()
        doc_id = str(doc.id)
        inv_id = str(inv.id)
        po_id = str(po.id)

    doc_res = api_client.get(f"/api/v1/documents/{doc_id}")
    assert doc_res.status_code == 200
    assert doc_res.json()["sha256_checksum"] == "a1" * 32
    assert doc_res.json()["uploaded_at"] is not None

    rec_list = api_client.get("/api/v1/records").json()["records"]
    inv_item = next(r for r in rec_list if r["id"] == inv_id)
    po_item = next(r for r in rec_list if r["id"] == po_id)
    assert inv_item["record_status"] == "issued"
    assert po_item["record_status"] is None

    patch_res = api_client.patch(
        f"/api/v1/records/{inv_id}",
        json={
            "corrections": {"total_amount": "2200.00", "due_date": "2026-12-31"},
            "reviewer_name": "Ops Analyst",
            "notes": "Verified revised amount",
        },
    )
    assert patch_res.status_code == 200
    body = patch_res.json()
    assert body["record_status"] == "issued"
    assert body["total_amount"] == 2200.0
    assert body["extraction_data"]["corrected_fields"] == ["due_date", "total_amount"]
    assert len(body["extraction_data"]["corrections"]) == 1
    assert "original_extraction" in body["extraction_data"]


def test_atomic_split_allocations_and_pending_manual_allocation_workflow(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify pending manual allocation, atomic split rollback on leg failure, and confirmed split commit."""
    with db_session_factory() as db:
        doc = Document(
            original_filename="SPLIT-ATOMIC.pdf",
            storage_path="/tmp/split-atomic.pdf",
            mime_type="application/pdf",
            file_size_bytes=512,
            sha256_checksum="b2" * 32,
            document_type="bank_statement",
            processing_status="processed",
        )
        db.add(doc)
        db.flush()
        inv1 = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-SP-1",
            currency="INR",
            total_amount=Decimal("600.00"),
            extraction_status="verified",
            record_status="issued",
            extraction_data={},
        )
        inv2 = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-SP-2",
            currency="INR",
            total_amount=Decimal("400.00"),
            extraction_status="verified",
            record_status="issued",
            extraction_data={},
        )
        inv_usd = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-SP-USD",
            currency="USD",
            total_amount=Decimal("100.00"),
            extraction_status="verified",
            record_status="issued",
            extraction_data={},
        )
        pay_split = BankTransaction(
            document_id=doc.id,
            external_reference="UTR-ATOMIC-SPLIT",
            transaction_date=date(2026, 12, 8),
            amount=Decimal("1000.00"),
            currency="INR",
            direction="credit",
            sender_name="Alpha Co",
        )
        pay_pend = BankTransaction(
            document_id=doc.id,
            external_reference="UTR-PEND-MAN",
            transaction_date=date(2026, 12, 8),
            amount=Decimal("200.00"),
            currency="INR",
            direction="credit",
            sender_name="Alpha Co",
        )
        db.add_all([inv1, inv2, inv_usd, pay_split, pay_pend])
        db.commit()
        inv1_id, inv2_id, inv_usd_id = str(inv1.id), str(inv2.id), str(inv_usd.id)
        pay_split_id, pay_pend_id = str(pay_split.id), str(pay_pend.id)

    # 1. Pending manual allocation leaves confirmed_outstanding untouched until approved
    pend_res = api_client.post(
        "/api/v1/reconciliation/matches",
        json={
            "payment_id": pay_pend_id,
            "invoice_record_id": inv1_id,
            "allocated_amount": "200.00",
            "match_status": "pending_review",
            "reviewer_name": "Clerk",
            "notes": "Draft partial match",
        },
    )
    assert pend_res.status_code == 201
    assert pend_res.json()["match_status"] == "pending_review"
    assert pend_res.json()["updated_confirmed_outstanding"] == 600.0

    bal1_pend = api_client.get(f"/api/v1/reconciliation/invoices/{inv1_id}").json()
    assert bal1_pend["confirmed_paid"] == 0.0
    assert bal1_pend["pending_payment"] == 200.0
    assert bal1_pend["confirmed_outstanding"] == 600.0
    assert bal1_pend["projected_outstanding_if_pending_approved"] == 400.0

    # Reject pending draft so INV-SP-1 stays cleanly open for full 600+400 split test
    rej_pend = api_client.post(f"/api/v1/verification/{pend_res.json()['match_id']}/reject")
    assert rej_pend.status_code == 200

    # 2. Failed atomic split (leg 1 valid INR, leg 2 currency mismatch USD) rolls back ALL legs
    bad_split = api_client.post(
        f"/api/v1/reconciliation/payments/{pay_split_id}/split-allocations",
        json={
            "allocations": [
                {"invoice_record_id": inv1_id, "allocated_amount": "500.00"},
                {"invoice_record_id": inv_usd_id, "allocated_amount": "100.00"},
            ]
        },
    )
    assert bad_split.status_code == 400
    assert bad_split.json()["error"]["code"] == "VALIDATION_ERROR"
    with db_session_factory() as db:
        assert (
            db.scalars(
                select(PaymentMatch).where(PaymentMatch.payment_id == pay_split.id)
            ).all()
            == []
        )

    # 3. Duplicate invoice_record_id in split payload rejected
    dup_inv = api_client.post(
        f"/api/v1/reconciliation/payments/{pay_split_id}/split-allocations",
        json={
            "allocations": [
                {"invoice_record_id": inv1_id, "allocated_amount": "300.00"},
                {"invoice_record_id": inv1_id, "allocated_amount": "200.00"},
            ]
        },
    )
    assert dup_inv.status_code == 400

    # 4. Valid atomic confirmed split (600 + 400 = 1000) commits both legs and sets both paid
    ok_split = api_client.post(
        f"/api/v1/reconciliation/payments/{pay_split_id}/split-allocations",
        json={
            "allocations": [
                {"invoice_record_id": inv1_id, "allocated_amount": "600.00"},
                {"invoice_record_id": inv2_id, "allocated_amount": "400.00"},
            ],
            "reviewer_name": "AR Lead",
            "notes": "Atomic remittance split",
        },
    )
    assert ok_split.status_code == 201
    split_body = ok_split.json()
    assert split_body["match_status"] == "confirmed"
    assert split_body["payment_allocated_amount"] == 1000.0
    assert split_body["payment_unallocated_amount"] == 0.0
    assert len(split_body["allocations"]) == 2
    assert all(a["updated_confirmed_outstanding"] == 0.0 for a in split_body["allocations"])

    with db_session_factory() as db:
        events = db.scalars(
            select(VerificationEvent).where(
                VerificationEvent.payment_match_id.in_(
                    [a["match_id"] for a in split_body["allocations"]]
                )
            )
        ).all()
        assert len(events) == 2

    # 5. Re-allocating already confirmed pair returns 409 INVALID_MATCH_STATE
    dup_conf = api_client.post(
        "/api/v1/reconciliation/matches",
        json={
            "payment_id": pay_split_id,
            "invoice_record_id": inv1_id,
            "allocated_amount": "10.00",
        },
    )
    assert dup_conf.status_code == 409
    assert dup_conf.json()["error"]["code"] == "INVALID_MATCH_STATE"
