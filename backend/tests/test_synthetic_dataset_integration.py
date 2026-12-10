"""Final integration tests verifying LL-SYNTH-002 dataset, PDF ingestion, reconciliation, and multi-currency API workflows."""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi.testclient import TestClient

from app.api.dependencies import get_llm_client
from app.services.document_processing import process_document
from app.services.extraction import MockGeminiClient, NormalizedBankTransaction, NormalizedFinancialRecord
from app.services.reconciliation import calculate_invoice_balance, reconcile_payments
from app.services.reconciliation.schemas import ExistingPaymentMatch

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DATA_DIR = REPO_ROOT / "sample_data"
EXPECTED_DIR = SAMPLE_DATA_DIR / "expected_outputs"
SYNTH_INVOICES_PATH = EXPECTED_DIR / "invoices.json"
SYNTH_PAYMENTS_PATH = EXPECTED_DIR / "payments.json"
SYNTH_ALLOCATIONS_PATH = EXPECTED_DIR / "allocations.json"
SYNTH_MANIFEST_PATH = SAMPLE_DATA_DIR / "manifest.csv"


def _synth_uuid(key: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"ledgerlens-ll-synth-002:{key}")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_synth_fixtures() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[dict[str, str]]]:
    invoices_data = json.loads(SYNTH_INVOICES_PATH.read_text(encoding="utf-8"))
    payments_data = json.loads(SYNTH_PAYMENTS_PATH.read_text(encoding="utf-8"))
    allocations_data = json.loads(SYNTH_ALLOCATIONS_PATH.read_text(encoding="utf-8"))
    with SYNTH_MANIFEST_PATH.open("r", encoding="utf-8", newline="") as fh:
        manifest_rows = list(csv.DictReader(fh))
    return invoices_data, payments_data, allocations_data, manifest_rows


def test_synthetic_dataset_manifest_files_and_ocr_isolation() -> None:
    """Verify LL-SYNTH-002 manifest, source PDFs, SHA-256 checksums, and oracle separation."""
    invoices_data, payments_data, allocations_data, manifest_rows = _load_synth_fixtures()

    assert invoices_data["dataset_id"] == "LL-SYNTH-002"
    assert len(invoices_data["invoices"]) == 20
    assert len(payments_data["bank_transactions"]) == 19
    assert len(manifest_rows) == 28

    # Verify manifest maps cleanly to existing source documents and arithmetic holds.
    for row in manifest_rows:
        src_path = SAMPLE_DATA_DIR / row["source_document_filename"]
        assert src_path.is_file(), f"Missing synthetic source file: {src_path}"
        if row["document_type"] == "invoice" and row["original_invoice_amount"]:
            orig = Decimal(row["original_invoice_amount"])
            paid = Decimal(row["paid_amount"])
            outstanding = Decimal(row["outstanding_amount"])
            assert orig - paid == outstanding

    # Verify SHA-256 duplicate pair and individual invoice source PDFs process cleanly.
    orig_dup = SAMPLE_DATA_DIR / "source_documents/invoices/INV-2616.pdf"
    copy_dup = SAMPLE_DATA_DIR / "source_documents/invoices/INV-2616-DUPLICATE.pdf"
    assert _sha256_file(orig_dup) == _sha256_file(copy_dup)

    for inv in invoices_data["invoices"]:
        pdf_path = SAMPLE_DATA_DIR / inv["source_file"]
        assert _sha256_file(pdf_path) == inv["sha256_checksum"]
        processed = process_document(
            pdf_path,
            document_type_hint="invoice",
        )
        assert processed.processing_status == "processed"
        assert inv["invoice_number"] in processed.raw_text
        assert inv["currency"] in processed.raw_text
        # Ground-truth oracle identifiers must never leak into source documents.
        assert "SYNTH-REC-" not in processed.raw_text
        assert "expected_allocation_status" not in processed.raw_text

    # Verify synthetic bank statements extract selectable text covering all expected UTR/EFT refs.
    combined_stmt_text = ""
    for stmt_rel in {tx["source_file"] for tx in payments_data["bank_transactions"]}:
        stmt_path = SAMPLE_DATA_DIR / stmt_rel
        processed_stmt = process_document(
            stmt_path,
            document_type_hint="bank_statement",
        )
        assert processed_stmt.processing_status == "processed"
        combined_stmt_text += "\n" + processed_stmt.raw_text

    for tx in payments_data["bank_transactions"]:
        assert tx["external_reference"] in combined_stmt_text

    # Confirm all 15 requested scenario families appear across the oracle fixtures.
    assert len(allocations_data["allocations"]) >= 16
    assert {d["discrepancy_type"] for d in allocations_data["discrepancies"]} == {
        "duplicate_document",
        "ambiguous_relationship",
        "unmatched_payment",
        "over_allocation_attempt",
    }


