"""Shared isolated PostgreSQL fixtures for LedgerLens backend API and DB tests."""

from __future__ import annotations

from collections.abc import Generator
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any

from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
import pgserver
import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import (
    get_app_settings,
    get_db_session_factory,
    get_llm_client,
)
from app.core.config import Settings, normalize_database_url
from app.database import Base, get_db
from app.database.session import build_engine, create_session_factory
from app.main import create_app
from app.services.extraction import MockGeminiClient
from app.services.reporting import register_report_renderer

BACKEND_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _canonical_mock_llm_handler(prompt: str, schema: Any, _sys: str) -> str:
    """Schema-aware deterministic MockGeminiClient handler for classification + typed extraction."""
    schema_name = getattr(schema, "__name__", "")

    if schema_name == "GeminiClassificationPayload":
        if "AMBIGUOUS-PO-INV.pdf" in prompt or "PURCHASE ORDER / PROFORMA TAX INVOICE DRAFT" in prompt:
            return json.dumps(
                {
                    "document_type": "purchase_order",
                    "confidence": 0.52,
                    "classification_evidence": ["PURCHASE ORDER / PROFORMA TAX INVOICE DRAFT"],
                    "candidate_types": [
                        {"document_type": "purchase_order", "confidence": 0.52, "rationale": "PO header"},
                        {"document_type": "invoice", "confidence": 0.48, "rationale": "Proforma invoice header"},
                    ],
                    "is_ambiguous": True,
                }
            )
        if "UNKNOWN-HR-MEMO.pdf" in prompt or "INTERNAL OFFICE MEMORANDUM" in prompt:
            return json.dumps(
                {
                    "document_type": "unknown",
                    "confidence": 0.25,
                    "classification_evidence": ["INTERNAL OFFICE MEMORANDUM", "Human Resources Department"],
                    "candidate_types": [
                        {"document_type": "other", "confidence": 0.25, "rationale": "Non-financial HR memo"}
                    ],
                    "is_ambiguous": False,
                }
            )
        if "INV-POOR-SCAN.png" in prompt or "INV-3099" in prompt:
            return json.dumps(
                {
                    "document_type": "invoice",
                    "confidence": 0.68,
                    "classification_evidence": ["INVOICE NO: INV-3099"],
                    "candidate_types": [
                        {"document_type": "invoice", "confidence": 0.68, "rationale": "Invoice header on low-contrast scan"}
                    ],
                    "is_ambiguous": False,
                }
            )
        if "PURCHASE ORDER (SYNTHETIC DEMO)" in prompt or "PO Number: PO-2026-041" in prompt:
            return json.dumps(
                {
                    "document_type": "purchase_order",
                    "confidence": 0.97,
                    "classification_evidence": ["PURCHASE ORDER (SYNTHETIC DEMO)", "PO Number: PO-2026-041"],
                    "candidate_types": [
                        {"document_type": "purchase_order", "confidence": 0.97, "rationale": "Explicit PO header and PO number"}
                    ],
                    "is_ambiguous": False,
                }
            )
        if "GOODS RECEIPT NOTE (SYNTHETIC DEMO)" in prompt or "GRN Number: GRN-2026-088" in prompt:
            return json.dumps(
                {
                    "document_type": "grn",
                    "confidence": 0.96,
                    "classification_evidence": ["GOODS RECEIPT NOTE (SYNTHETIC DEMO)", "GRN Number: GRN-2026-088"],
                    "candidate_types": [
                        {"document_type": "grn", "confidence": 0.96, "rationale": "Explicit GRN header and accepted quantity"}
                    ],
                    "is_ambiguous": False,
                }
            )
        if "BANK STATEMENT" in prompt or "Statement Period:" in prompt or "UTR-DEMO-AX9-001" in prompt and "Row 1" in prompt:
            return json.dumps(
                {
                    "document_type": "bank_statement",
                    "confidence": 0.98,
                    "classification_evidence": ["BANK STATEMENT", "Statement Period", "Multiple transaction rows"],
                    "candidate_types": [
                        {"document_type": "bank_statement", "confidence": 0.98, "rationale": "Multi-row bank statement structure"}
                    ],
                    "is_ambiguous": False,
                }
            )
        if "PAYMENT ADVICE" in prompt or "REMITTANCE ADVICE" in prompt:
            return json.dumps(
                {
                    "document_type": "payment_receipt",
                    "confidence": 0.95,
                    "classification_evidence": ["PAYMENT ADVICE", "UTR Reference"],
                    "candidate_types": [
                        {"document_type": "payment_receipt", "confidence": 0.95, "rationale": "Single payment advice document"}
                    ],
                    "is_ambiguous": False,
                }
            )
        if "DELIVERY NOTE" in prompt or "DELIVERY CHALLAN" in prompt:
            return json.dumps(
                {
                    "document_type": "delivery_note",
                    "confidence": 0.94,
                    "classification_evidence": ["DELIVERY NOTE", "Delivered Quantity"],
                    "candidate_types": [
                        {"document_type": "delivery_note", "confidence": 0.94, "rationale": "Delivery note header"}
                    ],
                    "is_ambiguous": False,
                }
            )
        if "INV-2099" in prompt:
            return json.dumps(
                {
                    "document_type": "invoice",
                    "confidence": 0.92,
                    "classification_evidence": ["Invoice: INV-2099"],
                    "candidate_types": [
                        {"document_type": "invoice", "confidence": 0.92, "rationale": "Invoice identifier INV-2099"}
                    ],
                    "is_ambiguous": False,
                }
            )
        if "INV-1042" in prompt or "TAX INVOICE" in prompt or "INVOICE NO:" in prompt:
            return json.dumps(
                {
                    "document_type": "invoice",
                    "confidence": 0.98,
                    "classification_evidence": ["TAX INVOICE", "INV-1042"],
                    "candidate_types": [
                        {"document_type": "invoice", "confidence": 0.98, "rationale": "Invoice header and due date"}
                    ],
                    "is_ambiguous": False,
                }
            )
        return json.dumps(
            {
                "document_type": "other",
                "confidence": 0.35,
                "classification_evidence": [],
                "candidate_types": [{"document_type": "other", "confidence": 0.35, "rationale": "Unrecognized content"}],
                "is_ambiguous": False,
            }
        )

    if schema_name == "GeminiPurchaseOrderPayload":
        return json.dumps(
            {
                "po_number": "PO-2026-041",
                "po_date": "2026-11-28",
                "buyer": "ABC Manufacturing Pvt Ltd",
                "seller": "XYZ Components Pvt Ltd",
                "currency": "INR",
                "line_items": [
                    {
                        "description": "Industrial Control Module",
                        "ordered_quantity": "100",
                        "unit_price": "1000.00",
                        "line_total": "100000.00",
                    }
                ],
                "total_amount": "100000.00",
                "field_evidence": [
                    {"field": "po_number", "page": 1, "text": "PO Number: PO-2026-041"},
                    {"field": "total_amount", "page": 1, "text": "Total Amount: INR 100000.00"},
                ],
                "warnings": [],
            }
        )

    if schema_name == "GeminiGRNPayload":
        return json.dumps(
            {
                "grn_number": "GRN-2026-088",
                "associated_po_reference": "PO-2026-041",
                "supplier": "XYZ Components Pvt Ltd",
                "buyer": "ABC Manufacturing Pvt Ltd",
                "receipt_date": "2026-11-30",
                "currency": "INR",
                "line_items": [
                    {
                        "description": "Industrial Control Module",
                        "received_quantity": "100",
                        "accepted_quantity": "100",
                        "rejected_quantity": "0",
                    }
                ],
                "field_evidence": [
                    {"field": "grn_number", "page": 1, "text": "GRN Number: GRN-2026-088"},
                    {"field": "associated_po_reference", "page": 1, "text": "Purchase Order Reference: PO-2026-041"},
                ],
                "warnings": [],
            }
        )

    if schema_name == "GeminiInvoicePayload":
        if "INV-3099" in prompt:
            return json.dumps(
                {
                    "invoice_number": "INV-3099",
                    "invoice_date": "2026-12-09",
                    "buyer": "ABC Manufacturing",
                    "seller": None,
                    "currency": None,
                    "total_amount": None,
                    "line_items": [],
                    "field_evidence": [
                        {"field": "invoice_number", "page": 1, "text": "INVOICE NO: INV-3099"}
                    ],
                    "warnings": ["Total amount and seller unreadable on poor-quality scan."],
                }
            )
        if "INV-2099" in prompt:
            return json.dumps(
                {
                    "invoice_number": "INV-2099",
                    "invoice_date": "2026-12-06",
                    "buyer": "ABC Manufacturing Pvt Ltd",
                    "seller": "XYZ Components Pvt Ltd",
                    "currency": None,
                    "total_amount": None,
                    "line_items": [],
                    "field_evidence": [
                        {"field": "record_number", "page": 1, "text": "Invoice: INV-2099"}
                    ],
                    "warnings": ["Currency and total amount are unreadable."],
                }
            )
        return json.dumps(
            {
                "invoice_number": "INV-1042",
                "invoice_date": "2026-12-01",
                "due_date": "2026-12-31",
                "po_reference": "PO-2026-041",
                "buyer": "ABC Manufacturing Pvt Ltd",
                "seller": "XYZ Components Pvt Ltd",
                "currency": "INR",
                "line_items": [
                    {
                        "description": "Industrial Control Module",
                        "quantity": "100",
                        "unit_price": "1000.00",
                        "line_total": "100000.00",
                    }
                ],
                "total_amount": "100000.00",
                "field_evidence": [
                    {"field": "record_number", "page": 1, "text": "Invoice No: INV-1042"},
                    {"field": "total_amount", "page": 1, "text": "Total Payable: INR 100000.00"},
                ],
                "warnings": [],
            }
        )

    if schema_name == "GeminiBankStatementPayload":
        if "BANK-STATEMENT-MULTI-001.pdf" in prompt or "First National Commercial Bank" in prompt:
            return json.dumps(
                {
                    "bank_name": "First National Commercial Bank",
                    "account_identification": "0045123498765432",
                    "account_holder": "XYZ Components Pvt Ltd",
                    "statement_period": "2026-12-01 to 2026-12-15",
                    "currency": "INR",
                    "opening_balance": "150000.00",
                    "closing_balance": "192500.00",
                    "transactions": [
                        {
                            "row_number": 1,
                            "transaction_date": "2026-12-03",
                            "description": "INV-1042 PART PAYMENT",
                            "debit_amount": None,
                            "credit_amount": "30000.00",
                            "balance": "180000.00",
                            "transaction_reference": "UTR-MULTI-101",
                            "sender_name": "ABC Manufacturing Pvt Ltd",
                            "receiver_name": "XYZ Components Pvt Ltd",
                            "currency": "INR",
                            "field_evidence": [
                                {"field": "transaction_reference", "page": 1, "row": 1, "text": "UTR-MULTI-101"}
                            ],
                        },
                        {
                            "row_number": 2,
                            "transaction_date": "2026-12-05",
                            "description": "FREIGHT CHARGES",
                            "debit_amount": "7500.00",
                            "credit_amount": None,
                            "balance": "172500.00",
                            "transaction_reference": "UTR-MULTI-102",
                            "sender_name": "XYZ Components Pvt Ltd",
                            "receiver_name": "Kaveri Logistics LLP",
                            "currency": "INR",
                            "field_evidence": [
                                {"field": "transaction_reference", "page": 1, "row": 2, "text": "UTR-MULTI-102"}
                            ],
                        },
                        {
                            "row_number": 3,
                            "transaction_date": "2026-12-08",
                            "description": "SETTLEMENT BATCH 7781",
                            "debit_amount": None,
                            "credit_amount": "20000.00",
                            "balance": "192500.00",
                            "transaction_reference": "UTR-MULTI-103",
                            "sender_name": "ABC MFG",
                            "receiver_name": "XYZ Components Pvt Ltd",
                            "currency": "INR",
                            "field_evidence": [
                                {"field": "transaction_reference", "page": 1, "row": 3, "text": "UTR-MULTI-103"}
                            ],
                        },
                    ],
                    "warnings": [],
                }
            )
        if "BANK-STATEMENT-REVISED.pdf" in prompt:
            return json.dumps(
                {
                    "bank_name": "Demo Bank",
                    "currency": "INR",
                    "transactions": [
                        {
                            "row_number": 1,
                            "transaction_date": "2026-12-03",
                            "description": "INV-1042 PART PAYMENT",
                            "credit_amount": "30000.00",
                            "debit_amount": None,
                            "transaction_reference": "UTR-DEMO-AX9-001",
                            "sender_name": "ABC Manufacturing Pvt Ltd",
                            "receiver_name": "XYZ Components Pvt Ltd",
                            "currency": "INR",
                            "field_evidence": [
                                {"field": "external_reference", "page": 1, "row": 1, "text": "UTR-DEMO-AX9-001"}
                            ],
                        }
                    ],
                    "warnings": [],
                }
            )
        return json.dumps(
            {
                "bank_name": "Demo Commercial Bank",
                "account_identification": "XXXX-XXXX-8841",
                "account_holder": "XYZ Components Pvt Ltd",
                "statement_period": "2026-12-01 to 2026-12-31",
                "currency": "INR",
                "transactions": [
                    {
                        "row_number": 1,
                        "transaction_date": "2026-12-03",
                        "description": "INV-1042 PART PAYMENT",
                        "credit_amount": "30000.00",
                        "debit_amount": None,
                        "transaction_reference": "UTR-DEMO-AX9-001",
                        "sender_name": "ABC Manufacturing Pvt Ltd",
                        "receiver_name": "XYZ Components Pvt Ltd",
                        "currency": "INR",
                        "field_evidence": [
                            {"field": "external_reference", "page": 1, "row": 1, "text": "UTR-DEMO-AX9-001"}
                        ],
                    },
                    {
                        "row_number": 2,
                        "transaction_date": "2026-12-05",
                        "description": "SETTLEMENT BATCH 7781",
                        "credit_amount": "20000.00",
                        "debit_amount": None,
                        "transaction_reference": "UTR-DEMO-AX9-002",
                        "sender_name": "ABC MFG",
                        "receiver_name": "XYZ Components",
                        "currency": "INR",
                        "field_evidence": [
                            {"field": "external_reference", "page": 1, "row": 2, "text": "UTR-DEMO-AX9-002"}
                        ],
                    },
                ],
                "warnings": [],
            }
        )

    if schema_name == "GeminiPaymentAdvicePayload":
        return json.dumps(
            {
                "transaction_reference": "TXN-ADV-2026-509",
                "transaction_date": "2026-12-10",
                "sender": "ABC Manufacturing Pvt Ltd",
                "receiver": "XYZ Components Pvt Ltd",
                "amount": "50000.00",
                "currency": "INR",
                "direction": "credit",
                "utr_reference": "UTR-ADV-2026-509",
                "payment_description": "NEFT Transfer towards INV-1042 balance settlement",
                "remittance_details": "Invoice INV-1042 final tranche INR 50000.00",
                "field_evidence": [
                    {"field": "utr_reference", "page": 1, "row": 1, "text": "UTR Reference: UTR-ADV-2026-509"}
                ],
                "warnings": [],
            }
        )

    if schema_name == "GeminiDeliveryNotePayload":
        return json.dumps(
            {
                "delivery_note_number": "DN-2026-055",
                "po_reference": "PO-2026-041",
                "invoice_reference": "INV-1042",
                "delivery_date": "2026-12-02",
                "supplier": "XYZ Components Pvt Ltd",
                "recipient": "ABC Manufacturing Pvt Ltd",
                "delivered_quantities": "100",
                "currency": None,
                "line_items": [
                    {
                        "description": "Industrial Control Module",
                        "delivered_quantity": "100",
                        "unit": "pcs",
                    }
                ],
                "field_evidence": [
                    {"field": "delivery_note_number", "page": 1, "text": "Delivery Note Number: DN-2026-055"}
                ],
                "warnings": [],
            }
        )

    return json.dumps({"warnings": ["Unhandled mock schema."]})


