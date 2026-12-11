"""FastAPI dependency providers for chatbot authentication, rate limiting, and AI clients."""

from __future__ import annotations

from typing import Optional

from fastapi import Depends, Header, Request

from app.chatbot.config import ChatbotSettings, get_chatbot_settings
from app.chatbot.security.auth import ChatPrincipal, ChatUnauthorizedError, decode_access_token
from app.chatbot.security.rate_limit import SlidingWindowRateLimiter
from app.chatbot.security.sanitizer import ChatPayloadTooLargeError
from app.chatbot.services.embedding_service import EmbeddingClient
from app.chatbot.services.gemini_service import ChatLLMClient

_RATE_LIMITER: Optional[SlidingWindowRateLimiter] = None
_LIMITER_CONFIG: Optional[tuple[int, int]] = None


def get_chatbot_app_settings() -> ChatbotSettings:
    """Provide cached ChatbotSettings (overridable cleanly in FastAPI tests)."""
    return get_chatbot_settings()


def get_chat_rate_limiter(
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
) -> SlidingWindowRateLimiter:
    """Provide process-wide sliding-window rate limiter synced to settings."""
    global _RATE_LIMITER, _LIMITER_CONFIG
    desired = (settings.chat_rate_limit_requests, settings.chat_rate_limit_window_seconds)
    if _RATE_LIMITER is None or _LIMITER_CONFIG != desired:
        _RATE_LIMITER = SlidingWindowRateLimiter(
            max_requests=settings.chat_rate_limit_requests,
            window_seconds=settings.chat_rate_limit_window_seconds,
        )
        _LIMITER_CONFIG = desired
    return _RATE_LIMITER


def get_chat_llm_client() -> Optional[ChatLLMClient]:
    """Optional override for chat LLM client (None uses GeminiChatService in production)."""
    return None


def get_chat_embedding_client() -> Optional[EmbeddingClient]:
    """Optional override for embedding client (None uses GeminiEmbeddingService in production)."""
    return None


def get_current_chat_principal(
    authorization: Optional[str] = Header(default=None),
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
) -> ChatPrincipal:
    """Authenticate caller strictly via `Authorization: Bearer <access_token>`."""
    if not authorization or not authorization.strip():
        raise ChatUnauthorizedError("Missing Authorization Bearer token.")

    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise ChatUnauthorizedError("Authorization header must use Bearer token scheme.")

    return decode_access_token(parts[1].strip(), secret=settings.chat_auth_secret)


def enforce_chat_rate_limit(
    request: Request,
    principal: ChatPrincipal = Depends(get_current_chat_principal),
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
    limiter: SlidingWindowRateLimiter = Depends(get_chat_rate_limiter),
) -> ChatPrincipal:
    """Check request payload size bounds and sliding-window rate limit."""
    raw_len = request.headers.get("content-length")
    if raw_len is not None:
        try:
            if int(raw_len) > settings.chat_max_request_bytes:
                raise ChatPayloadTooLargeError("Request payload exceeds allowed byte limit.")
        except ValueError:
            pass

    limiter.check_and_record(f"{principal.organization_id}:{principal.user_id}")
    return principal
