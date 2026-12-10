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


def _canonical_mock_llm_handler(prompt: str, _schema: Any, _sys: str) -> str:
    """Deterministic MockGeminiClient handler keyed by canonical filename in prompt."""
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
                        {"field": "record_number", "page": 1, "text": "PO Number: PO-2026-041"},
                        {"field": "total_amount", "page": 1, "text": "Total Amount: INR 100000.00"},
                    ],
                }
            ],
            "bank_transactions": [],
            "warnings": [],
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
                        {"field": "record_number", "page": 1, "text": "GRN Number: GRN-2026-088"},
                        {
                            "field": "purchase_order_reference",
                            "page": 1,
                            "text": "Purchase Order Reference: PO-2026-041",
                        },
                    ],
                }
            ],
            "bank_transactions": [],
            "warnings": [],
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
                        {"field": "record_number", "page": 1, "text": "Invoice No: INV-1042"},
                        {"field": "total_amount", "page": 1, "text": "Total Payable: INR 100000.00"},
                    ],
                }
            ],
            "bank_transactions": [],
            "warnings": [],
        },
        "INV-1042-scan.png": {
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
                        {"field": "record_number", "page": 1, "text": "INVOICE NO: INV-1042"},
                    ],
                }
            ],
            "bank_transactions": [],
            "warnings": [],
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
            "warnings": [],
        },
    }

    for filename, payload in payloads.items():
        if f"Source filename: {filename}" in prompt:
            return json.dumps(payload)

    if "INV-2099" in prompt:
        return json.dumps(
            {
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
                        "field_evidence": [
                            {"field": "record_number", "page": 1, "text": "INV-2099"}
                        ],
                    }
                ],
                "bank_transactions": [],
                "warnings": ["Currency and total amount are unreadable."],
            }
        )

    if "UTR-DEMO-AX9-001" in prompt:
        return json.dumps(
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
                    }
                ],
                "warnings": [],
            }
        )

    return json.dumps(
        {
            "document_type": "other",
            "records": [],
            "bank_transactions": [],
            "warnings": ["Unrecognized fixture payload."],
        }
    )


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
