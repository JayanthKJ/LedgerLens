"""Dedicated Gemini embedding service and deterministic offline mock embedder."""

from __future__ import annotations

from collections.abc import Callable
import hashlib
import logging
import math
import re
import time
from typing import Any, Optional, Protocol

from app.chatbot.config import ChatbotSettings
from app.chatbot.services.gemini_service import ChatbotUpstreamError, _map_sdk_exception

logger = logging.getLogger(__name__)


class EmbeddingClient(Protocol):
    """Protocol implemented by GeminiEmbeddingService and DeterministicMockEmbedder."""

    model_name: str
    dimension: int

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: str = "RETRIEVAL_DOCUMENT",
    ) -> list[list[float]]:
        """Generate normalized dense vectors for document chunks."""
        ...

    def embed_query(self, query: str) -> list[float]:
        """Generate a single embedding vector for a user retrieval query."""
        ...


class GeminiEmbeddingService:
    """Google GenAI embedding wrapper enforcing configured MRL dimensionality."""

    def __init__(
        self,
        *,
        settings: ChatbotSettings,
        sdk_client: Optional[Any] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        batch_size: int = 32,
    ) -> None:
        self.settings = settings
        self.model_name = settings.gemini_embedding_model
        self.dimension = settings.gemini_embedding_dimension
        self._sdk_client = sdk_client
        self._sleep_fn = sleep_fn
        self._batch_size = max(1, batch_size)

    def _get_client(self) -> Any:
        if self._sdk_client is not None:
            return self._sdk_client
        if not self.settings.gemini_api_key:
            raise ChatbotUpstreamError(
                "Gemini API credentials are not configured for embeddings.",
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

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: str = "RETRIEVAL_DOCUMENT",
    ) -> list[list[float]]:
        if not texts:
            return []

        from google.genai import types

        client = self._get_client()
        vectors: list[list[float]] = []

        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            cfg = types.EmbedContentConfig(
                output_dimensionality=self.dimension,
                task_type=task_type,
            )
            response = self._call_with_retry(
                lambda b=batch, c=cfg: client.models.embed_content(
                    model=self.model_name,
                    contents=b,
                    config=c,
                )
            )
            embeddings = getattr(response, "embeddings", None) or []
            if len(embeddings) != len(batch):
                raise ChatbotUpstreamError(
                    "Embedding provider returned an unexpected vector count.",
                    code="UPSTREAM_UNAVAILABLE",
                    status_code=502,
                    retryable=True,
                )
            for emb in embeddings:
                values = [float(v) for v in (getattr(emb, "values", None) or [])]
                if len(values) != self.dimension:
                    raise ChatbotUpstreamError(
                        f"Embedding dimension mismatch: expected {self.dimension}, received {len(values)}.",
                        code="UPSTREAM_UNAVAILABLE",
                        status_code=502,
                        retryable=False,
                    )
                norm = math.sqrt(sum(v * v for v in values))
                if norm > 0.0:
                    values = [v / norm for v in values]
                vectors.append(values)

        return vectors

    def embed_query(self, query: str) -> list[float]:
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Query text cannot be empty.")
        return self.embed_texts([cleaned], task_type="RETRIEVAL_QUERY")[0]

    def _call_with_retry(self, fn: Callable[[], Any]) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(self.settings.gemini_max_retries + 1):
            try:
                return fn()
            except Exception as exc:
                last_exc = exc
                mapped = _map_sdk_exception(exc)
                if not mapped.retryable or attempt >= self.settings.gemini_max_retries:
                    logger.warning("Gemini embedding call failed (%s)", exc.__class__.__name__)
                    raise mapped from exc
                self._sleep_fn(min(1.0 * (2**attempt), 8.0))
        assert last_exc is not None
        raise _map_sdk_exception(last_exc)


class DeterministicMockEmbedder:
    """Offline hashed BoW embedder producing cosine-meaningful unit vectors of exact dimension."""

    def __init__(
        self,
        *,
        dimension: int = 768,
        model_name: str = "mock-gemini-embedding-001",
    ) -> None:
        self.dimension = dimension
        self.model_name = model_name
        self.calls: list[tuple[str, int]] = []

    def _encode(self, text: str) -> list[float]:
        vec = [0.0] * self.dimension
        tokens = re.findall(r"[a-z0-9]+", text.lower())
        if not tokens:
            vec[0] = 1.0
            return vec

        for idx, token in enumerate(tokens):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            slot = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[slot] += sign
            if idx + 1 < len(tokens):
                bigram = f"{token}_{tokens[idx + 1]}"
                bdigest = hashlib.sha256(bigram.encode("utf-8")).digest()
                bslot = int.from_bytes(bdigest[:4], "big") % self.dimension
                bsign = 1.0 if bdigest[4] % 2 == 0 else -1.0
                vec[bslot] += 0.5 * bsign

        norm = math.sqrt(sum(v * v for v in vec))
        if norm <= 0.0:
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]

    def embed_texts(
        self,
        texts: list[str],
        *,
        task_type: str = "RETRIEVAL_DOCUMENT",
    ) -> list[list[float]]:
        self.calls.append((task_type, len(texts)))
        return [self._encode(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query], task_type="RETRIEVAL_QUERY")[0]
