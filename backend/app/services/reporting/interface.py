"""Reporting integration interface and PostgreSQL context builder for Team Member 4."""

from __future__ import annotations

import importlib
from typing import Optional, Protocol
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import (
    DependencyNotAvailableError,
    RecordNotFoundError,
    ValidationAppError,
)
from app.models import (
    BankTransaction,
    Discrepancy,
    Document,
    FinancialRecord,
    InvoiceAdjustmentRecord,
    PaymentMatch,
    TransactionLink,
    utc_now,
)
from app.services.orchestration.dashboard_service import get_invoice_timeline
from app.services.orchestration.mappers import (
    orm_adjustment_to_input,
    orm_match_to_existing,
    orm_record_to_normalized,
)
from app.services.reconciliation import calculate_invoice_balance

from .schemas import (
    InvoiceReportContext,
    ReportDiscrepancyItem,
    ReportLinkedRecordItem,
    ReportPaymentMatchItem,
    ReportSourceDocumentRef,
    ReportTimelineItem,
    ReportVerificationEventItem,
)


class InvoiceReportRenderer(Protocol):
    """Protocol implemented by Team Member 4's PDF report generator module."""

    def render_invoice_report_pdf(self, context: InvoiceReportContext) -> bytes:
        """Render an evidence-linked PDF document from verified InvoiceReportContext."""
        ...


_REGISTERED_RENDERER: Optional[InvoiceReportRenderer] = None


def register_report_renderer(renderer: Optional[InvoiceReportRenderer]) -> None:
    """Register or clear a concrete PDF renderer implementation."""
    global _REGISTERED_RENDERER
    _REGISTERED_RENDERER = renderer


def get_report_renderer() -> InvoiceReportRenderer:
    """Resolve Team Member 4's PDF renderer implementation or fail explicitly."""
    if _REGISTERED_RENDERER is not None:
        return _REGISTERED_RENDERER

    # Allow Team Member 4 to drop in `app/services/reporting/pdf_generator.py` exposing
    # `render_invoice_report_pdf(context)` or `InvoicePdfGenerator`.
    try:
        module = importlib.import_module("app.services.reporting.pdf_generator")
    except ModuleNotFoundError as exc:
        raise DependencyNotAvailableError(
            "REPORTING_NOT_IMPLEMENTED",
            "PDF reporting generator (Team Member 4 module `app.services.reporting.pdf_generator`) "
            "is not yet integrated.",
            details={
                "missing_dependency": "app.services.reporting.pdf_generator",
                "expected_interface": "InvoiceReportRenderer.render_invoice_report_pdf(context: InvoiceReportContext) -> bytes",
            },
        ) from exc

    if hasattr(module, "render_invoice_report_pdf"):
        class _FunctionRenderer:
            def render_invoice_report_pdf(self, context: InvoiceReportContext) -> bytes:
                return module.render_invoice_report_pdf(context)

        return _FunctionRenderer()

    if hasattr(module, "InvoicePdfGenerator"):
        return module.InvoicePdfGenerator()

    raise DependencyNotAvailableError(
        "REPORTING_NOT_IMPLEMENTED",
        "Reporting module `app.services.reporting.pdf_generator` does not expose "
        "`render_invoice_report_pdf` or `InvoicePdfGenerator`.",
    )


