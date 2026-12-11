"""SQLAlchemy ORM models for persistent chatbot conversations, feedback, and pgvector RAG chunks."""

from __future__ import annotations

from datetime import datetime
import math
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import UserDefinedType

from app.database.base import Base
from app.models.enums import sql_in_clause
from app.models.models import JSONB_VARIANT, utc_now

CHAT_MESSAGE_ROLES: tuple[str, ...] = ("user", "assistant")
CHAT_MESSAGE_STATUSES: tuple[str, ...] = ("complete", "streaming", "failed")
CHAT_FEEDBACK_RATINGS: tuple[str, ...] = ("positive", "negative")
CHAT_SOURCE_TYPES: tuple[str, ...] = (
    "invoice",
    "payment",
    "reconciliation",
    "customer",
    "forecast",
    "document",
)
KNOWLEDGE_INDEX_STATUSES: tuple[str, ...] = (
    "not_indexed",
    "queued",
    "processing",
    "indexed",
    "failed",
)

DEFAULT_VECTOR_DIMENSION = 768


def format_pgvector_literal(values: list[float]) -> str:
    """Validate finite floats and encode into pgvector literal syntax."""
    encoded: list[str] = []
    for v in values:
        fv = float(v)
        if not math.isfinite(fv):
            raise ValueError("Embedding vector contains non-finite value.")
        encoded.append(f"{fv:.8f}")
    return "[" + ",".join(encoded) + "]"


class PgVector(UserDefinedType[list[float]]):
    """Portable SQLAlchemy UserDefinedType mapping Python float lists to PostgreSQL `vector(dim)`."""

    cache_ok = True

    def __init__(self, dim: int = DEFAULT_VECTOR_DIMENSION) -> None:
        self.dim = dim

    def get_col_spec(self, **_kw: Any) -> str:
        return f"vector({self.dim})"

    def bind_processor(self, _dialect: Any):
        def process(value: Any) -> Optional[str]:
            if value is None:
                return None
            if isinstance(value, str):
                return value
            return format_pgvector_literal(list(value))

        return process

    def result_processor(self, _dialect: Any, _coltype: Any):
        def process(value: Any) -> Optional[list[float]]:
            if value is None:
                return None
            if isinstance(value, list):
                return [float(x) for x in value]
            if isinstance(value, str):
                trimmed = value.strip()
                if trimmed.startswith("[") and trimmed.endswith("]"):
                    inner = trimmed[1:-1].strip()
                    if not inner:
                        return []
                    return [float(part) for part in inner.split(",")]
            return [float(x) for x in value]

        return process


class ChatConversation(Base):
    """Organization- and user-scoped persistent chat session."""

    __tablename__ = "chat_conversations"
    __table_args__ = (
        Index("ix_chat_conversations_org_user_updated", "organization_id", "user_id", "updated_at"),
        Index("ix_chat_conversations_deleted_at", "deleted_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="New Conversation")
    summary_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now()
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at",
    )


class ChatMessage(Base):
    """Individual user or assistant turn stored inside a conversation."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint(sql_in_clause("role", CHAT_MESSAGE_ROLES), name="chat_message_role_valid"),
        CheckConstraint(sql_in_clause("status", CHAT_MESSAGE_STATUSES), name="chat_message_status_valid"),
        Index("ix_chat_messages_conv_created", "conversation_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("chat_conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="complete")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB_VARIANT, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now(), index=True
    )

    conversation: Mapped["ChatConversation"] = relationship(back_populates="messages")
    sources: Mapped[list["ChatMessageSource"]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan",
    )
    feedback_items: Mapped[list["ChatFeedback"]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan",
    )


class ChatMessageSource(Base):
    """Traceable financial record or pgvector document chunk citation linked to an assistant message."""

    __tablename__ = "chat_message_sources"
    __table_args__ = (
        CheckConstraint(sql_in_clause("source_type", CHAT_SOURCE_TYPES), name="chat_source_type_valid"),
        Index("ix_chat_message_sources_message_id", "message_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    message_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_id: Mapped[str] = mapped_column(String(120), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    document_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    chunk_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_chunks.id", ondelete="SET NULL"), nullable=True
    )
    excerpt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    relevance_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    message: Mapped["ChatMessage"] = relationship(back_populates="sources")


class ChatFeedback(Base):
    """User thumbs-up / thumbs-down evaluation on an assistant message."""

    __tablename__ = "chat_feedback"
    __table_args__ = (
        CheckConstraint(sql_in_clause("rating", CHAT_FEEDBACK_RATINGS), name="chat_feedback_rating_valid"),
        UniqueConstraint("message_id", "user_id", name="uq_chat_feedback_message_user"),
        Index("ix_chat_feedback_created_at", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    message_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    rating: Mapped[str] = mapped_column(String(20), nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )

    message: Mapped["ChatMessage"] = relationship(back_populates="feedback_items")


class ChatDocumentIndexState(Base):
    """Tracks per-organization RAG ingestion lifecycle for extracted LedgerLens documents."""

    __tablename__ = "chat_document_index_states"
    __table_args__ = (
        CheckConstraint(
            sql_in_clause("status", KNOWLEDGE_INDEX_STATUSES),
            name="knowledge_index_status_valid",
        ),
        UniqueConstraint("document_id", "organization_id", name="uq_chat_doc_index_doc_org"),
        Index("ix_chat_doc_index_org_status", "organization_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    index_job_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_indexed")
    chunks_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_checksum: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    embedding_model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    embedding_dimension: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_indexed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now, server_default=func.now()
    )


class DocumentChunk(Base):
    """Pgvector-backed semantic chunk extracted from an existing LedgerLens document."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("organization_id", "document_id", "chunk_index", name="uq_document_chunks_org_doc_idx"),
        Index("ix_document_chunks_org_doc", "organization_id", "document_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(PgVector(DEFAULT_VECTOR_DIMENSION), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB_VARIANT, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, server_default=func.now()
    )