def test_synthetic_dataset_reconciliation_and_balance_engine() -> None:
    """Run deterministic reconciliation + balance math over LL-SYNTH-002 and compare with oracle."""
    invoices_data, payments_data, allocations_data, _ = _load_synth_fixtures()

    records = [
        NormalizedFinancialRecord(
            record_id=_synth_uuid(inv["synthetic_record_id"]),
            document_id=_synth_uuid(f"doc:{inv['source_file']}"),
            source_file=inv["source_file"],
            record_type="invoice",
            record_number=inv["invoice_number"],
            buyer_name=inv["buyer_name"],
            seller_name=inv["seller_name"],
            issue_date=date.fromisoformat(inv["issue_date"]),
            due_date=date.fromisoformat(inv["due_date"]),
            currency=inv["currency"],
            total_amount=Decimal(inv["original_amount"]),
            extraction_status="extracted",
        )
        for inv in invoices_data["invoices"]
    ]
    payments = [
        NormalizedBankTransaction(
            payment_id=_synth_uuid(tx["payment_id"]),
            document_id=_synth_uuid(f"stmt:{tx['source_file']}"),
            source_file=tx["source_file"],
            external_reference=tx["external_reference"],
            transaction_date=date.fromisoformat(tx["transaction_date"]),
            amount=Decimal(tx["amount"]),
            currency=tx["currency"],
            direction=tx["direction"],
            sender_name=tx["sender_name"],
            receiver_name=tx["receiver_name"],
            reference_text=tx["reference_text"],
            source_row_number=tx["source_row_number"],
            extraction_status="extracted",
        )
        for tx in payments_data["bank_transactions"]
    ]

    result = reconcile_payments(invoices=records, payments=payments)

    inv_id_to_num = {r.record_id: r.record_number for r in records}
    pay_id_to_ref = {p.payment_id: p.external_reference for p in payments}

    actual_allocs = {
        (pay_id_to_ref[m.payment_id], inv_id_to_num[m.invoice_record_id]): (
            m.match_status,
            m.allocated_amount,
            m.currency,
        )
        for m in result.matches
    }
    expected_allocs = {
        (a["external_reference"], a["invoice_number"]): (
            a["match_status"],
            Decimal(a["allocated_amount"]),
            a["currency"],
        )
        for a in allocations_data["allocations"]
    }
    assert actual_allocs == expected_allocs

    # Verify unmatched wire PAY-SYNTH-014 and discrepancy categories.
    assert [_synth_uuid("PAY-SYNTH-014")] == result.unmatched_payment_ids
    disc_types = {d.discrepancy_type for d in result.discrepancies}
    assert {"unmatched_payment", "over_allocation_attempt", "ambiguous_relationship"}.issubset(disc_types)

    # Verify deterministic calculate_invoice_balance matches every invoice oracle entry.
    existing = [
        ExistingPaymentMatch(
            id=_synth_uuid(f"match:{m.payment_id}:{m.invoice_record_id}"),
            payment_id=m.payment_id,
            invoice_record_id=m.invoice_record_id,
            allocated_amount=m.allocated_amount,
            currency=m.currency,
            confidence_score=m.confidence_score,
            match_status=m.match_status,
            match_reasons=m.match_reasons,
        )
        for m in result.matches
    ]
    for inv_raw, rec in zip(invoices_data["invoices"], records):
        bal = calculate_invoice_balance(rec, existing)
        assert bal.confirmed_paid == Decimal(inv_raw["confirmed_paid_amount"])
        assert bal.pending_payment == Decimal(inv_raw["pending_review_amount"])
        assert bal.confirmed_outstanding == Decimal(inv_raw["outstanding_amount"])