def build_invoice_report_context(db: Session, invoice_record_id: UUID) -> InvoiceReportContext:
    """Assemble full evidence-grounded report context from PostgreSQL and deterministic balance math."""
    invoice = db.scalars(
        select(FinancialRecord)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
            selectinload(FinancialRecord.document),
        )
        .where(FinancialRecord.id == invoice_record_id)
    ).first()
    if invoice is None:
        raise RecordNotFoundError("The requested invoice record was not found.")
    if invoice.record_type != "invoice":
        raise ValidationAppError("PDF report requires an invoice financial record.")

    norm_invoice = orm_record_to_normalized(invoice)
    match_rows = db.scalars(
        select(PaymentMatch)
        .options(
            selectinload(PaymentMatch.payment).selectinload(BankTransaction.document),
            selectinload(PaymentMatch.verification_events),
        )
        .where(PaymentMatch.invoice_record_id == invoice.id)
        .order_by(PaymentMatch.created_at.asc())
    ).all()

    adj_rows = db.scalars(
        select(InvoiceAdjustmentRecord)
        .where(InvoiceAdjustmentRecord.invoice_record_id == invoice.id)
        .order_by(InvoiceAdjustmentRecord.effective_date.asc())
    ).all()

    existing_matches = [orm_match_to_existing(m, currency=norm_invoice.currency) for m in match_rows]
    existing_adjs = [orm_adjustment_to_input(a) for a in adj_rows]
    balance_summary = calculate_invoice_balance(
        norm_invoice,
        existing_matches,
        existing_adjs,
        explicit_status=invoice.record_status,
    )

    source_doc_map: dict[UUID, ReportSourceDocumentRef] = {}

    def _track_doc(doc: Document) -> ReportSourceDocumentRef:
        if doc.id not in source_doc_map:
            source_doc_map[doc.id] = ReportSourceDocumentRef(
                document_id=doc.id,
                file_name=doc.original_filename,
                document_type=doc.document_type,
                uploaded_at=doc.uploaded_at,
            )
        return source_doc_map[doc.id]

    inv_doc_ref = _track_doc(invoice.document)

    # Linked records: POs, GRNs via shared PO, and Delivery Notes.
    linked_records: list[ReportLinkedRecordItem] = []
    po_links = db.scalars(
        select(TransactionLink)
        .options(
            selectinload(TransactionLink.source_record).selectinload(FinancialRecord.document),
            selectinload(TransactionLink.source_record).selectinload(FinancialRecord.buyer_party),
            selectinload(TransactionLink.source_record).selectinload(FinancialRecord.seller_party),
        )
        .where(
            TransactionLink.target_record_id == invoice.id,
            TransactionLink.relationship_type == "po_to_invoice",
        )
    ).all()

    po_ids: list[UUID] = []
    for link in po_links:
        po = link.source_record
        if po is None:
            continue
        po_ids.append(po.id)
        _track_doc(po.document)
        norm_po = orm_record_to_normalized(po)
        linked_records.append(
            ReportLinkedRecordItem(
                record_id=po.id,
                record_type=po.record_type,
                record_number=po.record_number,
                relationship_type=link.relationship_type,
                link_status=link.status,
                issue_date=po.issue_date,
                total_amount=po.total_amount,
                currency=norm_po.currency,
                source_document_id=po.document_id,
                source_file_name=po.document.original_filename,
                field_evidence=norm_po.field_evidence,
            )
        )

    if po_ids:
        grn_links = db.scalars(
            select(TransactionLink)
            .options(
                selectinload(TransactionLink.target_record).selectinload(FinancialRecord.document),
                selectinload(TransactionLink.target_record).selectinload(FinancialRecord.buyer_party),
                selectinload(TransactionLink.target_record).selectinload(FinancialRecord.seller_party),
            )
            .where(
                TransactionLink.source_record_id.in_(po_ids),
                TransactionLink.relationship_type == "po_to_grn",
            )
        ).all()
        for link in grn_links:
            grn = link.target_record
            if grn is None:
                continue
            _track_doc(grn.document)
            norm_grn = orm_record_to_normalized(grn)
            linked_records.append(
                ReportLinkedRecordItem(
                    record_id=grn.id,
                    record_type=grn.record_type,
                    record_number=grn.record_number,
                    relationship_type=link.relationship_type,
                    link_status=link.status,
                    issue_date=grn.issue_date,
                    total_amount=grn.total_amount,
                    currency=norm_grn.currency,
                    source_document_id=grn.document_id,
                    source_file_name=grn.document.original_filename,
                    field_evidence=norm_grn.field_evidence,
                )
            )

    dn_links = db.scalars(
        select(TransactionLink)
        .options(
            selectinload(TransactionLink.target_record).selectinload(FinancialRecord.document),
            selectinload(TransactionLink.target_record).selectinload(FinancialRecord.buyer_party),
            selectinload(TransactionLink.target_record).selectinload(FinancialRecord.seller_party),
        )
        .where(
            TransactionLink.source_record_id == invoice.id,
            TransactionLink.relationship_type == "invoice_to_delivery",
        )
    ).all()
    for link in dn_links:
        dn = link.target_record
        if dn is None:
            continue
        _track_doc(dn.document)
        norm_dn = orm_record_to_normalized(dn)
        linked_records.append(
            ReportLinkedRecordItem(
                record_id=dn.id,
                record_type=dn.record_type,
                record_number=dn.record_number,
                relationship_type=link.relationship_type,
                link_status=link.status,
                issue_date=dn.issue_date,
                total_amount=dn.total_amount,
                currency=norm_dn.currency,
                source_document_id=dn.document_id,
                source_file_name=dn.document.original_filename,
                field_evidence=norm_dn.field_evidence,
            )
        )

    confirmed_matches: list[ReportPaymentMatchItem] = []
    pending_matches: list[ReportPaymentMatchItem] = []
    rejected_matches: list[ReportPaymentMatchItem] = []
    verification_events: list[ReportVerificationEventItem] = []
    payment_ids: list[UUID] = []

    for m in match_rows:
        pay = m.payment
        if pay is None:
            continue
        payment_ids.append(pay.id)
        _track_doc(pay.document)
        item = ReportPaymentMatchItem(
            match_id=m.id,
            payment_id=pay.id,
            external_reference=pay.external_reference,
            transaction_date=pay.transaction_date,
            allocated_amount=m.allocated_amount,
            currency=pay.currency.strip(),
            match_status=m.match_status,
            confidence_score=m.confidence_score,
            match_reasons=list(m.match_reasons or []),
            reference_text=pay.reference_text,
            sender_name=pay.sender_name,
            source_document_id=pay.document_id,
            source_file_name=pay.document.original_filename,
            source_row_number=pay.source_row_number,
        )
        if m.match_status == "confirmed":
            confirmed_matches.append(item)
        elif m.match_status == "pending_review":
            pending_matches.append(item)
        elif m.match_status == "rejected":
            rejected_matches.append(item)

        for ve in m.verification_events:
            verification_events.append(
                ReportVerificationEventItem(
                    event_id=ve.id,
                    payment_match_id=ve.payment_match_id,
                    decision=ve.decision,
                    reviewer_name=ve.reviewer_name,
                    notes=ve.notes,
                    created_at=ve.created_at,
                )
            )

    disc_filters = [Discrepancy.related_record_id == invoice.id]
    if payment_ids:
        disc_filters.append(Discrepancy.related_payment_id.in_(payment_ids))
    discrepancy_rows = db.scalars(
        select(Discrepancy).where(or_(*disc_filters)).order_by(Discrepancy.created_at.asc())
    ).all()
    discrepancies = [
        ReportDiscrepancyItem(
            discrepancy_id=d.id,
            discrepancy_type=d.discrepancy_type,
            description=d.description,
            severity=d.severity,
            status=d.status,
            related_record_id=d.related_record_id,
            related_payment_id=d.related_payment_id,
        )
        for d in discrepancy_rows
    ]

    timeline = get_invoice_timeline(db, invoice.id)
    timeline_items = [
        ReportTimelineItem(
            event_type=ev.event_type,
            event_date=ev.event_date,
            description=ev.description,
            source_document_id=ev.source_document_id,
        )
        for ev in timeline.events
    ]

    assert norm_invoice.currency is not None
    assert norm_invoice.total_amount is not None
    return InvoiceReportContext(
        invoice_record_id=invoice.id,
        invoice_number=norm_invoice.record_number,
        buyer_name=norm_invoice.buyer_name,
        seller_name=norm_invoice.seller_name,
        issue_date=norm_invoice.issue_date,
        due_date=norm_invoice.due_date,
        currency=norm_invoice.currency,
        total_amount=norm_invoice.total_amount,
        extraction_status=norm_invoice.extraction_status,
        invoice_source_document=inv_doc_ref,
        invoice_field_evidence=norm_invoice.field_evidence,
        balance_summary=balance_summary,
        linked_records=linked_records,
        confirmed_matches=confirmed_matches,
        pending_matches=pending_matches,
        rejected_matches=rejected_matches,
        verification_events=verification_events,
        discrepancies=discrepancies,
        timeline_events=timeline_items,
        source_documents=list(source_doc_map.values()),
        generated_at=utc_now(),
    )
