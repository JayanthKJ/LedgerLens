"""End-to-end FastAPI + PostgreSQL integration tests covering API_CONTRACT.md v1.0-mvp."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_app_settings, get_pdf_report_renderer
from app.core.config import Settings
from app.models import BankTransaction, Discrepancy, PaymentMatch, VerificationEvent
from app.services.reporting import InvoiceReportContext

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_RECON_PATH = REPO_ROOT / "sample_data" / "expected_outputs" / "expected_reconciliation.json"


def _upload_and_process(client: TestClient, file_path: Path, document_type: str | None = None) -> dict:
    data = {"document_type": document_type} if document_type else {}
    with file_path.open("rb") as f:
        up = client.post(
            "/api/v1/documents/upload",
            files={"file": (file_path.name, f, "application/pdf")},
            data=data,
        )
    assert up.status_code == 201, up.text
    doc_id = up.json()["document_id"]
    proc = client.post(f"/api/v1/documents/{doc_id}/process")
    assert proc.status_code == 202, proc.text
    assert proc.json()["processing_status"] == "queued"
    return up.json()


def test_health_readiness_swagger_and_cors(api_client: TestClient) -> None:
    health = api_client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json() == {"status": "healthy", "application": "LedgerLens"}

    ready = api_client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json()["database"] == "connected"

    docs = api_client.get("/docs")
    assert docs.status_code == 200
    openapi = api_client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/api/v1/documents/upload" in paths
    assert "/api/v1/reconciliation/run" in paths
    assert "/api/v1/reports/invoices/{invoice_record_id}/pdf" in paths

    # Allowed CORS origin passes; untrusted origin is omitted.
    cors_ok = api_client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert cors_ok.headers.get("access-control-allow-origin") == "http://localhost:5173"

    cors_denied = api_client.options(
        "/api/v1/health",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert cors_denied.headers.get("access-control-allow-origin") is None


def test_readiness_fails_when_schema_tables_missing(
    api_client: TestClient,
    monkeypatch,
) -> None:
    from app.api.routes import health as health_route

    monkeypatch.setattr(health_route, "get_missing_schema_tables", lambda _db: ["documents"])
    ready = api_client.get("/api/v1/health/ready")
    assert ready.status_code == 503
    payload = ready.json()["error"]
    assert payload["code"] == "DATABASE_ERROR"
    assert "alembic upgrade head" in payload["message"]
    assert payload["details"] == {"missing_tables": ["documents"]}


def test_document_upload_validation_duplicate_and_download(
    api_client: TestClient,
    test_settings: Settings,
) -> None:
    # 1. Unsupported MIME / magic bytes rejected cleanly.
    bad_type = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert bad_type.status_code == 415
    assert bad_type.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"

    # 2. Empty file rejected.
    empty = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "VALIDATION_ERROR"

    # 3. File too large rejected cleanly using configured limit.
    small_settings = test_settings.model_copy(update={"max_upload_size_mb": 1})
    api_client.app.dependency_overrides[get_app_settings] = lambda: small_settings  # type: ignore[attr-defined]
    oversized = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("big.pdf", b"%PDF-1.4\n" + b"0" * (1024 * 1024 + 64), "application/pdf")},
    )
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "FILE_TOO_LARGE"
    api_client.app.dependency_overrides[get_app_settings] = lambda: test_settings  # type: ignore[attr-defined]

    # 4. Valid upload, duplicate upload rejection (TC-05), and safe download.
    inv_bytes = (FIXTURES_DIR / "INV-1042.pdf").read_bytes()
    up1 = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("INV-1042.pdf", inv_bytes, "application/pdf")},
        data={"document_type": "invoice"},
    )
    assert up1.status_code == 201
    doc_id = up1.json()["document_id"]

    dup = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("INV-1042-copy.pdf", inv_bytes, "application/pdf")},
        data={"document_type": "invoice"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "VALIDATION_ERROR"
    assert dup.json()["error"]["details"]["existing_document_id"] == doc_id

    detail = api_client.get(f"/api/v1/documents/{doc_id}")
    assert detail.status_code == 200
    detail_json = detail.json()
    assert detail_json["file_name"] == "INV-1042.pdf"
    assert "storage_path" not in detail_json

    download = api_client.get(f"/api/v1/documents/{doc_id}/file")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/pdf"
    assert download.content == inv_bytes

    missing = api_client.get(f"/api/v1/documents/{uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"


def test_full_demo_workflow_reconciliation_approval_timeline_and_reporting(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    oracle = json.loads(EXPECTED_RECON_PATH.read_text(encoding="utf-8"))

    po_up = _upload_and_process(api_client, FIXTURES_DIR / "PO-2026-041.pdf", "purchase_order")
    grn_up = _upload_and_process(api_client, FIXTURES_DIR / "GRN-2026-088.pdf", "grn")
    inv_up = _upload_and_process(api_client, FIXTURES_DIR / "INV-1042.pdf", "invoice")
    bank_up = _upload_and_process(
        api_client, FIXTURES_DIR / "BANK-STATEMENT-2026-12.pdf", "bank_statement"
    )

    # Duplicate processing trigger must be blocked cleanly.
    reprocess = api_client.post(f"/api/v1/documents/{inv_up['document_id']}/process")
    assert reprocess.status_code == 409
    assert reprocess.json()["error"]["code"] == "PROCESSING_FAILED"

    # Document listing & filtering.
    docs_list = api_client.get("/api/v1/documents", params={"processing_status": "processed", "limit": 2, "offset": 0})
    assert docs_list.status_code == 200
    assert docs_list.json()["total"] == 4
    assert len(docs_list.json()["documents"]) == 2

    # Extraction results contract check.
    inv_ext = api_client.get(f"/api/v1/documents/{inv_up['document_id']}/extraction")
    assert inv_ext.status_code == 200
    inv_ext_json = inv_ext.json()
    assert inv_ext_json["extraction_status"] == "extracted"
    assert inv_ext_json["extracted_fields"]["record_number"] == "INV-1042"
    assert inv_ext_json["extracted_fields"]["total_amount"] == 100000.0
    assert inv_ext_json["field_evidence"][0]["field"] == "record_number"

    bank_ext = api_client.get(f"/api/v1/documents/{bank_up['document_id']}/extraction")
    assert bank_ext.status_code == 200
    assert len(bank_ext.json()["bank_transactions"]) == 2

    # Records listing & detail.
    records_resp = api_client.get("/api/v1/records", params={"record_type": "invoice", "party_name": "ABC"})
    assert records_resp.status_code == 200
    assert records_resp.json()["total"] == 1
    inv_record_id = records_resp.json()["records"][0]["id"]

    rec_detail = api_client.get(f"/api/v1/records/{inv_record_id}")
    assert rec_detail.status_code == 200
    assert rec_detail.json()["source_document"]["file_name"] == "INV-1042.pdf"

    # Record links (po_to_invoice and po_to_grn only) + review confirmation.
    links_resp = api_client.get("/api/v1/links/suggestions", params={"record_id": inv_record_id})
    assert links_resp.status_code == 200
    links = links_resp.json()["links"]
    assert len(links) == 1
    assert links[0]["relationship_type"] == "po_to_invoice"

    all_links = api_client.get("/api/v1/links/suggestions").json()["links"]
    assert {l["relationship_type"] for l in all_links} == {"po_to_invoice", "po_to_grn"}

    confirm_link = api_client.patch(
        f"/api/v1/links/{links[0]['id']}",
        json={"status": "confirmed", "notes": "Verified PO-2026-041 on invoice."},
    )
    assert confirm_link.status_code == 200
    assert confirm_link.json()["status"] == "confirmed"

    # Confirmed link cannot be flipped to rejected and survives refresh.
    flip_link = api_client.patch(
        f"/api/v1/links/{links[0]['id']}",
        json={"status": "rejected"},
    )
    assert flip_link.status_code == 409
    assert flip_link.json()["error"]["code"] == "INVALID_MATCH_STATE"

    # Run reconciliation (first run + idempotent rerun TC-12).
    recon_1 = api_client.post("/api/v1/reconciliation/run", json={})
    assert recon_1.status_code == 200
    assert recon_1.json() == {
        "status": "completed",
        "matches_created": 2,
        "matches_updated": 0,
        "unmatched_payments": 0,
    }

    recon_2 = api_client.post("/api/v1/reconciliation/run")
    assert recon_2.status_code == 200
    assert recon_2.json()["matches_created"] == 0
    assert recon_2.json()["matches_updated"] == 1

    # Verify matches and balances before human review.
    matches_resp = api_client.get("/api/v1/reconciliation/matches")
    assert matches_resp.status_code == 200
    assert matches_resp.json()["total"] == 2
    matches = matches_resp.json()["matches"]
    confirmed_match = next(m for m in matches if m["match_status"] == "confirmed")
    pending_match = next(m for m in matches if m["match_status"] == "pending_review")
    assert confirmed_match["allocated_amount"] == 30000.0
    assert pending_match["allocated_amount"] == 20000.0

    inv_balance_before = api_client.get(f"/api/v1/reconciliation/invoices/{inv_record_id}")
    assert inv_balance_before.status_code == 200
    b_before = inv_balance_before.json()
    assert Decimal(str(b_before["confirmed_paid"])) == Decimal(oracle["before_review"]["confirmed_paid"])
    assert Decimal(str(b_before["pending_payment"])) == Decimal(oracle["before_review"]["pending_payment"])
    assert Decimal(str(b_before["confirmed_outstanding"])) == Decimal(
        oracle["before_review"]["confirmed_outstanding"]
    )
    assert Decimal(str(b_before["projected_outstanding_if_pending_approved"])) == Decimal(
        oracle["before_review"]["projected_outstanding_if_pending_approved"]
    )

    dash_before = api_client.get("/api/v1/dashboard/summary")
    assert dash_before.status_code == 200
    assert dash_before.json()["total_invoiced"] == 100000.0
    assert dash_before.json()["total_confirmed_paid"] == 30000.0
    assert dash_before.json()["total_confirmed_outstanding"] == 70000.0
    assert dash_before.json()["pending_review_amount"] == 20000.0
    assert dash_before.json()["open_discrepancies"] == 1
    assert dash_before.json()["currency"] == "INR"

    # Discrepancies listing & detail.
    disc_list = api_client.get("/api/v1/discrepancies", params={"status": "open"})
    assert disc_list.status_code == 200
    assert disc_list.json()["total"] == 1
    disc_id = disc_list.json()["discrepancies"][0]["id"]
    disc_detail = api_client.get(f"/api/v1/discrepancies/{disc_id}")
    assert disc_detail.status_code == 200
    assert disc_detail.json()["related_payment"]["external_reference"] == "UTR-DEMO-AX9-002"
    assert {d["file_name"] for d in disc_detail.json()["source_documents"]} == {
        "INV-1042.pdf",
        "BANK-STATEMENT-2026-12.pdf",
    }

    # Approve pending match (TC-03) and check idempotency.
    approve = api_client.post(
        f"/api/v1/verification/{pending_match['id']}/approve",
        json={"notes": "Confirmed batch 7781 against buyer ABC MFG.", "reviewer_name": "QA Lead"},
    )
    assert approve.status_code == 200
    assert approve.json()["match_status"] == "confirmed"
    assert Decimal(str(approve.json()["updated_confirmed_outstanding"])) == Decimal(
        oracle["after_approval"]["confirmed_outstanding"]
    )

    repeat_approve = api_client.post(
        f"/api/v1/verification/{pending_match['id']}/approve",
        json={"notes": "Duplicate click"},
    )
    assert repeat_approve.status_code == 200
    assert repeat_approve.json()["updated_confirmed_outstanding"] == 50000.0

    # Confirm VerificationEvent is append-only with 1 event (no duplicate on repeat click).
    with db_session_factory() as db:
        events = db.scalars(
            select(VerificationEvent).where(VerificationEvent.payment_match_id == pending_match["id"])
        ).all()
        assert len(events) == 1
        assert events[0].decision == "approved"

    # Rejecting an already-confirmed match must fail.
    bad_reject = api_client.post(
        f"/api/v1/verification/{pending_match['id']}/reject",
        json={"notes": "Should fail"},
    )
    assert bad_reject.status_code == 409
    assert bad_reject.json()["error"]["code"] == "INVALID_MATCH_STATE"

    # Dashboard & balance updated after approval.
    dash_after = api_client.get("/api/v1/dashboard/summary").json()
    assert dash_after["total_confirmed_paid"] == 50000.0
    assert dash_after["total_confirmed_outstanding"] == 50000.0
    assert dash_after["pending_review_amount"] == 0.0
    assert dash_after["open_discrepancies"] == 0

    # Timeline contains PO -> GRN (via PO) -> Invoice -> Payments -> Verification with source docs.
    timeline = api_client.get(f"/api/v1/transactions/{inv_record_id}/timeline")
    assert timeline.status_code == 200
    tl_events = timeline.json()["events"]
    tl_types = [e["event_type"] for e in tl_events]
    assert tl_types[0] == "purchase_order_created"
    assert "goods_received" in tl_types
    assert "invoice_created" in tl_types
    assert tl_types.count("payment_received") == 2
    assert "verification_approved" in tl_types
    assert all(e["source_document_id"] is not None for e in tl_events)

    # PDF Report endpoint: integrated Team Member 4 renderer returns real PDF bytes by default,
    # and /context returns the verified InvoiceReportContext.
    ctx_resp = api_client.get(f"/api/v1/reports/invoices/{inv_record_id}/context")
    assert ctx_resp.status_code == 200
    assert Decimal(str(ctx_resp.json()["balance_summary"]["confirmed_paid"])) == Decimal("50000.00")

    pdf_resp = api_client.get(f"/api/v1/reports/invoices/{inv_record_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert "LedgerLens-Invoice-Report-INV-1042.pdf" in pdf_resp.headers["content-disposition"]
    assert pdf_resp.content.startswith(b"%PDF-1.")
    assert len(pdf_resp.content) > 1000

    # Also verify dependency-override hook captures the verified InvoiceReportContext.
    captured_contexts: list[InvoiceReportContext] = []

    class _StubRenderer:
        def render_invoice_report_pdf(self, context: InvoiceReportContext) -> bytes:
            captured_contexts.append(context)
            return b"%PDF-1.4\n%Stub LedgerLens Report\n%%EOF"

    api_client.app.dependency_overrides[get_pdf_report_renderer] = lambda: _StubRenderer()  # type: ignore[attr-defined]
    override_resp = api_client.get(f"/api/v1/reports/invoices/{inv_record_id}/pdf")
    assert override_resp.status_code == 200
    assert override_resp.content.startswith(b"%PDF-1.4")

    assert len(captured_contexts) == 1
    ctx = captured_contexts[0]
    assert ctx.balance_summary.confirmed_paid == Decimal("50000.00")
    assert ctx.balance_summary.confirmed_outstanding == Decimal("50000.00")
    assert len(ctx.confirmed_matches) == 2
    assert len(ctx.linked_records) == 2
    assert {r.record_type for r in ctx.linked_records} == {"purchase_order", "grn"}
    assert len(ctx.verification_events) == 1


def test_rejection_flow_and_over_allocation_guards_tc04_tc07_tc08(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    _upload_and_process(api_client, FIXTURES_DIR / "INV-1042.pdf", "invoice")
    _upload_and_process(api_client, FIXTURES_DIR / "BANK-STATEMENT-2026-12.pdf", "bank_statement")

    run = api_client.post("/api/v1/reconciliation/run")
    assert run.status_code == 200

    inv_id = api_client.get("/api/v1/records", params={"record_type": "invoice"}).json()["records"][0]["id"]
    matches = api_client.get("/api/v1/reconciliation/matches").json()["matches"]
    pending = next(m for m in matches if m["match_status"] == "pending_review")

    # Reject pending match (TC-04) -> confirmed outstanding remains 70,000.
    reject = api_client.post(
        f"/api/v1/verification/{pending['id']}/reject",
        json={"notes": "Reference does not support INV-1042."},
    )
    assert reject.status_code == 200
    assert reject.json()["match_status"] == "rejected"
    assert reject.json()["updated_confirmed_outstanding"] == 70000.0

    # Over-allocation guard (TC-07/08): seed a pending match exceeding invoice remaining payable.
    with db_session_factory() as db:
        doc_id = db.scalars(select(BankTransaction.document_id)).first()
        assert doc_id is not None
        huge_tx = BankTransaction(
            document_id=doc_id,
            external_reference="UTR-OVER-999",
            amount=Decimal("80000.00"),
            currency="INR",
            direction="credit",
            sender_name="ABC Manufacturing Pvt Ltd",
            reference_text="SETTLEMENT",
        )
        db.add(huge_tx)
        db.flush()
        over_match = PaymentMatch(
            payment_id=huge_tx.id,
            invoice_record_id=inv_id,
            allocated_amount=Decimal("80000.00"),
            match_status="pending_review",
            match_reasons=["Manual test candidate"],
        )
        db.add(over_match)
        db.commit()
        over_match_id = str(over_match.id)

    over_resp = api_client.post(f"/api/v1/verification/{over_match_id}/approve", json={"notes": "Try overpay"})
    assert over_resp.status_code == 409
    assert over_resp.json()["error"]["code"] == "ALLOCATION_LIMIT_EXCEEDED"

    # Balance must remain untouched at 70,000.
    bal = api_client.get(f"/api/v1/reconciliation/invoices/{inv_id}").json()
    assert bal["confirmed_outstanding"] == 70000.0


def _write_minimal_text_pdf(target_path: Path, lines: list[str]) -> None:
    """Write a minimal valid single-page PDF with selectable text using stdlib only."""
    escaped = [
        line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        for line in lines
    ]
    ops = ["BT", "/F1 12 Tf", "50 760 Td"]
    for idx, text_line in enumerate(escaped):
        if idx > 0:
            ops.append("0 -20 Td")
        ops.append(f"({text_line}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
        + stream
        + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    target_path.write_bytes(bytes(pdf))


def test_field_correction_null_currency_and_duplicate_utr_across_files_tc06_tc11(
    api_client: TestClient,
    tmp_path: Path,
    db_session_factory: sessionmaker[Session],
) -> None:
    # 1. Create PDF with missing currency/total (TC-11).
    incomplete_pdf = tmp_path / "INV-2099.pdf"
    _write_minimal_text_pdf(
        incomplete_pdf,
        [
            "Invoice: INV-2099",
            "Buyer: ABC Manufacturing Pvt Ltd",
            "Note: Currency and amount unreadable on scan",
        ],
    )

    up = _upload_and_process(api_client, incomplete_pdf, "invoice")
    ext = api_client.get(f"/api/v1/documents/{up['document_id']}/extraction").json()
    assert ext["extraction_status"] == "needs_review"
    assert ext["extracted_fields"]["currency"] is None
    assert ext["extracted_fields"]["total_amount"] is None

    rec_id = ext["records"][0]["record_id"]
    # Running reconciliation before correction must NOT create a match; flags missing_document.
    recon = api_client.post("/api/v1/reconciliation/run")
    assert recon.status_code == 200
    assert recon.json()["matches_created"] == 0

    # Refreshing record links must NOT prematurely close reconciliation missing_document discrepancy.
    api_client.get("/api/v1/links/suggestions")
    open_discs_before_fix = api_client.get("/api/v1/discrepancies", params={"status": "open"}).json()
    assert any(
        "missing required currency or amount" in d["description"]
        for d in open_discs_before_fix["discrepancies"]
    )

    # Apply human field correction via PATCH /api/v1/records/{id} (including line_items).
    corrected = api_client.patch(
        f"/api/v1/records/{rec_id}",
        json={
            "corrections": {
                "currency": "INR",
                "total_amount": "50000.00",
                "line_items": [
                    {
                        "description": "Control Module",
                        "quantity": "50",
                        "unit_price": "1000.00",
                        "line_total": "50000.00",
                    }
                ],
            },
            "reviewer_name": "Finance Analyst",
            "notes": "Confirmed currency and amount from cover sheet.",
        },
    )
    assert corrected.status_code == 200
    corr_json = corrected.json()
    assert corr_json["currency"] == "INR"
    assert corr_json["total_amount"] == 50000.0
    assert corr_json["line_items"][0]["description"] == "Control Module"
    assert corr_json["extraction_status"] == "verified"
    assert corr_json["extraction_data"]["original_extraction"]["currency"] is None
    assert corr_json["extraction_data"]["original_extraction"]["total_amount"] is None
    assert len(corr_json["extraction_data"]["corrections"]) == 1
    assert len(corr_json["field_evidence"]) == 1

    # Extraction endpoint must reflect the verified status and corrected fields.
    ext_after = api_client.get(f"/api/v1/documents/{up['document_id']}/extraction").json()
    assert ext_after["extraction_status"] == "verified"
    assert ext_after["extracted_fields"]["currency"] == "INR"

    # Incomplete-invoice discrepancy should now be resolved.
    open_discs_after_fix = api_client.get("/api/v1/discrepancies", params={"status": "open"}).json()
    assert not any(
        "missing required currency or amount" in d["description"]
        for d in open_discs_after_fix["discrepancies"]
    )

    # 2. Duplicate UTR across two distinct statement files (TC-06).
    _upload_and_process(api_client, FIXTURES_DIR / "BANK-STATEMENT-2026-12.pdf", "bank_statement")

    dup_stmt_pdf = tmp_path / "BANK-STATEMENT-REVISED.pdf"
    _write_minimal_text_pdf(
        dup_stmt_pdf,
        [
            "BANK STATEMENT REVISED",
            "Row 1 | 2026-12-03 | UTR-DEMO-AX9-001 | Credit | INR 30000.00 | Ref: INV-1042 PART PAYMENT",
        ],
    )
    _upload_and_process(api_client, dup_stmt_pdf, "bank_statement")

    with db_session_factory() as db:
        utr_rows = db.scalars(
            select(BankTransaction).where(BankTransaction.external_reference == "UTR-DEMO-AX9-001")
        ).all()
        assert len(utr_rows) == 1
        dup_discs = db.scalars(
            select(Discrepancy).where(Discrepancy.discrepancy_type == "duplicate_document")
        ).all()
        assert len(dup_discs) == 1


def test_scanned_png_ocr_and_multicurrency_dashboard_isolation(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    # Real RapidOCR path through FastAPI upload -> process -> extraction.
    scan_up = _upload_and_process(api_client, FIXTURES_DIR / "INV-1042-scan.png", "invoice")
    scan_ext = api_client.get(f"/api/v1/documents/{scan_up['document_id']}/extraction")
    assert scan_ext.status_code == 200
    assert scan_ext.json()["extracted_fields"]["record_number"] == "INV-1042"

    # Add a USD invoice directly and ensure dashboard NEVER sums INR and USD together.
    with db_session_factory() as db:
        from app.models import Document, FinancialRecord

        usd_doc = Document(
            original_filename="INV-USD-1.pdf",
            storage_path="/tmp/inv-usd-1.pdf",
            mime_type="application/pdf",
            file_size_bytes=512,
            sha256_checksum="b" * 64,
            document_type="invoice",
            processing_status="processed",
        )
        db.add(usd_doc)
        db.flush()
        db.add(
            FinancialRecord(
                document_id=usd_doc.id,
                record_type="invoice",
                record_number="INV-USD-1",
                currency="USD",
                total_amount=Decimal("2500.00"),
                extraction_status="extracted",
                extraction_data={},
            )
        )
        db.commit()

    inr_dash = api_client.get("/api/v1/dashboard/summary", params={"currency": "INR"}).json()
    usd_dash = api_client.get("/api/v1/dashboard/summary", params={"currency": "USD"}).json()
    assert inr_dash["total_invoiced"] == 100000.0
    assert usd_dash["total_invoiced"] == 2500.0
    assert len(usd_dash["currency_breakdown"]) == 2

    bad_curr = api_client.get("/api/v1/dashboard/summary", params={"currency": "123"})
    assert bad_curr.status_code == 400
    assert bad_curr.json()["error"]["code"] == "VALIDATION_ERROR"


def test_upload_order_independence_and_app_restart_persistence(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Verify invoice-before-PO discrepancy auto-resolves and state survives app restart."""
    from collections.abc import Generator
    from app.api.dependencies import get_app_settings, get_db_session_factory
    from app.database import get_db
    from app.main import create_app

    # Upload & process Invoice FIRST (without PO yet) -> missing_document opens.
    inv_up = _upload_and_process(api_client, FIXTURES_DIR / "INV-1042.pdf")
    assert api_client.get(f"/api/v1/documents/{inv_up['document_id']}").json()["document_type"] == "invoice"
    discs_before_po = api_client.get("/api/v1/discrepancies", params={"status": "open"}).json()
    assert discs_before_po["total"] == 1
    assert discs_before_po["discrepancies"][0]["discrepancy_type"] == "missing_document"

    # Upload & process PO SECOND -> missing_document discrepancy resolves and po_to_invoice link appears.
    _upload_and_process(api_client, FIXTURES_DIR / "PO-2026-041.pdf")
    discs_after_po = api_client.get("/api/v1/discrepancies", params={"status": "open"}).json()
    assert discs_after_po["total"] == 0
    links = api_client.get("/api/v1/links/suggestions").json()["links"]
    assert len(links) == 1
    assert links[0]["relationship_type"] == "po_to_invoice"

    # Simulate full backend restart by creating a brand new FastAPI app instance against the same PostgreSQL DB.
    fresh_app = create_app(settings_override=test_settings)

    def _fresh_get_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    fresh_app.dependency_overrides[get_db] = _fresh_get_db
    fresh_app.dependency_overrides[get_db_session_factory] = lambda: db_session_factory
    fresh_app.dependency_overrides[get_app_settings] = lambda: test_settings

    with TestClient(fresh_app) as restarted_client:
        docs = restarted_client.get("/api/v1/documents").json()
        assert docs["total"] == 2
        dash = restarted_client.get("/api/v1/dashboard/summary").json()
        assert dash["total_invoiced"] == 100000.0
        assert dash["currency"] == "INR"
        inv_id = restarted_client.get("/api/v1/records", params={"record_type": "invoice"}).json()["records"][0]["id"]
        tl = restarted_client.get(f"/api/v1/transactions/{inv_id}/timeline").json()
        assert [e["event_type"] for e in tl["events"]] == [
            "purchase_order_created",
            "invoice_created",
            "discrepancy_flagged",
        ]
        assert "[resolved]" in tl["events"][2]["description"]
        dl = restarted_client.get(f"/api/v1/documents/{inv_up['document_id']}/file")
        assert dl.status_code == 200