@pytest.fixture(scope="session")
def pg_database_url() -> Generator[str, None, None]:
    """Provide an isolated PostgreSQL database URL for the test session."""
    override = os.getenv("TEST_DATABASE_URL")
    if override:
        yield normalize_database_url(override)
        return

    pg_data_dir = Path(tempfile.mkdtemp(prefix="ledgerlens_pgtest_"))
    server = pgserver.get_server(pg_data_dir)
    try:
        yield normalize_database_url(server.get_uri())
    finally:
        server.cleanup()
        shutil.rmtree(pg_data_dir, ignore_errors=True)


@pytest.fixture(scope="session")
def pg_engine(pg_database_url: str) -> Generator[Engine, None, None]:
    """Run Alembic migrations once on the isolated PostgreSQL instance and return the Engine."""
    alembic_cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", pg_database_url)
    command.upgrade(alembic_cfg, "head")

    engine = build_engine(pg_database_url, echo=False)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session_factory(pg_engine: Engine) -> Generator[sessionmaker[Session], None, None]:
    """Return a clean PostgreSQL sessionmaker with all tables truncated before each test."""
    table_names = ", ".join(table.name for table in reversed(Base.metadata.sorted_tables))
    with pg_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {table_names} RESTART IDENTITY CASCADE"))

    yield create_session_factory(pg_engine)


@pytest.fixture()
def test_settings(tmp_path: Path, pg_database_url: str) -> Settings:
    """Isolated Settings pointing to temp upload storage and test PostgreSQL."""
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        app_env="development",
        database_url=pg_database_url,
        upload_dir=upload_dir,
        max_upload_size_mb=15,
        frontend_url="http://localhost:5173",
        gemini_api_key=None,
    )


@pytest.fixture()
def api_client(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> Generator[TestClient, None, None]:
    """FastAPI TestClient wired to isolated PostgreSQL, temp uploads, and MockGeminiClient."""
    register_report_renderer(None)
    app = create_app(settings_override=test_settings)
    mock_llm = MockGeminiClient(_canonical_mock_llm_handler)

    def _override_get_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_db_session_factory] = lambda: db_session_factory
    app.dependency_overrides[get_app_settings] = lambda: test_settings
    app.dependency_overrides[get_llm_client] = lambda: mock_llm

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    register_report_renderer(None)
