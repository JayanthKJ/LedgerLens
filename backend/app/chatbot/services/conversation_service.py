"""Service layer for persistent conversation management, history, sources, and feedback."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.chatbot.models import ChatMessageSource
from app.chatbot.repositories import chat_repository
from app.chatbot.schemas import (
    ConversationListItem,
    ConversationListResponse,
    ConversationResponse,
    DeleteConversationResponse,
    FeedbackRequest,
    FeedbackResponse,
    MessageItem,
    MessageListResponse,
    MessageSourcesResponse,
    SourceItem,
)
from app.chatbot.security.auth import ChatPrincipal


def serialize_source(row: ChatMessageSource) -> SourceItem:
    return SourceItem(
        source_id=row.source_id,
        source_type=row.source_type,  # type: ignore[arg-type]
        label=row.label,
        document_id=row.document_id,
        chunk_id=row.chunk_id,
        excerpt=row.excerpt,
        relevance_score=row.relevance_score,
    )


def create_conversation_service(
    db: Session,
    *,
    principal: ChatPrincipal,
    title: str,
) -> ConversationResponse:
    conv = chat_repository.create_conversation(db, principal=principal, title=title)
    return ConversationResponse(
        conversation_id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def list_conversations_service(
    db: Session,
    *,
    principal: ChatPrincipal,
    limit: int = 20,
    cursor: Optional[str] = None,
) -> ConversationListResponse:
    rows, next_cursor = chat_repository.list_conversations(
        db,
        principal=principal,
        limit=limit,
        cursor=cursor,
    )
    return ConversationListResponse(
        items=[
            ConversationListItem(
                conversation_id=conv.id,
                title=conv.title,
                created_at=conv.created_at,
                updated_at=conv.updated_at,
                last_message_preview=preview,
            )
            for conv, preview in rows
        ],
        next_cursor=next_cursor,
    )


def get_conversation_service(
    db: Session,
    *,
    conversation_id: UUID,
    principal: ChatPrincipal,
) -> ConversationResponse:
    conv = chat_repository.get_owned_conversation(
        db, conversation_id=conversation_id, principal=principal
    )
    return ConversationResponse(
        conversation_id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def rename_conversation_service(
    db: Session,
    *,
    conversation_id: UUID,
    principal: ChatPrincipal,
    title: str,
) -> ConversationResponse:
    conv = chat_repository.get_owned_conversation(
        db, conversation_id=conversation_id, principal=principal
    )
    updated = chat_repository.rename_conversation(db, conversation=conv, title=title)
    return ConversationResponse(
        conversation_id=updated.id,
        title=updated.title,
        created_at=updated.created_at,
        updated_at=updated.updated_at,
    )


def delete_conversation_service(
    db: Session,
    *,
    conversation_id: UUID,
    principal: ChatPrincipal,
) -> DeleteConversationResponse:
    conv = chat_repository.get_owned_conversation(
        db, conversation_id=conversation_id, principal=principal
    )
    chat_repository.soft_delete_conversation(db, conversation=conv)
    return DeleteConversationResponse(conversation_id=conversation_id, deleted=True)


def list_messages_service(
    db: Session,
    *,
    conversation_id: UUID,
    principal: ChatPrincipal,
    limit: int = 50,
    cursor: Optional[str] = None,
) -> MessageListResponse:
    chat_repository.get_owned_conversation(
        db, conversation_id=conversation_id, principal=principal
    )
    rows, next_cursor = chat_repository.list_messages(
        db, conversation_id=conversation_id, limit=limit, cursor=cursor
    )
    return MessageListResponse(
        items=[
            MessageItem(
                message_id=msg.id,
                conversation_id=msg.conversation_id,
                role=msg.role,  # type: ignore[arg-type]
                content=msg.content,
                created_at=msg.created_at,
                status=msg.status,  # type: ignore[arg-type]
                sources=[serialize_source(s) for s in msg.sources],
                metadata=dict(msg.metadata_json or {}),
            )
            for msg in rows
        ],
        next_cursor=next_cursor,
    )


def get_message_sources_service(
    db: Session,
    *,
    message_id: UUID,
    principal: ChatPrincipal,
) -> MessageSourcesResponse:
    msg = chat_repository.get_owned_message(db, message_id=message_id, principal=principal)
    return MessageSourcesResponse(
        message_id=msg.id,
        sources=[serialize_source(s) for s in msg.sources],
    )


def submit_feedback_service(
    db: Session,
    *,
    message_id: UUID,
    principal: ChatPrincipal,
    payload: FeedbackRequest,
) -> FeedbackResponse:
    msg = chat_repository.get_owned_message(db, message_id=message_id, principal=principal)
    fb = chat_repository.upsert_feedback(
        db,
        message=msg,
        principal=principal,
        rating=payload.rating,
        comment=payload.comment,
    )
    return FeedbackResponse(
        feedback_id=fb.id,
        message_id=fb.message_id,
        rating=fb.rating,  # type: ignore[arg-type]
        created_at=fb.created_at,
    )
