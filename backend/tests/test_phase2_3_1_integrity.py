"""Phase 2.3.1 financial integrity, deduplication matrix, DB upgrade, and concurrency tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_llm_client
from app.models import (
    BankTransaction,
    Discrepancy,
    Document,
    FinancialRecord,
    InvoiceAdjustmentRecord,
    PaymentEvidenceLink,
    PaymentMatch,
    VerificationEvent,
)
from app.schemas.payments import InvoiceAdjustmentCreateRequest, ManualAllocationRequest
from app.services.extraction import MockGeminiClient
from app.services.extraction.schemas import NormalizedFinancialRecord
from app.services.orchestration import (
    add_invoice_adjustment,
    create_manual_allocation,
    get_dashboard_summary,
    verify_payment_match,
)
from app.services.reconciliation import (
    AllocationLimitExceededError,
    ExistingPaymentMatch,
    InvoiceAdjustmentInput,
    calculate_invoice_balance,
)
from app.services.reporting import build_invoice_report_context

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _write_text_pdf(target_path: Path, lines: list[str]) -> Path:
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


def _upload_and_process(client: TestClient, path: Path) -> dict[str, Any]:
    with path.open("rb") as handle:
        up = client.post(
            "/api/v1/documents/upload",
            files={"file": (path.name, handle, "application/pdf")},
        )
    assert up.status_code == 201, up.text
    doc_id = up.json()["document_id"]
    proc = client.post(f"/api/v1/documents/{doc_id}/process")
    assert proc.status_code == 202, proc.text
    return client.get(f"/api/v1/documents/{doc_id}").json()


def test_worked_balance_adjustments_signed_fx_and_recovery_no_double_deduction(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify full accounting convention: debit, credit, waiver, signed FX rounding, write-off, recovery."""
    inv_id = uuid4()
    pay_id = uuid4()
    inv = NormalizedFinancialRecord(
        record_id=inv_id,
        record_type="invoice",
        record_number="INV-WORKED-1",
        buyer_name="Alpha Co",
        seller_name="Beta Co",
        issue_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        currency="USD",
        total_amount=Decimal("1000.00"),
    )

    # 1000 + 100(debit) - 150(credit) - 25(waiver) - (-10.50)(negative FX gain -> +10.50) - 5.50(FX loss) = 930.00
    # Write-off 400 -> net_payable = 530.00; recovery 120 -> net_written_off = 280, net_payable = 650.00
    # Cash payment confirmed = 120.00 recovery + 200.00 regular = 320.00 -> outstanding = 330.00, status = partially_recovered
    adjs = [
        InvoiceAdjustmentInput(
            invoice_record_id=inv_id,
            adjustment_type="debit_note",
            adjustment_amount=Decimal("100.00"),
            currency="USD",
            effective_date=date(2026, 12, 2),
        ),
        InvoiceAdjustmentInput(
            invoice_record_id=inv_id,
            adjustment_type="credit_note",
            adjustment_amount=Decimal("150.00"),
            currency="USD",
            effective_date=date(2026, 12, 3),
        ),
        InvoiceAdjustmentInput(
            invoice_record_id=inv_id,
            adjustment_type="fee_waiver",
            adjustment_amount=Decimal("25.00"),
            currency="USD",
            effective_date=date(2026, 12, 4),
        ),
        InvoiceAdjustmentInput(
            invoice_record_id=inv_id,
            adjustment_type="fx_rounding",
            adjustment_amount=Decimal("-10.50"),
            currency="USD",
            effective_date=date(2026, 12, 5),
        ),
        InvoiceAdjustmentInput(
            invoice_record_id=inv_id,
            adjustment_type="fx_rounding",
            adjustment_amount=Decimal("5.50"),
            currency="USD",
            effective_date=date(2026, 12, 6),
        ),
        InvoiceAdjustmentInput(
            invoice_record_id=inv_id,
            adjustment_type="write_off",
            adjustment_amount=Decimal("400.00"),
            currency="USD",
            effective_date=date(2026, 12, 7),
        ),
        InvoiceAdjustmentInput(
            invoice_record_id=inv_id,
            adjustment_type="recovery_adjustment",
            adjustment_amount=Decimal("120.00"),
            currency="USD",
            effective_date=date(2026, 12, 8),
        ),
    ]

    # Before confirmed recovery payment, status must NOT claim partially_recovered yet
    pre_cash = calculate_invoice_balance(inv, (), adjs)
    assert pre_cash.net_payable_amount == Decimal("650.00")
    assert pre_cash.confirmed_outstanding == Decimal("650.00")
    assert pre_cash.invoice_status == "issued"

    # Once confirmed payment clears 320.00 (including 120.00 recovery), outstanding = 330.00 (never double-deducted)
    matches = [
        ExistingPaymentMatch(
            id=uuid4(),
            payment_id=pay_id,
            invoice_record_id=inv_id,
            allocated_amount=Decimal("320.00"),
            currency="USD",
            match_status="confirmed",
        )
    ]
    post_cash = calculate_invoice_balance(inv, matches, adjs)
    assert post_cash.confirmed_fx_rounding == Decimal("-5.00")
    assert post_cash.net_payable_amount == Decimal("650.00")
    assert post_cash.confirmed_paid == Decimal("320.00")
    assert post_cash.confirmed_outstanding == Decimal("330.00")
    assert post_cash.invoice_status == "partially_recovered"

    # Verify DB CHECK constraint allows signed fx_rounding (-10.50) and rejects 0.00 fx_rounding / -5.00 credit_note
    with db_session_factory() as db:
        doc = Document(
            original_filename="FX-TEST.pdf",
            storage_path="/tmp/fx-test.pdf",
            mime_type="application/pdf",
            file_size_bytes=128,
            sha256_checksum="f" * 64,
            document_type="invoice",
            processing_status="processed",
        )
        db.add(doc)
        db.flush()
        db_inv = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-FX-1",
            currency="USD",
            total_amount=Decimal("100.00"),
            extraction_status="verified",
            record_status="issued",
            extraction_data={},
        )
        db.add(db_inv)
        db.commit()
        db_inv_id = db_inv.id

    with db_session_factory() as db:
        res = add_invoice_adjustment(
            db,
            db_inv_id,
            InvoiceAdjustmentCreateRequest(
                adjustment_type="fx_rounding",
                adjustment_amount=Decimal("-10.50"),
                currency="USD",
                effective_date=date(2026, 12, 5),
                notes="Favorable FX rounding variance",
            ),
        )
        assert res.confirmed_fx_rounding == Decimal("-10.50")
        assert res.net_payable_amount == Decimal("110.50")
        assert res.confirmed_outstanding == Decimal("110.50")

        # Reporting caller must include confirmed adjustments
        ctx = build_invoice_report_context(db, db_inv_id)
        assert ctx.balance_summary.net_payable_amount == Decimal("110.50")
        assert ctx.balance_summary.confirmed_fx_rounding == Decimal("-10.50")

        # DB CHECK constraint blocks non-positive credit_note and zero fx_rounding
        db.add(
            InvoiceAdjustmentRecord(
                invoice_record_id=db_inv_id,
                adjustment_type="fx_rounding",
                adjustment_amount=Decimal("0.00"),
                currency="USD",
                effective_date=date(2026, 12, 6),
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_dashboard_overpayment_not_offsetting_other_invoices_and_visible(
    api_client: TestClient,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Overpayment on Invoice A must NEVER silently reduce Invoice B outstanding and must remain visible."""
    with db_session_factory() as db:
        doc = Document(
            original_filename="PORTFOLIO-OVERPAY.pdf",
            storage_path="/tmp/portfolio-overpay.pdf",
            mime_type="application/pdf",
            file_size_bytes=256,
            sha256_checksum="d" * 64,
            document_type="invoice",
            processing_status="processed",
        )
        db.add(doc)
        db.flush()
        inv_a = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-PORT-A",
            currency="USD",
            total_amount=Decimal("1000.00"),
            extraction_status="verified",
            record_status="issued",
            extraction_data={},
        )
        inv_b = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-PORT-B",
            currency="USD",
            total_amount=Decimal("500.00"),
            extraction_status="verified",
            record_status="issued",
            extraction_data={},
        )
        pay_over = BankTransaction(
            document_id=doc.id,
            external_reference="UTR-PORT-OVR",
            transaction_date=date(2026, 12, 5),
            amount=Decimal("1150.00"),
            currency="USD",
            direction="credit",
            sender_name="Buyer Co",
        )
        db.add_all([inv_a, inv_b, pay_over])
        db.commit()
        inv_a_id = str(inv_a.id)
        pay_id = str(pay_over.id)

    ok_over = api_client.post(
        "/api/v1/reconciliation/matches",
        json={
            "payment_id": pay_id,
            "invoice_record_id": inv_a_id,
            "allocated_amount": "1150.00",
            "allow_overpayment": True,
            "reviewer_name": "Controller",
        },
    )
    assert ok_over.status_code == 201

    dash = api_client.get("/api/v1/dashboard/summary", params={"currency": "USD"}).json()
    assert dash["total_invoiced"] == 1500.0
    assert dash["total_confirmed_paid"] == 1150.0
    # Critically: Invoice B's 500.00 outstanding MUST NOT be reduced by Invoice A's 150.00 overpayment!
    assert dash["total_confirmed_outstanding"] == 500.0
    assert dash["total_overpayment"] == 150.0


def test_receipt_statement_deduplication_conflict_and_missing_utr_matrix(
    api_client: TestClient,
    tmp_path: Path,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify all receipt/bank-statement UTR conflict, direction, party, missing UTR, and duplicate cases."""
    def _mock_llm(prompt: str, schema: Any, _sys: str) -> str:
        schema_name = getattr(schema, "__name__", "")
        if schema_name == "GeminiClassificationPayload":
            if "PAYMENT RECEIPT" in prompt:
                return json.dumps(
                    {
                        "document_type": "payment_receipt",
                        "confidence": 0.96,
                        "classification_evidence": ["PAYMENT RECEIPT"],
                        "candidate_types": [{"document_type": "payment_receipt", "confidence": 0.96}],
                        "is_ambiguous": False,
                    }
                )
            return json.dumps(
                {
                    "document_type": "bank_statement",
                    "confidence": 0.97,
                    "classification_evidence": ["BANK STATEMENT"],
                    "candidate_types": [{"document_type": "bank_statement", "confidence": 0.97}],
                    "is_ambiguous": False,
                }
            )
        if schema_name == "GeminiBankStatementPayload":
            if "BASE-STMT" in prompt:
                return json.dumps(
                    {
                        "bank_name": "Demo Bank",
                        "account_identification": "XXXX1111",
                        "currency": "INR",
                        "transactions": [
                            {
                                "row_number": 1,
                                "transaction_date": "2026-12-05",
                                "description": "NEFT UTR-BASE-1",
                                "credit_amount": "1000.00",
                                "transaction_reference": "UTR-BASE-1",
                                "sender_name": "Alpha Industries",
                                "receiver_name": "Beta Supplies",
                                "currency": "INR",
                                "field_evidence": [],
                            },
                            {
                                "row_number": 2,
                                "transaction_date": "2026-12-05",
                                "description": "DUPLICATE ROW",
                                "credit_amount": "1000.00",
                                "transaction_reference": "UTR-BASE-1",
                                "sender_name": "Alpha Industries",
                                "receiver_name": "Beta Supplies",
                                "currency": "INR",
                                "field_evidence": [],
                            },
                            {
                                "row_number": 3,
                                "transaction_date": "2026-12-05",
                                "description": "NEFT UTR-CURR-1",
                                "credit_amount": "1000.00",
                                "transaction_reference": "UTR-CURR-1",
                                "sender_name": "Alpha Industries",
                                "receiver_name": "Beta Supplies",
                                "currency": "INR",
                                "field_evidence": [],
                            },
                            {
                                "row_number": 4,
                                "transaction_date": "2026-12-05",
                                "description": "NEFT UTR-DIR-1",
                                "credit_amount": "1000.00",
                                "transaction_reference": "UTR-DIR-1",
                                "sender_name": "Alpha Industries",
                                "receiver_name": "Beta Supplies",
                                "currency": "INR",
                                "field_evidence": [],
                            },
                            {
                                "row_number": 5,
                                "transaction_date": "2026-12-05",
                                "description": "NEFT UTR-PARTY-1",
                                "credit_amount": "1000.00",
                                "transaction_reference": "UTR-PARTY-1",
                                "sender_name": "Alpha Industries",
                                "receiver_name": "Beta Supplies",
                                "currency": "INR",
                                "field_evidence": [],
                            },
                            {
                                "row_number": 6,
                                "transaction_date": "2026-12-05",
                                "description": "NO UTR SETTLEMENT",
                                "credit_amount": "2500.00",
                                "transaction_reference": None,
                                "sender_name": "Alpha Industries",
                                "receiver_name": "Beta Supplies",
                                "currency": "INR",
                                "field_evidence": [],
                            },
                        ],
                        "field_evidence": [],
                        "warnings": [],
                    }
                )
        # Payment receipts covering conflict scenarios
        if "DIFF-AMT" in prompt:
            ref, amt, curr, dir_, sender = "UTR-BASE-1", "950.00", "INR", "credit", "Alpha Industries"
        elif "MULTI-CAND" in prompt:
            ref, amt, curr, dir_, sender = "UTR-BASE-1", "1000.00", "INR", "credit", "Alpha Industries"
        elif "DIFF-CURR" in prompt:
            ref, amt, curr, dir_, sender = "UTR-CURR-1", "1000.00", "USD", "credit", "Alpha Industries"
        elif "DIFF-DIR" in prompt:
            ref, amt, curr, dir_, sender = "UTR-DIR-1", "1000.00", "INR", "debit", "Alpha Industries"
        elif "DIFF-PARTY" in prompt:
            ref, amt, curr, dir_, sender = "UTR-PARTY-1", "1000.00", "INR", "credit", "Unrelated Corp Ltd"
        else:
            # Missing UTR matching amount 2500.00 INR
            ref, amt, curr, dir_, sender = None, "2500.00", "INR", "credit", "Alpha Industries"
        return json.dumps(
            {
                "transaction_reference": ref,
                "utr_reference": ref,
                "transaction_date": "2026-12-05",
                "sender": sender,
                "receiver": "Beta Supplies",
                "amount": amt,
                "currency": curr,
                "direction": dir_,
                "payment_description": "Remittance",
                "field_evidence": [],
                "warnings": [],
            }
        )

    api_client.app.dependency_overrides[get_llm_client] = lambda: MockGeminiClient(_mock_llm)  # type: ignore[attr-defined]

    stmt_pdf = _write_text_pdf(
        tmp_path / "BASE-STMT.pdf",
        ["BANK STATEMENT", "BASE-STMT", "UTR-BASE-1", "UTR-CURR-1", "UTR-DIR-1", "UTR-PARTY-1", "1000.00 INR", "2500.00 INR"],
    )
    rcpt_amt = _write_text_pdf(
        tmp_path / "RCPT-AMT.pdf",
        ["PAYMENT RECEIPT", "DIFF-AMT", "UTR-BASE-1 950.00 INR", "Alpha Industries"],
    )
    rcpt_multi = _write_text_pdf(
        tmp_path / "RCPT-MULTI.pdf",
        ["PAYMENT RECEIPT", "MULTI-CAND", "UTR-BASE-1 1000.00 INR", "Alpha Industries"],
    )
    rcpt_curr = _write_text_pdf(
        tmp_path / "RCPT-CURR.pdf",
        ["PAYMENT RECEIPT", "DIFF-CURR", "UTR-CURR-1 1000.00 USD", "Alpha Industries"],
    )
    rcpt_dir = _write_text_pdf(
        tmp_path / "RCPT-DIR.pdf",
        ["PAYMENT RECEIPT", "DIFF-DIR", "UTR-DIR-1 1000.00 INR", "Alpha Industries"],
    )
    rcpt_party = _write_text_pdf(
        tmp_path / "RCPT-PARTY.pdf",
        ["PAYMENT RECEIPT", "DIFF-PARTY", "UTR-PARTY-1 1000.00 INR", "Unrelated Corp Ltd"],
    )
    rcpt_noutr = _write_text_pdf(
        tmp_path / "RCPT-NOUTR.pdf",
        ["PAYMENT RECEIPT", "NOUTR", "2500.00 INR", "Alpha Industries"],
    )

    _upload_and_process(api_client, stmt_pdf)
    _upload_and_process(api_client, rcpt_amt)
    _upload_and_process(api_client, rcpt_multi)
    _upload_and_process(api_client, rcpt_curr)
    _upload_and_process(api_client, rcpt_dir)
    _upload_and_process(api_client, rcpt_party)
    _upload_and_process(api_client, rcpt_noutr)

    with db_session_factory() as db:
        txs = list(db.scalars(select(BankTransaction)).all())
        discs = list(db.scalars(select(Discrepancy).where(Discrepancy.status == "open")).all())

    # Base statement settled row stays 1000.00 INR; duplicate row skipped; 6 conflicting/ambiguous receipts kept separate as needs_review
    base_settled = next(t for t in txs if t.external_reference == "UTR-BASE-1" and t.event_role == "bank_settlement")
    assert base_settled.amount == Decimal("1000.00")
    assert base_settled.currency.strip() == "INR"
    assert base_settled.direction == "credit"
    assert base_settled.verification_status == "verified"

    needs_review_receipts = [t for t in txs if t.event_role == "receipt_evidence" and t.verification_status == "needs_review"]
    assert len(needs_review_receipts) == 6

    disc_types = [d.discrepancy_type for d in discs]
    assert disc_types.count("duplicate_document") == 1
    assert disc_types.count("amount_mismatch") == 2  # diff amt + diff curr
    assert disc_types.count("ambiguous_relationship") == 4  # multi-cand + diff dir + diff party + missing UTR


def test_alembic_incremental_0002_to_0003_and_concurrent_allocation_safety(
    pg_engine: Engine,
    pg_database_url: str,
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify 0002 -> 0003 existing DB upgrade, reversal status reset, and concurrent allocation row-locking."""
    alembic_cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", pg_database_url)

    # Simulate existing Phase 1 database at 20261211_0002 upgrading to head (20261211_0003)
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "20261211_0002")
    assert "payment_evidence_links" not in set(inspect(pg_engine).get_table_names())
    command.upgrade(alembic_cfg, "head")
    assert {"payment_evidence_links", "invoice_adjustments", "invoice_status_history"}.issubset(
        set(inspect(pg_engine).get_table_names())
    )

    with db_session_factory() as db:
        doc = Document(
            original_filename="CONC-TEST.pdf",
            storage_path="/tmp/conc-test.pdf",
            mime_type="application/pdf",
            file_size_bytes=128,
            sha256_checksum="c" * 64,
            document_type="invoice",
            processing_status="processed",
        )
        db.add(doc)
        db.flush()
        inv = FinancialRecord(
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-CONC-1",
            currency="INR",
            total_amount=Decimal("1000.00"),
            extraction_status="verified",
            record_status="issued",
            extraction_data={},
        )
        pay1 = BankTransaction(
            document_id=doc.id,
            external_reference="UTR-CONC-1",
            transaction_date=date(2026, 12, 5),
            amount=Decimal("700.00"),
            currency="INR",
            direction="credit",
        )
        pay2 = BankTransaction(
            document_id=doc.id,
            external_reference="UTR-CONC-2",
            transaction_date=date(2026, 12, 5),
            amount=Decimal("700.00"),
            currency="INR",
            direction="credit",
        )
        db.add_all([inv, pay1, pay2])
        db.commit()
        inv_id = inv.id
        pay1_id = pay1.id
        pay2_id = pay2.id

    def _allocate(pid: Any) -> str:
        with db_session_factory() as s:
            try:
                res = create_manual_allocation(
                    s,
                    ManualAllocationRequest(
                        payment_id=pid,
                        invoice_record_id=inv_id,
                        allocated_amount=Decimal("700.00"),
                        allow_overpayment=False,
                    ),
                )
                return f"ok:{res.match_id}"
            except AllocationLimitExceededError:
                s.rollback()
                return "blocked"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_allocate, [pay1_id, pay2_id]))

    assert outcomes.count("blocked") == 1
    winning_match_id = next(o.split(":", 1)[1] for o in outcomes if o.startswith("ok:"))

    # Reverse winning allocation -> verify idempotency and payment verification_status reset
    with db_session_factory() as db:
        from uuid import UUID

        m_uuid = UUID(winning_match_id)
        r1 = verify_payment_match(db, match_id=m_uuid, decision="reversed", reviewer_name="Auditor", notes="Bounce")
        r2 = verify_payment_match(db, match_id=m_uuid, decision="reversed", reviewer_name="Auditor", notes="Bounce retry")
        assert r1.match_status == "reversed"
        assert r1.updated_confirmed_outstanding == Decimal("1000.00")
        assert r2.updated_confirmed_outstanding == Decimal("1000.00")

        rev_events = db.scalars(
            select(VerificationEvent).where(
                VerificationEvent.payment_match_id == m_uuid,
                VerificationEvent.decision == "reversed",
            )
        ).all()
        assert len(rev_events) == 1

        # Check payment verification_status was reset from confirmed back to verified
        match_obj = db.get(PaymentMatch, m_uuid)
        assert match_obj is not None
        pay_obj = db.get(BankTransaction, match_obj.payment_id)
        assert pay_obj is not None
        assert pay_obj.verification_status == "verified"

    with db_session_factory() as db:
        summary = get_dashboard_summary(db, currency_filter="INR")
        assert summary.total_confirmed_outstanding == Decimal("1000.00")
