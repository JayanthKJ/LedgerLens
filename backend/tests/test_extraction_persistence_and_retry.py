"""Tests for PostgreSQL extraction persistence, reference preservation, status review, and safe retry."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_llm_client
from app.core.config import Settings
from app.models import (
    Document,
    DocumentExtraction,
    FinancialRecord,
    TransactionLink,
)
from app.services.extraction import (
    GeminiConfig,
    MockGeminiClient,
    extract_document_data,
    validate_extraction_payload,
)
from app.services.document_processing.models import PageContent, ProcessedDocument

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _load_scan_png_or_pdf() -> tuple[str, bytes, str]:
    scan_path = FIXTURES_DIR / "INV-1042-scan.png"
    if scan_path.exists():
        return "INV-1042-scan.png", scan_path.read_bytes(), "image/png"
    pdf_path = FIXTURES_DIR / "INV-1042.pdf"
    return "INV-1042.pdf", pdf_path.read_bytes(), "application/pdf"


def test_document_upload_extraction_persists_in_postgresql_and_blocks_duplicates(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Verify upload -> process -> PostgreSQL persistence -> GET endpoints -> duplicate 409 guard."""
    filename, content, mime = _load_scan_png_or_pdf()

    upload_res = api_client.post(
        "/api/v1/documents/upload",
        files={"file": (filename, content, mime)},
        data={"document_type": "invoice"},
    )
    assert upload_res.status_code == 201
    uploaded_payload = upload_res.json()
    doc_id = uploaded_payload["document_id"]
    assert uploaded_payload["processing_status"] == "uploaded"

    # Duplicate upload with identical file content must be blocked with 409 and create no duplicate row.
    dup_res = api_client.post(
        "/api/v1/documents/upload",
        files={"file": (f"copy-{filename}", content, mime)},
        data={"document_type": "invoice"},
    )
    assert dup_res.status_code == 409
    dup_err = dup_res.json()["error"]
    assert dup_err["details"]["duplicate"] is True
    assert dup_err["details"]["existing_document_id"] == doc_id

    # Trigger background processing (runs before TestClient returns response).
    proc_res = api_client.post(f"/api/v1/documents/{doc_id}/process")
    assert proc_res.status_code == 202

    # Confirm rows exist in a fresh PostgreSQL session (simulates browser refresh / backend restart).
    with db_session_factory() as db:
        docs = db.scalars(select(Document)).all()
        assert len(docs) == 1
        doc_row = docs[0]
        assert doc_row.processing_status == "processed"
        assert len(doc_row.sha256_checksum) == 64
        assert Path(doc_row.storage_path).resolve().parent == test_settings.upload_dir.resolve()
        assert Path(doc_row.storage_path).is_file()

        ext_row = db.scalars(
            select(DocumentExtraction).where(DocumentExtraction.document_id == UUID(doc_id))
        ).first()
        assert ext_row is not None
        assert ext_row.extraction_status in {"extracted", "needs_review"}
        assert len(ext_row.field_evidence) >= 1

        rec_rows = db.scalars(
            select(FinancialRecord).where(FinancialRecord.document_id == UUID(doc_id))
        ).all()
        assert len(rec_rows) == 1
        rec_row = rec_rows[0]
        assert rec_row.record_number == "INV-1042"
        assert rec_row.currency == "INR"
        assert rec_row.total_amount == Decimal("100000.00")
        assert rec_row.extraction_data.get("purchase_order_reference") == "PO-2026-041"
        assert rec_row.buyer_party_id is not None
        assert rec_row.seller_party_id is not None

    # Verify HTTP retrieval endpoints reflect persisted DB state cleanly.
    detail_res = api_client.get(f"/api/v1/documents/{doc_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["processing_status"] == "processed"
    assert len(detail["record_ids"]) == 1
    record_id = detail["record_ids"][0]

    file_res = api_client.get(f"/api/v1/documents/{doc_id}/file")
    assert file_res.status_code == 200
    assert file_res.content == content

    ext_api = api_client.get(f"/api/v1/documents/{doc_id}/extraction")
    assert ext_api.status_code == 200
    assert ext_api.json()["extracted_fields"]["record_number"] == "INV-1042"

    rec_api = api_client.get(f"/api/v1/records/{record_id}")
    assert rec_api.status_code == 200
    assert rec_api.json()["extraction_data"]["purchase_order_reference"] == "PO-2026-041"

    summary_res = api_client.get("/api/v1/dashboard/summary")
    assert summary_res.status_code == 200
    assert summary_res.json()["total_invoiced"] == 100000.0


def test_reference_fields_extraction_and_review_status_preservation(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify GRN/DN/Invoice refs & tax_amount persist and Mark-for-Review keeps needs_review."""
    processed = ProcessedDocument(
        document_id=None,
        original_filename="DN-2026-501.pdf",
        mime_type="application/pdf",
        file_size_bytes=512,
        sha256_checksum="a" * 64,
        document_type_hint="delivery_note",
        processing_status="processed",
        pages=[
            PageContent(
                page_number=1,
                text=(
                    "Delivery Note: DN-2026-501\n"
                    "PO Reference: PO-2026-041\n"
                    "GRN Reference: GRN-2026-088\n"
                    "Invoice Reference: INV-1042\n"
                    "Tax: INR 1800.00\n"
                    "Total: INR 11800.00"
                ),
                extraction_method="pypdf",
                char_count=140,
            )
        ],
        raw_text=(
            "Delivery Note: DN-2026-501\n"
            "PO Reference: PO-2026-041\n"
            "GRN Reference: GRN-2026-088\n"
            "Invoice Reference: INV-1042\n"
            "Tax: INR 1800.00\n"
            "Total: INR 11800.00"
        ),
    )

    def _typed_dn_handler(_prompt: str, schema: Any, _sys: str) -> str:
        if getattr(schema, "__name__", "") == "GeminiClassificationPayload":
            return json.dumps(
                {
                    "document_type": "delivery_note",
                    "confidence": 0.97,
                    "classification_evidence": ["Delivery Note: DN-2026-501"],
                    "candidate_types": [{"document_type": "delivery_note", "confidence": 0.97}],
                    "is_ambiguous": False,
                }
            )
        return json.dumps(
            {
                "delivery_note_number": "DN-2026-501",
                "po_reference": "PO-2026-041",
                "invoice_reference": "INV-1042",
                "delivery_date": "2026-12-02",
                "supplier": "XYZ Components Pvt Ltd",
                "recipient": "ABC Manufacturing Pvt Ltd",
                "currency": "INR",
                "line_items": [],
                "field_evidence": [{"field": "record_number", "page": 1, "text": "DN-2026-501"}],
                "warnings": [],
            }
        )

    mock_client = MockGeminiClient(_typed_dn_handler)

    ext_result = extract_document_data(
        processed,
        document_type_hint="delivery_note",
        llm_client=mock_client,
        gemini_config=GeminiConfig(api_key=None, model="gemini-3.5-flash-lite"),
    )
    assert len(ext_result.records) == 1
    assert ext_result.records[0].extraction_data["purchase_order_reference"] == "PO-2026-041"
    assert ext_result.records[0].extraction_data["invoice_reference"] == "INV-1042"

    # Also verify legacy payload compatibility preserves GRN/DN/Invoice refs & tax_amount cleanly.
    legacy_result = validate_extraction_payload(
        json.dumps(
            {
                "document_type": "delivery_note",
                "records": [
                    {
                        "record_type": "delivery_note",
                        "record_number": "DN-2026-501",
                        "buyer_name": "ABC Manufacturing Pvt Ltd",
                        "seller_name": "XYZ Components Pvt Ltd",
                        "issue_date": "2026-12-02",
                        "purchase_order_reference": "PO-2026-041",
                        "grn_reference": "GRN-2026-088",
                        "invoice_reference": "INV-1042",
                        "delivery_note_reference": "DN-2026-501",
                        "currency": "INR",
                        "tax_amount": "1800.00",
                        "total_amount": "11800.00",
                        "field_evidence": [{"field": "record_number", "page": 1, "text": "DN-2026-501"}],
                    }
                ],
                "bank_transactions": [],
                "warnings": [],
            }
        ),
        source_file="DN-2026-501.pdf",
        raw_text=processed.raw_text,
        document_type=None,
    )
    assert len(legacy_result.records) == 1
    extra = legacy_result.records[0].extraction_data
    assert extra["purchase_order_reference"] == "PO-2026-041"
    assert extra["grn_reference"] == "GRN-2026-088"
    assert extra["invoice_reference"] == "INV-1042"
    assert extra["delivery_note_reference"] == "DN-2026-501"
    assert extra["tax_amount"] == "1800.00"

    # Now verify PATCH /records/{id} preserves explicit needs_review decision vs verified.
    pdf_path = FIXTURES_DIR / "INV-1042.pdf"
    up = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("INV-1042.pdf", pdf_path.read_bytes(), "application/pdf")},
        data={"document_type": "invoice"},
    )
    assert up.status_code == 201
    doc_id = up.json()["document_id"]
    api_client.post(f"/api/v1/documents/{doc_id}/process")
    record_id = api_client.get(f"/api/v1/documents/{doc_id}").json()["record_ids"][0]

    flag_res = api_client.patch(
        f"/api/v1/records/{record_id}",
        json={
            "corrections": {"extraction_status": "needs_review"},
            "reviewer_name": "Test Reviewer",
            "notes": "Verify line rate.",
        },
    )
    assert flag_res.status_code == 200
    assert flag_res.json()["extraction_status"] == "needs_review"

    with db_session_factory() as db:
        row = db.scalars(select(FinancialRecord).where(FinancialRecord.id == UUID(record_id))).first()
        assert row is not None
        assert row.extraction_status == "needs_review"
        assert "extraction_status" not in row.extraction_data

    approve_res = api_client.patch(
        f"/api/v1/records/{record_id}",
        json={
            "corrections": {"currency": "INR", "tax_amount": "1500.00", "extraction_status": "verified"},
            "reviewer_name": "Test Reviewer",
        },
    )
    assert approve_res.status_code == 200
    approved = approve_res.json()
    assert approved["extraction_status"] == "verified"
    assert approved["extraction_data"]["tax_amount"] == "1500.00"
    assert "tax_amount" in approved["extraction_data"]["corrected_fields"]
    assert "original_extraction" in approved["extraction_data"]


def test_failed_extraction_preserves_original_file_and_allows_safe_retry(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify failed extraction leaves zero partial FinancialRecords and retry succeeds cleanly."""
    pdf_path = FIXTURES_DIR / "INV-1042.pdf"
    content = pdf_path.read_bytes()

    up = api_client.post(
        "/api/v1/documents/upload",
        files={"file": ("INV-1042.pdf", content, "application/pdf")},
        data={"document_type": "invoice"},
    )
    assert up.status_code == 201
    doc_id = up.json()["document_id"]

    # Inject a failing LLM handler on first processing attempt.
    def _failing_handler(_prompt: str, _schema: Any, _sys: str) -> str:
        return "{invalid json"

    failing_llm = MockGeminiClient(_failing_handler)
    original_override = api_client.app.dependency_overrides[get_llm_client]  # type: ignore[attr-defined]
    api_client.app.dependency_overrides[get_llm_client] = lambda: failing_llm  # type: ignore[attr-defined]

    try:
        proc1 = api_client.post(f"/api/v1/documents/{doc_id}/process")
        assert proc1.status_code == 202
    finally:
        api_client.app.dependency_overrides[get_llm_client] = original_override  # type: ignore[attr-defined]

    detail1 = api_client.get(f"/api/v1/documents/{doc_id}")
    assert detail1.status_code == 200
    assert detail1.json()["processing_status"] == "failed"
    assert detail1.json()["record_ids"] == []

    # Original file remains preserved for safe retry.
    assert api_client.get(f"/api/v1/documents/{doc_id}/file").status_code == 200

    with db_session_factory() as db:
        assert db.scalars(select(FinancialRecord)).all() == []
        assert db.scalars(select(TransactionLink)).all() == []

    # Retry with working extractor: must succeed cleanly without duplicate records.
    proc2 = api_client.post(f"/api/v1/documents/{doc_id}/process")
    assert proc2.status_code == 202

    detail2 = api_client.get(f"/api/v1/documents/{doc_id}")
    assert detail2.status_code == 200
    assert detail2.json()["processing_status"] == "processed"
    assert len(detail2.json()["record_ids"]) == 1
