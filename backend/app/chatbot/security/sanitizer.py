"""Input validation, size guards, and prompt-injection / sensitive-data sanitization."""

from __future__ import annotations


class ChatPayloadTooLargeError(Exception):
    """Raised with HTTP 413 when request body or message exceeds allowed safety bounds."""

    def __init__(self, message: str = "Message exceeds the maximum allowed size.") -> None:
        super().__init__(message)
        self.code = "PAYLOAD_TOO_LARGE"
        self.message = message
        self.status_code = 413


def validate_message_size(message: str, *, max_chars: int) -> str:
    cleaned = message.strip()
    if len(cleaned) > max_chars:
        raise ChatPayloadTooLargeError(
            f"Message length ({len(cleaned)} chars) exceeds maximum allowed limit ({max_chars} chars)."
        )
    return cleaned
