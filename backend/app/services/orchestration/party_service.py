"""Party normalization and persistence helpers."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Party
from app.services.record_linking import normalize_party_name


def get_or_create_party(db: Session, legal_name: Optional[str]) -> Optional[Party]:
    """Find or create a normalized Party entity without fabricating identifiers."""
    if not legal_name or not legal_name.strip():
        return None

    cleaned = legal_name.strip()[:255]
    normalized = normalize_party_name(cleaned) or cleaned.upper()
    normalized = normalized[:255]

    existing = db.scalars(
        select(Party).where(Party.normalized_name == normalized).order_by(Party.created_at.asc())
    ).first()
    if existing is not None:
        return existing

    party = Party(legal_name=cleaned, normalized_name=normalized)
    db.add(party)
    db.flush()
    return party
