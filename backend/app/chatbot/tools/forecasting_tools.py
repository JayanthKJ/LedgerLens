"""Forecasting integration adapter connecting to Phase 2 forecasting if installed."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional, Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.chatbot.schemas import SourceItem


class ForecastingProvider(Protocol):
    """Contract implemented by a future LedgerLens Phase 2 forecasting service."""

    def get_collection_forecast(
        self,
        db: Session,
        *,
        organization_id: UUID,
        horizon_days: int,
        as_of: date,
    ) -> dict[str, Any]:
        """Return structured expected collections, timing, confidence, and baseline metadata."""
        ...


_REGISTERED_FORECAST_PROVIDER: Optional[ForecastingProvider] = None


def register_forecasting_provider(provider: Optional[ForecastingProvider]) -> None:
    """Register or clear a Phase 2 forecasting provider cleanly (useful for future integration & tests)."""
    global _REGISTERED_FORECAST_PROVIDER
    _REGISTERED_FORECAST_PROVIDER = provider


def get_forecasting_provider() -> Optional[ForecastingProvider]:
    """Discover a registered or installed Phase 2 forecasting provider without fabricating one."""
    if _REGISTERED_FORECAST_PROVIDER is not None:
        return _REGISTERED_FORECAST_PROVIDER
    try:
        import importlib

        mod = importlib.import_module("app.services.forecasting")
        if hasattr(mod, "get_collection_forecast"):
            return mod  # type: ignore[return-value]
    except ImportError:
        return None
    return None


def get_collection_forecast(
    db: Session,
    *,
    organization_id: UUID,
    horizon_days: int = 30,
    as_of: Optional[date] = None,
) -> tuple[dict[str, Any], list[SourceItem]]:
    """Retrieve Phase 2 collection forecast for 7/30/60 days, or honestly report unavailability."""
    as_of_date = as_of or datetime.now(timezone.utc).date()
    bounded_horizon = max(1, min(int(horizon_days), 365))

    provider = get_forecasting_provider()
    if provider is None:
        return (
            {
                "available": False,
                "as_of_date": as_of_date.isoformat(),
                "requested_horizon_days": bounded_horizon,
                "supported_horizons": [7, 30, 60],
                "reason": (
                    "Phase 2 predictive receivables forecasting engine (backend/app/services/forecasting/) "
                    "is not implemented in this LedgerLens build."
                ),
                "note": (
                    "Do not extrapolate or invent predicted collection amounts. "
                    "Use actual confirmed_outstanding and pending_review totals from structured tools."
                ),
            },
            [],
        )

    forecast_payload = provider.get_collection_forecast(
        db,
        organization_id=organization_id,
        horizon_days=bounded_horizon,
        as_of=as_of_date,
    )
    citations = [
        SourceItem(
            source_id=f"forecast-{as_of_date.isoformat()}-{bounded_horizon}d",
            source_type="forecast",
            label=f"Receivables Collection Forecast ({bounded_horizon}d as of {as_of_date.isoformat()})",
            document_id=None,
            chunk_id=None,
            excerpt=str(forecast_payload.get("summary", f"Baseline={forecast_payload.get('model_version', 'Phase2')}")),
            relevance_score=1.0,
        )
    ]
    return {"available": True, **forecast_payload}, citations
