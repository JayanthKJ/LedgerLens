"""Response serialization, citation formatting, and standards-compliant SSE event framing."""

from __future__ import annotations

import json
from typing import Any

from app.chatbot.schemas import SourceItem


def format_sse_event(event: str, data: dict[str, Any]) -> str:
    """Serialize an SSE event terminated by a blank line (`\\n\\n`) cleanly."""
    payload = json.dumps(data, separators=(",", ":"), default=str)
    return f"event: {event}\ndata: {payload}\n\n"


def serialize_sources_list(sources: list[SourceItem]) -> list[dict[str, Any]]:
    return [src.model_dump(mode="json") for src in sources]
