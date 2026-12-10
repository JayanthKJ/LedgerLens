"""DTO schemas for Team Member 4 PDF reporting integration."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.services.extraction.schemas import FieldEvidence
from app.services.reconciliation.schemas import InvoiceBalanceSummary


class ReportSourceDocumentRef(BaseModel):
    """Source document reference included in the evidence report."""

    document_id: UUID
    file_name: str
    document_type: str
    uploaded_at: datetime


class ReportLinkedRecordItem(BaseModel):
    """Linked PO, GRN, or delivery note included in the invoice report."""

    record_id: UUID
    record_type: str
    record_number: Optional[str] = None
    relationship_type: str
    link_status: str
    issue_date: Optional[date] = None
    total_amount: Optional[Decimal] = None
    currency: Optional[str] = None
    source_document_id: UUID
    source_file_name: str
    field_evidence: list[FieldEvidence] = Field(default_factory=list)


class ReportPaymentMatchItem(BaseModel):
    """Confirmed, pending, or rejected payment match entry for PDF reporting."""

    match_id: UUID
    payment_id: UUID
    external_reference: Optional[str] = None
    transaction_date: Optional[date] = None
    allocated_amount: Decimal
    currency: str
    match_status: str
    confidence_score: Optional[Decimal] = None
    match_reasons: list[str] = Field(default_factory=list)
    reference_text: Optional[str] = None
    sender_name: Optional[str] = None
    source_document_id: UUID
    source_file_name: str
    source_row_number: Optional[int] = None


class ReportVerificationEventItem(BaseModel):
    """Audit event documenting human approval or rejection."""

    event_id: UUID
    payment_match_id: UUID
    decision: str
    reviewer_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime


class ReportDiscrepancyItem(BaseModel):
    """Discrepancy entry affecting the invoice or its related payments."""

    discrepancy_id: UUID
    discrepancy_type: str
    description: str
    severity: str
    status: str
    related_record_id: Optional[UUID] = None
    related_payment_id: Optional[UUID] = None


class ReportTimelineItem(BaseModel):
    """Chronological timeline entry in the evidence report."""

    event_type: str
    event_date: date
    description: str
    source_document_id: Optional[UUID] = None


class InvoiceReportContext(BaseModel):
    """Complete evidence-grounded payload assembled from PostgreSQL for Team Member 4 PDF rendering."""

    invoice_record_id: UUID
    invoice_number: Optional[str] = None
    buyer_name: Optional[str] = None
    seller_name: Optional[str] = None
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    currency: str
    total_amount: Decimal
    extraction_status: str
    invoice_source_document: ReportSourceDocumentRef
    invoice_field_evidence: list[FieldEvidence] = Field(default_factory=list)
    balance_summary: InvoiceBalanceSummary
    linked_records: list[ReportLinkedRecordItem] = Field(default_factory=list)
    confirmed_matches: list[ReportPaymentMatchItem] = Field(default_factory=list)
    pending_matches: list[ReportPaymentMatchItem] = Field(default_factory=list)
    rejected_matches: list[ReportPaymentMatchItem] = Field(default_factory=list)
    verification_events: list[ReportVerificationEventItem] = Field(default_factory=list)
    discrepancies: list[ReportDiscrepancyItem] = Field(default_factory=list)
    timeline_events: list[ReportTimelineItem] = Field(default_factory=list)
    source_documents: list[ReportSourceDocumentRef] = Field(default_factory=list)
    generated_at: datetime
    disclaimer: str = (
        "Informational reconciliation summary only. Pending or rejected items are excluded from "
        "confirmed totals. Not a legally certified audit or tax statement."
    )
