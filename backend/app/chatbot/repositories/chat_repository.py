"""PostgreSQL repository for persistent chat conversations, messages, sources, feedback, and metrics."""

from __future__ import annotations

import base64
from datetime import datetime, time, timezone
import json
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.chatbot.models import ChatConversation, ChatFeedback, ChatMessage, ChatMessageSource
from app.chatbot.schemas import SourceItem
from app.chatbot.security.auth import ChatPrincipal
from app.chatbot.security.permissions import assert_conversation_accessible
from app.core.exceptions import RecordNotFoundError, ValidationAppError
from app.models import utc_now


def encode_cursor(ts: datetime, item_id: UUID) -> str:
    payload = json.dumps({"ts": ts.isoformat(), "id": str(item_id)}, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        return datetime.fromisoformat(str(data["ts"])), UUID(str(data["id"]))
    except Exception as exc:
        raise ValidationAppError("Invalid pagination cursor.") from exc


def create_conversation(
    db: Session,
    *,
    principal: ChatPrincipal,
    title: str,
) -> ChatConversation:
    conv = ChatConversation(
        user_id=principal.user_id,
        organization_id=principal.organization_id,
        title=title,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def get_owned_conversation(
    db: Session,
    *,
    conversation_id: UUID,
    principal: ChatPrincipal,
) -> ChatConversation:
    conv = db.scalars(
        select(ChatConversation).where(
            ChatConversation.id == conversation_id,
            ChatConversation.deleted_at.is_(None),
        )
    ).first()
    if conv is None:
        raise RecordNotFoundError("The requested conversation was not found.")
    assert_conversation_accessible(conv, principal=principal)
    return conv


def list_conversations(
    db: Session,
    *,
    principal: ChatPrincipal,
    limit: int = 20,
    cursor: Optional[str] = None,
) -> tuple[list[tuple[ChatConversation, Optional[str]]], Optional[str]]:
    stmt = (
        select(ChatConversation)
        .where(
            ChatConversation.organization_id == principal.organization_id,
            ChatConversation.user_id == principal.user_id,
            ChatConversation.deleted_at.is_(None),
        )
        .order_by(ChatConversation.updated_at.desc(), ChatConversation.id.desc())
    )
    if cursor:
        cursor_ts, cursor_id = decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                ChatConversation.updated_at < cursor_ts,
                and_(ChatConversation.updated_at == cursor_ts, ChatConversation.id < cursor_id),
            )
        )

    rows = list(db.scalars(stmt.limit(limit + 1)).all())
    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = encode_cursor(page[-1].updated_at, page[-1].id) if has_more and page else None

    result: list[tuple[ChatConversation, Optional[str]]] = []
    for conv in page:
        last_msg = db.scalars(
            select(ChatMessage.content)
            .where(ChatMessage.conversation_id == conv.id)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(1)
        ).first()
        preview = (last_msg[:120] + "...") if last_msg and len(last_msg) > 120 else last_msg
        result.append((conv, preview))

    return result, next_cursor


def rename_conversation(
    db: Session,
    *,
    conversation: ChatConversation,
    title: str,
) -> ChatConversation:
    conversation.title = title
    conversation.updated_at = utc_now()
    db.commit()
    db.refresh(conversation)
    return conversation


def soft_delete_conversation(
    db: Session,
    *,
    conversation: ChatConversation,
) -> ChatConversation:
    now = utc_now()
    conversation.deleted_at = now
    conversation.updated_at = now
    db.commit()
    return conversation


def list_messages(
    db: Session,
    *,
    conversation_id: UUID,
    limit: int = 50,
    cursor: Optional[str] = None,
) -> tuple[list[ChatMessage], Optional[str]]:
    stmt = (
        select(ChatMessage)
        .options(selectinload(ChatMessage.sources))
        .where(ChatMessage.conversation_id == conversation_id)
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
    )
    if cursor:
        cursor_ts, cursor_id = decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                ChatMessage.created_at > cursor_ts,
                and_(ChatMessage.created_at == cursor_ts, ChatMessage.id > cursor_id),
            )
        )
    rows = list(db.scalars(stmt.limit(limit + 1)).all())
    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = encode_cursor(page[-1].created_at, page[-1].id) if has_more and page else None
    return page, next_cursor


def get_recent_window_messages(
    db: Session,
    *,
    conversation_id: UUID,
    limit: int,
    exclude_message_ids: Optional[set[UUID]] = None,
) -> list[dict[str, str]]:
    rows = list(
        db.scalars(
            select(ChatMessage)
            .where(
                ChatMessage.conversation_id == conversation_id,
                ChatMessage.status == "complete",
            )
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(limit + len(exclude_message_ids or ()))
        ).all()
    )
    filtered = [m for m in rows if m.id not in (exclude_message_ids or set())][:limit]
    filtered.reverse()
    return [{"role": m.role, "content": m.content} for m in filtered]


def create_message(
    db: Session,
    *,
    conversation: ChatConversation,
    role: str,
    content: str,
    status: str = "complete",
    metadata: Optional[dict[str, Any]] = None,
    sources: Optional[list[SourceItem]] = None,
) -> ChatMessage:
    now = utc_now()
    msg = ChatMessage(
        conversation_id=conversation.id,
        role=role,
        content=content,
        status=status,
        metadata_json=dict(metadata or {}),
        created_at=now,
    )
    db.add(msg)
    db.flush()

    for src in sources or []:
        db.add(
            ChatMessageSource(
                message_id=msg.id,
                source_type=src.source_type,
                source_id=src.source_id,
                label=src.label,
                document_id=src.document_id,
                chunk_id=src.chunk_id,
                excerpt=src.excerpt,
                relevance_score=src.relevance_score,
            )
        )

    conversation.updated_at = now
    db.flush()
    return msg


