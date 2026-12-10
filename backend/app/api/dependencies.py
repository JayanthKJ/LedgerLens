"""FastAPI route dependency providers."""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.database.session import get_session_factory
from app.services.extraction import StructuredLLMClient
from app.services.reporting import InvoiceReportRenderer, get_report_renderer


def get_app_settings() -> Settings:
    """Provide application settings."""
    return get_settings()


def get_db_session_factory() -> sessionmaker[Session]:
    """Provide SQLAlchemy session factory for background processing tasks."""
    return get_session_factory()


def get_llm_client() -> Optional[StructuredLLMClient]:
    """Provide optional LLM client override (None uses GeminiStructuredClient in production)."""
    return None


def get_pdf_report_renderer() -> InvoiceReportRenderer:
    """Provide Team Member 4 PDF renderer implementation."""
    return get_report_renderer()
