"""End-to-end integration test across upload -> OCR/PDF -> extraction -> linking -> reconciliation -> evidence."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from app.services.document_processing import compute_sha256, process_document
from app.services.extraction import MockGeminiClient, extract_document_data
from app.services.reconciliation import (
    ExistingPaymentMatch,
    apply_verification_decision,
    calculate_invoice_balance,
    reconcile_payments,
)
from app.services.record_linking import suggest_record_links

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
EXPECTED_RECON_PATH = REPO_ROOT / "sample_data" / "expected_outputs" / "expected_reconciliation.json"


def _mock_llm_for_fixture(fixture_name: str) -> MockGeminiClient:
    payloads = {
        "PO-2026-041.pdf": {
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
                        {"field": "record_number", "page": 1, "text": "PO Number: PO-2026-041"}
                    ],
                }
            ],
            "bank_transactions": [],
        },
        "GRN-2026-088.pdf": {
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
                        {"field": "record_number", "page": 1, "text": "GRN Number: GRN-2026-088"}
                    ],
                }
            ],
            "bank_transactions": [],
        },
        "INV-1042.pdf": {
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
        },
        "BANK-STATEMENT-2026-12.pdf": {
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
        },
    }
    return MockGeminiClient(json.dumps(payloads[fixture_name]))


def test_end_to_end_upload_to_evidence_pipeline() -> None:
    oracle = json.loads(EXPECTED_RECON_PATH.read_text(encoding="utf-8"))

    specs = [
        ("PO-2026-041.pdf", "purchase_order"),
        ("GRN-2026-088.pdf", "grn"),
        ("INV-1042.pdf", "invoice"),
        ("BANK-STATEMENT-2026-12.pdf", "bank_statement"),
    ]

    seen_checksums: set[str] = set()
    persisted_records = []
    persisted_payments = []
    doc_ids = {}

    for filename, doc_type in specs:
        raw_bytes = (FIXTURES_DIR / filename).read_bytes()
        checksum = compute_sha256(raw_bytes)
        assert checksum not in seen_checksums
        seen_checksums.add(checksum)

        doc_id = uuid4()
        doc_ids[filename] = doc_id
        processed = process_document(
            raw_bytes,
            document_id=doc_id,
            original_filename=filename,
            document_type_hint=doc_type,  # type: ignore[arg-type]
        )
        assert processed.processing_status == "processed"
        assert processed.sha256_checksum == checksum

        extracted = extract_document_data(processed, llm_client=_mock_llm_for_fixture(filename))
        assert extracted.extraction_status == "extracted"

        api_resp = extracted.to_api_response()
        assert api_resp["document_id"] == str(doc_id)
        assert len(api_resp["field_evidence"]) >= 1

        for rec in extracted.records:
            assert rec.is_reconciliation_ready is True
            persisted_records.append(rec.model_copy(update={"record_id": uuid4()}))
        for tx in extracted.bank_transactions:
            assert tx.is_reconciliation_ready is True
            persisted_payments.append(tx.model_copy(update={"payment_id": uuid4()}))

    # Linking stage
    linking = suggest_record_links(persisted_records)
    assert {l.relationship_type for l in linking.links} == {"po_to_invoice", "po_to_grn"}
    assert linking.discrepancies == []

    # Reconciliation stage
    invoice = next(r for r in persisted_records if r.record_type == "invoice")
    recon = reconcile_payments([invoice], persisted_payments)
    assert recon.matches_created == 2

    persisted_matches = [
        ExistingPaymentMatch(
            id=uuid4(),
            payment_id=m.payment_id,
            invoice_record_id=m.invoice_record_id,
            allocated_amount=m.allocated_amount,
            currency=m.currency,
            confidence_score=m.confidence_score,
            match_status=m.match_status,
            match_reasons=m.match_reasons,
        )
        for m in recon.matches
    ]

    before = calculate_invoice_balance(invoice, persisted_matches)
    assert before.confirmed_outstanding == Decimal(oracle["before_review"]["confirmed_outstanding"])
    assert before.projected_outstanding_if_pending_approved == Decimal(
        oracle["before_review"]["projected_outstanding_if_pending_approved"]
    )

    # Human verification approval updates balance and preserves source traceability.
    pending_match = next(m for m in persisted_matches if m.match_status == "pending_review")
    pending_payment = next(p for p in persisted_payments if p.payment_id == pending_match.payment_id)
    approved = apply_verification_decision(
        pending_match,
        "approved",
        payment=pending_payment,
        invoice=invoice,
        all_matches=persisted_matches,
        reviewer_name="Integration Reviewer",
        notes="Confirmed against bank statement row 2",
    )
    assert approved.changed is True
    assert approved.balance_summary.confirmed_outstanding == Decimal(
        oracle["after_approval"]["confirmed_outstanding"]
    )
    assert invoice.document_id == doc_ids["INV-1042.pdf"]
    assert pending_payment.document_id == doc_ids["BANK-STATEMENT-2026-12.pdf"]
    assert pending_payment.source_row_number == 2

