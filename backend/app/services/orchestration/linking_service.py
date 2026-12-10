"""Record linking persistence and review orchestration."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import RecordNotFoundError, ValidationAppError
from app.models import Discrepancy, FinancialRecord, TransactionLink, utc_now
from app.models.enums import LINK_RELATIONSHIP_TYPES, LINK_STATUSES
from app.services.reconciliation import InvalidMatchStateError
from app.services.record_linking import LinkingResult, suggest_record_links

from .mappers import orm_link_to_existing, orm_record_to_normalized


def sync_record_links(db: Session) -> LinkingResult:
    """Run record-linking suggestions over persisted records and persist changes idempotently."""
    records = db.scalars(
        select(FinancialRecord)
        .options(
            selectinload(FinancialRecord.buyer_party),
            selectinload(FinancialRecord.seller_party),
            selectinload(FinancialRecord.document),
        )
        .order_by(FinancialRecord.created_at.asc())
    ).all()

    if not records:
        return LinkingResult()

    existing_links = db.scalars(select(TransactionLink)).all()
    existing_by_id = {link.id: link for link in existing_links}
    existing_by_key = {
        (link.source_record_id, link.target_record_id, link.relationship_type): link
        for link in existing_links
    }

    normalized_records = [orm_record_to_normalized(rec) for rec in records]
    existing_payloads = [orm_link_to_existing(link) for link in existing_links]
    result = suggest_record_links(normalized_records, existing_links=existing_payloads)

    for candidate in result.links:
        link_row: Optional[TransactionLink] = None
        if candidate.existing_link_id is not None:
            link_row = existing_by_id.get(candidate.existing_link_id)
        if link_row is None:
            link_row = existing_by_key.get(
                (candidate.source_record_id, candidate.target_record_id, candidate.relationship_type)
            )

        if link_row is not None:
            if link_row.status in {"confirmed", "rejected"}:
                continue
            reasons = list(candidate.match_reasons)
            changed = (
                link_row.confidence_score != candidate.confidence_score
                or link_row.status != candidate.status
                or list(link_row.match_reasons or []) != reasons
            )
            if changed:
                link_row.confidence_score = candidate.confidence_score
                link_row.status = candidate.status
                link_row.match_reasons = reasons
                link_row.updated_at = utc_now()
        else:
            new_link = TransactionLink(
                source_record_id=candidate.source_record_id,
                target_record_id=candidate.target_record_id,
                relationship_type=candidate.relationship_type,
                confidence_score=candidate.confidence_score,
                status=candidate.status,
                match_reasons=list(candidate.match_reasons),
            )
            db.add(new_link)
            existing_by_key[(candidate.source_record_id, candidate.target_record_id, candidate.relationship_type)] = new_link

    # Sync linking discrepancies without touching discrepancies emitted by payment reconciliation.
    expected_keys = {
        (d.discrepancy_type, d.related_record_id, d.description)
        for d in result.discrepancies
    }
    open_linking_discrepancies = db.scalars(
        select(Discrepancy).where(
            Discrepancy.status == "open",
            Discrepancy.related_payment_id.is_(None),
            Discrepancy.discrepancy_type.in_(["missing_document", "amount_mismatch"]),
            or_(
                Discrepancy.description.ilike("%references PO%"),
                Discrepancy.description.ilike("%has no matching Purchase Order link%"),
                Discrepancy.description.ilike("%differs from PO%"),
                Discrepancy.description.ilike("%conflicts with PO%"),
            ),
        )
    ).all()

    already_open: set[tuple[str, Optional[UUID], str]] = set()
    now = utc_now()
    for disc in open_linking_discrepancies:
        key = (disc.discrepancy_type, disc.related_record_id, disc.description)
        if key in expected_keys:
            already_open.add(key)
        else:
            disc.status = "resolved"
            disc.resolved_at = now

    for d in result.discrepancies:
        key = (d.discrepancy_type, d.related_record_id, d.description)
        if key not in already_open:
            db.add(
                Discrepancy(
                    related_record_id=d.related_record_id,
                    related_payment_id=None,
                    discrepancy_type=d.discrepancy_type,
                    description=d.description,
                    severity=d.severity,
                    status="open",
                )
            )
            already_open.add(key)

    db.flush()
    return result


def list_link_suggestions(
    db: Session,
    *,
    record_id: Optional[UUID] = None,
    relationship_type: Optional[str] = None,
    status_filter: Optional[str] = None,
    refresh: bool = True,
) -> list[TransactionLink]:
    """List transaction links, optionally filtering by record, type, and status."""
    if relationship_type is not None and relationship_type not in LINK_RELATIONSHIP_TYPES:
        raise ValidationAppError(
            f"Unsupported relationship_type '{relationship_type}'. Allowed: {', '.join(LINK_RELATIONSHIP_TYPES)}."
        )
    if status_filter is not None and status_filter not in LINK_STATUSES:
        raise ValidationAppError(
            f"Unsupported status '{status_filter}'. Allowed: {', '.join(LINK_STATUSES)}."
        )

    if refresh:
        try:
            sync_record_links(db)
            db.commit()
        except IntegrityError:
            db.rollback()

    stmt = select(TransactionLink).order_by(TransactionLink.created_at.asc())
    if record_id is not None:
        stmt = stmt.where(
            or_(
                TransactionLink.source_record_id == record_id,
                TransactionLink.target_record_id == record_id,
            )
        )
    if relationship_type is not None:
        stmt = stmt.where(TransactionLink.relationship_type == relationship_type)
    if status_filter is not None:
        stmt = stmt.where(TransactionLink.status == status_filter)

    return list(db.scalars(stmt).all())


def review_transaction_link(
    db: Session,
    *,
    link_id: UUID,
    new_status: str,
    notes: Optional[str] = None,
) -> TransactionLink:
    """Confirm or reject a suggested transaction link inside a database transaction."""
    if new_status not in {"confirmed", "rejected"}:
        raise ValidationAppError("Link review status must be 'confirmed' or 'rejected'.")

    link = db.scalars(
        select(TransactionLink).where(TransactionLink.id == link_id).with_for_update()
    ).first()
    if link is None:
        raise RecordNotFoundError("The requested transaction link was not found.")

    if link.status in {"confirmed", "rejected"} and link.status != new_status:
        raise InvalidMatchStateError(
            f"Cannot transition transaction link from '{link.status}' to '{new_status}'."
        )

    if link.status != new_status:
        link.status = new_status
        link.updated_at = utc_now()
    if notes is not None:
        link.notes = notes
        link.updated_at = utc_now()

    db.commit()
    db.refresh(link)
    return link
