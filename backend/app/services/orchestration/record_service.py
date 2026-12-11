"""Financial record querying, detail reconstruction, and field correction services."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.core.exceptions import RecordNotFoundError, ValidationAppError
from app.models import Discrepancy, FinancialRecord, Party, TransactionLink, utc_now
from app.models.enums import RECORD_TYPES
from app.schemas.records import (
    FieldCorrectionRequest,
    RecordDetailResponse,
    RecordListItem,
    RecordListResponse,
    SourceDocumentMeta,
    TransactionLinkItem,
)
from app.services.extraction import apply_field_corrections
from app.services.extraction.schemas import LineItem

from .linking_service import sync_record_links
from .mappers import build_record_extraction_data, orm_record_to_normalized
from .party_service import get_or_create_party


def list_financial_records(
    db: Session,
    *,
    record_type: Optional[str] = None,
    party_name: Optional[str] = None,
    document_id: Optional[UUID] = None,
    limit: int = 50,
    offset: int = 0,
) -> RecordListResponse:
    """List extracted financial records with pagination and filters."""
    if record_type is not None and record_type not in RECORD_TYPES:
        raise ValidationAppError(
            f"Unsupported record_type '{record_type}'. Allowed: {', '.join(RECORD_TYPES)}."
        )

    buyer_alias = aliased(Party)
    seller_alias = aliased(Party)

    filters = []
    if record_type is not None:
        filters.append(FinancialRecord.record_type == record_type)
    if document_id is not None:
        filters.append(FinancialRecord.document_id == document_id)
    if party_name is not None and party_name.strip():
        pattern = f"%{party_name.strip()}%"
        filters.append(
            or_(
                buyer_alias.legal_name.ilike(pattern),
                buyer_alias.normalized_name.ilike(pattern),
                seller_alias.legal_name.ilike(pattern),
                seller_alias.normalized_name.ilike(pattern),
            )
        )

    base_stmt = (
        select(FinancialRecord)
        .outerjoin(buyer_alias, FinancialRecord.buyer_party_id == buyer_alias.id)
        .outerjoin(seller_alias, FinancialRecord.seller_party_id == seller_alias.id)
        .where(*filters)
    )

    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0

    rows = db.scalars(
        base_stmt.options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
        )
        .order_by(FinancialRecord.created_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()

    items: list[RecordListItem] = []
    for rec in rows:
        resolved_party = None
        if rec.buyer_party is not None:
            resolved_party = rec.buyer_party.legal_name
        elif rec.seller_party is not None:
            resolved_party = rec.seller_party.legal_name

        items.append(
            RecordListItem(
                id=rec.id,
                document_id=rec.document_id,
                record_type=rec.record_type,
                record_number=rec.record_number,
                party_name=resolved_party,
                total_amount=rec.total_amount,
                currency=rec.currency.strip() if rec.currency else None,
                issue_date=rec.issue_date,
                extraction_status=rec.extraction_status,
                record_status=rec.record_status,
            )
        )

    return RecordListResponse(records=items, total=int(total))


def get_financial_record_detail(db: Session, record_id: UUID) -> RecordDetailResponse:
    """Retrieve full normalized record fields, source document metadata, and relevant links."""
    rec = db.scalars(
        select(FinancialRecord)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
            selectinload(FinancialRecord.document),
        )
        .where(FinancialRecord.id == record_id)
    ).first()
    if rec is None:
        raise RecordNotFoundError("The requested financial record was not found.")

    links = db.scalars(
        select(TransactionLink)
        .where(
            or_(
                TransactionLink.source_record_id == rec.id,
                TransactionLink.target_record_id == rec.id,
            )
        )
        .order_by(TransactionLink.created_at.asc())
    ).all()

    normalized = orm_record_to_normalized(rec)
    doc = rec.document

    return RecordDetailResponse(
        id=rec.id,
        document_id=rec.document_id,
        record_type=normalized.record_type,
        record_number=normalized.record_number,
        buyer_name=normalized.buyer_name,
        seller_name=normalized.seller_name,
        issue_date=normalized.issue_date,
        due_date=normalized.due_date,
        currency=normalized.currency,
        total_amount=normalized.total_amount,
        line_items=[item.model_dump(mode="json") for item in normalized.line_items],
        extraction_data=normalized.extraction_data,
        field_evidence=[ev.model_dump(exclude_none=True) for ev in normalized.field_evidence],
        extraction_status=normalized.extraction_status,
        record_status=rec.record_status,
        source_document=SourceDocumentMeta(
            id=doc.id,
            file_name=doc.original_filename,
            document_type=doc.document_type,
            mime_type=doc.mime_type,
            processing_status=doc.processing_status,
            uploaded_at=doc.uploaded_at,
        ),
        links=[
            TransactionLinkItem(
                id=link.id,
                source_record_id=link.source_record_id,
                target_record_id=link.target_record_id,
                relationship_type=link.relationship_type,
                confidence_score=link.confidence_score,
                status=link.status,
                match_reasons=list(link.match_reasons or []),
                notes=link.notes,
            )
            for link in links
        ],
        created_at=rec.created_at,
        updated_at=rec.updated_at,
    )


def apply_record_field_corrections(
    db: Session,
    *,
    record_id: UUID,
    payload: FieldCorrectionRequest,
) -> RecordDetailResponse:
    """Apply human field corrections while preserving original AI extraction and field_evidence."""
    rec = db.scalars(
        select(FinancialRecord)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
            selectinload(FinancialRecord.document),
        )
        .where(FinancialRecord.id == record_id)
        .with_for_update()
    ).first()
    if rec is None:
        raise RecordNotFoundError("The requested financial record was not found.")

    normalized = orm_record_to_normalized(rec)
    try:
        corrected = apply_field_corrections(
            normalized,
            payload.corrections,
            reviewer_name=payload.reviewer_name,
            notes=payload.notes,
        )
        if "line_items" in payload.corrections:
            raw_items = payload.corrections["line_items"]
            if not isinstance(raw_items, list):
                raise ValueError("line_items must be a list.")
            parsed_items = [LineItem.model_validate(item) for item in raw_items]
            corrected = corrected.model_copy(update={"line_items": parsed_items})
    except ValueError as exc:
        raise ValidationAppError(f"Invalid corrected field value: {exc}") from exc

    rec.record_number = corrected.record_number
    rec.issue_date = corrected.issue_date
    rec.due_date = corrected.due_date
    rec.currency = corrected.currency
    rec.total_amount = corrected.total_amount
    rec.extraction_status = corrected.extraction_status
    rec.extraction_data = build_record_extraction_data(corrected)
    rec.updated_at = utc_now()

    if "buyer_name" in payload.corrections:
        buyer_party = get_or_create_party(db, corrected.buyer_name)
        rec.buyer_party_id = buyer_party.id if buyer_party else None
    if "seller_name" in payload.corrections:
        seller_party = get_or_create_party(db, corrected.seller_name)
        rec.seller_party_id = seller_party.id if seller_party else None

    if corrected.is_reconciliation_ready:
        open_incomplete_discs = db.scalars(
            select(Discrepancy).where(
                Discrepancy.status == "open",
                Discrepancy.related_record_id == rec.id,
                Discrepancy.discrepancy_type == "missing_document",
                Discrepancy.description.ilike("%missing required currency or amount%"),
            )
        ).all()
        now = utc_now()
        for disc in open_incomplete_discs:
            disc.status = "resolved"
            disc.resolved_at = now

    db.flush()
    sync_record_links(db)
    db.commit()
    return get_financial_record_detail(db, record_id)
