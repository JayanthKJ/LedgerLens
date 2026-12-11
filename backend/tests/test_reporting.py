"""Unit and API tests for LedgerLens evidence-linked PDF report generation."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import importlib
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from pypdf import PdfReader
import pytest

from app.core.exceptions import DependencyNotAvailableError
from app.services.extraction.schemas import FieldEvidence
from app.services.reconciliation.schemas import InvoiceBalanceSummary
from app.services.reporting import (
    InvoicePdfGenerator,
    InvoiceReportContext,
    ReportDiscrepancyItem,
    ReportLinkedRecordItem,
    ReportPaymentMatchItem,
    ReportSourceDocumentRef,
    ReportTimelineItem,
    ReportVerificationEventItem,
    get_report_renderer,
    register_report_renderer,
    render_invoice_report_pdf,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(BytesIO(pdf_bytes))
    raw = "\n".join((page.extract_text() or "") for page in reader.pages)
    return " ".join(raw.split())


def _sample_context(*, include_special_chars: bool = False) -> InvoiceReportContext:
    inv_id = uuid4()
    inv_doc_id = uuid4()
    po_doc_id = uuid4()
    stmt_doc_id = uuid4()
    now = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)

    buyer = "ABC & Co. <Manufacturing> Pvt Ltd" if include_special_chars else "ABC Manufacturing Pvt Ltd"
    snippet = "Invoice No: INV-1042 & <verified>" if include_special_chars else "Invoice No: INV-1042"
    note = "Checked <batch> & bank ref" if include_special_chars else "Verified batch 7781 against statement."

    m1_id = uuid4()
    m2_id = uuid4()
    m3_id = uuid4()
    p1_id = uuid4()
    p2_id = uuid4()
    p3_id = uuid4()

    return InvoiceReportContext(
        invoice_record_id=inv_id,
        invoice_number="INV-1042",
        buyer_name=buyer,
        seller_name="XYZ Components Pvt Ltd",
        issue_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        currency="INR",
        total_amount=Decimal("100000.00"),
        extraction_status="extracted",
        invoice_source_document=ReportSourceDocumentRef(
            document_id=inv_doc_id,
            file_name="INV-1042.pdf",
            document_type="invoice",
            uploaded_at=now,
        ),
        invoice_field_evidence=[
            FieldEvidence(field="record_number", page=1, row=None, text=snippet),
            FieldEvidence(field="total_amount", page=1, row=None, text="Total Payable: INR 100000.00"),
        ],
        balance_summary=InvoiceBalanceSummary(
            invoice_record_id=inv_id,
            invoice_number="INV-1042",
            invoice_amount=Decimal("100000.00"),
            confirmed_paid=Decimal("30000.00"),
            pending_payment=Decimal("20000.00"),
            confirmed_outstanding=Decimal("70000.00"),
            projected_outstanding_if_pending_approved=Decimal("50000.00"),
            currency="INR",
        ),
        linked_records=[
            ReportLinkedRecordItem(
                record_id=uuid4(),
                record_type="purchase_order",
                record_number="PO-2026-041",
                relationship_type="po_to_invoice",
                link_status="confirmed",
                issue_date=date(2026, 11, 28),
                total_amount=Decimal("100000.00"),
                currency="INR",
                source_document_id=po_doc_id,
                source_file_name="PO-2026-041.pdf",
                field_evidence=[FieldEvidence(field="record_number", page=1, text="PO Number: PO-2026-041")],
            )
        ],
        confirmed_matches=[
            ReportPaymentMatchItem(
                match_id=m1_id,
                payment_id=p1_id,
                external_reference="UTR-DEMO-AX9-001",
                transaction_date=date(2026, 12, 3),
                allocated_amount=Decimal("30000.00"),
                currency="INR",
                match_status="confirmed",
                confidence_score=Decimal("0.99"),
                match_reasons=["Exact invoice number INV-1042 in reference"],
                reference_text="INV-1042 PART PAYMENT",
                sender_name="ABC Manufacturing Pvt Ltd",
                source_document_id=stmt_doc_id,
                source_file_name="BANK-STATEMENT-2026-12.pdf",
                source_row_number=1,
            )
        ],
        pending_matches=[
            ReportPaymentMatchItem(
                match_id=m2_id,
                payment_id=p2_id,
                external_reference="UTR-DEMO-AX9-002",
                transaction_date=date(2026, 12, 5),
                allocated_amount=Decimal("20000.00"),
                currency="INR",
                match_status="pending_review",
                confidence_score=Decimal("0.68"),
                match_reasons=["Sender fuzzy-matches buyer; invoice reference absent"],
                reference_text="SETTLEMENT BATCH 7781",
                sender_name="ABC MFG",
                source_document_id=stmt_doc_id,
                source_file_name="BANK-STATEMENT-2026-12.pdf",
                source_row_number=2,
            )
        ],
        rejected_matches=[
            ReportPaymentMatchItem(
                match_id=m3_id,
                payment_id=p3_id,
                external_reference="UTR-DEMO-REJ-003",
                transaction_date=date(2026, 12, 6),
                allocated_amount=Decimal("5000.00"),
                currency="INR",
                match_status="rejected",
                confidence_score=Decimal("0.46"),
                match_reasons=["Rejected candidate"],
                reference_text="MISC TRANSFER",
                sender_name="UNKNOWN",
                source_document_id=stmt_doc_id,
                source_file_name="BANK-STATEMENT-2026-12.pdf",
                source_row_number=3,
            )
        ],
        verification_events=[
            ReportVerificationEventItem(
                event_id=uuid4(),
                payment_match_id=m3_id,
                decision="rejected",
                reviewer_name="QA Reviewer",
                notes=note,
                created_at=now,
            )
        ],
        discrepancies=[
            ReportDiscrepancyItem(
                discrepancy_id=uuid4(),
                discrepancy_type="ambiguous_relationship",
                description="Payment UTR-DEMO-AX9-002 lacks invoice number.",
                severity="medium",
                status="open",
                related_record_id=inv_id,
                related_payment_id=p2_id,
            )
        ],
        timeline_events=[
            ReportTimelineItem(
                event_type="purchase_order_created",
                event_date=date(2026, 11, 28),
                description="Purchase order PO-2026-041 created.",
                source_document_id=po_doc_id,
            ),
            ReportTimelineItem(
                event_type="invoice_created",
                event_date=date(2026, 12, 1),
                description="Invoice INV-1042 issued.",
                source_document_id=inv_doc_id,
            ),
        ],
        source_documents=[
            ReportSourceDocumentRef(
                document_id=inv_doc_id,
                file_name="INV-1042.pdf",
                document_type="invoice",
                uploaded_at=now,
            ),
            ReportSourceDocumentRef(
                document_id=po_doc_id,
                file_name="PO-2026-041.pdf",
                document_type="purchase_order",
                uploaded_at=now,
            ),
            ReportSourceDocumentRef(
                document_id=stmt_doc_id,
                file_name="BANK-STATEMENT-2026-12.pdf",
                document_type="bank_statement",
                uploaded_at=now,
            ),
        ],
        generated_at=now,
    )


def test_pdf_generator_renders_all_sections_and_distinguishes_statuses() -> None:
    ctx = _sample_context()
    pdf_bytes = render_invoice_report_pdf(ctx)
    assert pdf_bytes.startswith(b"%PDF-1.")

    text = _extract_pdf_text(pdf_bytes)
    assert "INV-1042" in text
    assert "PO-2026-041" in text
    assert "UTR-DEMO-AX9-001" in text
    assert "UTR-DEMO-AX9-002" in text
    assert "UTR-DEMO-REJ-003" in text
    assert "INR 100,000.00" in text
    assert "INR 30,000.00" in text
    assert "INR 70,000.00" in text
    assert "INR 20,000.00" in text
    assert "INR 50,000.00" in text
    assert "4.1 Confirmed Payments" in text
    assert "4.2 Pending Review Candidates" in text
    assert "4.3 Rejected Candidates" in text
    assert "Not a legally certified audit or tax statement" in text
    assert "Page 1 of" in text


def test_pdf_generator_escapes_xml_special_characters_and_handles_empty_lists() -> None:
    special_ctx = _sample_context(include_special_chars=True)
    special_pdf = InvoicePdfGenerator().render_invoice_report_pdf(special_ctx)
    text = _extract_pdf_text(special_pdf)
    assert "ABC & Co. <Manufacturing> Pvt Ltd" in text
    assert "Invoice No: INV-1042 & <verified>" in text

    inv_id = uuid4()
    now = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
    minimal_ctx = InvoiceReportContext(
        invoice_record_id=inv_id,
        invoice_number=None,
        currency="INR",
        total_amount=Decimal("5000.00"),
        extraction_status="extracted",
        invoice_source_document=ReportSourceDocumentRef(
            document_id=uuid4(),
            file_name="min.pdf",
            document_type="invoice",
            uploaded_at=now,
        ),
        balance_summary=InvoiceBalanceSummary(
            invoice_record_id=inv_id,
            invoice_number=None,
            invoice_amount=Decimal("5000.00"),
            confirmed_paid=Decimal("0.00"),
            pending_payment=Decimal("0.00"),
            confirmed_outstanding=Decimal("5000.00"),
            projected_outstanding_if_pending_approved=Decimal("5000.00"),
            currency="INR",
        ),
        generated_at=now,
    )
    minimal_pdf = render_invoice_report_pdf(minimal_ctx)
    minimal_text = _extract_pdf_text(minimal_pdf)
    assert "INR 5,000.00" in minimal_text
    assert "No linked Purchase Order, GRN, or Delivery Note records." in minimal_text


def test_get_report_renderer_resolves_pdf_generator_and_errors_when_missing(monkeypatch) -> None:
    register_report_renderer(None)
    renderer = get_report_renderer()
    assert hasattr(renderer, "render_invoice_report_pdf")

    real_import = importlib.import_module

    def _missing_pdf_module(name: str, package: str | None = None):
        if name == "app.services.reporting.pdf_generator":
            raise ModuleNotFoundError("Simulated missing pdf_generator")
        return real_import(name, package)

    monkeypatch.setattr(importlib, "import_module", _missing_pdf_module)
    with pytest.raises(DependencyNotAvailableError) as exc_info:
        get_report_renderer()
    assert exc_info.value.code == "REPORTING_NOT_IMPLEMENTED"


def test_reports_endpoints_before_and_after_approval_and_error_cases(api_client: TestClient) -> None:
    for fname, dtype in (
        ("PO-2026-041.pdf", "purchase_order"),
        ("GRN-2026-088.pdf", "grn"),
        ("INV-1042.pdf", "invoice"),
        ("BANK-STATEMENT-2026-12.pdf", "bank_statement"),
    ):
        with (FIXTURES_DIR / fname).open("rb") as f:
            up = api_client.post(
                "/api/v1/documents/upload",
                files={"file": (fname, f, "application/pdf")},
                data={"document_type": dtype},
            )
        assert up.status_code == 201
        doc_id = up.json()["document_id"]
        assert api_client.post(f"/api/v1/documents/{doc_id}/process").status_code == 202

    assert api_client.post("/api/v1/reconciliation/run").status_code == 200

    records = api_client.get("/api/v1/records").json()["records"]
    inv_id = next(r["id"] for r in records if r["record_type"] == "invoice")
    po_id = next(r["id"] for r in records if r["record_type"] == "purchase_order")

    # Before approval: confirmed outstanding 70,000, pending 20,000.
    before_pdf = api_client.get(f"/api/v1/reports/invoices/{inv_id}/pdf")
    assert before_pdf.status_code == 200
    assert before_pdf.headers["content-type"] == "application/pdf"
    before_text = _extract_pdf_text(before_pdf.content)
    assert "INR 70,000.00" in before_text
    assert "INR 20,000.00" in before_text
    assert "UTR-DEMO-AX9-001" in before_text
    assert "UTR-DEMO-AX9-002" in before_text

    # Approve pending match -> PDF reflects 50,000 confirmed paid & 50,000 confirmed outstanding.
    matches = api_client.get("/api/v1/reconciliation/matches", params={"status": "pending_review"}).json()["matches"]
    assert len(matches) == 1
    assert (
        api_client.post(
            f"/api/v1/verification/{matches[0]['id']}/approve",
            json={"notes": "Approved in reporting test", "reviewer_name": "Auditor"},
        ).status_code
        == 200
    )

    after_pdf = api_client.get(f"/api/v1/reports/invoices/{inv_id}/pdf")
    assert after_pdf.status_code == 200
    after_text = _extract_pdf_text(after_pdf.content)
    assert "INR 50,000.00" in after_text
    assert "APPROVED" in after_text
    assert "Auditor" in after_text

    # Missing UUID -> 404; non-invoice record (PO) -> 400 VALIDATION_ERROR.
    assert api_client.get(f"/api/v1/reports/invoices/{uuid4()}/pdf").status_code == 404
    non_inv = api_client.get(f"/api/v1/reports/invoices/{po_id}/pdf")
    assert non_inv.status_code == 400
    assert non_inv.json()["error"]["code"] == "VALIDATION_ERROR"
