"""Dedicated Gemini LLM chat service using google-genai with streaming, tool validation, and safe errors."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
import logging
import time
from typing import Any, Optional, Protocol

from app.chatbot.config import ChatbotSettings
from app.services.extraction.gemini_client import _is_retryable_exception

logger = logging.getLogger(__name__)


class ChatbotUpstreamError(Exception):
    """Safe domain error raised when Gemini chat or embedding generation fails."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "UPSTREAM_UNAVAILABLE",
        status_code: int = 502,
        retryable: bool = True,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class ChatGenerationResult:
    """Normalized Gemini chat generation output."""

    text: str
    model: str
    tool_calls_executed: list[str] = field(default_factory=list)


class ChatLLMClient(Protocol):
    """Protocol implemented by live GeminiChatService and MockChatLLMService."""

    model_name: str

    def generate_response(
        self,
        *,
        prompt: str,
        system_instruction: str,
        history: Optional[list[dict[str, str]]] = None,
        tool_declarations: Optional[list[Any]] = None,
        tool_executor: Optional[Callable[[str, dict[str, Any]], dict[str, Any]]] = None,
    ) -> ChatGenerationResult:
        """Generate a synchronous grounded assistant response."""
        ...

    def stream_response(
        self,
        *,
        prompt: str,
        system_instruction: str,
        history: Optional[list[dict[str, str]]] = None,
    ) -> Iterator[str]:
        """Yield incremental text chunks from the assistant."""
        ...


def _is_timeout_error(exc: Exception) -> bool:
    msg = str(exc).upper()
    return any(tok in msg for tok in ("TIMEOUT", "TIMED OUT", "DEADLINE_EXCEEDED"))


def _is_rate_limit_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    status_code = getattr(exc, "status_code", None)
    if code == 429 or status_code == 429:
        return True
    msg = str(exc).upper()
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg or "QUOTA" in msg


def _map_sdk_exception(exc: Exception) -> ChatbotUpstreamError:
    if isinstance(exc, ChatbotUpstreamError):
        return exc
    if _is_timeout_error(exc):
        return ChatbotUpstreamError(
            "The AI assistant timed out waiting for a response. Please try again.",
            code="UPSTREAM_TIMEOUT",
            status_code=504,
            retryable=True,
        )
    if _is_rate_limit_error(exc):
        return ChatbotUpstreamError(
            "AI provider rate limit exceeded. Please wait briefly and try again.",
            code="RATE_LIMITED",
            status_code=429,
            retryable=True,
        )
    return ChatbotUpstreamError(
        "The AI assistant is temporarily unavailable.",
        code="UPSTREAM_UNAVAILABLE",
        status_code=503,
        retryable=_is_retryable_exception(exc),
    )


def _build_genai_contents(
    *,
    prompt: str,
    history: Optional[list[dict[str, str]]],
) -> list[dict[str, Any]]:
    contents: list[dict[str, Any]] = []
    for turn in history or []:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = str(turn.get("content") or "").strip()
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})
    contents.append({"role": "user", "parts": [{"text": prompt}]})
    return contents


