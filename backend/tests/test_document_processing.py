"""Tests for PDF text extraction, RapidOCR fallback, SHA-256 detection, and error handling."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from app.services.document_processing import (
    compute_sha256,
    detect_mime_type,
    process_document,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def test_digital_pdf_extraction_preserves_pages_and_text() -> None:
    doc_id = uuid4()
    result = process_document(
        FIXTURES_DIR / "INV-1042.pdf",
        document_id=doc_id,
        document_type_hint="invoice",
    )

    assert result.processing_status == "processed"
    assert result.document_id == doc_id
    assert result.mime_type == "application/pdf"
    assert result.ocr_used is False
    assert len(result.pages) == 1
    assert result.pages[0].page_number == 1
    assert result.pages[0].extraction_method == "pypdf"
    assert "INV-1042" in result.raw_text
    assert "PO-2026-041" in result.raw_text
    assert "100000.00" in result.raw_text


def test_bank_statement_digital_pdf_contains_both_rows() -> None:
    result = process_document(
        FIXTURES_DIR / "BANK-STATEMENT-2026-12.pdf",
        document_type_hint="bank_statement",
    )

    assert result.processing_status == "processed"
    assert "UTR-DEMO-AX9-001" in result.raw_text
    assert "UTR-DEMO-AX9-002" in result.raw_text
    assert "INV-1042 PART PAYMENT" in result.raw_text
    assert "SETTLEMENT BATCH 7781" in result.raw_text


def test_scanned_png_uses_rapidocr() -> None:
    result = process_document(
        FIXTURES_DIR / "INV-1042-scan.png",
        document_type_hint="invoice",
    )

    assert result.processing_status == "processed"
    assert result.mime_type == "image/png"
    assert result.ocr_used is True
    assert result.pages[0].extraction_method == "ocr"
    assert result.pages[0].ocr_confidence is not None
    assert "INV-1042" in result.raw_text
    assert "PO-2026-041" in result.raw_text


def test_scanned_pdf_falls_back_to_pypdfium2_and_rapidocr() -> None:
    result = process_document(
        FIXTURES_DIR / "INV-1042-scanned.pdf",
        document_type_hint="invoice",
    )

    assert result.processing_status == "processed"
    assert result.mime_type == "application/pdf"
    assert result.ocr_used is True
    assert result.pages[0].extraction_method == "ocr"
    assert "INV-1042" in result.raw_text
    assert "100000" in result.raw_text


def test_sha256_duplicate_detection_is_deterministic() -> None:
    bytes_a = (FIXTURES_DIR / "BANK-STATEMENT-2026-12.pdf").read_bytes()
    bytes_b = (FIXTURES_DIR / "INV-1042.pdf").read_bytes()

    assert compute_sha256(bytes_a) == compute_sha256(bytes_a)
    assert compute_sha256(bytes_a) != compute_sha256(bytes_b)
    assert detect_mime_type(bytes_a) == "application/pdf"


def test_unsupported_and_corrupted_files_fail_safely() -> None:
    unsupported = process_document(
        b"col1,col2\n1,2\n",
        original_filename="notes.txt",
        mime_type="text/plain",
    )
    assert unsupported.processing_status == "failed"
    assert unsupported.error_code == "UNSUPPORTED_FILE_TYPE"

    empty = process_document(b"", original_filename="empty.pdf")
    assert empty.processing_status == "failed"
    assert empty.error_code == "VALIDATION_ERROR"

    corrupted_pdf = process_document(b"%PDF-1.4\ncorrupted_bytes", original_filename="broken.pdf")
    assert corrupted_pdf.processing_status == "failed"
    assert corrupted_pdf.error_code == "PROCESSING_FAILED"
