"""Party name normalization and RapidFuzz matching utilities."""

from __future__ import annotations

import re
from typing import Optional

from rapidfuzz import fuzz

_LEGAL_SUFFIXES = frozenset(
    {
        "PVT",
        "PRIVATE",
        "LTD",
        "LIMITED",
        "LLP",
        "INC",
        "INCORPORATED",
        "CORP",
        "CORPORATION",
        "CO",
        "COMPANY",
        "PLC",
        "LLC",
        "GMBH",
    }
)

_ABBREVIATIONS = {
    "MFG": "MANUFACTURING",
    "MFR": "MANUFACTURING",
    "IND": "INDUSTRIES",
    "TECH": "TECHNOLOGIES",
    "SVCS": "SERVICES",
    "SVC": "SERVICE",
    "INTL": "INTERNATIONAL",
    "ENT": "ENTERPRISES",
    "SYS": "SYSTEMS",
    "COMP": "COMPONENTS",
    "ASSOC": "ASSOCIATES",
}


def normalize_party_name(name: Optional[str], *, expand_abbreviations: bool = True) -> str:
    """Normalize a company/party name by stripping punctuation and legal entity suffixes."""
    if not name:
        return ""
    cleaned = re.sub(r"[^A-Za-z0-9\s]", " ", name.upper())
    tokens = [tok for tok in cleaned.split() if tok and tok not in _LEGAL_SUFFIXES]
    if expand_abbreviations:
        tokens = [_ABBREVIATIONS.get(tok, tok) for tok in tokens]
    return " ".join(tokens)


def party_similarity_score(name_a: Optional[str], name_b: Optional[str]) -> float:
    """Return a 0-100 similarity score between two party names using RapidFuzz."""
    norm_a = normalize_party_name(name_a)
    norm_b = normalize_party_name(name_b)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 100.0

    # Combine token_sort_ratio and token_set_ratio while penalizing subset-only matches
    # when extra unrelated tokens exist.
    sort_score = float(fuzz.token_sort_ratio(norm_a, norm_b))
    set_score = float(fuzz.token_set_ratio(norm_a, norm_b))

    tokens_a = norm_a.split()
    tokens_b = norm_b.split()
    # If one is a strict token prefix/abbreviation of the other (e.g., "XYZ COMPONENTS" vs "XYZ COMPONENTS"),
    # sort_score already handles it; if one drops trailing descriptors ("ABC" vs "ABC MANUFACTURING"),
    # use weighted blend.
    if set(tokens_a).issubset(set(tokens_b)) or set(tokens_b).issubset(set(tokens_a)):
        return round(0.5 * sort_score + 0.5 * set_score, 2)
    return round(sort_score, 2)


def parties_match(
    name_a: Optional[str],
    name_b: Optional[str],
    *,
    threshold: float = 80.0,
) -> tuple[bool, float]:
    """Check if two party names are compatible at or above the configured threshold."""
    score = party_similarity_score(name_a, name_b)
    return score >= threshold, score