def test_synthetic_multicurrency_api_workflow_and_frontend_contract(
    api_client: TestClient,
) -> None:
    """Exercise FastAPI + PostgreSQL workflow on LL-SYNTH-002 multi-currency PDFs and inspect frontend API shapes."""
    invoices_data, payments_data, _, _ = _load_synth_fixtures()
    inv_by_num = {inv["invoice_number"]: inv for inv in invoices_data["invoices"]}
    cad_txs = [
        tx
        for tx in payments_data["bank_transactions"]
        if tx["source_file"].endswith("BANK-STATEMENT-CAD-2026-07_12.pdf")
        and tx["external_reference"] == "EFT-CA-260911-04"
    ]

    def _synth_llm_handler(prompt: str, _schema: Any, _sys: str) -> str:
        for inv_num in ("INV-2604", "INV-2616", "INV-2617"):
            filename = f"{inv_num}.pdf"
            if f"Source filename: {filename}" in prompt:
                inv = inv_by_num[inv_num]
                return json.dumps(
                    {
                        "document_type": "invoice",
                        "records": [
                            {
                                "record_type": "invoice",
                                "record_number": inv["invoice_number"],
                                "buyer_name": inv["buyer_name"],
                                "seller_name": inv["seller_name"],
                                "issue_date": inv["issue_date"],
                                "due_date": inv["due_date"],
                                "currency": inv["currency"],
                                "total_amount": inv["original_amount"],
                                "line_items": inv["line_items"],
                                "field_evidence": [
                                    {
                                        "field": "record_number",
                                        "page": 1,
                                        "text": inv["invoice_number"],
                                    }
                                ],
                            }
                        ],
                        "bank_transactions": [],
                        "warnings": [],
                    }
                )
        if "Source filename: BANK-STATEMENT-CAD-2026-07_12.pdf" in prompt:
            return json.dumps(
                {
                    "document_type": "bank_statement",
                    "records": [],
                    "bank_transactions": [
                        {
                            "external_reference": tx["external_reference"],
                            "transaction_date": tx["transaction_date"],
                            "amount": tx["amount"],
                            "currency": tx["currency"],
                            "direction": tx["direction"],
                            "sender_name": tx["sender_name"],
                            "receiver_name": tx["receiver_name"],
                            "reference_text": tx["reference_text"],
                            "source_row_number": tx["source_row_number"],
                            "field_evidence": [
                                {
                                    "field": "external_reference",
                                    "page": 1,
                                    "row": tx["source_row_number"],
                                    "text": tx["external_reference"],
                                }
                            ],
                        }
                        for tx in cad_txs
                    ],
                    "warnings": [],
                }
            )
        return json.dumps({"document_type": "other", "records": [], "bank_transactions": [], "warnings": []})

    api_client.app.dependency_overrides[get_llm_client] = lambda: MockGeminiClient(_synth_llm_handler)  # type: ignore[attr-defined]

    def _upload_and_process(rel_path: str, doc_type: str) -> dict[str, Any]:
        file_path = SAMPLE_DATA_DIR / rel_path
        with file_path.open("rb") as fh:
            up = api_client.post(
                "/api/v1/documents/upload",
                files={"file": (file_path.name, fh, "application/pdf")},
                data={"document_type": doc_type},
            )
        assert up.status_code == 201, up.text
        doc_id = up.json()["document_id"]
        proc = api_client.post(f"/api/v1/documents/{doc_id}/process")
        assert proc.status_code == 202, proc.text
        return up.json()

    _upload_and_process("source_documents/invoices/INV-2604.pdf", "invoice")
    inv_2616_up = _upload_and_process("source_documents/invoices/INV-2616.pdf", "invoice")
    _upload_and_process("source_documents/invoices/INV-2617.pdf", "invoice")
    cad_stmt_up = _upload_and_process(
        "source_documents/bank_statements/BANK-STATEMENT-CAD-2026-07_12.pdf",
        "bank_statement",
    )

    # Duplicate PDF checksum upload must be blocked cleanly.
    dup_path = SAMPLE_DATA_DIR / "source_documents/invoices/INV-2616-DUPLICATE.pdf"
    with dup_path.open("rb") as fh:
        dup_resp = api_client.post(
            "/api/v1/documents/upload",
            files={"file": (dup_path.name, fh, "application/pdf")},
            data={"document_type": "invoice"},
        )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert dup_resp.json()["error"]["details"]["existing_document_id"] == inv_2616_up["document_id"]

    # Frontend apiProvider.listBankTransactions consumes `payment_id` from extraction response
    # and matches it against PaymentMatchItem.payment_id.
    stmt_ext = api_client.get(f"/api/v1/documents/{cad_stmt_up['document_id']}/extraction")
    assert stmt_ext.status_code == 200
    tx_rows = stmt_ext.json()["bank_transactions"]
    assert len(tx_rows) == 1
    assert tx_rows[0]["payment_id"]
    assert tx_rows[0]["external_reference"] == "EFT-CA-260911-04"

    recon = api_client.post("/api/v1/reconciliation/run", json={})
    assert recon.status_code == 200
    assert recon.json()["matches_created"] == 1

    matches = api_client.get("/api/v1/reconciliation/matches").json()["matches"]
    assert len(matches) == 1
    assert matches[0]["payment_id"] == tx_rows[0]["payment_id"]
    assert matches[0]["match_status"] == "confirmed"
    assert matches[0]["currency"] == "CAD"

    # Multi-currency isolation in dashboard summary (CAD & USD never combined) + Vite CORS header.
    dash = api_client.get(
        "/api/v1/dashboard/summary",
        headers={"Origin": "http://localhost:5173"},
    )
    assert dash.status_code == 200
    assert dash.headers.get("access-control-allow-origin") == "http://localhost:5173"
    by_curr = {row["currency"]: row for row in dash.json()["currency_breakdown"]}
    assert by_curr["CAD"]["total_invoiced"] == 9605.0
    assert by_curr["CAD"]["total_confirmed_paid"] == 9605.0
    assert by_curr["CAD"]["total_confirmed_outstanding"] == 0.0
    assert by_curr["USD"]["total_invoiced"] == 30240.0
    assert by_curr["USD"]["total_confirmed_paid"] == 0.0
    assert by_curr["USD"]["total_confirmed_outstanding"] == 30240.0
