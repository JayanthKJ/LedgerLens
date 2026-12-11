"""Add pgvector RAG tables, chat persistence, and optional document organization scope.

Revision ID: 20261212_0005
Revises: 20261211_0004
Create Date: 2026-12-12
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261212_0005"
down_revision: Union[str, Sequence[str], None] = "20261211_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb_type():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    from app.chatbot.models import DEFAULT_VECTOR_DIMENSION, PgVector

    # Enable pgvector extension idempotently for semantic vector search.
    op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))

    # Add nullable tenant scope column to existing documents table without breaking MVP inserts.
    op.add_column("documents", sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=True))
    op.create_index(op.f("ix_documents_organization_id"), "documents", ["organization_id"], unique=False)

    op.create_table(
        "chat_conversations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_conversations")),
    )
    op.create_index(op.f("ix_chat_conversations_user_id"), "chat_conversations", ["user_id"], unique=False)
    op.create_index(
        op.f("ix_chat_conversations_organization_id"), "chat_conversations", ["organization_id"], unique=False
    )
    op.create_index(
        "ix_chat_conversations_org_user_updated",
        "chat_conversations",
        ["organization_id", "user_id", "updated_at"],
        unique=False,
    )
    op.create_index("ix_chat_conversations_deleted_at", "chat_conversations", ["deleted_at"], unique=False)

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", PgVector(DEFAULT_VECTOR_DIMENSION), nullable=False),
        sa.Column("metadata", _jsonb_type(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_document_chunks_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_chunks")),
        sa.UniqueConstraint("organization_id", "document_id", "chunk_index", name="uq_document_chunks_org_doc_idx"),
    )
    op.create_index(op.f("ix_document_chunks_organization_id"), "document_chunks", ["organization_id"], unique=False)
    op.create_index(op.f("ix_document_chunks_document_id"), "document_chunks", ["document_id"], unique=False)
    op.create_index("ix_document_chunks_org_doc", "document_chunks", ["organization_id", "document_id"], unique=False)
    op.execute(
        sa.text(
            "CREATE INDEX ix_document_chunks_embedding_hnsw ON document_chunks "
            "USING hnsw (embedding vector_cosine_ops)"
        )
    )

    op.create_table(
        "chat_document_index_states",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("index_job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("chunks_count", sa.Integer(), nullable=False),
        sa.Column("content_checksum", sa.String(length=64), nullable=True),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_dimension", sa.Integer(), nullable=True),
        sa.Column("last_indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('not_indexed', 'queued', 'processing', 'indexed', 'failed')",
            name=op.f("ck_chat_document_index_states_knowledge_index_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_chat_document_index_states_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_document_index_states")),
        sa.UniqueConstraint("document_id", "organization_id", name="uq_chat_doc_index_doc_org"),
    )
    op.create_index(
        op.f("ix_chat_document_index_states_document_id"),
        "chat_document_index_states",
        ["document_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chat_document_index_states_organization_id"),
        "chat_document_index_states",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_chat_doc_index_org_status",
        "chat_document_index_states",
        ["organization_id", "status"],
        unique=False,
    )

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("metadata", _jsonb_type(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("role IN ('user', 'assistant')", name=op.f("ck_chat_messages_chat_message_role_valid")),
        sa.CheckConstraint(
            "status IN ('complete', 'streaming', 'failed')",
            name=op.f("ck_chat_messages_chat_message_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["chat_conversations.id"],
            name=op.f("fk_chat_messages_conversation_id_chat_conversations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
    )
    op.create_index(op.f("ix_chat_messages_conversation_id"), "chat_messages", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_chat_messages_created_at"), "chat_messages", ["created_at"], unique=False)
    op.create_index("ix_chat_messages_conv_created", "chat_messages", ["conversation_id", "created_at"], unique=False)

    op.create_table(
        "chat_message_sources",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("message_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("source_id", sa.String(length=120), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("chunk_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("relevance_score", sa.Float(), nullable=True),
        sa.CheckConstraint(
            "source_type IN ('invoice', 'payment', 'reconciliation', 'customer', 'forecast', 'document')",
            name=op.f("ck_chat_message_sources_chat_source_type_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["document_chunks.id"],
            name=op.f("fk_chat_message_sources_chunk_id_document_chunks"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_chat_message_sources_document_id_documents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["chat_messages.id"],
            name=op.f("fk_chat_message_sources_message_id_chat_messages"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_message_sources")),
    )
    op.create_index("ix_chat_message_sources_message_id", "chat_message_sources", ["message_id"], unique=False)

    op.create_table(
        "chat_feedback",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("message_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("rating", sa.String(length=20), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "rating IN ('positive', 'negative')",
            name=op.f("ck_chat_feedback_chat_feedback_rating_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["chat_messages.id"],
            name=op.f("fk_chat_feedback_message_id_chat_messages"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_feedback")),
        sa.UniqueConstraint("message_id", "user_id", name="uq_chat_feedback_message_user"),
    )
    op.create_index(op.f("ix_chat_feedback_message_id"), "chat_feedback", ["message_id"], unique=False)
    op.create_index(op.f("ix_chat_feedback_user_id"), "chat_feedback", ["user_id"], unique=False)
    op.create_index("ix_chat_feedback_created_at", "chat_feedback", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_chat_feedback_created_at", table_name="chat_feedback")
    op.drop_index(op.f("ix_chat_feedback_user_id"), table_name="chat_feedback")
    op.drop_index(op.f("ix_chat_feedback_message_id"), table_name="chat_feedback")
    op.drop_table("chat_feedback")

    op.drop_index("ix_chat_message_sources_message_id", table_name="chat_message_sources")
    op.drop_table("chat_message_sources")

    op.drop_index("ix_chat_messages_conv_created", table_name="chat_messages")
    op.drop_index(op.f("ix_chat_messages_created_at"), table_name="chat_messages")
    op.drop_index(op.f("ix_chat_messages_conversation_id"), table_name="chat_messages")
    op.drop_table("chat_messages")

    op.drop_index("ix_chat_doc_index_org_status", table_name="chat_document_index_states")
    op.drop_index(op.f("ix_chat_document_index_states_organization_id"), table_name="chat_document_index_states")
    op.drop_index(op.f("ix_chat_document_index_states_document_id"), table_name="chat_document_index_states")
    op.drop_table("chat_document_index_states")

    op.execute(sa.text("DROP INDEX IF EXISTS ix_document_chunks_embedding_hnsw"))
    op.drop_index("ix_document_chunks_org_doc", table_name="document_chunks")
    op.drop_index(op.f("ix_document_chunks_document_id"), table_name="document_chunks")
    op.drop_index(op.f("ix_document_chunks_organization_id"), table_name="document_chunks")
    op.drop_table("document_chunks")

    op.drop_index("ix_chat_conversations_deleted_at", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_org_user_updated", table_name="chat_conversations")
    op.drop_index(op.f("ix_chat_conversations_organization_id"), table_name="chat_conversations")
    op.drop_index(op.f("ix_chat_conversations_user_id"), table_name="chat_conversations")
    op.drop_table("chat_conversations")

    op.drop_index(op.f("ix_documents_organization_id"), table_name="documents")
    op.drop_column("documents", "organization_id")
