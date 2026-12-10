"""Shared Pydantic API schemas and Decimal-to-JSON-number helpers."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any, Optional

from pydantic import BaseModel, PlainSerializer


def _serialize_money(value: Optional[Decimal]) -> Optional[float]:
    return float(value) if value is not None else None


def _serialize_score(value: Optional[Decimal]) -> Optional[float]:
    return float(value) if value is not None else None


MoneyNumber = Annotated[
    Decimal,
    PlainSerializer(lambda v: float(v), return_type=float, when_used="json"),
]

OptionalMoneyNumber = Annotated[
    Optional[Decimal],
    PlainSerializer(_serialize_money, return_type=Optional[float], when_used="json"),
]

ScoreNumber = Annotated[
    Optional[Decimal],
    PlainSerializer(_serialize_score, return_type=Optional[float], when_used="json"),
]


class ErrorDetail(BaseModel):
    """Standardized error detail block."""

    code: str
    message: str
    details: Any = None


class ErrorEnvelope(BaseModel):
    """Standardized API error envelope."""

    error: ErrorDetail


class HealthResponse(BaseModel):
    """Response for GET /api/v1/health."""

    status: str
    application: str


class ReadinessResponse(BaseModel):
    """Response for GET /api/v1/health/ready."""

    status: str
    application: str
    database: str
