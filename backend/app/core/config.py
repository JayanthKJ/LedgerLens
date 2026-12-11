"""Application settings loaded from environment variables and `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


_PLACEHOLDER_API_KEYS = frozenset({"", "replace_me", "your_api_key_here"})


def normalize_database_url(raw_url: str) -> str:
    """Normalize PostgreSQL URLs to SQLAlchemy's psycopg v3 dialect."""
    cleaned = raw_url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    return cleaned


class Settings(BaseSettings):
    """Centralized FastAPI backend configuration."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "LedgerLens"
    app_version: str = "1.0.0-mvp"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://user:password@localhost:5432/ledgerlens"
    db_echo: bool = False

    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-3.5-flash-lite"

    upload_dir: Path = REPO_ROOT / "uploads"
    max_upload_size_mb: int = Field(default=15, ge=1, le=200)

    frontend_url: str = "http://localhost:5173"
    cors_origins: str = ""

    auto_confirm_exact_reference: bool = True

    classification_confidence_threshold: float = Field(default=0.75, ge=0.0, le=1.0)
    classification_ambiguity_margin: float = Field(default=0.15, ge=0.0, le=1.0)
    classification_min_extraction_confidence: float = Field(default=0.50, ge=0.0, le=1.0)
    classification_ocr_confidence_threshold: float = Field(default=0.60, ge=0.0, le=1.0)

    @field_validator("upload_dir", mode="before")
    @classmethod
    def _resolve_upload_dir(cls, value: str | Path) -> Path:
        path = Path(value)
        if not path.is_absolute():
            return (REPO_ROOT / path).resolve()
        return path.resolve()

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def _normalize_empty_api_key(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if cleaned.lower() in _PLACEHOLDER_API_KEYS:
            return None
        return cleaned

    @property
    def sqlalchemy_database_url(self) -> str:
        """Return normalized SQLAlchemy connection string."""
        return normalize_database_url(self.database_url)

    @property
    def max_upload_size_bytes(self) -> int:
        """Maximum accepted upload size in bytes."""
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def allowed_cors_origins(self) -> list[str]:
        """Compute explicit allowed CORS origins without unsafe wildcards."""
        origins: list[str] = []
        candidates = [self.frontend_url]
        if self.cors_origins:
            candidates.extend(self.cors_origins.split(","))

        for origin in candidates:
            cleaned = origin.strip().rstrip("/")
            if cleaned and cleaned != "*" and cleaned not in origins:
                origins.append(cleaned)

        if self.app_env.lower() == "development" and "http://localhost:5173" in origins:
            if "http://127.0.0.1:5173" not in origins:
                origins.append("http://127.0.0.1:5173")

        return origins

    @property
    def is_development(self) -> bool:
        """True when running in local development mode."""
        return self.app_env.lower() in {"development", "dev", "local", "test"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