class GeminiChatService:
    """Official google-genai SDK wrapper for LedgerLens chat completions and SSE streaming."""

    def __init__(
        self,
        *,
        settings: ChatbotSettings,
        sdk_client: Optional[Any] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self.model_name = settings.gemini_chat_model
        self._sdk_client = sdk_client
        self._sleep_fn = sleep_fn

    def _get_client(self) -> Any:
        if self._sdk_client is not None:
            return self._sdk_client
        if not self.settings.gemini_api_key:
            raise ChatbotUpstreamError(
                "Gemini API credentials are not configured.",
                code="UPSTREAM_UNAVAILABLE",
                status_code=503,
                retryable=False,
            )
        from google import genai
        from google.genai import types

        timeout_ms = int(self.settings.gemini_timeout_seconds * 1000)
        self._sdk_client = genai.Client(
            api_key=self.settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        return self._sdk_client

    def generate_response(
        self,
        *,
        prompt: str,
        system_instruction: str,
        history: Optional[list[dict[str, str]]] = None,
        tool_declarations: Optional[list[Any]] = None,
        tool_executor: Optional[Callable[[str, dict[str, Any]], dict[str, Any]]] = None,
    ) -> ChatGenerationResult:
        from google.genai import types

        client = self._get_client()
        contents = _build_genai_contents(prompt=prompt, history=history)
        config_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "temperature": self.settings.gemini_chat_temperature,
        }
        if tool_declarations and tool_executor is not None:
            config_kwargs["tools"] = tool_declarations

        config = types.GenerateContentConfig(**config_kwargs)
        executed_tools: list[str] = []

        for round_idx in range(3):
            response = self._call_with_retry(
                lambda: client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=config,
                )
            )

            function_calls = getattr(response, "function_calls", None) or []
            if function_calls and tool_executor is not None and round_idx < 2:
                model_content = response.candidates[0].content if getattr(response, "candidates", None) else None
                if model_content is not None:
                    contents.append(model_content)
                tool_parts = []
                for fc in function_calls:
                    name = getattr(fc, "name", "")
                    args = dict(getattr(fc, "args", None) or {})
                    result_payload = tool_executor(name, args)
                    executed_tools.append(name)
                    tool_parts.append(
                        types.Part.from_function_response(name=name, response=result_payload)
                    )
                contents.append(types.Content(role="user", parts=tool_parts))
                continue

            text = getattr(response, "text", None)
            if not text or not str(text).strip():
                raise ChatbotUpstreamError(
                    "The AI assistant returned an empty response.",
                    code="UPSTREAM_UNAVAILABLE",
                    status_code=502,
                    retryable=True,
                )
            return ChatGenerationResult(
                text=str(text).strip(),
                model=self.model_name,
                tool_calls_executed=executed_tools,
            )

        raise ChatbotUpstreamError(
            "The AI assistant exceeded allowed tool-calling rounds without a final answer.",
            code="UPSTREAM_UNAVAILABLE",
            status_code=502,
            retryable=True,
        )

    def stream_response(
        self,
        *,
        prompt: str,
        system_instruction: str,
        history: Optional[list[dict[str, str]]] = None,
    ) -> Iterator[str]:
        from google.genai import types

        client = self._get_client()
        contents = _build_genai_contents(prompt=prompt, history=history)
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=self.settings.gemini_chat_temperature,
        )

        try:
            stream = client.models.generate_content_stream(
                model=self.model_name,
                contents=contents,
                config=config,
            )
            emitted_any = False
            for chunk in stream:
                piece = getattr(chunk, "text", None)
                if piece:
                    emitted_any = True
                    yield str(piece)
            if not emitted_any:
                raise ChatbotUpstreamError(
                    "The AI assistant stream produced no output.",
                    code="UPSTREAM_UNAVAILABLE",
                    status_code=502,
                    retryable=True,
                )
        except ChatbotUpstreamError:
            raise
        except Exception as exc:
            logger.warning("Gemini stream failure (%s)", exc.__class__.__name__)
            raise _map_sdk_exception(exc) from exc

    def _call_with_retry(self, fn: Callable[[], Any]) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(self.settings.gemini_max_retries + 1):
            try:
                return fn()
            except Exception as exc:
                last_exc = exc
                mapped = _map_sdk_exception(exc)
                if not mapped.retryable or attempt >= self.settings.gemini_max_retries:
                    logger.warning("Gemini chat call failed (%s)", exc.__class__.__name__)
                    raise mapped from exc
                self._sleep_fn(min(1.0 * (2**attempt), 8.0))
        assert last_exc is not None
        raise _map_sdk_exception(last_exc)


class MockChatLLMService:
    """Deterministic offline LLM client for automated chatbot and SSE streaming tests."""

    def __init__(
        self,
        handler: Callable[[str, str, Optional[list[dict[str, str]]]], str] | str = "Mock grounded financial response.",
        *,
        model_name: str = "mock-gemini-chat",
        chunk_size: int = 24,
    ) -> None:
        self._handler = handler
        self.model_name = model_name
        self.chunk_size = max(1, chunk_size)
        self.calls: list[dict[str, Any]] = []

    def generate_response(
        self,
        *,
        prompt: str,
        system_instruction: str,
        history: Optional[list[dict[str, str]]] = None,
        tool_declarations: Optional[list[Any]] = None,
        tool_executor: Optional[Callable[[str, dict[str, Any]], dict[str, Any]]] = None,
    ) -> ChatGenerationResult:
        self.calls.append(
            {
                "prompt": prompt,
                "system_instruction": system_instruction,
                "history_len": len(history or []),
                "tool_count": len(tool_declarations or []),
            }
        )
        raw = (
            self._handler(prompt, system_instruction, history)
            if callable(self._handler)
            else self._handler
        )
        if not raw or not str(raw).strip():
            raise ChatbotUpstreamError(
                "The AI assistant returned an empty response.",
                code="UPSTREAM_UNAVAILABLE",
                status_code=502,
            )
        return ChatGenerationResult(text=str(raw).strip(), model=self.model_name)

    def stream_response(
        self,
        *,
        prompt: str,
        system_instruction: str,
        history: Optional[list[dict[str, str]]] = None,
    ) -> Iterator[str]:
        result = self.generate_response(
            prompt=prompt,
            system_instruction=system_instruction,
            history=history,
        )
        text = result.text
        for idx in range(0, len(text), self.chunk_size):
            yield text[idx : idx + self.chunk_size]
