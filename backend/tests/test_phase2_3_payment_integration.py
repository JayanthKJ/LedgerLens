"""End-to-end PostgreSQL, API, classification, and ledger tests for Phase 2.3."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_llm_client
from app.models import (
    BankTransaction,
    Discrepancy,
    FinancialRecord,
    InvoiceAdjustmentRecord,
    InvoiceStatusHistoryRecord,
    PaymentEvidenceLink,
    PaymentMatch,
    VerificationEvent,
)
from app.services.extraction import MockGeminiClient


def _write_text_pdf(target_path: Path, lines: list[str]) -> Path:
    """Write a minimal single-page selectable-text PDF."""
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
    return target_path


def _phase23_mock_llm(prompt: str, schema: Any, _sys: str) -> str:
    """Deterministic mock Gemini client handling invoices, statements, receipts, and credit/debit notes."""
    schema_name = getattr(schema, "__name__", "")
    if schema_name == "GeminiClassificationPayload":
        if "CREDIT NOTE" in prompt:
            return json.dumps(
                {
                    "document_type": "credit_note",
                    "confidence": 0.96,
                    "classification_evidence": ["CREDIT NOTE"],
                    "candidate_types": [{"document_type": "credit_note", "confidence": 0.96}],
                    "is_ambiguous": False,
                }
            )
        if "DEBIT NOTE" in prompt:
            return json.dumps(
                {
                    "document_type": "debit_note",
                    "confidence": 0.95,
                    "classification_evidence": ["DEBIT NOTE"],
                    "candidate_types": [{"document_type": "debit_note", "confidence": 0.95}],
                    "is_ambiguous": False,
                }
            )
        if "PAYMENT RECEIPT" in prompt or "PAYMENT ADVICE" in prompt:
            return json.dumps(
                {
                    "document_type": "payment_receipt",
                    "confidence": 0.95,
                    "classification_evidence": ["PAYMENT RECEIPT"],
                    "candidate_types": [{"document_type": "payment_receipt", "confidence": 0.95}],
                    "is_ambiguous": False,
                }
            )
        if "BANK STATEMENT" in prompt:
            return json.dumps(
                {
                    "document_type": "bank_statement",
                    "confidence": 0.98,
                    "classification_evidence": ["BANK STATEMENT"],
                    "candidate_types": [{"document_type": "bank_statement", "confidence": 0.98}],
                    "is_ambiguous": False,
                }
            )
        return json.dumps(
            {
                "document_type": "invoice",
                "confidence": 0.97,
                "classification_evidence": ["TAX INVOICE"],
                "candidate_types": [{"document_type": "invoice", "confidence": 0.97}],
                "is_ambiguous": False,
            }
        )

    if schema_name == "GeminiCreditNotePayload":
        return json.dumps(
            {
                "credit_note_number": "CN-2026-01",
                "invoice_reference": "INV-9001",
                "adjustment_date": "2026-12-06",
                "buyer": "Alpha Industries",
                "seller": "Beta Supplies",
                "currency": "INR",
                "amount": "1500.00",
                "reason": "Damaged units credit allowance",
                "field_evidence": [{"field": "credit_note_number", "page": 1, "text": "CN-2026-01"}],
                "warnings": [],
            }
        )

    if schema_name == "GeminiDebitNotePayload":
        return json.dumps(
            {
                "debit_note_number": "DN-2026-02",
                "invoice_reference": "INV-9001",
                "adjustment_date": "2026-12-07",
                "buyer": "Alpha Industries",
                "seller": "Beta Supplies",
                "currency": "INR",
                "amount": "500.00",
                "reason": "Freight surcharge adjustment",
                "field_evidence": [{"field": "debit_note_number", "page": 1, "text": "DN-2026-02"}],
                "warnings": [],
            }
        )

    if schema_name == "GeminiPaymentAdvicePayload":
        return json.dumps(
            {
                "transaction_reference": "UTR-9001-RCPT",
                "utr_reference": "UTR-9001-RCPT",
                "transaction_date": "2026-12-04",
                "sender": "Alpha Industries",
                "receiver": "Beta Supplies",
                "amount": "4000.00",
                "currency": "INR",
                "direction": "credit",
                "payment_description": "NEFT INV-9001 PARTIAL",
                "field_evidence": [{"field": "utr_reference", "page": 1, "text": "UTR-9001-RCPT"}],
                "warnings": [],
            }
        )

    if schema_name == "GeminiBankStatementPayload":
        if "INV-9002" in prompt:
            return json.dumps(
                {
                    "bank_name": "Demo Bank",
                    "account_identification": "XXXXXXXX4401",
                    "currency": "INR",
                    "transactions": [
                        {
                            "row_number": 1,
                            "transaction_date": "2026-12-08",
                            "description": "SPLIT INV-9001: 4000 INV-9002: 3000",
                            "credit_amount": "7000.00",
                            "transaction_reference": "UTR-9002-SPLIT",
                            "sender_name": "Alpha Industries",
                            "receiver_name": "Beta Supplies",
                            "currency": "INR",
                            "field_evidence": [
                                {"field": "transaction_reference", "page": 1, "row": 1, "text": "UTR-9002-SPLIT"}
                            ],
                        },
                        {
                            "row_number": 2,
                            "transaction_date": "2026-12-09",
                            "description": "UNREF CASH DEPOSIT",
                            "credit_amount": "900.00",
                            "transaction_reference": "UTR-9003-UNREF",
                            "sender_name": "Mystery Remitter",
                            "receiver_name": "Beta Supplies",
                            "currency": "INR",
                            "field_evidence": [
                                {"field": "transaction_reference", "page": 1, "row": 2, "text": "UTR-9003-UNREF"}
                            ],
                        },
                        {
                            "row_number": 3,
                            "transaction_date": "2026-12-10",
                            "description": "REFUND INV-9002",
                            "debit_amount": "500.00",
                            "transaction_reference": "UTR-9004-REFUND",
                            "sender_name": "Beta Supplies",
                            "receiver_name": "Alpha Industries",
                            "currency": "INR",
                            "field_evidence": [
                                {"field": "transaction_reference", "page": 1, "row": 3, "text": "UTR-9004-REFUND"}
                            ],
                        },
                    ],
                    "field_evidence": [],
                    "warnings": [],
                }
            )
        return json.dumps(
            {
                "bank_name": "Demo Bank",
                "account_identification": "XXXXXXXX4401",
                "currency": "INR",
                "transactions": [
                    {
                        "row_number": 1,
                        "transaction_date": "2026-12-04",
                        "description": "NEFT INV-9001 PARTIAL",
                        "credit_amount": "4000.00",
                        "transaction_reference": "UTR-9001-RCPT",
                        "sender_name": "Alpha Industries",
                        "receiver_name": "Beta Supplies",
                        "currency": "INR",
                        "field_evidence": [
                            {"field": "transaction_reference", "page": 1, "row": 1, "text": "UTR-9001-RCPT"}
                        ],
                    }
                ],
                "field_evidence": [],
                "warnings": [],
            }
        )

    # Invoice payload
    inv_no = "INV-9002" if "INV-9002" in prompt else "INV-9001"
    amt = "3000.00" if inv_no == "INV-9002" else "10000.00"
    return json.dumps(
        {
            "invoice_number": inv_no,
            "invoice_date": "2026-12-01",
            "due_date": "2026-12-31",
            "buyer": "Alpha Industries",
            "seller": "Beta Supplies",
            "currency": "INR",
            "line_items": [
                {"description": "Industrial Valve", "quantity": "1", "unit_price": amt, "line_total": amt}
            ],
            "total_amount": amt,
            "field_evidence": [{"field": "invoice_number", "page": 1, "text": inv_no}],
            "warnings": [],
        }
    )


def _upload_and_process(client: TestClient, path: Path, hint: str | None = None) -> dict[str, Any]:
    with path.open("rb") as handle:
        data = {"document_type": hint} if hint else {}
        up = client.post(
            "/api/v1/documents/upload",
            files={"file": (path.name, handle, "application/pdf")},
            data=data,
        )
    assert up.status_code == 201, up.text
    doc_id = up.json()["document_id"]
    proc = client.post(f"/api/v1/documents/{doc_id}/process")
    assert proc.status_code == 202, proc.text
    return client.get(f"/api/v1/documents/{doc_id}").json()


def test_receipt_before_and_after_statement_evidence_adjustments_split_and_reversals(
    api_client: TestClient,
    tmp_path: Path,
    db_session_factory: sessionmaker[Session],
) -> None:
    """End-to-end payment recognition, receipt-evidence promotion, credit/debit notes, split, unallocated, and reversals."""
    api_client.app.dependency_overrides[get_llm_client] = lambda: MockGeminiClient(_phase23_mock_llm)  # type: ignore[attr-defined]

    # Check Phase 2.3 tables exist in migrated PostgreSQL DB
    with db_session_factory() as db:
        tables = set(inspect(db.bind).get_table_names())  # type: ignore[arg-type]
        assert {"payment_evidence_links", "invoice_adjustments", "invoice_status_history"}.issubset(tables)

    inv1_pdf = _write_text_pdf(
        tmp_path / "INV-9001.pdf",
        ["TAX INVOICE", "Invoice No: INV-9001", "Buyer: Alpha Industries", "Total: INR 10000.00"],
    )
    inv2_pdf = _write_text_pdf(
        tmp_path / "INV-9002.pdf",
        ["TAX INVOICE", "Invoice No: INV-9002", "Buyer: Alpha Industries", "Total: INR 3000.00"],
    )
    rcpt_pdf = _write_text_pdf(
        tmp_path / "RCPT-9001.pdf",
        [
            "PAYMENT RECEIPT",
            "UTR-9001-RCPT",
            "Amount: INR 4000.00",
            "Ref: NEFT INV-9001 PARTIAL",
        ],
    )
    stmt1_pdf = _write_text_pdf(
        tmp_path / "STMT-9001.pdf",
        [
            "BANK STATEMENT",
            "Row 1 | 2026-12-04 | UTR-9001-RCPT | NEFT INV-9001 PARTIAL | Credit INR 4000.00",
        ],
    )
    cn_pdf = _write_text_pdf(
        tmp_path / "CN-01.pdf",
        ["CREDIT NOTE", "CN-2026-01", "Invoice Ref: INV-9001", "Credit Amount: INR 1500.00"],
    )
    dn_pdf = _write_text_pdf(
        tmp_path / "DN-02.pdf",
        ["DEBIT NOTE", "DN-2026-02", "Invoice Ref: INV-9001", "Debit Amount: INR 500.00"],
    )
    stmt2_pdf = _write_text_pdf(
        tmp_path / "STMT-9002.pdf",
        [
            "BANK STATEMENT",
            "Row 1 | 2026-12-08 | UTR-9002-SPLIT | SPLIT INV-9001: 4000 INV-9002: 3000 | Credit INR 7000.00",
            "Row 2 | 2026-12-09 | UTR-9003-UNREF | UNREF CASH DEPOSIT | Credit INR 900.00",
            "Row 3 | 2026-12-10 | UTR-9004-REFUND | REFUND INV-9002 | Debit INR 500.00",
        ],
    )

    _upload_and_process(api_client, inv1_pdf)
    _upload_and_process(api_client, inv2_pdf)

    # 1. Upload Payment Receipt FIRST -> must NOT create a confirmed settlement or invoice record!
    rcpt_detail = _upload_and_process(api_client, rcpt_pdf)
    assert rcpt_detail["document_type"] == "payment_receipt"
    assert rcpt_detail["record_ids"] == []

    # Reprocessing same document stays blocked (409 idempotent guard)
    assert api_client.post(f"/api/v1/documents/{rcpt_detail['id']}/process").status_code == 409

    payments_after_rcpt = api_client.get("/api/v1/payments").json()
    assert payments_after_rcpt["total"] == 1
    assert payments_after_rcpt["payments"][0]["event_role"] == "receipt_evidence"

    # Reconciling with ONLY receipt evidence keeps candidate pending_review (never auto-confirms receipt!)
    api_client.post("/api/v1/reconciliation/run")
    matches_rcpt = api_client.get("/api/v1/reconciliation/matches").json()["matches"]
    assert len(matches_rcpt) == 1
    assert matches_rcpt[0]["match_status"] == "pending_review"

    # 2. Now upload matching Bank Statement row with same UTR -> promotes existing BankTransaction to bank_settlement!
    stmt1_detail = _upload_and_process(api_client, stmt1_pdf)
    assert stmt1_detail["document_type"] == "bank_statement"

    payments_after_stmt1 = api_client.get("/api/v1/payments").json()
    assert payments_after_stmt1["total"] == 1
    pay_utr1 = payments_after_stmt1["payments"][0]
    assert pay_utr1["event_role"] == "bank_settlement"
    assert pay_utr1["payment_method"] == "neft"
    # BOTH receipt and statement documents attached as supporting evidence on the single payment!
    ev_types = {ev["evidence_type"] for ev in pay_utr1["evidence_links"]}
    assert ev_types == {"payment_receipt", "bank_statement_row"}

    # Re-run reconciliation now that bank settlement exists -> auto-confirms UTR-9001-RCPT (4,000)
    api_client.post("/api/v1/reconciliation/run")
    recs = api_client.get("/api/v1/records", params={"record_type": "invoice"}).json()["records"]
    inv1_id = next(r["id"] for r in recs if r["record_number"] == "INV-9001")
    inv2_id = next(r["id"] for r in recs if r["record_number"] == "INV-9002")

    bal1_part = api_client.get(f"/api/v1/reconciliation/invoices/{inv1_id}").json()
    assert bal1_part["confirmed_paid"] == 4000.0
    assert bal1_part["confirmed_outstanding"] == 6000.0
    assert bal1_part["invoice_status"] == "partially_paid"

    # 3. Upload Credit Note (-1,500) and Debit Note (+500) documents -> NEVER create invoices; net payable becomes 9,000!
    cn_doc = _upload_and_process(api_client, cn_pdf)
    dn_doc = _upload_and_process(api_client, dn_pdf)
    assert cn_doc["document_type"] == "credit_note" and cn_doc["record_ids"] == []
    assert dn_doc["document_type"] == "debit_note" and dn_doc["record_ids"] == []
    assert api_client.get("/api/v1/records", params={"record_type": "invoice"}).json()["total"] == 2

    bal1_adj = api_client.get(f"/api/v1/reconciliation/invoices/{inv1_id}").json()
    assert bal1_adj["confirmed_credit_adjustments"] == 1500.0
    assert bal1_adj["confirmed_debit_adjustments"] == 500.0
    assert bal1_adj["net_payable_amount"] == 9000.0
    assert bal1_adj["confirmed_outstanding"] == 5000.0

    # 4. Upload second Bank Statement with split settlement (7,000 -> 4,000 INV-9001 + 3,000 INV-9002),
    # unallocated receipt (900), and outgoing debit refund (500).
    _upload_and_process(api_client, stmt2_pdf)
    api_client.post("/api/v1/reconciliation/run")

    matches_all = api_client.get("/api/v1/reconciliation/matches").json()["matches"]
    split_matches = [m for m in matches_all if m["match_status"] == "pending_review"]
    assert len(split_matches) == 2
    assert sum(m["allocated_amount"] for m in split_matches) == 7000.0

    # Approve both legs of split payment
    for sm in split_matches:
        ok = api_client.post(f"/api/v1/verification/{sm['id']}/approve", json={"reviewer_name": "AR Clerk"})
        assert ok.status_code == 200

    # Unmatched payment filter returns UTR-9003-UNREF (900) and UTR-9004-REFUND (500)
    unmatched = api_client.get("/api/v1/payments", params={"unmatched_only": True}).json()
    assert unmatched["total"] == 2
    assert {p["external_reference"] for p in unmatched["payments"]} == {"UTR-9003-UNREF", "UTR-9004-REFUND"}

    # Check balances after split: INV-9001 paid 8,000 vs net payable 9,000 -> 1,000 outstanding; INV-9002 paid -> 0.00!
    bal1_after_split = api_client.get(f"/api/v1/reconciliation/invoices/{inv1_id}").json()
    bal2_after_split = api_client.get(f"/api/v1/reconciliation/invoices/{inv2_id}").json()
    assert bal1_after_split["confirmed_outstanding"] == 1000.0
    assert bal2_after_split["confirmed_outstanding"] == 0.0
    assert bal2_after_split["invoice_status"] == "paid"

    # 5. Reverse the INV-9002 allocation (simulating refund/chargeback) -> restores 3,000.00 outstanding!
    inv2_match_id = next(
        m["id"]
        for m in api_client.get("/api/v1/reconciliation/matches", params={"invoice_record_id": inv2_id}).json()["matches"]
        if m["match_status"] == "confirmed"
    )
    rev_resp = api_client.post(
        f"/api/v1/verification/{inv2_match_id}/reverse",
        json={"reviewer_name": "Controller", "notes": "Customer cheque bounced / reversed"},
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["match_status"] == "reversed"
    assert rev_resp.json()["updated_confirmed_outstanding"] == 3000.0

    # Verify history & timeline record the reversal + adjustments
    hist1 = api_client.get(f"/api/v1/records/{inv1_id}/history").json()
    assert len(hist1["adjustments"]) == 2
    assert len(hist1["allocations"]) == 2
    assert len(hist1["status_history"]) >= 2

    hist2 = api_client.get(f"/api/v1/records/{inv2_id}/history").json()
    assert hist2["balance_summary"]["confirmed_outstanding"] == 3000.0
    assert any(a["match_status"] == "reversed" for a in hist2["allocations"])

    tl2 = api_client.get(f"/api/v1/transactions/{inv2_id}/timeline").json()
    assert any(ev["event_type"] == "payment_reversed" for ev in tl2["events"])


def test_overpayment_writeoff_currency_mismatch_duplicate_flag_and_rollback(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify explicit overpayment, write-off, currency guard, duplicate payment blocking, and DB rollback."""
    with db_session_factory() as db:
        from app.models import Document

        doc = Document(
            original_filename="LEDGER-EDGE.pdf",
            storage_path="/tmp/ledger-edge.pdf",
            mime_type="application/pdf",
            file_size_bytes=512,
            sha256_checksum="e" * 64,
            document_type="invoice",
            processing_status="processed",
        )
        db.add(doc)
        db.flush()
        inv_over = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-OVR-1",
            currency="USD",
            total_amount=Decimal("1000.00"),
            extraction_status="verified",
            record_status="issued",
            extraction_data={},
        )
        inv_wo = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-WO-1",
            currency="USD",
            total_amount=Decimal("500.00"),
            extraction_status="verified",
            record_status="issued",
            extraction_data={},
        )
        pay_over = BankTransaction(
            document_id=doc.id,
            external_reference="UTR-OVR-1",
            transaction_date=date(2026, 12, 5),
            amount=Decimal("1150.00"),
            currency="USD",
            direction="credit",
            sender_name="Buyer Co",
            reference_text="INV-OVR-1",
        )
        db.add_all([inv_over, inv_wo, pay_over])
        db.flush()
        # Duplicate payment linked to pay_over
        pay_dup = BankTransaction(
            document_id=doc.id,
            external_reference="UTR-OVR-1-DUP",
            transaction_date=date(2026, 12, 6),
            amount=Decimal("1150.00"),
            currency="USD",
            direction="credit",
            sender_name="Buyer Co",
            is_duplicate=True,
            duplicate_of_payment_id=pay_over.id,
            verification_status="rejected",
            event_role="duplicate_ignored",
        )
        db.add(pay_dup)
        db.commit()
        inv_over_id = str(inv_over.id)
        inv_wo_id = str(inv_wo.id)
        pay_over_id = str(pay_over.id)
        pay_dup_id = str(pay_dup.id)

    # 1. Unflagged overpayment must fail with 409 ALLOCATION_LIMIT_EXCEEDED
    bad_over = api_client.post(
        "/api/v1/reconciliation/matches",
        json={
            "payment_id": pay_over_id,
            "invoice_record_id": inv_over_id,
            "allocated_amount": "1150.00",
            "allow_overpayment": False,
        },
    )
    assert bad_over.status_code == 409

    # 2. Explicit flagged overpayment succeeds and records overpayment_amount = 150.00
    ok_over = api_client.post(
        "/api/v1/reconciliation/matches",
        json={
            "payment_id": pay_over_id,
            "invoice_record_id": inv_over_id,
            "allocated_amount": "1150.00",
            "allow_overpayment": True,
            "reviewer_name": "AR Manager",
            "notes": "Customer remitted excess for credit",
        },
    )
    assert ok_over.status_code == 201
    bal_over = api_client.get(f"/api/v1/reconciliation/invoices/{inv_over_id}").json()
    assert bal_over["confirmed_paid"] == 1150.0
    assert bal_over["confirmed_outstanding"] == 0.0
    assert bal_over["overpayment_amount"] == 150.0
    assert bal_over["invoice_status"] == "overpaid"

    # 3. Duplicate payment allocation must be rejected even with manual override
    dup_attempt = api_client.post(
        "/api/v1/reconciliation/matches",
        json={
            "payment_id": pay_dup_id,
            "invoice_record_id": inv_wo_id,
            "allocated_amount": "500.00",
        },
    )
    assert dup_attempt.status_code == 409

    # 4. Currency mismatch on adjustment rejected (INR adjustment on USD invoice)
    bad_curr_adj = api_client.post(
        f"/api/v1/records/{inv_wo_id}/adjustments",
        json={
            "adjustment_type": "write_off",
            "adjustment_amount": "500.00",
            "currency": "INR",
            "effective_date": "2026-12-10",
        },
    )
    assert bad_curr_adj.status_code == 400
    assert bad_curr_adj.json()["error"]["code"] == "VALIDATION_ERROR"

    # 5. Valid write-off reduces confirmed_outstanding -> 0.00 and sets status = written_off
    wo_resp = api_client.post(
        f"/api/v1/records/{inv_wo_id}/adjustments",
        json={
            "adjustment_type": "write_off",
            "adjustment_amount": "500.00",
            "currency": "USD",
            "effective_date": "2026-12-10",
            "notes": "Bad debt write-off approved",
        },
    )
    assert wo_resp.status_code == 201
    wo_json = wo_resp.json()
    assert wo_json["confirmed_write_offs"] == 500.0
    assert wo_json["confirmed_outstanding"] == 0.0
    assert wo_json["invoice_status"] == "written_off"

    # Dashboard USD summary must reflect written-off reduction cleanly (outstanding = 0)
    usd_dash = api_client.get("/api/v1/dashboard/summary", params={"currency": "USD"}).json()
    assert usd_dash["total_confirmed_outstanding"] == 0.0

    # 6. PostgreSQL transaction rollback & check-constraint enforcement on non-positive adjustment
    with db_session_factory() as db:
        db.add(
            InvoiceAdjustmentRecord(
                invoice_record_id=inv_wo.id,
                adjustment_type="credit_note",
                adjustment_amount=Decimal("0.00"),
                currency="USD",
                effective_date=date(2026, 12, 10),
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        # No zero-amount adjustment persisted after rollback
        adjs = db.scalars(
            select(InvoiceAdjustmentRecord).where(InvoiceAdjustmentRecord.invoice_record_id == inv_wo.id)
        ).all()
        assert len(adjs) == 1
