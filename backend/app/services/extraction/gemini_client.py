"""Gemini structured-output client wrapper with retry/backoff and offline mock support."""

from __future__ import annotations

from dataclasses import dataclass
import os
import time
from typing import Any, Callable, Optional, Protocol

from pydantic import BaseModel

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})
_PLACEHOLDER_API_KEYS = frozenset({"", "replace_me", "your_api_key_here"})


class GeminiExtractionError(Exception):
    """Safe error raised when Gemini extraction fails."""

    def __init__(self, message: str, *, code: str = "PROCESSING_FAILED", retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class StructuredLLMClient(Protocol):
    """Protocol for structured JSON extraction clients (live Gemini or offline mock)."""

    model_name: str

    def extract_structured(
        self,
        *,
        prompt: str,
        response_schema: type[BaseModel],
        system_instruction: str,
    ) -> str:
        """Return a JSON string conforming to response_schema."""
        ...


def _load_dotenv_files() -> None:
    """Load repo-root / backend `.env` into process env without overriding existing vars."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return

    here = os.path.abspath(os.path.dirname(__file__))
    # .../backend/app/services/extraction -> repo root is parents[4]
    backend_dir = os.path.abspath(os.path.join(here, "..", "..", "..", ".."))
    repo_root = os.path.abspath(os.path.join(backend_dir, ".."))
    for candidate in (os.path.join(repo_root, ".env"), os.path.join(backend_dir, ".env")):
        if os.path.isfile(candidate):
            load_dotenv(candidate, override=False)


@dataclass(frozen=True)
class GeminiConfig:
    """Configuration for Gemini API structured extraction."""

    api_key: Optional[str] = None
    model: str = DEFAULT_GEMINI_MODEL
    max_retries: int = 3
    base_backoff_seconds: float = 1.0
    max_backoff_seconds: float = 16.0
    temperature: float = 0.0

    @classmethod
    def from_env(cls) -> "GeminiConfig":
        _load_dotenv_files()
        raw_key = (os.getenv("GEMINI_API_KEY") or "").strip()
        resolved_key = None if raw_key.lower() in _PLACEHOLDER_API_KEYS else raw_key
        return cls(
            api_key=resolved_key,
            model=(os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL,
        )


def _is_retryable_exception(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    if isinstance(code, int) and code in RETRYABLE_STATUS_CODES:
        return True
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int) and status_code in RETRYABLE_STATUS_CODES:
        return True
    msg = str(exc).upper()
    return any(
        marker in msg
        for marker in ("429", "502", "503", "504", "RESOURCE_EXHAUSTED", "UNAVAILABLE", "TIMED OUT", "TIMEOUT")
    )


class GeminiStructuredClient:
    """Google GenAI SDK wrapper using Interactions API with 429/503 exponential backoff."""

    def __init__(
        self,
        *,
        config: Optional[GeminiConfig] = None,
        sdk_client: Optional[Any] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config or GeminiConfig.from_env()
        self.model_name = self.config.model
        self._sdk_client = sdk_client
        self._sleep_fn = sleep_fn

    def _get_client(self) -> Any:
        if self._sdk_client is not None:
            return self._sdk_client
        if not self.config.api_key:
            raise GeminiExtractionError(
                "GEMINI_API_KEY is not configured.",
                code="PROCESSING_FAILED",
                retryable=False,
            )
        from google import genai

        self._sdk_client = genai.Client(api_key=self.config.api_key)
        return self._sdk_client

    def _call_once(
        self,
        *,
        prompt: str,
        response_schema: type[BaseModel],
        system_instruction: str,
    ) -> str:
        client = self._get_client()
        json_schema = response_schema.model_json_schema()

        if hasattr(client, "interactions"):
            interaction = client.interactions.create(
                model=self.config.model,
                input=prompt,
                system_instruction=system_instruction,
                store=False,
                generation_config={"temperature": self.config.temperature},
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": json_schema,
                },
            )
            if getattr(interaction, "status", None) == "failed":
                raise GeminiExtractionError(
                    "Gemini interaction failed to complete extraction.",
                    code="PROCESSING_FAILED",
                    retryable=False,
                )
            output_text = getattr(interaction, "output_text", None)
            if not output_text:
                raise GeminiExtractionError(
                    "Gemini interaction returned empty output.",
                    code="PROCESSING_FAILED",
                    retryable=False,
                )
            return str(output_text)

        # Compatibility fallback if an injected client implements classic models.generate_content.
        from google.genai import types

        response = client.models.generate_content(
            model=self.config.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=self.config.temperature,
                response_mime_type="application/json",
                response_json_schema=json_schema,
            ),
        )
        text = getattr(response, "text", None)
        if not text:
            raise GeminiExtractionError(
                "Gemini model returned empty response.",
                code="PROCESSING_FAILED",
                retryable=False,
            )
        return str(text)

    def extract_structured(
        self,
        *,
        prompt: str,
        response_schema: type[BaseModel],
        system_instruction: str,
    ) -> str:
        last_error: Optional[Exception] = None
        for attempt in range(self.config.max_retries + 1):
            try:
                return self._call_once(
                    prompt=prompt,
                    response_schema=response_schema,
                    system_instruction=system_instruction,
                )
            except GeminiExtractionError:
                raise
            except Exception as exc:
                last_error = exc
                retryable = _is_retryable_exception(exc)
                if not retryable or attempt >= self.config.max_retries:
                    raise GeminiExtractionError(
                        "Gemini extraction request failed.",
                        code="PROCESSING_FAILED",
                        retryable=retryable,
                    ) from exc
                delay = min(
                    self.config.base_backoff_seconds * (2**attempt),
                    self.config.max_backoff_seconds,
                )
                self._sleep_fn(delay)

        raise GeminiExtractionError(
            "Gemini extraction exhausted retries.",
            code="PROCESSING_FAILED",
            retryable=True,
        ) from last_error


class MockGeminiClient:
    """Deterministic offline LLM client for unit tests and local development."""

    def __init__(
        self,
        handler: Callable[[str, type[BaseModel], str], str] | str,
        *,
        model_name: str = "mock-gemini",
    ) -> None:
        self._handler = handler
        self.model_name = model_name
        self.calls: list[dict[str, Any]] = []

    def extract_structured(
        self,
        *,
        prompt: str,
        response_schema: type[BaseModel],
        system_instruction: str,
    ) -> str:
        self.calls.append(
            {
                "prompt": prompt,
                "schema": response_schema.__name__,
                "system_instruction": system_instruction,
            }
        )
        if callable(self._handler):
            return self._handler(prompt, response_schema, system_instruction)
        return self._handler
