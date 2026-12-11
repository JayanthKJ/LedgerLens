"""Frozen conversation and message Pydantic request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from .source_schema import SourceItem

MessageRole = Literal["user", "assistant"]
MessageStatus = Literal["complete", "streaming", "failed"]


class CreateConversationRequest(BaseModel):
    """Request for POST /api/v1/chat/conversations."""

    title: str = Field(default="New Conversation", min_length=1, max_length=255)

    @field_validator("title", mode="before")
    @classmethod
    def _clean_title(cls, value: Optional[str]) -> str:
        if value is None:
            return "New Conversation"
        cleaned = str(value).strip()
        return cleaned or "New Conversation"


class RenameConversationRequest(BaseModel):
    """Request for PATCH /api/v1/chat/conversations/{conversation_id}."""

    title: str = Field(min_length=1, max_length=255)

    @field_validator("title", mode="before")
    @classmethod
    def _require_non_empty(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Conversation title must be a non-empty string.")
        return value.strip()


class ConversationResponse(BaseModel):
    """Response for POST / GET / PATCH conversation metadata."""

    conversation_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationListItem(BaseModel):
    """Item in GET /api/v1/chat/conversations."""

    conversation_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    last_message_preview: Optional[str] = None


class ConversationListResponse(BaseModel):
    """Cursor-paginated response for GET /api/v1/chat/conversations."""

    items: list[ConversationListItem] = Field(default_factory=list)
    next_cursor: Optional[str] = None


class DeleteConversationResponse(BaseModel):
    """Response for DELETE /api/v1/chat/conversations/{conversation_id}."""

    conversation_id: UUID
    deleted: bool


class MessageItem(BaseModel):
    """Frozen message schema for GET /conversations/{id}/messages."""

    message_id: UUID
    conversation_id: UUID
    role: MessageRole
    content: str
    created_at: datetime
    status: MessageStatus
    sources: list[SourceItem] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageListResponse(BaseModel):
    """Cursor-paginated response for GET /conversations/{id}/messages."""

    items: list[MessageItem] = Field(default_factory=list)
    next_cursor: Optional[str] = None


class SendMessageRequest(BaseModel):
    """Request for POST /conversations/{id}/messages and /messages/stream."""

    message: str = Field(min_length=1, max_length=20000)
    include_sources: bool = True

    @field_validator("message", mode="before")
    @classmethod
    def _clean_message(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Message cannot be empty.")
        return value.strip()


class UserMessageSummary(BaseModel):
    """Frozen user_message shape returned inside SendMessageResponse."""

    message_id: UUID
    role: Literal["user"] = "user"
    content: str
    created_at: datetime


class AssistantMessageSummary(BaseModel):
    """Frozen assistant_message shape returned inside SendMessageResponse."""

    message_id: UUID
    role: Literal["assistant"] = "assistant"
    content: str
    created_at: datetime
    status: MessageStatus
    sources: list[SourceItem] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SendMessageResponse(BaseModel):
    """Frozen response for POST /api/v1/chat/conversations/{conversation_id}/messages."""

    user_message: UserMessageSummary
    assistant_message: AssistantMessageSummary
