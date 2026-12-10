"""Pydantic schemas for record-linking endpoints."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

from .records import TransactionLinkItem


class LinkSuggestionsResponse(BaseModel):
    """Response for GET /api/v1/links/suggestions."""

    links: list[TransactionLinkItem]


class LinkReviewRequest(BaseModel):
    """Request for PATCH /api/v1/links/{link_id}."""

    status: Literal["confirmed", "rejected"]
    notes: Optional[str] = None
