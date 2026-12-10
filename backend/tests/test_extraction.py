"""Tests for Gemini structured extraction, Pydantic validation, anti-hallucination, and retries."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from uuid import uuid4

from app.services.document_processing import process_document
from app.services.extraction import (
    GeminiConfig,
    GeminiStructuredClient,
    MockGeminiClient,
    apply_field_corrections,
    extract_document_data,
    validate_extraction_payload,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
EXPECTED_EXTRACTION_PATH = REPO_ROOT / "sample_data" / "expected_outputs" / "expected_extraction.json"


def _load_expected_extraction() -> dict:
    return json.loads(EXPECTED_EXTRACTION_PATH.read_text(encoding="utf-8"))


def test_canonical_po_invoice_grn_and_bank_statement_extraction_match_oracle() -> None:
    expected = _load_expected_extraction()

    po_doc = process_document(FIXTURES_DIR / "PO-2026-041.pdf", document_id=uuid4(), document_type_hint="purchase_order")
    inv_doc = process_document(FIXTURES_DIR / "INV-1042.pdf", document_id=uuid4(), document_type_hint="invoice")
    grn_doc = process_document(FIXTURES_DIR / "GRN-2026-088.pdf", document_id=uuid4(), document_type_hint="grn")
    bank_doc = process_document(
        FIXTURES_DIR / "BANK-STATEMENT-2026-12.pdf", document_id=uuid4(), document_type_hint="bank_statement"
    )

    po_mock = MockGeminiClient(
        json.dumps(
            {
                "document_type": "purchase_order",
                "records": [
                    {
                        "record_type": "purchase_order",
                        "record_number": "PO-2026-041",
                        "buyer_name": "ABC Manufacturing Pvt Ltd",
                        "seller_name": "XYZ Components Pvt Ltd",
                        "issue_date": "2026-11-28",
                        "currency": "INR",
                        "total_amount": "100000.00",
                        "line_items": [
                            {
                                "description": "Industrial Control Module",
                                "quantity": "100",
                                "unit_price": "1000.00",
                                "line_total": "100000.00",
                            }
                        ],
                        "field_evidence": [
                            {"field": "record_number", "page": 1, "text": "PO Number: PO-2026-041"},
                            {"field": "total_amount", "page": 1, "text": "Total Amount: INR 100000.00"},
                        ],
                    }
                ],
                "bank_transactions": [],
                "warnings": [],
            }
        )
    )
    grn_mock = MockGeminiClient(
        json.dumps(
            {
                "document_type": "grn",
                "records": [
                    {
                        "record_type": "grn",
                        "record_number": "GRN-2026-088",
                        "issue_date": "2026-11-30",
                        "purchase_order_reference": "PO-2026-041",
                        "accepted_quantity": "100",
                        "currency": "INR",
                        "field_evidence": [
                            {"field": "record_number", "page": 1, "text": "GRN Number: GRN-2026-088"},
                            {"field": "purchase_order_reference", "page": 1, "text": "Purchase Order Reference: PO-2026-041"},
                        ],
                    }
                ],
                "bank_transactions": [],
                "warnings": [],
            }
        )
    )
    inv_mock = MockGeminiClient(
        json.dumps(
            {
                "document_type": "invoice",
                "records": [
                    {
                        "record_type": "invoice",
                        "record_number": "INV-1042",
                        "buyer_name": "ABC Manufacturing Pvt Ltd",
                        "seller_name": "XYZ Components Pvt Ltd",
                        "issue_date": "2026-12-01",
                        "due_date": "2026-12-31",
                        "purchase_order_reference": "PO-2026-041",
                        "currency": "INR",
                        "total_amount": "100000.00",
                        "line_items": [
                            {
                                "description": "Industrial Control Module",
                                "quantity": "100",
                                "unit_price": "1000.00",
                                "line_total": "100000.00",
                            }
                        ],
                        "field_evidence": [
                            {"field": "record_number", "page": 1, "text": "Invoice No: INV-1042"}
                        ],
                    }
                ],
                "bank_transactions": [],
                "warnings": [],
            }
        )
    )
    bank_mock = MockGeminiClient(
        json.dumps(
            {
                "document_type": "bank_statement",
                "records": [],
                "bank_transactions": [
                    {
                        "external_reference": "UTR-DEMO-AX9-001",
                        "transaction_date": "2026-12-03",
                        "amount": "30000.00",
                        "currency": "INR",
                        "direction": "credit",
                        "sender_name": "ABC Manufacturing Pvt Ltd",
                        "receiver_name": "XYZ Components Pvt Ltd",
                        "reference_text": "INV-1042 PART PAYMENT",
                        "source_row_number": 1,
                        "field_evidence": [
                            {"field": "external_reference", "page": 1, "row": 1, "text": "UTR-DEMO-AX9-001"}
                        ],
                    },
                    {
                        "external_reference": "UTR-DEMO-AX9-002",
                        "transaction_date": "2026-12-05",
                        "amount": "20000.00",
                        "currency": "INR",
                        "direction": "credit",
                        "sender_name": "ABC MFG",
                        "receiver_name": "XYZ Components",
                        "reference_text": "SETTLEMENT BATCH 7781",
                        "source_row_number": 2,
                        "field_evidence": [
                            {"field": "external_reference", "page": 1, "row": 2, "text": "UTR-DEMO-AX9-002"}
                        ],
                    },
                ],
                "warnings": [],
            }
        )
    )

    po_res = extract_document_data(po_doc, llm_client=po_mock)
    grn_res = extract_document_data(grn_doc, llm_client=grn_mock)
    inv_res = extract_document_data(inv_doc, llm_client=inv_mock)
    bank_res = extract_document_data(bank_doc, llm_client=bank_mock)

    exp_po, exp_grn, exp_inv = expected["records"]
    assert po_res.extraction_status == "extracted"
    assert po_res.records[0].record_number == exp_po["record_number"]
    assert po_res.records[0].total_amount == Decimal(exp_po["total_amount"])
    assert po_res.records[0].issue_date == date.fromisoformat(exp_po["issue_date"])

    assert grn_res.extraction_status == "extracted"
    assert grn_res.records[0].record_number == exp_grn["record_number"]
    assert grn_res.records[0].extraction_data["purchase_order_reference"] == exp_grn["purchase_order_reference"]
    assert grn_res.records[0].extraction_data["accepted_quantity"] == exp_grn["accepted_quantity"]

    assert inv_res.extraction_status == "extracted"
    assert inv_res.records[0].record_number == exp_inv["record_number"]
    assert inv_res.records[0].total_amount == Decimal(exp_inv["total_amount"])
    assert inv_res.records[0].is_reconciliation_ready is True

    api_payload = inv_res.to_api_response()
    assert api_payload["extracted_fields"]["record_number"] == "INV-1042"
    assert api_payload["extracted_fields"]["issue_date"] == "2026-12-01"
    assert api_payload["extracted_fields"]["total_amount"] == 100000.0
    assert api_payload["field_evidence"][0]["field"] == "record_number"

    assert bank_res.extraction_status == "extracted"
    assert len(bank_res.bank_transactions) == 2
    for parsed_tx, exp_tx in zip(bank_res.bank_transactions, expected["bank_transactions"]):
        assert parsed_tx.external_reference == exp_tx["external_reference"]
        assert parsed_tx.amount == Decimal(exp_tx["amount"])
        assert parsed_tx.reference_text == exp_tx["reference_text"]
        assert parsed_tx.direction == exp_tx["direction"]


def test_missing_currency_and_unreadable_fields_never_invented_tc11() -> None:
    payload = {
        "document_type": "invoice",
        "records": [
            {
                "record_type": "invoice",
                "record_number": "INV-2099",
                "buyer_name": "ABC Manufacturing Pvt Ltd",
                "seller_name": "XYZ Components Pvt Ltd",
                "issue_date": "2026-12-06",
                "currency": None,
                "total_amount": None,
                "field_evidence": [{"field": "record_number", "page": 1, "text": "Invoice: INV-2099"}],
            }
        ],
        "bank_transactions": [],
        "warnings": ["Total amount and currency blurred on scan."],
    }
    res = validate_extraction_payload(
        payload,
        raw_text="Invoice: INV-2099\nBuyer: ABC Manufacturing Pvt Ltd",
    )

    assert res.extraction_status == "needs_review"
    rec = res.records[0]
    assert rec.currency is None
    assert rec.total_amount is None
    assert rec.is_reconciliation_ready is False
    assert rec.extraction_status == "needs_review"


def test_hallucination_guard_flags_unverified_amounts_and_numbers() -> None:
    payload = {
        "document_type": "invoice",
        "records": [
            {
                "record_type": "invoice",
                "record_number": "INV-9999",
                "currency": "INR",
                "total_amount": "55555.00",
                "field_evidence": [],
            }
        ],
        "bank_transactions": [],
    }
    res = validate_extraction_payload(
        payload,
        raw_text="Invoice No: INV-1042\nTotal Payable: INR 100000.00",
    )

    assert res.extraction_status == "needs_review"
    assert any("could not be verified in source text" in w for w in res.warnings)


def test_apply_field_corrections_preserves_original_extraction_and_evidence() -> None:
    res = validate_extraction_payload(
        {
            "document_type": "invoice",
            "records": [
                {
                    "record_type": "invoice",
                    "record_number": "INV-1042",
                    "currency": None,
                    "total_amount": "100000.00",
                    "field_evidence": [{"field": "record_number", "page": 1, "text": "Invoice No: INV-1042"}],
                }
            ],
        },
        raw_text="Invoice No: INV-1042\nTotal: 100000.00",
    )
    original = res.records[0]
    corrected = apply_field_corrections(
        original,
        {"currency": "INR"},
        reviewer_name="QA Reviewer",
        notes="Confirmed INR from cover email",
    )

    assert corrected.currency == "INR"
    assert corrected.extraction_status == "verified"
    assert corrected.is_reconciliation_ready is True
    assert corrected.extraction_data["original_extraction"]["currency"] is None
    assert corrected.extraction_data["original_extraction"]["field_evidence"][0]["field"] == "record_number"
    assert len(corrected.extraction_data["corrections"]) == 1


def test_gemini_client_retries_429_and_503_with_exponential_backoff() -> None:
    class _RateLimitError(Exception):
        code = 429

    class _UnavailableError(Exception):
        code = 503

    class _FakeInteraction:
        output_text = '{"document_type": "invoice", "records": [], "bank_transactions": []}'

    class _FakeInteractions:
        def __init__(self) -> None:
            self.attempts = 0

        def create(self, **kwargs):
            self.attempts += 1
            if self.attempts == 1:
                raise _RateLimitError("429 Too Many Requests")
            if self.attempts == 2:
                raise _UnavailableError("503 Service Unavailable")
            return _FakeInteraction()

    class _FakeSDK:
        def __init__(self) -> None:
            self.interactions = _FakeInteractions()

    sleeps: list[float] = []
    client = GeminiStructuredClient(
        config=GeminiConfig(api_key="test", model="gemini-3.5-flash-lite", max_retries=3, base_backoff_seconds=1.5),
        sdk_client=_FakeSDK(),
        sleep_fn=sleeps.append,
    )

    out = client.extract_structured(
        prompt="extract",
        response_schema=type("Dummy", (), {"model_json_schema": staticmethod(lambda: {})}),  # type: ignore[arg-type]
        system_instruction="sys",
    )
    assert "invoice" in out
    assert sleeps == [1.5, 3.0]


def test_placeholder_api_key_ignored_and_markdown_fences_stripped(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "replace_me")
    cfg = GeminiConfig.from_env()
    assert cfg.api_key is None

    fenced = '```json\n{"document_type": "invoice", "records": [{"record_type": "invoice", "record_number": "INV-1042", "currency": "INR", "total_amount": "100000.00"}], "bank_transactions": []}\n```'
    res = validate_extraction_payload(
        fenced,
        raw_text="Invoice No: INV-1042\nTotal: INR 100000.00",
    )
    assert res.extraction_status == "extracted"
    assert res.records[0].record_number == "INV-1042"
    assert res.records[0].total_amount == Decimal("100000.00")
