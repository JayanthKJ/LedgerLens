"""Pydantic schemas for record-link suggestions and configuration."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

RelationshipType = Literal["po_to_invoice", "po_to_grn", "invoice_to_delivery"]
LinkStatus = Literal["suggested", "pending_review", "confirmed", "rejected"]
DiscrepancySeverity = Literal["low", "medium", "high"]


class LinkingConfig(BaseModel):
    """Configurable thresholds for record linking."""

    party_similarity_threshold: float = Field(default=80.0, ge=0.0, le=100.0)
    suggested_confidence_threshold: Decimal = Field(default=Decimal("0.7500"), ge=Decimal("0"), le=Decimal("1"))
    min_candidate_confidence: Decimal = Field(default=Decimal("0.5000"), ge=Decimal("0"), le=Decimal("1"))


class ExistingTransactionLink(BaseModel):
    """Representation of an already-persisted transaction_links row for idempotent reruns."""

    id: UUID
    source_record_id: UUID
    target_record_id: UUID
    relationship_type: RelationshipType
    status: LinkStatus


class RecordLinkCandidate(BaseModel):
    """Candidate or updated link matching DATA_SCHEMA.md transaction_links."""

    existing_link_id: Optional[UUID] = None
    source_record_id: UUID
    target_record_id: UUID
    relationship_type: RelationshipType
    confidence_score: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    status: LinkStatus
    match_reasons: list[str] = Field(default_factory=list)


class LinkingDiscrepancy(BaseModel):
    """Discrepancy identified during record linking (e.g. missing_document, amount_mismatch)."""

    related_record_id: Optional[UUID] = None
    discrepancy_type: Literal["missing_document", "amount_mismatch", "ambiguous_relationship"]
    description: str
    severity: DiscrepancySeverity = "medium"


class LinkingResult(BaseModel):
    """Output of suggest_record_links()."""

    links: list[RecordLinkCandidate] = Field(default_factory=list)
    discrepancies: list[LinkingDiscrepancy] = Field(default_factory=list)
    links_created: int = 0
    links_updated: int = 0
