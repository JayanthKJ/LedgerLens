"""Frozen REST and SSE routes for AI Financial Assistant conversations, messages, sources, and feedback."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_db_session_factory
from app.chatbot.api.dependencies import (
    enforce_chat_rate_limit,
    get_chat_embedding_client,
    get_chat_llm_client,
    get_chatbot_app_settings,
    get_current_chat_principal,
)
from app.chatbot.config import ChatbotSettings
from app.chatbot.schemas import (
    ConversationListResponse,
    ConversationResponse,
    CreateConversationRequest,
    DeleteConversationResponse,
    FeedbackRequest,
    FeedbackResponse,
    MessageListResponse,
    MessageSourcesResponse,
    RenameConversationRequest,
    SendMessageRequest,
    SendMessageResponse,
)
from app.chatbot.security.auth import ChatPrincipal
from app.chatbot.services import (
    create_conversation_service,
    delete_conversation_service,
    get_conversation_service,
    get_message_sources_service,
    list_conversations_service,
    list_messages_service,
    prepare_and_stream_chat_message,
    rename_conversation_service,
    send_chat_message,
    submit_feedback_service,
)
from app.chatbot.services.embedding_service import EmbeddingClient
from app.chatbot.services.gemini_service import ChatLLMClient
from app.database import get_db

router = APIRouter(prefix="/chat", tags=["AI Chatbot"])


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(
    payload: Optional[CreateConversationRequest] = Body(default=None),
    principal: ChatPrincipal = Depends(enforce_chat_rate_limit),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Create a persistent organization- and user-scoped chat conversation."""
    req = payload or CreateConversationRequest()
    return create_conversation_service(db, principal=principal, title=req.title)


@router.get("/conversations", response_model=ConversationListResponse)
def list_conversations(
    limit: int = Query(default=20, ge=1, le=100),
    cursor: Optional[str] = Query(default=None),
    principal: ChatPrincipal = Depends(get_current_chat_principal),
    db: Session = Depends(get_db),
) -> ConversationListResponse:
    """List caller's non-deleted conversations with opaque cursor pagination."""
    return list_conversations_service(db, principal=principal, limit=limit, cursor=cursor)


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: UUID,
    principal: ChatPrincipal = Depends(get_current_chat_principal),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Retrieve metadata for an owned conversation."""
    return get_conversation_service(db, conversation_id=conversation_id, principal=principal)


@router.patch("/conversations/{conversation_id}", response_model=ConversationResponse)
def rename_conversation(
    conversation_id: UUID,
    payload: RenameConversationRequest,
    principal: ChatPrincipal = Depends(enforce_chat_rate_limit),
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Rename an owned conversation."""
    return rename_conversation_service(
        db,
        conversation_id=conversation_id,
        principal=principal,
        title=payload.title,
    )


@router.delete("/conversations/{conversation_id}", response_model=DeleteConversationResponse)
def delete_conversation(
    conversation_id: UUID,
    principal: ChatPrincipal = Depends(enforce_chat_rate_limit),
    db: Session = Depends(get_db),
) -> DeleteConversationResponse:
    """Soft-delete an owned conversation without removing LedgerLens business records."""
    return delete_conversation_service(db, conversation_id=conversation_id, principal=principal)


@router.get("/conversations/{conversation_id}/messages", response_model=MessageListResponse)
def list_conversation_messages(
    conversation_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    cursor: Optional[str] = Query(default=None),
    principal: ChatPrincipal = Depends(get_current_chat_principal),
    db: Session = Depends(get_db),
) -> MessageListResponse:
    """Retrieve chronological persisted messages and source citations for a conversation."""
    return list_messages_service(
        db,
        conversation_id=conversation_id,
        principal=principal,
        limit=limit,
        cursor=cursor,
    )


@router.post("/conversations/{conversation_id}/messages", response_model=SendMessageResponse)
def send_message(
    conversation_id: UUID,
    payload: SendMessageRequest,
    principal: ChatPrincipal = Depends(enforce_chat_rate_limit),
    db: Session = Depends(get_db),
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
    llm_client: Optional[ChatLLMClient] = Depends(get_chat_llm_client),
    embedder: Optional[EmbeddingClient] = Depends(get_chat_embedding_client),
) -> SendMessageResponse:
    """Send a financial question and persist the grounded Gemini response and sources."""
    return send_chat_message(
        db,
        conversation_id=conversation_id,
        principal=principal,
        raw_message=payload.message,
        include_sources=payload.include_sources,
        settings=settings,
        llm_client=llm_client,
        embedder=embedder,
    )


@router.post("/conversations/{conversation_id}/messages/stream")
def stream_message(
    conversation_id: UUID,
    payload: SendMessageRequest,
    principal: ChatPrincipal = Depends(enforce_chat_rate_limit),
    db: Session = Depends(get_db),
    session_factory: sessionmaker[Session] = Depends(get_db_session_factory),
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
    llm_client: Optional[ChatLLMClient] = Depends(get_chat_llm_client),
    embedder: Optional[EmbeddingClient] = Depends(get_chat_embedding_client),
) -> StreamingResponse:
    """Stream grounded assistant tokens as Server-Sent Events (text/event-stream)."""
    stream_iter = prepare_and_stream_chat_message(
        db,
        session_factory=session_factory,
        conversation_id=conversation_id,
        principal=principal,
        raw_message=payload.message,
        include_sources=payload.include_sources,
        settings=settings,
        llm_client=llm_client,
        embedder=embedder,
    )
    return StreamingResponse(
        stream_iter,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/messages/{message_id}/sources", response_model=MessageSourcesResponse)
def get_message_sources(
    message_id: UUID,
    principal: ChatPrincipal = Depends(get_current_chat_principal),
    db: Session = Depends(get_db),
) -> MessageSourcesResponse:
    """Retrieve persisted source citations linked to an owned message."""
    return get_message_sources_service(db, message_id=message_id, principal=principal)


@router.post("/messages/{message_id}/feedback", response_model=FeedbackResponse)
def submit_message_feedback(
    message_id: UUID,
    payload: FeedbackRequest,
    principal: ChatPrincipal = Depends(enforce_chat_rate_limit),
    db: Session = Depends(get_db),
) -> FeedbackResponse:
    """Store user feedback (positive/negative) on an owned assistant message."""
    return submit_feedback_service(
        db,
        message_id=message_id,
        principal=principal,
        payload=payload,
    )