def finalize_assistant_message(
    db: Session,
    *,
    message_id: UUID,
    content: str,
    status: str,
    metadata: Optional[dict[str, Any]] = None,
    sources: Optional[list[SourceItem]] = None,
) -> ChatMessage:
    msg = db.scalars(
        select(ChatMessage)
        .options(selectinload(ChatMessage.sources), selectinload(ChatMessage.conversation))
        .where(ChatMessage.id == message_id)
    ).first()
    if msg is None:
        raise RecordNotFoundError("Assistant message not found.")

    msg.content = content
    msg.status = status
    msg.metadata_json = dict(metadata or {})
    if msg.conversation is not None:
        msg.conversation.updated_at = utc_now()

    for src in sources or []:
        db.add(
            ChatMessageSource(
                message_id=msg.id,
                source_type=src.source_type,
                source_id=src.source_id,
                label=src.label,
                document_id=src.document_id,
                chunk_id=src.chunk_id,
                excerpt=src.excerpt,
                relevance_score=src.relevance_score,
            )
        )

    db.commit()
    db.refresh(msg)
    return msg


def get_owned_message(
    db: Session,
    *,
    message_id: UUID,
    principal: ChatPrincipal,
) -> ChatMessage:
    msg = db.scalars(
        select(ChatMessage)
        .options(
            selectinload(ChatMessage.conversation),
            selectinload(ChatMessage.sources),
        )
        .where(ChatMessage.id == message_id)
    ).first()
    if msg is None or msg.conversation is None or msg.conversation.deleted_at is not None:
        raise RecordNotFoundError("The requested message was not found.")
    assert_conversation_accessible(msg.conversation, principal=principal)
    return msg


def upsert_feedback(
    db: Session,
    *,
    message: ChatMessage,
    principal: ChatPrincipal,
    rating: str,
    comment: Optional[str],
) -> ChatFeedback:
    if message.role != "assistant":
        raise ValidationAppError("Feedback can only be submitted for assistant messages.")

    existing = db.scalars(
        select(ChatFeedback).where(
            ChatFeedback.message_id == message.id,
            ChatFeedback.user_id == principal.user_id,
        )
    ).first()
    if existing is not None:
        existing.rating = rating
        existing.comment = comment
        db.commit()
        db.refresh(existing)
        return existing

    fb = ChatFeedback(
        message_id=message.id,
        user_id=principal.user_id,
        rating=rating,
        comment=comment,
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return fb


def get_admin_metrics(
    db: Session,
    *,
    organization_id: UUID,
    from_date_str: str,
    to_date_str: str,
) -> dict[str, Any]:
    try:
        from_d = datetime.strptime(from_date_str, "%Y-%m-%d").date()
        to_d = datetime.strptime(to_date_str, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationAppError("Query parameters 'from' and 'to' must use YYYY-MM-DD format.") from exc
    if to_d < from_d:
        raise ValidationAppError("'to' date must be on or after 'from' date.")

    start_dt = datetime.combine(from_d, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(to_d, time.max, tzinfo=timezone.utc)

    conversations_count = int(
        db.scalar(
            select(func.count(ChatConversation.id)).where(
                ChatConversation.organization_id == organization_id,
                ChatConversation.deleted_at.is_(None),
                ChatConversation.created_at >= start_dt,
                ChatConversation.created_at <= end_dt,
            )
        )
        or 0
    )

    msg_rows = db.scalars(
        select(ChatMessage)
        .join(ChatConversation, ChatMessage.conversation_id == ChatConversation.id)
        .where(
            ChatConversation.organization_id == organization_id,
            ChatMessage.created_at >= start_dt,
            ChatMessage.created_at <= end_dt,
        )
    ).all()

    user_count = 0
    assistant_count = 0
    failed_count = 0
    intent_breakdown: dict[str, int] = {}

    for m in msg_rows:
        if m.role == "user":
            user_count += 1
        elif m.role == "assistant":
            assistant_count += 1
            if m.status == "failed":
                failed_count += 1
            intent = str((m.metadata_json or {}).get("intent") or "unknown")
            intent_breakdown[intent] = intent_breakdown.get(intent, 0) + 1

    fb_rows = db.execute(
        select(ChatFeedback.rating, func.count(ChatFeedback.id))
        .join(ChatMessage, ChatFeedback.message_id == ChatMessage.id)
        .join(ChatConversation, ChatMessage.conversation_id == ChatConversation.id)
        .where(
            ChatConversation.organization_id == organization_id,
            ChatFeedback.created_at >= start_dt,
            ChatFeedback.created_at <= end_dt,
        )
        .group_by(ChatFeedback.rating)
    ).all()
    fb_counts = {str(r): int(c) for r, c in fb_rows}

    return {
        "organization_id": organization_id,
        "from_date": from_date_str,
        "to_date": to_date_str,
        "conversations_count": conversations_count,
        "user_messages_count": user_count,
        "assistant_messages_count": assistant_count,
        "failed_messages_count": failed_count,
        "positive_feedback_count": fb_counts.get("positive", 0),
        "negative_feedback_count": fb_counts.get("negative", 0),
        "intent_breakdown": intent_breakdown,
    }
