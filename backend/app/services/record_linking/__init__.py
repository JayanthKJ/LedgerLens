"""Record linking and party matching service package."""

from .linker import suggest_record_links
from .party_matching import normalize_party_name, parties_match, party_similarity_score
from .schemas import (
    DiscrepancySeverity,
    ExistingTransactionLink,
    LinkStatus,
    LinkingConfig,
    LinkingDiscrepancy,
    LinkingResult,
    RecordLinkCandidate,
    RelationshipType,
)

__all__ = [
    "DiscrepancySeverity",
    "ExistingTransactionLink",
    "LinkStatus",
    "LinkingConfig",
    "LinkingDiscrepancy",
    "LinkingResult",
    "RecordLinkCandidate",
    "RelationshipType",
    "normalize_party_name",
    "parties_match",
    "party_similarity_score",
    "suggest_record_links",
]
