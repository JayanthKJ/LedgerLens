"""Health and database readiness routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.core.exceptions import AppError
from app.database import check_database_connection, get_db, get_missing_schema_tables
from app.schemas.common import HealthResponse, ReadinessResponse, error_responses

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
def health_check(settings: Settings = Depends(get_app_settings)) -> HealthResponse:
    """Confirm the FastAPI service process is running."""
    return HealthResponse(status="healthy", application=settings.app_name)


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses=error_responses(503),
)
def readiness_check(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ReadinessResponse:
    """Verify PostgreSQL connectivity and required database schema tables."""
    try:
        check_database_connection(db)
        missing_tables = get_missing_schema_tables(db)
    except SQLAlchemyError as exc:
        raise AppError(
            "DATABASE_ERROR",
            "PostgreSQL database is unavailable.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    if missing_tables:
        raise AppError(
            "DATABASE_ERROR",
            "Database schema is not initialized. Run 'alembic upgrade head'.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details={"missing_tables": missing_tables},
        )

    return ReadinessResponse(
        status="ready",
        application=settings.app_name,
        database="connected",
    )
