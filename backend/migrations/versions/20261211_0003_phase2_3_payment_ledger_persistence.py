"""Add Phase 2.3 payment event metadata, allocation lifecycle, adjustments, status history, and evidence links.

Revision ID: 20261211_0003
Revises: 20261211_0002
Create Date: 2026-12-11
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261211_0003"
down_revision: Union[str, Sequence[str], None] = "20261211_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_DOC_TYPES = (
    "document_type IN ('purchase_order', 'invoice', 'grn', 'bank_statement', "
    "'delivery_note', 'payment_receipt', 'contract', 'other')"
)
_NEW_DOC_TYPES = (
    "document_type IN ('purchase_order', 'invoice', 'grn', 'bank_statement', "
    "'delivery_note', 'payment_receipt', 'credit_note', 'debit_note', 'contract', 'other')"
)
_OLD_MATCH_STATUSES = "match_status IN ('pending_review', 'confirmed', 'rejected', 'unmatched')"
_NEW_MATCH_STATUSES = (
    "match_status IN ('pending_review', 'confirmed', 'rejected', 'unmatched', 'reversed')"
)
_OLD_VERIFICATION_DECISIONS = "decision IN ('approved', 'rejected')"
_NEW_VERIFICATION_DECISIONS = "decision IN ('approved', 'rejected', 'reversed')"


def upgrade() -> None:
    # 1. Extend document_type check constraints on documents & document_extractions
    op.drop_constraint(op.f("ck_documents_document_type_valid"), "documents", type_="check")
    op.create_check_constraint(op.f("ck_documents_document_type_valid"), "documents", _NEW_DOC_TYPES)

    op.drop_constraint(
        op.f("ck_document_extractions_document_type_valid"), "document_extractions", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_document_extractions_document_type_valid"), "document_extractions", _NEW_DOC_TYPES
    )

    # 2. FinancialRecord: current lifecycle status column
    op.add_column("financial_records", sa.Column("record_status", sa.String(length=30), nullable=True))
    op.create_index(op.f("ix_financial_records_record_status"), "financial_records", ["record_status"], unique=False)

    # 3. BankTransaction -> full PaymentEvent fields
    op.add_column(
        "bank_transactions",
        sa.Column("payment_method", sa.String(length=20), server_default="unknown", nullable=False),
    )
    op.add_column(
        "bank_transactions",
        sa.Column("verification_status", sa.String(length=30), server_default="extracted", nullable=False),
    )
    op.add_column(
        "bank_transactions",
        sa.Column("event_role", sa.String(length=30), server_default="bank_settlement", nullable=False),
    )
    op.add_column("bank_transactions", sa.Column("payer_party_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("bank_transactions", sa.Column("payee_party_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column(
        "bank_transactions",
        sa.Column("is_duplicate", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "bank_transactions",
        sa.Column("duplicate_of_payment_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_bank_transactions_payment_method_valid"),
        "bank_transactions",
        "payment_method IN ('ach', 'wire', 'neft', 'rtgs', 'imps', 'check', 'card', 'cash', 'other', 'unknown')",
    )
    op.create_check_constraint(
        op.f("ck_bank_transactions_event_role_valid"),
        "bank_transactions",
        "event_role IN ('bank_settlement', 'receipt_evidence', 'reversal_or_refund', 'duplicate_ignored')",
    )
    op.create_check_constraint(
        op.f("ck_bank_transactions_verification_status_valid"),
        "bank_transactions",
        "verification_status IN ('extracted', 'needs_review', 'pending_review', 'verified', 'confirmed', 'rejected')",
    )
    op.create_foreign_key(
        op.f("fk_bank_transactions_payer_party_id_parties"),
        "bank_transactions",
        "parties",
        ["payer_party_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_bank_transactions_payee_party_id_parties"),
        "bank_transactions",
        "parties",
        ["payee_party_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_bank_transactions_duplicate_of_payment_id_bank_transactions"),
        "bank_transactions",
        "bank_transactions",
        ["duplicate_of_payment_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_bank_transactions_event_role"), "bank_transactions", ["event_role"], unique=False)
    op.create_index(op.f("ix_bank_transactions_payer_party_id"), "bank_transactions", ["payer_party_id"], unique=False)
    op.create_index(op.f("ix_bank_transactions_payee_party_id"), "bank_transactions", ["payee_party_id"], unique=False)

    # 4. PaymentMatch -> full PaymentAllocation fields + reversal support
    op.drop_constraint(op.f("ck_payment_matches_match_status_valid"), "payment_matches", type_="check")
    op.create_check_constraint(
        op.f("ck_payment_matches_match_status_valid"), "payment_matches", _NEW_MATCH_STATUSES
    )
    op.add_column("payment_matches", sa.Column("currency", sa.CHAR(length=3), nullable=True))
    op.add_column(
        "payment_matches",
        sa.Column("allocation_method", sa.String(length=30), server_default="exact_reference", nullable=False),
    )
    op.add_column("payment_matches", sa.Column("evidence_reference", sa.Text(), nullable=True))
    op.add_column("payment_matches", sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("payment_matches", sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("payment_matches", sa.Column("reversal_reason", sa.Text(), nullable=True))
    op.add_column(
        "payment_matches",
        sa.Column("is_overpayment", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_payment_matches_allocation_method_valid"),
        "payment_matches",
        "allocation_method IN ('exact_reference', 'manual_review', 'fuzzy_matched', 'remittance_advice')",
    )

    # 5. VerificationEvent -> allow 'reversed' decision
    op.drop_constraint(op.f("ck_verification_events_decision_valid"), "verification_events", type_="check")
    op.create_check_constraint(
        op.f("ck_verification_events_decision_valid"), "verification_events", _NEW_VERIFICATION_DECISIONS
    )

    # 6. PaymentEvidenceLink table
    op.create_table(
        "payment_evidence_links",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("payment_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("supporting_document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("evidence_type", sa.String(length=30), nullable=False),
        sa.Column("external_reference", sa.String(length=120), nullable=True),
        sa.Column("reported_amount", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("currency", sa.CHAR(length=3), nullable=True),
        sa.Column("transaction_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "evidence_type IN ('payment_receipt', 'bank_statement_row', 'remittance_advice')",
            name=op.f("ck_payment_evidence_links_evidence_type_valid"),
        ),
        sa.CheckConstraint(
            "reported_amount IS NULL OR reported_amount > 0",
            name=op.f("ck_payment_evidence_links_reported_amount_positive"),
        ),
        sa.ForeignKeyConstraint(["payment_id"], ["bank_transactions.id"], name=op.f("fk_payment_evidence_links_payment_id_bank_transactions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supporting_document_id"], ["documents.id"], name=op.f("fk_payment_evidence_links_supporting_document_id_documents"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_evidence_links")),
        sa.UniqueConstraint("payment_id", "supporting_document_id", name="uq_payment_evidence_doc"),
    )
    op.create_index(op.f("ix_payment_evidence_links_payment_id"), "payment_evidence_links", ["payment_id"], unique=False)
    op.create_index(op.f("ix_payment_evidence_links_supporting_document_id"), "payment_evidence_links", ["supporting_document_id"], unique=False)

    # 7. InvoiceAdjustmentRecord table
    op.create_table(
        "invoice_adjustments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("invoice_record_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("adjustment_type", sa.String(length=30), nullable=False),
        sa.Column("adjustment_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("verification_status", sa.String(length=30), server_default="verified", nullable=False),
        sa.Column("reference_number", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "(adjustment_type = 'fx_rounding' AND adjustment_amount != 0) OR "
            "(adjustment_type != 'fx_rounding' AND adjustment_amount > 0)",
            name=op.f("ck_invoice_adjustments_adjustment_amount_positive"),
        ),
        sa.CheckConstraint(
            "adjustment_type IN ('credit_note', 'debit_note', 'write_off', 'fee_waiver', 'fx_rounding', 'recovery_adjustment')",
            name=op.f("ck_invoice_adjustments_adjustment_type_valid"),
        ),
        sa.CheckConstraint(
            "verification_status IN ('extracted', 'needs_review', 'pending_review', 'verified', 'confirmed', 'rejected')",
            name=op.f("ck_invoice_adjustments_verification_status_valid"),
        ),
        sa.ForeignKeyConstraint(["invoice_record_id"], ["financial_records.id"], name=op.f("fk_invoice_adjustments_invoice_record_id_financial_records"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_document_id"], ["documents.id"], name=op.f("fk_invoice_adjustments_source_document_id_documents"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoice_adjustments")),
    )
    op.create_index(op.f("ix_invoice_adjustments_adjustment_type"), "invoice_adjustments", ["adjustment_type"], unique=False)
    op.create_index(op.f("ix_invoice_adjustments_effective_date"), "invoice_adjustments", ["effective_date"], unique=False)
    op.create_index(op.f("ix_invoice_adjustments_invoice_record_id"), "invoice_adjustments", ["invoice_record_id"], unique=False)
    op.create_index(op.f("ix_invoice_adjustments_source_document_id"), "invoice_adjustments", ["source_document_id"], unique=False)

    # 8. InvoiceStatusHistoryRecord table
    op.create_table(
        "invoice_status_history",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("invoice_record_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("verification_status", sa.String(length=30), server_default="verified", nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "status IN ('issued', 'partially_paid', 'paid', 'overpaid', 'disputed', 'written_off', 'partially_recovered', 'cancelled')",
            name=op.f("ck_invoice_status_history_status_valid"),
        ),
        sa.CheckConstraint(
            "verification_status IN ('extracted', 'needs_review', 'pending_review', 'verified', 'confirmed', 'rejected')",
            name=op.f("ck_invoice_status_history_verification_status_valid"),
        ),
        sa.ForeignKeyConstraint(["invoice_record_id"], ["financial_records.id"], name=op.f("fk_invoice_status_history_invoice_record_id_financial_records"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_document_id"], ["documents.id"], name=op.f("fk_invoice_status_history_source_document_id_documents"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoice_status_history")),
    )
    op.create_index(op.f("ix_invoice_status_history_effective_at"), "invoice_status_history", ["effective_at"], unique=False)
    op.create_index(op.f("ix_invoice_status_history_invoice_record_id"), "invoice_status_history", ["invoice_record_id"], unique=False)
    op.create_index(op.f("ix_invoice_status_history_status"), "invoice_status_history", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_invoice_status_history_status"), table_name="invoice_status_history")
    op.drop_index(op.f("ix_invoice_status_history_invoice_record_id"), table_name="invoice_status_history")
    op.drop_index(op.f("ix_invoice_status_history_effective_at"), table_name="invoice_status_history")
    op.drop_table("invoice_status_history")

    op.drop_index(op.f("ix_invoice_adjustments_source_document_id"), table_name="invoice_adjustments")
    op.drop_index(op.f("ix_invoice_adjustments_invoice_record_id"), table_name="invoice_adjustments")
    op.drop_index(op.f("ix_invoice_adjustments_effective_date"), table_name="invoice_adjustments")
    op.drop_index(op.f("ix_invoice_adjustments_adjustment_type"), table_name="invoice_adjustments")
    op.drop_table("invoice_adjustments")

    op.drop_index(op.f("ix_payment_evidence_links_supporting_document_id"), table_name="payment_evidence_links")
    op.drop_index(op.f("ix_payment_evidence_links_payment_id"), table_name="payment_evidence_links")
    op.drop_table("payment_evidence_links")

    op.drop_constraint(op.f("ck_verification_events_decision_valid"), "verification_events", type_="check")
    op.create_check_constraint(
        op.f("ck_verification_events_decision_valid"), "verification_events", _OLD_VERIFICATION_DECISIONS
    )

    op.drop_constraint(op.f("ck_payment_matches_allocation_method_valid"), "payment_matches", type_="check")
    op.drop_column("payment_matches", "is_overpayment")
    op.drop_column("payment_matches", "reversal_reason")
    op.drop_column("payment_matches", "reversed_at")
    op.drop_column("payment_matches", "verified_at")
    op.drop_column("payment_matches", "evidence_reference")
    op.drop_column("payment_matches", "allocation_method")
    op.drop_column("payment_matches", "currency")
    op.drop_constraint(op.f("ck_payment_matches_match_status_valid"), "payment_matches", type_="check")
    op.create_check_constraint(
        op.f("ck_payment_matches_match_status_valid"), "payment_matches", _OLD_MATCH_STATUSES
    )

    op.drop_index(op.f("ix_bank_transactions_payee_party_id"), table_name="bank_transactions")
    op.drop_index(op.f("ix_bank_transactions_payer_party_id"), table_name="bank_transactions")
    op.drop_index(op.f("ix_bank_transactions_event_role"), table_name="bank_transactions")
    op.drop_constraint(
        op.f("fk_bank_transactions_duplicate_of_payment_id_bank_transactions"),
        "bank_transactions",
        type_="foreignkey",
    )
    op.drop_constraint(op.f("fk_bank_transactions_payee_party_id_parties"), "bank_transactions", type_="foreignkey")
    op.drop_constraint(op.f("fk_bank_transactions_payer_party_id_parties"), "bank_transactions", type_="foreignkey")
    op.drop_constraint(op.f("ck_bank_transactions_verification_status_valid"), "bank_transactions", type_="check")
    op.drop_constraint(op.f("ck_bank_transactions_event_role_valid"), "bank_transactions", type_="check")
    op.drop_constraint(op.f("ck_bank_transactions_payment_method_valid"), "bank_transactions", type_="check")
    op.drop_column("bank_transactions", "duplicate_of_payment_id")
    op.drop_column("bank_transactions", "is_duplicate")
    op.drop_column("bank_transactions", "payee_party_id")
    op.drop_column("bank_transactions", "payer_party_id")
    op.drop_column("bank_transactions", "event_role")
    op.drop_column("bank_transactions", "verification_status")
    op.drop_column("bank_transactions", "payment_method")

    op.drop_index(op.f("ix_financial_records_record_status"), table_name="financial_records")
    op.drop_column("financial_records", "record_status")

    op.drop_constraint(
        op.f("ck_document_extractions_document_type_valid"), "document_extractions", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_document_extractions_document_type_valid"), "document_extractions", _OLD_DOC_TYPES
    )
    op.drop_constraint(op.f("ck_documents_document_type_valid"), "documents", type_="check")
    op.create_check_constraint(op.f("ck_documents_document_type_valid"), "documents", _OLD_DOC_TYPES)
