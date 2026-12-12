"""Centralized configuration for the LedgerLens AI chatbot, Gemini chat/embeddings, and RAG."""

from __future__ import annotations

from functools import lru_cache
from typing import Optional
from uuid import UUID

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import BACKEND_DIR, REPO_ROOT, _PLACEHOLDER_API_KEYS


class ChatbotSettings(BaseSettings):
    """Independent settings for chatbot LLM, embeddings, RAG chunking, auth, and guardrails."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    gemini_api_key: Optional[str] = None
    gemini_chat_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    # Matryoshka dimensionality supported by gemini-embedding-001 and <= 2000 for pgvector HNSW.
    gemini_embedding_dimension: int = Field(default=768, ge=64, le=2000)
    gemini_chat_temperature: float = Field(default=0.1, ge=0.0, le=1.0)
    gemini_timeout_seconds: float = Field(default=30.0, gt=1.0, le=180.0)
    gemini_max_retries: int = Field(default=2, ge=0, le=6)

    # RAG chunking & retrieval defaults (token-approximated cleanly and configurable).
    rag_chunk_size_tokens: int = Field(default=600, ge=100, le=2000)
    rag_chunk_overlap_tokens: int = Field(default=80, ge=0, le=400)
    rag_top_k: int = Field(default=5, ge=1, le=20)
    rag_min_relevance_score: float = Field(default=0.35, ge=-1.0, le=1.0)
    rag_auto_index_on_extraction: bool = True

    # Controlled history window sent to Gemini (prevents unbounded context growth).
    chat_history_window_messages: int = Field(default=10, ge=2, le=50)
    chat_max_message_chars: int = Field(default=4000, ge=100, le=20000)
    chat_max_request_bytes: int = Field(default=65536, ge=1024, le=1048576)

    # Bearer token signature secret (HS256) compatible with core auth or test tokens.
    chat_auth_secret: str = "dev-insecure-change-me-in-production"
    chat_token_ttl_seconds: int = Field(default=86400, ge=300, le=604800)
    # When False, documents without an explicit organization_id are blocked in multi-tenant checks.
    # Set True only for single-tenant MVP demos where legacy documents have organization_id IS NULL.
    chat_allow_unscoped_mvp_documents: bool = False
    chat_default_organization_id: Optional[UUID] = None

    # Rate limiting (per authenticated user/organization window).
    chat_rate_limit_requests: int = Field(default=30, ge=1, le=1000)
    chat_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def _clean_api_key(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = str(value).strip()
        if cleaned.lower() in _PLACEHOLDER_API_KEYS:
            return None
        return cleaned

    @field_validator("gemini_chat_model", "gemini_embedding_model", mode="before")
    @classmethod
    def _clean_model_name(cls, value: Optional[str]) -> str:
        if not value or not str(value).strip():
            raise ValueError("Model name cannot be empty.")
        return str(value).strip()


@lru_cache(maxsize=1)
def get_chatbot_settings() -> ChatbotSettings:
    """Return cached chatbot configuration loaded from `.env` and environment."""
    return ChatbotSettings()
