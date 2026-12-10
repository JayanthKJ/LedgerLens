"""Discrepancy listing and detail retrieval services."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import RecordNotFoundError, ValidationAppError
from app.models import Discrepancy, Document
from app.models.enums import DISCREPANCY_SEVERITIES, DISCREPANCY_STATUSES, DISCREPANCY_TYPES
from app.schemas.discrepancies import (
    DiscrepancyDetailResponse,
    DiscrepancyListItem,
    DiscrepancyListResponse,
    DiscrepancyRelatedPayment,
    DiscrepancyRelatedRecord,
)
from app.schemas.records import SourceDocumentMeta


def list_discrepancies(
    db: Session,
    *,
    status_filter: Optional[str] = None,
    severity: Optional[str] = None,
    discrepancy_type: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> DiscrepancyListResponse:
    """List discrepancies with filtering and pagination."""
    if status_filter is not None and status_filter not in DISCREPANCY_STATUSES:
        raise ValidationAppError(
            f"Unsupported discrepancy status '{status_filter}'. Allowed: {', '.join(DISCREPANCY_STATUSES)}."
        )
    if severity is not None and severity not in DISCREPANCY_SEVERITIES:
        raise ValidationAppError(
            f"Unsupported severity '{severity}'. Allowed: {', '.join(DISCREPANCY_SEVERITIES)}."
        )
    if discrepancy_type is not None and discrepancy_type not in DISCREPANCY_TYPES:
        raise ValidationAppError(
            f"Unsupported discrepancy_type '{discrepancy_type}'. Allowed: {', '.join(DISCREPANCY_TYPES)}."
        )

    filters = []
    if status_filter is not None:
        filters.append(Discrepancy.status == status_filter)
    if severity is not None:
        filters.append(Discrepancy.severity == severity)
    if discrepancy_type is not None:
        filters.append(Discrepancy.discrepancy_type == discrepancy_type)

    total = db.scalar(select(func.count(Discrepancy.id)).where(*filters)) or 0
    rows = db.scalars(
        select(Discrepancy)
        .where(*filters)
        .order_by(Discrepancy.created_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()

    return DiscrepancyListResponse(
        discrepancies=[
            DiscrepancyListItem(
                id=d.id,
                discrepancy_type=d.discrepancy_type,
                description=d.description,
                severity=d.severity,
                status=d.status,
                related_payment_id=d.related_payment_id,
                related_record_id=d.related_record_id,
            )
            for d in rows
        ],
        total=int(total),
    )


def get_discrepancy_detail(db: Session, discrepancy_id: UUID) -> DiscrepancyDetailResponse:
    """Retrieve discrepancy detail with related records, payments, and source documents."""
    disc = db.scalars(
        select(Discrepancy)
        .options(
            selectinload(Discrepancy.related_record),
            selectinload(Discrepancy.related_payment),
        )
        .where(Discrepancy.id == discrepancy_id)
    ).first()
    if disc is None:
        raise RecordNotFoundError("The requested discrepancy was not found.")

    related_rec_dto: Optional[DiscrepancyRelatedRecord] = None
    related_pay_dto: Optional[DiscrepancyRelatedPayment] = None
    doc_ids: list[UUID] = []

    if disc.related_record is not None:
        rec = disc.related_record
        doc_ids.append(rec.document_id)
        related_rec_dto = DiscrepancyRelatedRecord(
            id=rec.id,
            document_id=rec.document_id,
            record_type=rec.record_type,
            record_number=rec.record_number,
            total_amount=rec.total_amount,
            currency=rec.currency.strip() if rec.currency else None,
            issue_date=rec.issue_date,
            extraction_status=rec.extraction_status,
        )

    if disc.related_payment is not None:
        pay = disc.related_payment
        if pay.document_id not in doc_ids:
            doc_ids.append(pay.document_id)
        related_pay_dto = DiscrepancyRelatedPayment(
            id=pay.id,
            document_id=pay.document_id,
            external_reference=pay.external_reference,
            transaction_date=pay.transaction_date,
            amount=pay.amount,
            currency=pay.currency.strip(),
            direction=pay.direction,
            sender_name=pay.sender_name,
            receiver_name=pay.receiver_name,
            reference_text=pay.reference_text,
            source_row_number=pay.source_row_number,
        )

    source_docs: list[SourceDocumentMeta] = []
    if doc_ids:
        docs = db.scalars(select(Document).where(Document.id.in_(doc_ids))).all()
        source_docs = [
            SourceDocumentMeta(
                id=doc.id,
                file_name=doc.original_filename,
                document_type=doc.document_type,
                mime_type=doc.mime_type,
                processing_status=doc.processing_status,
                uploaded_at=doc.uploaded_at,
            )
            for doc in docs
        ]

    return DiscrepancyDetailResponse(
        id=disc.id,
        discrepancy_type=disc.discrepancy_type,
        description=disc.description,
        severity=disc.severity,
        status=disc.status,
        related_record_id=disc.related_record_id,
        related_payment_id=disc.related_payment_id,
        related_record=related_rec_dto,
        related_payment=related_pay_dto,
        source_documents=source_docs,
        created_at=disc.created_at,
        resolved_at=disc.resolved_at,
    )
