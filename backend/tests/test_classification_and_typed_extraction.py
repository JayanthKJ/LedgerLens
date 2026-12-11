"""Comprehensive tests for document-type classification, type-specific schemas, safety guards, and DB normalization."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import TypeAdapter
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import BankTransaction, Document, DocumentExtraction, FinancialRecord
from app.services.document_processing import process_document
from app.services.extraction import (
    ClassificationConfig,
    ExtractedDataPayload,
    MockGeminiClient,
    classify_document,
    extract_document_data,
    mask_account_identification,
    normalize_document_type,
    validate_extraction_payload,
)
from tests.conftest import _canonical_mock_llm_handler

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _upload_and_process(
    client: TestClient,
    file_path: Path,
    document_type: str | None = None,
    mime_type: str = "application/pdf",
) -> dict:
    data = {"document_type": document_type} if document_type else {}
    with file_path.open("rb") as f:
        up = client.post(
            "/api/v1/documents/upload",
            files={"file": (file_path.name, f, mime_type)},
            data=data,
        )
    assert up.status_code == 201, up.text
    doc_id = up.json()["document_id"]
    proc = client.post(f"/api/v1/documents/{doc_id}/process")
    assert proc.status_code == 202, proc.text
    return up.json()


def test_classification_normalizes_aliases_and_never_defaults_unknown_to_invoice() -> None:
    assert normalize_document_type("purchase_order") == "purchase_order"
    assert normalize_document_type("goods_receipt_note") == "grn"
    assert normalize_document_type("payment_advice") == "payment_receipt"
    assert normalize_document_type("bank_transaction") == "payment_receipt"
    assert normalize_document_type("delivery_note") == "delivery_note"
    assert normalize_document_type("unknown") == "other"
    assert normalize_document_type("unsupported") == "other"
    assert normalize_document_type("completely_made_up") == "other"
    assert normalize_document_type(None) == "other"


def test_account_identification_masking_preserves_last_four_digits() -> None:
    assert mask_account_identification("0045123498765432") == "XXXXXXXXXXXX5432"
    assert mask_account_identification("ACCT-9876543210") == "ACCT-XXXXXX3210"
    assert mask_account_identification("XXXX-XXXX-8841") == "XXXX-XXXX-8841"
    assert mask_account_identification(None) is None


@pytest.mark.parametrize(
    ("fixture_name", "expected_doc_type", "expected_schema_name", "expected_union_tag"),
    [
        ("PO-2026-041.pdf", "purchase_order", "GeminiPurchaseOrderPayload", "purchase_order"),
        ("GRN-2026-088.pdf", "grn", "GeminiGRNPayload", "grn"),
        ("INV-1042.pdf", "invoice", "GeminiInvoicePayload", "invoice"),
        ("BANK-STATEMENT-MULTI-001.pdf", "bank_statement", "GeminiBankStatementPayload", "bank_statement"),
        ("PAYMENT-ADVICE-001.pdf", "payment_receipt", "GeminiPaymentAdvicePayload", "payment_advice"),
        ("DELIVERY-NOTE-001.pdf", "delivery_note", "GeminiDeliveryNotePayload", "delivery_note"),
    ],
)
def test_classification_dispatches_to_distinct_type_specific_schema_without_invoice_contamination(
    fixture_name: str,
    expected_doc_type: str,
    expected_schema_name: str,
    expected_union_tag: str,
) -> None:
    # Intentionally supply WRONG uploader hint ("invoice") to prove classifier ignores misleading hint.
    processed = process_document(
        FIXTURES_DIR / fixture_name,
        document_id=uuid4(),
        original_filename=fixture_name,
        document_type_hint="invoice",
    )
    assert processed.processing_status == "processed"

    mock_llm = MockGeminiClient(_canonical_mock_llm_handler)
    result = extract_document_data(
        processed,
        document_type_hint="invoice",
        llm_client=mock_llm,
        classification_config=ClassificationConfig(),
    )

    # Verify two-stage execution: classification schema first, then ONLY the matching typed schema.
    assert [c["schema"] for c in mock_llm.calls] == [
        "GeminiClassificationPayload",
        expected_schema_name,
    ]
    if expected_doc_type != "invoice":
        assert "GeminiInvoicePayload" not in [c["schema"] for c in mock_llm.calls]

    assert result.document_type == expected_doc_type
    assert result.classification_confidence is not None and result.classification_confidence >= 0.90
    assert result.extraction_status == "extracted"
    assert result.requires_review is False
    assert result.extracted_data is not None
    assert result.extracted_data.schema_type == expected_union_tag

    # Discriminated union round-trip validation.
    adapter = TypeAdapter(ExtractedDataPayload)
    validated = adapter.validate_python(result.extracted_data.model_dump(mode="json"))
    assert validated.schema_type == expected_union_tag


def test_type_specific_fields_for_all_supported_document_types() -> None:
    # 1. Purchase Order with delivery terms and tax information.
    po_res = validate_extraction_payload(
        {
            "po_number": "PO-2026-777",
            "po_date": "2026-12-01",
            "buyer": "ABC Manufacturing Pvt Ltd",
            "seller": "XYZ Components Pvt Ltd",
            "currency": "INR",
            "line_items": [
                {
                    "description": "Industrial Sensor",
                    "ordered_quantity": "50",
                    "unit_price": "1000.00",
                    "line_total": "50000.00",
                }
            ],
            "subtotal": "50000.00",
            "tax_amount": "9000.00",
            "tax_information": "IGST 18%",
            "total_amount": "59000.00",
            "delivery_terms": "FOB Mysuru Plant, Net 30",
        },
        document_type="purchase_order",
        raw_text="PO-2026-777 Subtotal 50000.00 IGST 18% 9000.00 Total 59000.00",
    )
    assert po_res.extraction_status == "extracted"
    assert po_res.extracted_data.schema_type == "purchase_order"  # type: ignore[union-attr]
    assert po_res.extracted_data.delivery_terms == "FOB Mysuru Plant, Net 30"  # type: ignore[union-attr]
    assert po_res.extracted_data.tax_information == "IGST 18%"  # type: ignore[union-attr]
    assert po_res.records[0].record_type == "purchase_order"
    assert po_res.records[0].due_date is None

    # 2. GRN with received / accepted / rejected quantities (no invoice total/due_date needed).
    grn_res = validate_extraction_payload(
        {
            "grn_number": "GRN-2026-501",
            "associated_po_reference": "PO-2026-777",
            "supplier": "XYZ Components Pvt Ltd",
            "buyer": "ABC Manufacturing Pvt Ltd",
            "receipt_date": "2026-12-03",
            "line_items": [
                {
                    "description": "Industrial Sensor",
                    "received_quantity": "50",
                    "accepted_quantity": "48",
                    "rejected_quantity": "2",
                }
            ],
        },
        document_type="grn",
        raw_text="GRN-2026-501 PO-2026-777 Received 50 Accepted 48 Rejected 2",
    )
    assert grn_res.extraction_status == "extracted"
    assert grn_res.extracted_data.schema_type == "grn"  # type: ignore[union-attr]
    assert grn_res.extracted_data.line_items[0].rejected_quantity == Decimal("2")  # type: ignore[union-attr]
    assert grn_res.records[0].record_type == "grn"
    assert grn_res.records[0].total_amount is None
    assert grn_res.records[0].extraction_data["accepted_quantity"] == "48"
    assert grn_res.records[0].extraction_data["rejected_quantity"] == "2"

    # 3. Bank Statement with multiple rows, debits/credits, balances, masked account.
    bs_doc = process_document(FIXTURES_DIR / "BANK-STATEMENT-MULTI-001.pdf", original_filename="BANK-STATEMENT-MULTI-001.pdf")
    bs_res = extract_document_data(bs_doc, llm_client=MockGeminiClient(_canonical_mock_llm_handler))
    assert bs_res.document_type == "bank_statement"
    assert bs_res.records == []
    assert len(bs_res.bank_transactions) == 3
    assert bs_res.extracted_data.schema_type == "bank_statement"  # type: ignore[union-attr]
    assert bs_res.extracted_data.account_identification == "XXXXXXXXXXXX5432"  # type: ignore[union-attr]
    assert bs_res.extracted_data.opening_balance == Decimal("150000.00")  # type: ignore[union-attr]
    assert bs_res.extracted_data.closing_balance == Decimal("192500.00")  # type: ignore[union-attr]
    assert [t.direction for t in bs_res.bank_transactions] == ["credit", "debit", "credit"]
    assert [t.amount for t in bs_res.bank_transactions] == [
        Decimal("30000.00"),
        Decimal("7500.00"),
        Decimal("20000.00"),
    ]

    # 4. Payment Advice -> BankTransaction only, never FinancialRecord.
    pa_doc = process_document(FIXTURES_DIR / "PAYMENT-ADVICE-001.pdf", original_filename="PAYMENT-ADVICE-001.pdf")
    pa_res = extract_document_data(pa_doc, llm_client=MockGeminiClient(_canonical_mock_llm_handler))
    assert pa_res.document_type == "payment_receipt"
    assert pa_res.records == []
    assert len(pa_res.bank_transactions) == 1
    assert pa_res.bank_transactions[0].external_reference == "UTR-ADV-2026-509"
    assert "INV-1042" in (pa_res.bank_transactions[0].reference_text or "")

    # 5. Delivery Note -> delivery_note FinancialRecord.
    dn_doc = process_document(FIXTURES_DIR / "DELIVERY-NOTE-001.pdf", original_filename="DELIVERY-NOTE-001.pdf")
    dn_res = extract_document_data(dn_doc, llm_client=MockGeminiClient(_canonical_mock_llm_handler))
    assert dn_res.document_type == "delivery_note"
    assert len(dn_res.records) == 1
    assert dn_res.records[0].record_type == "delivery_note"
    assert dn_res.records[0].record_number == "DN-2026-055"
    assert dn_res.records[0].extraction_data["purchase_order_reference"] == "PO-2026-041"


def test_unknown_and_ambiguous_documents_never_become_invoices_and_require_review() -> None:
    # 1. Unknown HR memo with misleading "invoice" hint.
    unk_doc = process_document(
        FIXTURES_DIR / "UNKNOWN-HR-MEMO.pdf",
        original_filename="UNKNOWN-HR-MEMO.pdf",
        document_type_hint="invoice",
    )
    unk_llm = MockGeminiClient(_canonical_mock_llm_handler)
    unk_res = extract_document_data(unk_doc, document_type_hint="invoice", llm_client=unk_llm)

    assert len(unk_llm.calls) == 1
    assert unk_llm.calls[0]["schema"] == "GeminiClassificationPayload"
    assert unk_res.document_type == "other"
    assert unk_res.extraction_status == "needs_review"
    assert unk_res.requires_review is True
    assert unk_res.records == []
    assert unk_res.bank_transactions == []
    assert unk_res.extracted_data is not None
    assert unk_res.extracted_data.schema_type == "unknown"

    # 2. Ambiguous document (PO/Invoice draft) -> enters human review without invoking invoice schema.
    amb_doc = process_document(FIXTURES_DIR / "AMBIGUOUS-PO-INV.pdf", original_filename="AMBIGUOUS-PO-INV.pdf")
    amb_llm = MockGeminiClient(_canonical_mock_llm_handler)
    amb_res = extract_document_data(amb_doc, llm_client=amb_llm)

    assert len(amb_llm.calls) == 1
    assert amb_llm.calls[0]["schema"] == "GeminiClassificationPayload"
    assert amb_res.document_type == "other"
    assert amb_res.extraction_status == "needs_review"
    assert amb_res.requires_review is True
    assert len(amb_res.candidate_types) == 2
    assert amb_res.records == []
    assert amb_res.extracted_data is not None
    assert amb_res.extracted_data.schema_type == "unknown"


def test_low_confidence_and_poor_quality_scan_trigger_human_review() -> None:
    # Verify configurable ambiguity margin & confidence threshold in ClassificationConfig.
    processed = process_document(
        FIXTURES_DIR / "INV-POOR-SCAN.png",
        original_filename="INV-POOR-SCAN.png",
    )
    assert processed.processing_status == "processed"
    assert processed.ocr_used is True

    mock_llm = MockGeminiClient(_canonical_mock_llm_handler)
    res = extract_document_data(
        processed,
        llm_client=mock_llm,
        classification_config=ClassificationConfig(
            confidence_threshold=0.80,
            ambiguity_margin=0.15,
            min_extraction_confidence=0.50,
            ocr_confidence_threshold=0.95,
        ),
    )
    assert res.document_type == "invoice"
    assert res.classification_confidence == 0.68
    assert res.extraction_status == "needs_review"
    assert res.requires_review is True
    assert any("below configured threshold" in err for err in res.validation_errors)

    # Also test deterministic ambiguity detection even if LLM didn't set is_ambiguous=True.
    ambiguous_without_flag = MockGeminiClient(
        json.dumps(
            {
                "document_type": "purchase_order",
                "confidence": 0.62,
                "classification_evidence": ["Header unclear"],
                "candidate_types": [
                    {"document_type": "purchase_order", "confidence": 0.62},
                    {"document_type": "invoice", "confidence": 0.55},
                ],
                "is_ambiguous": False,
            }
        )
    )
    cls_res = classify_document(
        processed,
        llm_client=ambiguous_without_flag,
        classification_config=ClassificationConfig(confidence_threshold=0.75, ambiguity_margin=0.15),
    )
    assert cls_res.is_ambiguous is True
    assert cls_res.requires_review is True


def test_required_field_validation_across_types_distinguishes_absent_fields_from_failures() -> None:
    # Missing required fields on PO -> needs_review (not failed!), currency never invented.
    po_missing = validate_extraction_payload(
        {"po_number": "PO-1", "buyer": "Buyer A", "currency": None, "total_amount": None, "line_items": []},
        document_type="purchase_order",
        raw_text="PO-1 Buyer A",
    )
    assert po_missing.extraction_status == "needs_review"
    assert po_missing.requires_review is True
    assert po_missing.records[0].currency is None
    assert po_missing.records[0].total_amount is None
    assert any("Currency" in e for e in po_missing.validation_errors)

    # Malformed JSON -> failed (extraction failure, retryable=True).
    bad_json = validate_extraction_payload("{not-json", document_type="invoice")
    assert bad_json.extraction_status == "failed"
    assert bad_json.error_code == "VALIDATION_ERROR"
    assert bad_json.retryable is True


def test_end_to_end_api_multidocument_classification_persistence_and_linking(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    # Upload PO, GRN, Delivery Note, Bank Statement (multi-row), Payment Advice, Unknown, Ambiguous
    # WITHOUT specifying document_type (or with wrong hint on PO) -> classifier classifies all accurately!
    po_up = _upload_and_process(api_client, FIXTURES_DIR / "PO-2026-041.pdf", document_type="invoice")
    grn_up = _upload_and_process(api_client, FIXTURES_DIR / "GRN-2026-088.pdf")
    inv_up = _upload_and_process(api_client, FIXTURES_DIR / "INV-1042.pdf")
    dn_up = _upload_and_process(api_client, FIXTURES_DIR / "DELIVERY-NOTE-001.pdf")
    bs_up = _upload_and_process(api_client, FIXTURES_DIR / "BANK-STATEMENT-MULTI-001.pdf")
    pa_up = _upload_and_process(api_client, FIXTURES_DIR / "PAYMENT-ADVICE-001.pdf")
    unk_up = _upload_and_process(api_client, FIXTURES_DIR / "UNKNOWN-HR-MEMO.pdf", document_type="invoice")
    amb_up = _upload_and_process(api_client, FIXTURES_DIR / "AMBIGUOUS-PO-INV.pdf")

    # Verify /extraction response envelope and corrected document types.
    po_ext = api_client.get(f"/api/v1/documents/{po_up['document_id']}/extraction").json()
    assert po_ext["document_type"] == "purchase_order"
    assert po_ext["extracted_data"]["schema_type"] == "purchase_order"
    assert po_ext["extracted_data"]["po_number"] == "PO-2026-041"
    assert po_ext["requires_review"] is False

    grn_ext = api_client.get(f"/api/v1/documents/{grn_up['document_id']}/extraction").json()
    assert grn_ext["document_type"] == "grn"
    assert grn_ext["extracted_data"]["schema_type"] == "grn"
    assert grn_ext["extracted_data"]["grn_number"] == "GRN-2026-088"

    bs_ext = api_client.get(f"/api/v1/documents/{bs_up['document_id']}/extraction").json()
    assert bs_ext["document_type"] == "bank_statement"
    assert bs_ext["extracted_fields"] is None
    assert bs_ext["records"] == []
    assert bs_ext["extracted_data"]["schema_type"] == "bank_statement"
    assert bs_ext["extracted_data"]["account_identification"] == "XXXXXXXXXXXX5432"
    assert len(bs_ext["bank_transactions"]) == 3

    pa_ext = api_client.get(f"/api/v1/documents/{pa_up['document_id']}/extraction").json()
    assert pa_ext["document_type"] == "payment_receipt"
    assert pa_ext["records"] == []
    assert pa_ext["extracted_data"]["schema_type"] == "payment_advice"
    assert len(pa_ext["bank_transactions"]) == 1

    unk_ext = api_client.get(f"/api/v1/documents/{unk_up['document_id']}/extraction").json()
    assert unk_ext["document_type"] == "other"
    assert unk_ext["extraction_status"] == "needs_review"
    assert unk_ext["requires_review"] is True
    assert unk_ext["extracted_data"]["schema_type"] == "unknown"
    assert unk_ext["records"] == []
    assert unk_ext["bank_transactions"] == []

    amb_ext = api_client.get(f"/api/v1/documents/{amb_up['document_id']}/extraction").json()
    assert amb_ext["document_type"] == "other"
    assert amb_ext["extraction_status"] == "needs_review"
    assert amb_ext["requires_review"] is True
    assert len(amb_ext["candidate_types"]) == 2

    # Verify PostgreSQL canonical normalization:
    # - PO, GRN, Invoice, Delivery Note -> 4 FinancialRecords (0 for Bank Statement / Payment Advice / Unknown / Ambiguous)
    # - Bank Statement (3) + Payment Advice (1) -> 4 BankTransactions
    with db_session_factory() as db:
        fin_records = db.scalars(select(FinancialRecord)).all()
        assert {r.record_type for r in fin_records} == {
            "purchase_order",
            "grn",
            "invoice",
            "delivery_note",
        }
        assert len(fin_records) == 4

        bank_txs = db.scalars(select(BankTransaction)).all()
        assert len(bank_txs) == 4

        # Verify wrong uploader hints on PO and Unknown were overwritten in documents table.
        po_doc_row = db.get(Document, po_up["document_id"])
        unk_doc_row = db.get(Document, unk_up["document_id"])
        assert po_doc_row is not None and po_doc_row.document_type == "purchase_order"
        assert unk_doc_row is not None and unk_doc_row.document_type == "other"

        ext_row = db.scalars(
            select(DocumentExtraction).where(DocumentExtraction.document_id == bs_up["document_id"])
        ).first()
        assert ext_row is not None and ext_row.extracted_data is not None
        assert ext_row.extracted_data["bank_name"] == "First National Commercial Bank"

    # Verify record linking across PO -> Invoice, PO -> GRN, and Invoice -> Delivery Note still works!
    links = api_client.get("/api/v1/links/suggestions").json()["links"]
    assert {l["relationship_type"] for l in links} == {
        "po_to_invoice",
        "po_to_grn",
        "invoice_to_delivery",
    }

    # Verify payment reconciliation works against extracted invoice + bank statement/advice transactions!
    recon = api_client.post("/api/v1/reconciliation/run").json()
    assert recon["status"] == "completed"
    assert recon["matches_created"] >= 2

