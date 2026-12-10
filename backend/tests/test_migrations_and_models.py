"""Tests for Alembic migrations, PostgreSQL schema, constraints, and persistence."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config as AlembicConfig
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import normalize_database_url
from app.database.session import build_engine
from app.models import (
    BankTransaction,
    Document,
    FinancialRecord,
    Party,
    PaymentMatch,
    TransactionLink,
)

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_alembic_downgrade_and_upgrade_roundtrip(pg_engine: Engine, pg_database_url: str) -> None:
    """Verify Alembic migrations cleanly create and tear down the full PostgreSQL schema."""
    alembic_cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", pg_database_url)

    command.downgrade(alembic_cfg, "base")
    inspector_after_down = inspect(pg_engine)
    remaining_tables = set(inspector_after_down.get_table_names()) - {"alembic_version"}
    assert remaining_tables == set()

    command.upgrade(alembic_cfg, "head")
    inspector = inspect(pg_engine)
    expected_tables = {
        "parties",
        "documents",
        "document_extractions",
        "financial_records",
        "bank_transactions",
        "transaction_links",
        "payment_matches",
        "verification_events",
        "discrepancies",
    }
    assert expected_tables.issubset(set(inspector.get_table_names()))

    fin_cols = {col["name"]: col for col in inspector.get_columns("financial_records")}
    assert "NUMERIC" in str(fin_cols["total_amount"]["type"]).upper()
    assert "JSONB" in str(fin_cols["extraction_data"]["type"]).upper()
    assert fin_cols["currency"]["nullable"] is True


def test_postgresql_persistence_and_check_constraints(
    db_session_factory: sessionmaker[Session],
) -> None:
    """Verify data persists across sessions and database constraints enforce financial safety."""
    doc_id = uuid4()
    inv_id = uuid4()
    pay_id = uuid4()

    with db_session_factory() as db:
        party = Party(legal_name="ABC Manufacturing Pvt Ltd", normalized_name="ABC MANUFACTURING")
        doc = Document(
            id=doc_id,
            original_filename="INV-1042.pdf",
            storage_path="/tmp/inv-1042.pdf",
            mime_type="application/pdf",
            file_size_bytes=1024,
            sha256_checksum="a" * 64,
            document_type="invoice",
            processing_status="processed",
        )
        db.add_all([party, doc])
        db.flush()

        inv = FinancialRecord(
            id=inv_id,
            document_id=doc.id,
            record_type="invoice",
            record_number="INV-1042",
            buyer_party_id=party.id,
            currency="INR",
            total_amount=Decimal("100000.00"),
            extraction_status="extracted",
            extraction_data={"purchase_order_reference": "PO-2026-041"},
        )
        pay = BankTransaction(
            id=pay_id,
            document_id=doc.id,
            external_reference="UTR-TEST-1",
            amount=Decimal("30000.00"),
            currency="INR",
            direction="credit",
            reference_text="INV-1042",
        )
        db.add_all([inv, pay])
        db.commit()

    # Open an independent session to confirm durable PostgreSQL persistence.
    with db_session_factory() as db2:
        persisted_inv = db2.get(FinancialRecord, inv_id)
        assert persisted_inv is not None
        assert persisted_inv.total_amount == Decimal("100000.00")
        assert persisted_inv.extraction_data["purchase_order_reference"] == "PO-2026-041"

        # Non-positive allocated_amount must be rejected at DB constraint level.
        bad_match = PaymentMatch(
            payment_id=pay_id,
            invoice_record_id=inv_id,
            allocated_amount=Decimal("0.00"),
            match_status="pending_review",
        )
        db2.add(bad_match)
        with pytest.raises(IntegrityError):
            db2.commit()
        db2.rollback()

        # Self-referencing transaction_link must be rejected at DB constraint level.
        bad_link = TransactionLink(
            source_record_id=inv_id,
            target_record_id=inv_id,
            relationship_type="po_to_invoice",
            status="suggested",
        )
        db2.add(bad_link)
        with pytest.raises(IntegrityError):
            db2.commit()
        db2.rollback()
