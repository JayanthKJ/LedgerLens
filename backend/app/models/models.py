"""SQLAlchemy ORM models for the LedgerLens PostgreSQL schema."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    CHAR,
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

from .enums import (
    ADJUSTMENT_TYPES,
    ALLOCATION_METHODS,
    DISCREPANCY_SEVERITIES,
    DISCREPANCY_STATUSES,
    DOCUMENT_TYPES,
    EXTRACTION_STATUSES,
    INVOICE_STATUSES,
    LINK_RELATIONSHIP_TYPES,
    LINK_STATUSES,
    MATCH_STATUSES,
    PAYMENT_DIRECTIONS,
    PAYMENT_EVENT_ROLES,
    PAYMENT_EVIDENCE_TYPES,
    PAYMENT_METHODS,
    PAYMENT_VERIFICATION_STATUSES,
    PROCESSING_STATUSES,
    RECORD_TYPES,
    VERIFICATION_DECISIONS,
    sql_in_clause,
)

JSONB_VARIANT = JSON().with_variant(JSONB, "postgresql")


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Party(Base):
    """Normalized business entity (buyer or seller)."""

    __tablename__ = "parties"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    tax_identifier: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    buyer_records: Mapped[list["FinancialRecord"]] = relationship(
        back_populates="buyer_party",
        foreign_keys="FinancialRecord.buyer_party_id",
    )
    seller_records: Mapped[list["FinancialRecord"]] = relationship(
        back_populates="seller_party",
        foreign_keys="FinancialRecord.seller_party_id",
    )


class Document(Base):
    """Uploaded source document metadata and processing state."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("file_size_bytes >= 0", name="file_size_non_negative"),
        CheckConstraint(sql_in_clause("document_type", DOCUMENT_TYPES), name="document_type_valid"),
        CheckConstraint(
            sql_in_clause("processing_status", PROCESSING_STATUSES),
            name="processing_status_valid",
        ),
        Index("ix_documents_type_status", "document_type", "processing_status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True, index=True)
    document_type: Mapped[str] = mapped_column(String(40), nullable=False, default="other")
    processing_status: Mapped[str] = mapped_column(String(30), nullable=False, default="uploaded")
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now(), index=True
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    financial_records: Mapped[list["FinancialRecord"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    bank_transactions: Mapped[list["BankTransaction"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    extraction: Mapped[Optional["DocumentExtraction"]] = relationship(
        back_populates="document", uselist=False, cascade="all, delete-orphan"
    )


class DocumentExtraction(Base):
    """Document-level extraction state, raw OCR text, warnings, and bank row evidence."""

    __tablename__ = "document_extractions"
    __table_args__ = (
        CheckConstraint(sql_in_clause("document_type", DOCUMENT_TYPES), name="document_type_valid"),
        CheckConstraint(
            sql_in_clause("extraction_status", EXTRACTION_STATUSES),
            name="extraction_status_valid",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    document_type: Mapped[str] = mapped_column(String(40), nullable=False)
    classification_confidence: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 4), nullable=True)
    classification_evidence: Mapped[list[str]] = mapped_column(JSONB_VARIANT, nullable=False, default=list)
    candidate_types: Mapped[list[dict[str, Any]]] = mapped_column(JSONB_VARIANT, nullable=False, default=list)
    extraction_status: Mapped[str] = mapped_column(String(30), nullable=False)
    extracted_data: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB_VARIANT, nullable=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    field_evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB_VARIANT, nullable=False, default=list)
    validation_errors: Mapped[list[str]] = mapped_column(JSONB_VARIANT, nullable=False, default=list)
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    warnings: Mapped[list[str]] = mapped_column(JSONB_VARIANT, nullable=False, default=list)
    payment_evidence: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False, default=dict)
    unpersisted_items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB_VARIANT, nullable=False, default=list)
    model_used: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    retryable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now()
    )

    document: Mapped["Document"] = relationship(back_populates="extraction")


class FinancialRecord(Base):
    """Extracted purchase order, invoice, GRN, or delivery note record."""

    __tablename__ = "financial_records"
    __table_args__ = (
        CheckConstraint(sql_in_clause("record_type", RECORD_TYPES), name="record_type_valid"),
        CheckConstraint(
            sql_in_clause("extraction_status", EXTRACTION_STATUSES),
            name="extraction_status_valid",
        ),
        Index("ix_financial_records_type_number", "record_type", "record_number"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    record_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    record_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    buyer_party_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("parties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    seller_party_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("parties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    issue_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(CHAR(3), nullable=True)
    total_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    extraction_status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    record_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    extraction_data: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False, default=dict)
    field_evidence: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSONB_VARIANT, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now()
    )

    document: Mapped["Document"] = relationship(back_populates="financial_records")
    buyer_party: Mapped[Optional["Party"]] = relationship(
        back_populates="buyer_records", foreign_keys=[buyer_party_id]
    )
    seller_party: Mapped[Optional["Party"]] = relationship(
        back_populates="seller_records", foreign_keys=[seller_party_id]
    )
    outgoing_links: Mapped[list["TransactionLink"]] = relationship(
        back_populates="source_record",
        foreign_keys="TransactionLink.source_record_id",
        cascade="all, delete-orphan",
    )
    incoming_links: Mapped[list["TransactionLink"]] = relationship(
        back_populates="target_record",
        foreign_keys="TransactionLink.target_record_id",
        cascade="all, delete-orphan",
    )
    payment_matches: Mapped[list["PaymentMatch"]] = relationship(
        back_populates="invoice_record", cascade="all, delete-orphan"
    )
    adjustments: Mapped[list["InvoiceAdjustmentRecord"]] = relationship(
        back_populates="invoice_record",
        cascade="all, delete-orphan",
        order_by="InvoiceAdjustmentRecord.effective_date",
    )
    status_history: Mapped[list["InvoiceStatusHistoryRecord"]] = relationship(
        back_populates="invoice_record",
        cascade="all, delete-orphan",
        order_by="InvoiceStatusHistoryRecord.effective_at",
    )
    discrepancies: Mapped[list["Discrepancy"]] = relationship(back_populates="related_record")


class BankTransaction(Base):
    """Individual bank statement transaction, receipt evidence, or reversal event."""

    __tablename__ = "bank_transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(sql_in_clause("direction", PAYMENT_DIRECTIONS), name="direction_valid"),
        CheckConstraint(sql_in_clause("payment_method", PAYMENT_METHODS), name="payment_method_valid"),
        CheckConstraint(sql_in_clause("event_role", PAYMENT_EVENT_ROLES), name="event_role_valid"),
        CheckConstraint(
            sql_in_clause("verification_status", PAYMENT_VERIFICATION_STATUSES),
            name="verification_status_valid",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    external_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    transaction_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False, default="unknown")
    sender_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    receiver_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    reference_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_row_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    payment_method: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown", server_default="unknown")
    verification_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="extracted", server_default="extracted"
    )
    event_role: Mapped[str] = mapped_column(
        String(30), nullable=False, default="bank_settlement", server_default="bank_settlement", index=True
    )
    payer_party_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("parties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    payee_party_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("parties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_duplicate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    duplicate_of_payment_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("bank_transactions.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    document: Mapped["Document"] = relationship(back_populates="bank_transactions")
    payer_party: Mapped[Optional["Party"]] = relationship(foreign_keys=[payer_party_id])
    payee_party: Mapped[Optional["Party"]] = relationship(foreign_keys=[payee_party_id])
    payment_matches: Mapped[list["PaymentMatch"]] = relationship(
        back_populates="payment", cascade="all, delete-orphan"
    )
    evidence_links: Mapped[list["PaymentEvidenceLink"]] = relationship(
        back_populates="payment", cascade="all, delete-orphan", order_by="PaymentEvidenceLink.created_at"
    )
    discrepancies: Mapped[list["Discrepancy"]] = relationship(back_populates="related_payment")


class TransactionLink(Base):
    """Relationship between two financial_records (PO-to-invoice, PO-to-GRN, invoice-to-delivery)."""

    __tablename__ = "transaction_links"
    __table_args__ = (
        UniqueConstraint(
            "source_record_id",
            "target_record_id",
            "relationship_type",
            name="uq_transaction_links_pair_type",
        ),
        CheckConstraint("source_record_id != target_record_id", name="distinct_records"),
        CheckConstraint(
            sql_in_clause("relationship_type", LINK_RELATIONSHIP_TYPES),
            name="relationship_type_valid",
        ),
        CheckConstraint(sql_in_clause("status", LINK_STATUSES), name="status_valid"),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="confidence_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_record_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("financial_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_record_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("financial_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    relationship_type: Mapped[str] = mapped_column(String(40), nullable=False)
    confidence_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 4), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="suggested", index=True)
    match_reasons: Mapped[Optional[list[str]]] = mapped_column(JSONB_VARIANT, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now()
    )

    source_record: Mapped["FinancialRecord"] = relationship(
        back_populates="outgoing_links", foreign_keys=[source_record_id]
    )
    target_record: Mapped["FinancialRecord"] = relationship(
        back_populates="incoming_links", foreign_keys=[target_record_id]
    )


class PaymentMatch(Base):
    """Proposed, confirmed, rejected, or reversed allocation between a payment and an invoice."""

    __tablename__ = "payment_matches"
    __table_args__ = (
        UniqueConstraint("payment_id", "invoice_record_id", name="uq_payment_matches_payment_invoice"),
        CheckConstraint("allocated_amount > 0", name="allocated_amount_positive"),
        CheckConstraint(sql_in_clause("match_status", MATCH_STATUSES), name="match_status_valid"),
        CheckConstraint(sql_in_clause("allocation_method", ALLOCATION_METHODS), name="allocation_method_valid"),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="confidence_range",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    payment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("bank_transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    invoice_record_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("financial_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[Optional[str]] = mapped_column(CHAR(3), nullable=True)
    confidence_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 4), nullable=True)
    match_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_review", index=True)
    allocation_method: Mapped[str] = mapped_column(
        String(30), nullable=False, default="exact_reference", server_default="exact_reference"
    )
    evidence_reference: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reversed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reversal_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_overpayment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    match_reasons: Mapped[Optional[list[str]]] = mapped_column(JSONB_VARIANT, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now()
    )

    payment: Mapped["BankTransaction"] = relationship(back_populates="payment_matches")
    invoice_record: Mapped["FinancialRecord"] = relationship(back_populates="payment_matches")
    verification_events: Mapped[list["VerificationEvent"]] = relationship(
        back_populates="payment_match",
        cascade="all, delete-orphan",
        order_by="VerificationEvent.created_at",
    )


class VerificationEvent(Base):
    """Append-only human verification audit history."""

    __tablename__ = "verification_events"
    __table_args__ = (
        CheckConstraint(sql_in_clause("decision", VERIFICATION_DECISIONS), name="decision_valid"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    payment_match_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("payment_matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    reviewer_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now(), index=True
    )

    payment_match: Mapped["PaymentMatch"] = relationship(back_populates="verification_events")


class Discrepancy(Base):
    """Flagged mismatch, missing document, duplicate, or ambiguous relationship."""

    __tablename__ = "discrepancies"
    __table_args__ = (
        CheckConstraint(sql_in_clause("severity", DISCREPANCY_SEVERITIES), name="severity_valid"),
        CheckConstraint(sql_in_clause("status", DISCREPANCY_STATUSES), name="status_valid"),
        Index("ix_discrepancies_status_severity", "status", "severity"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    related_record_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("financial_records.id", ondelete="SET NULL"), nullable=True, index=True
    )
    related_payment_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("bank_transactions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    discrepancy_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="medium", index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open", index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    related_record: Mapped[Optional["FinancialRecord"]] = relationship(back_populates="discrepancies")
    related_payment: Mapped[Optional["BankTransaction"]] = relationship(back_populates="discrepancies")


class PaymentEvidenceLink(Base):
    """Supporting document evidence (receipts, advice, statement rows) linked to a PaymentEvent."""

    __tablename__ = "payment_evidence_links"
    __table_args__ = (
        UniqueConstraint("payment_id", "supporting_document_id", name="uq_payment_evidence_doc"),
        CheckConstraint(sql_in_clause("evidence_type", PAYMENT_EVIDENCE_TYPES), name="evidence_type_valid"),
        CheckConstraint(
            "reported_amount IS NULL OR reported_amount > 0",
            name="reported_amount_positive",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    payment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("bank_transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supporting_document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_type: Mapped[str] = mapped_column(String(30), nullable=False)
    external_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    reported_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(CHAR(3), nullable=True)
    transaction_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    payment: Mapped["BankTransaction"] = relationship(back_populates="evidence_links")
    supporting_document: Mapped["Document"] = relationship()


class InvoiceAdjustmentRecord(Base):
    """Credit notes, debit notes, write-offs, fee waivers, and recovery adjustments."""

    __tablename__ = "invoice_adjustments"
    __table_args__ = (
        CheckConstraint(
            "(adjustment_type = 'fx_rounding' AND adjustment_amount != 0) OR "
            "(adjustment_type != 'fx_rounding' AND adjustment_amount > 0)",
            name="adjustment_amount_positive",
        ),
        CheckConstraint(sql_in_clause("adjustment_type", ADJUSTMENT_TYPES), name="adjustment_type_valid"),
        CheckConstraint(
            sql_in_clause("verification_status", PAYMENT_VERIFICATION_STATUSES),
            name="verification_status_valid",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    invoice_record_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("financial_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_document_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    adjustment_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    adjustment_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="verified", server_default="verified"
    )
    reference_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now()
    )

    invoice_record: Mapped["FinancialRecord"] = relationship(back_populates="adjustments")
    source_document: Mapped[Optional["Document"]] = relationship()


class InvoiceStatusHistoryRecord(Base):
    """Append-only lifecycle state history for an invoice."""

    __tablename__ = "invoice_status_history"
    __table_args__ = (
        CheckConstraint(sql_in_clause("status", INVOICE_STATUSES), name="status_valid"),
        CheckConstraint(
            sql_in_clause("verification_status", PAYMENT_VERIFICATION_STATUSES),
            name="verification_status_valid",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    invoice_record_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("financial_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_document_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now(), index=True
    )
    verification_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="verified", server_default="verified"
    )
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    invoice_record: Mapped["FinancialRecord"] = relationship(back_populates="status_history")
    source_document: Mapped[Optional["Document"]] = relationship()
