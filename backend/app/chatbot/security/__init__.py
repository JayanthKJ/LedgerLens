"""Security, authentication, authorization, rate limiting, and sanitization helpers."""

from .auth import (
    ChatPrincipal,
    ChatUnauthorizedError,
    create_access_token,
    decode_access_token,
)
from .permissions import (
    ChatForbiddenError,
    assert_admin_principal,
    assert_conversation_accessible,
    assert_document_accessible,
)
from .rate_limit import ChatRateLimitError, SlidingWindowRateLimiter
from .sanitizer import ChatPayloadTooLargeError, validate_message_size

__all__ = [
    "ChatForbiddenError",
    "ChatPayloadTooLargeError",
    "ChatPrincipal",
    "ChatRateLimitError",
    "ChatUnauthorizedError",
    "SlidingWindowRateLimiter",
    "assert_conversation_accessible",
    "assert_document_accessible",
    "create_access_token",
    "decode_access_token",
    "validate_message_size",
]
