"""Frozen source citation, feedback, knowledge indexing, and monitoring Pydantic schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

SourceType = Literal[
    "invoice",
    "payment",
    "reconciliation",
    "customer",
    "forecast",
    "document",
]
FeedbackRating = Literal["positive", "negative"]
KnowledgeStatus = Literal[
    "not_indexed",
    "queued",
    "processing",
    "indexed",
    "failed",
]


class SourceItem(BaseModel):
    """Frozen source citation payload linking answers to records or RAG chunks."""

    source_id: str
    source_type: SourceType
    label: str
    document_id: Optional[UUID] = None
    chunk_id: Optional[UUID] = None
    excerpt: Optional[str] = None
    relevance_score: Optional[float] = None


class MessageSourcesResponse(BaseModel):
    """Response for GET /api/v1/chat/messages/{message_id}/sources."""

    message_id: UUID
    sources: list[SourceItem] = Field(default_factory=list)


class FeedbackRequest(BaseModel):
    """Request for POST /api/v1/chat/messages/{message_id}/feedback."""

    rating: FeedbackRating
    comment: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("comment", mode="before")
    @classmethod
    def _clean_comment(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None


class FeedbackResponse(BaseModel):
    """Response for POST /api/v1/chat/messages/{message_id}/feedback."""

    feedback_id: UUID
    message_id: UUID
    rating: FeedbackRating
    created_at: datetime


class IndexDocumentRequest(BaseModel):
    """Request for POST /api/v1/chat/knowledge/documents/{document_id}/index."""

    force_reindex: bool = False


class IndexDocumentResponse(BaseModel):
    """Response for POST /api/v1/chat/knowledge/documents/{document_id}/index."""

    document_id: UUID
    index_job_id: UUID
    status: KnowledgeStatus


class ReindexDocumentsRequest(BaseModel):
    """Request for POST /api/v1/chat/knowledge/reindex."""

    document_ids: list[UUID] = Field(min_length=1, max_length=100)
    force_reindex: bool = False


class ReindexDocumentsResponse(BaseModel):
    """Response for POST /api/v1/chat/knowledge/reindex."""

    job_id: UUID
    status: KnowledgeStatus
    documents_queued: int = Field(ge=0)


class DocumentIndexStatusResponse(BaseModel):
    """Response for GET /api/v1/chat/knowledge/documents/{document_id}/status."""

    document_id: UUID
    status: KnowledgeStatus
    chunks_count: int = Field(ge=0)
    last_indexed_at: Optional[datetime] = None
    error: Optional[str] = None


class DeleteDocumentIndexResponse(BaseModel):
    """Response for DELETE /api/v1/chat/knowledge/documents/{document_id}/index."""

    document_id: UUID
    index_deleted: bool


class ChatHealthResponse(BaseModel):
    """Response for GET /api/v1/chat/health."""

    status: str
    database: str
    pgvector: str
    chat_model: str
    embedding_model: str
    gemini_configured: bool


class KnowledgeStatsResponse(BaseModel):
    """Response for GET /api/v1/chat/knowledge/stats."""

    organization_id: UUID
    total_indexed_documents: int = Field(ge=0)
    queued_documents: int = Field(ge=0)
    processing_documents: int = Field(ge=0)
    failed_documents: int = Field(ge=0)
    total_chunks: int = Field(ge=0)


class AdminMetricsResponse(BaseModel):
    """Response for GET /api/v1/chat/admin/metrics."""

    organization_id: UUID
    from_date: str
    to_date: str
    conversations_count: int = Field(ge=0)
    user_messages_count: int = Field(ge=0)
    assistant_messages_count: int = Field(ge=0)
    failed_messages_count: int = Field(ge=0)
    positive_feedback_count: int = Field(ge=0)
    negative_feedback_count: int = Field(ge=0)
    intent_breakdown: dict[str, int] = Field(default_factory=dict)