def test_split_payment_verification_keeps_payment_discrepancy_open_until_all_legs_verified(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    from app.models import Document, FinancialRecord

    with db_session_factory() as db:
        doc = Document(
            original_filename="SPLIT-TEST.pdf",
            storage_path="/tmp/split.pdf",
            mime_type="application/pdf",
            file_size_bytes=256,
            sha256_checksum="c" * 64,
            document_type="bank_statement",
            processing_status="processed",
        )
        db.add(doc)
        db.flush()
        inv1 = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-5001",
            currency="INR",
            total_amount=Decimal("60000.00"),
            extraction_status="extracted",
            extraction_data={},
        )
        inv2 = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-5002",
            currency="INR",
            total_amount=Decimal("40000.00"),
            extraction_status="extracted",
            extraction_data={},
        )
        pay = BankTransaction(
            document_id=doc.id,
            external_reference="UTR-SPLIT-999",
            amount=Decimal("50000.00"),
            currency="INR",
            direction="credit",
            reference_text="INV-5001: 30000, INV-5002: 20000",
        )
        db.add_all([inv1, inv2, pay])
        db.flush()
        m1 = PaymentMatch(
            payment_id=pay.id,
            invoice_record_id=inv1.id,
            allocated_amount=Decimal("30000.00"),
            match_status="pending_review",
            match_reasons=["Split payment leg 1"],
        )
        m2 = PaymentMatch(
            payment_id=pay.id,
            invoice_record_id=inv2.id,
            allocated_amount=Decimal("20000.00"),
            match_status="pending_review",
            match_reasons=["Split payment leg 2"],
        )
        disc = Discrepancy(
            related_record_id=None,
            related_payment_id=pay.id,
            discrepancy_type="ambiguous_relationship",
            description="Split payment awaiting verification across two invoices.",
            severity="medium",
            status="open",
        )
        db.add_all([m1, m2, disc])
        db.commit()
        m1_id, m2_id = str(m1.id), str(m2.id)

    # Approve leg 1 -> leg 2 still pending so payment-level discrepancy remains open.
    a1 = api_client.post(f"/api/v1/verification/{m1_id}/approve")
    assert a1.status_code == 200
    assert api_client.get("/api/v1/discrepancies", params={"status": "open"}).json()["total"] == 1

    # Approve leg 2 -> all legs verified so payment-level discrepancy resolves.
    a2 = api_client.post(f"/api/v1/verification/{m2_id}/approve")
    assert a2.status_code == 200
    assert api_client.get("/api/v1/discrepancies", params={"status": "open"}).json()["total"] == 0
