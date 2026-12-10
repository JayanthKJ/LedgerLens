"""Initial LedgerLens PostgreSQL schema matching DATA_SCHEMA.md v1.0-mvp.

Revision ID: 20261210_0001
Revises:
Create Date: 2026-12-10
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261210_0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb_type():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "parties",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("legal_name", sa.String(length=255), nullable=False),
        sa.Column("normalized_name", sa.String(length=255), nullable=False),
        sa.Column("tax_identifier", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parties")),
    )
    op.create_index(op.f("ix_parties_normalized_name"), "parties", ["normalized_name"], unique=False)

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.CHAR(length=64), nullable=False),
        sa.Column("document_type", sa.String(length=40), nullable=False),
        sa.Column("processing_status", sa.String(length=30), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("file_size_bytes >= 0", name=op.f("ck_documents_file_size_non_negative")),
        sa.CheckConstraint(
            "document_type IN ('purchase_order', 'invoice', 'grn', 'bank_statement', 'delivery_note', 'payment_receipt', 'contract', 'other')",
            name=op.f("ck_documents_document_type_valid"),
        ),
        sa.CheckConstraint(
            "processing_status IN ('uploaded', 'queued', 'processing', 'processed', 'failed')",
            name=op.f("ck_documents_processing_status_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
    )
    op.create_index(op.f("ix_documents_sha256_checksum"), "documents", ["sha256_checksum"], unique=True)
    op.create_index("ix_documents_type_status", "documents", ["document_type", "processing_status"], unique=False)
    op.create_index(op.f("ix_documents_uploaded_at"), "documents", ["uploaded_at"], unique=False)

    op.create_table(
        "document_extractions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_type", sa.String(length=40), nullable=False),
        sa.Column("extraction_status", sa.String(length=30), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("field_evidence", _jsonb_type(), nullable=False),
        sa.Column("warnings", _jsonb_type(), nullable=False),
        sa.Column("payment_evidence", _jsonb_type(), nullable=False),
        sa.Column("unpersisted_items", _jsonb_type(), nullable=False),
        sa.Column("model_used", sa.String(length=120), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("retryable", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "document_type IN ('purchase_order', 'invoice', 'grn', 'bank_statement', 'delivery_note', 'payment_receipt', 'contract', 'other')",
            name=op.f("ck_document_extractions_document_type_valid"),
        ),
        sa.CheckConstraint(
            "extraction_status IN ('extracted', 'needs_review', 'verified', 'failed')",
            name=op.f("ck_document_extractions_extraction_status_valid"),
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_document_extractions_document_id_documents"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_extractions")),
        sa.UniqueConstraint("document_id", name=op.f("uq_document_extractions_document_id")),
    )

    op.create_table(
        "financial_records",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("record_type", sa.String(length=40), nullable=False),
        sa.Column("record_number", sa.String(length=100), nullable=True),
        sa.Column("buyer_party_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("seller_party_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("currency", sa.CHAR(length=3), nullable=True),
        sa.Column("total_amount", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("extraction_status", sa.String(length=30), nullable=False),
        sa.Column("extraction_data", _jsonb_type(), nullable=False),
        sa.Column("field_evidence", _jsonb_type(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "record_type IN ('purchase_order', 'invoice', 'grn', 'delivery_note')",
            name=op.f("ck_financial_records_record_type_valid"),
        ),
        sa.CheckConstraint(
            "extraction_status IN ('extracted', 'needs_review', 'verified', 'failed')",
            name=op.f("ck_financial_records_extraction_status_valid"),
        ),
        sa.ForeignKeyConstraint(["buyer_party_id"], ["parties.id"], name=op.f("fk_financial_records_buyer_party_id_parties"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_financial_records_document_id_documents"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["seller_party_id"], ["parties.id"], name=op.f("fk_financial_records_seller_party_id_parties"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_financial_records")),
    )
    op.create_index(op.f("ix_financial_records_buyer_party_id"), "financial_records", ["buyer_party_id"], unique=False)
    op.create_index(op.f("ix_financial_records_document_id"), "financial_records", ["document_id"], unique=False)
    op.create_index(op.f("ix_financial_records_extraction_status"), "financial_records", ["extraction_status"], unique=False)
    op.create_index(op.f("ix_financial_records_record_number"), "financial_records", ["record_number"], unique=False)
    op.create_index(op.f("ix_financial_records_record_type"), "financial_records", ["record_type"], unique=False)
    op.create_index(op.f("ix_financial_records_seller_party_id"), "financial_records", ["seller_party_id"], unique=False)
    op.create_index("ix_financial_records_type_number", "financial_records", ["record_type", "record_number"], unique=False)

    op.create_table(
        "bank_transactions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("external_reference", sa.String(length=120), nullable=True),
        sa.Column("transaction_date", sa.Date(), nullable=True),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("direction", sa.String(length=10), nullable=False),
        sa.Column("sender_name", sa.String(length=255), nullable=True),
        sa.Column("receiver_name", sa.String(length=255), nullable=True),
        sa.Column("reference_text", sa.Text(), nullable=True),
        sa.Column("source_row_number", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("amount > 0", name=op.f("ck_bank_transactions_amount_positive")),
        sa.CheckConstraint("direction IN ('credit', 'debit', 'unknown')", name=op.f("ck_bank_transactions_direction_valid")),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], name=op.f("fk_bank_transactions_document_id_documents"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bank_transactions")),
    )
    op.create_index(op.f("ix_bank_transactions_document_id"), "bank_transactions", ["document_id"], unique=False)
    op.create_index(op.f("ix_bank_transactions_external_reference"), "bank_transactions", ["external_reference"], unique=False)
    op.create_index(op.f("ix_bank_transactions_transaction_date"), "bank_transactions", ["transaction_date"], unique=False)

    op.create_table(
        "transaction_links",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_record_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("target_record_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("relationship_type", sa.String(length=40), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("match_reasons", _jsonb_type(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("source_record_id != target_record_id", name=op.f("ck_transaction_links_distinct_records")),
        sa.CheckConstraint(
            "relationship_type IN ('po_to_invoice', 'po_to_grn', 'invoice_to_delivery')",
            name=op.f("ck_transaction_links_relationship_type_valid"),
        ),
        sa.CheckConstraint(
            "status IN ('suggested', 'pending_review', 'confirmed', 'rejected')",
            name=op.f("ck_transaction_links_status_valid"),
        ),
        sa.CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name=op.f("ck_transaction_links_confidence_range"),
        ),
        sa.ForeignKeyConstraint(["source_record_id"], ["financial_records.id"], name=op.f("fk_transaction_links_source_record_id_financial_records"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_record_id"], ["financial_records.id"], name=op.f("fk_transaction_links_target_record_id_financial_records"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transaction_links")),
        sa.UniqueConstraint("source_record_id", "target_record_id", "relationship_type", name="uq_transaction_links_pair_type"),
    )
    op.create_index(op.f("ix_transaction_links_source_record_id"), "transaction_links", ["source_record_id"], unique=False)
    op.create_index(op.f("ix_transaction_links_status"), "transaction_links", ["status"], unique=False)
    op.create_index(op.f("ix_transaction_links_target_record_id"), "transaction_links", ["target_record_id"], unique=False)

    op.create_table(
        "payment_matches",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("payment_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("invoice_record_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("allocated_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("match_status", sa.String(length=20), nullable=False),
        sa.Column("match_reasons", _jsonb_type(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("allocated_amount > 0", name=op.f("ck_payment_matches_allocated_amount_positive")),
        sa.CheckConstraint(
            "match_status IN ('pending_review', 'confirmed', 'rejected', 'unmatched')",
            name=op.f("ck_payment_matches_match_status_valid"),
        ),
        sa.CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name=op.f("ck_payment_matches_confidence_range"),
        ),
        sa.ForeignKeyConstraint(["invoice_record_id"], ["financial_records.id"], name=op.f("fk_payment_matches_invoice_record_id_financial_records"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["payment_id"], ["bank_transactions.id"], name=op.f("fk_payment_matches_payment_id_bank_transactions"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_matches")),
        sa.UniqueConstraint("payment_id", "invoice_record_id", name="uq_payment_matches_payment_invoice"),
    )
    op.create_index(op.f("ix_payment_matches_invoice_record_id"), "payment_matches", ["invoice_record_id"], unique=False)
    op.create_index(op.f("ix_payment_matches_match_status"), "payment_matches", ["match_status"], unique=False)
    op.create_index(op.f("ix_payment_matches_payment_id"), "payment_matches", ["payment_id"], unique=False)

    op.create_table(
        "verification_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("payment_match_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("reviewer_name", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("decision IN ('approved', 'rejected')", name=op.f("ck_verification_events_decision_valid")),
        sa.ForeignKeyConstraint(["payment_match_id"], ["payment_matches.id"], name=op.f("fk_verification_events_payment_match_id_payment_matches"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_events")),
    )
    op.create_index(op.f("ix_verification_events_created_at"), "verification_events", ["created_at"], unique=False)
    op.create_index(op.f("ix_verification_events_payment_match_id"), "verification_events", ["payment_match_id"], unique=False)

    op.create_table(
        "discrepancies",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("related_record_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("related_payment_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("discrepancy_type", sa.String(length=40), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("severity IN ('low', 'medium', 'high')", name=op.f("ck_discrepancies_severity_valid")),
        sa.CheckConstraint("status IN ('open', 'resolved', 'dismissed')", name=op.f("ck_discrepancies_status_valid")),
        sa.ForeignKeyConstraint(["related_payment_id"], ["bank_transactions.id"], name=op.f("fk_discrepancies_related_payment_id_bank_transactions"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["related_record_id"], ["financial_records.id"], name=op.f("fk_discrepancies_related_record_id_financial_records"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discrepancies")),
    )
    op.create_index(op.f("ix_discrepancies_discrepancy_type"), "discrepancies", ["discrepancy_type"], unique=False)
    op.create_index(op.f("ix_discrepancies_related_payment_id"), "discrepancies", ["related_payment_id"], unique=False)
    op.create_index(op.f("ix_discrepancies_related_record_id"), "discrepancies", ["related_record_id"], unique=False)
    op.create_index(op.f("ix_discrepancies_severity"), "discrepancies", ["severity"], unique=False)
    op.create_index(op.f("ix_discrepancies_status"), "discrepancies", ["status"], unique=False)
    op.create_index("ix_discrepancies_status_severity", "discrepancies", ["status", "severity"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_discrepancies_status_severity", table_name="discrepancies")
    op.drop_index(op.f("ix_discrepancies_status"), table_name="discrepancies")
    op.drop_index(op.f("ix_discrepancies_severity"), table_name="discrepancies")
    op.drop_index(op.f("ix_discrepancies_related_record_id"), table_name="discrepancies")
    op.drop_index(op.f("ix_discrepancies_related_payment_id"), table_name="discrepancies")
    op.drop_index(op.f("ix_discrepancies_discrepancy_type"), table_name="discrepancies")
    op.drop_table("discrepancies")

    op.drop_index(op.f("ix_verification_events_payment_match_id"), table_name="verification_events")
    op.drop_index(op.f("ix_verification_events_created_at"), table_name="verification_events")
    op.drop_table("verification_events")

    op.drop_index(op.f("ix_payment_matches_payment_id"), table_name="payment_matches")
    op.drop_index(op.f("ix_payment_matches_match_status"), table_name="payment_matches")
    op.drop_index(op.f("ix_payment_matches_invoice_record_id"), table_name="payment_matches")
    op.drop_table("payment_matches")

    op.drop_index(op.f("ix_transaction_links_target_record_id"), table_name="transaction_links")
    op.drop_index(op.f("ix_transaction_links_status"), table_name="transaction_links")
    op.drop_index(op.f("ix_transaction_links_source_record_id"), table_name="transaction_links")
    op.drop_table("transaction_links")

    op.drop_index(op.f("ix_bank_transactions_transaction_date"), table_name="bank_transactions")
    op.drop_index(op.f("ix_bank_transactions_external_reference"), table_name="bank_transactions")
    op.drop_index(op.f("ix_bank_transactions_document_id"), table_name="bank_transactions")
    op.drop_table("bank_transactions")

    op.drop_index("ix_financial_records_type_number", table_name="financial_records")
    op.drop_index(op.f("ix_financial_records_seller_party_id"), table_name="financial_records")
    op.drop_index(op.f("ix_financial_records_record_type"), table_name="financial_records")
    op.drop_index(op.f("ix_financial_records_record_number"), table_name="financial_records")
    op.drop_index(op.f("ix_financial_records_extraction_status"), table_name="financial_records")
    op.drop_index(op.f("ix_financial_records_document_id"), table_name="financial_records")
    op.drop_index(op.f("ix_financial_records_buyer_party_id"), table_name="financial_records")
    op.drop_table("financial_records")

    op.drop_table("document_extractions")

    op.drop_index(op.f("ix_documents_uploaded_at"), table_name="documents")
    op.drop_index("ix_documents_type_status", table_name="documents")
    op.drop_index(op.f("ix_documents_sha256_checksum"), table_name="documents")
    op.drop_table("documents")

    op.drop_index(op.f("ix_parties_normalized_name"), table_name="parties")
    op.drop_table("parties")
