"""Receivables cash-inflow forecasting endpoints (Phase 2.4)."""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.common import error_responses
from app.schemas.forecasting import (
    ForecastBacktestRequest,
    ForecastBucketListResponse,
    ForecastCustomerListResponse,
    ForecastEvaluationListResponse,
    ForecastInvoiceListResponse,
    ForecastMetadataResponse,
    ForecastRunCreateRequest,
    ForecastRunDetailResponse,
    ForecastRunListResponse,
)
from app.services.orchestration import (
    create_or_get_forecast_run,
    get_forecast_metadata,
    get_forecast_run,
    list_forecast_buckets,
    list_forecast_customers,
    list_forecast_evaluations,
    list_forecast_invoices,
    list_forecast_runs,
    run_and_persist_backtest,
)

router = APIRouter(prefix="/forecasting", tags=["Cash-Inflow Forecasting"])


@router.post(
    "/runs",
    response_model=ForecastRunDetailResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 422),
)
def generate_forecast_run(
    payload: ForecastRunCreateRequest,
    db: Session = Depends(get_db),
) -> ForecastRunDetailResponse:
    """Generate and persist a reproducible point-in-time receivables cash-inflow forecast run (idempotent)."""
    return create_or_get_forecast_run(db, payload)


@router.get(
    "/runs",
    response_model=ForecastRunListResponse,
    responses=error_responses(422),
)
def get_forecast_runs(
    scenario: Optional[Literal["conservative", "expected", "optimistic"]] = Query(default=None),
    snapshot_as_of: Optional[date] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ForecastRunListResponse:
    """List persisted historical receivables cash-inflow forecast runs."""
    return list_forecast_runs(
        db,
        scenario=scenario,
        snapshot_as_of=snapshot_as_of,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/runs/{run_id}",
    response_model=ForecastRunDetailResponse,
    responses=error_responses(404, 422),
)
def get_forecast_run_detail(
    run_id: UUID,
    db: Session = Depends(get_db),
) -> ForecastRunDetailResponse:
    """Retrieve a persisted forecast run with daily, weekly, and monthly currency-isolated buckets."""
    return get_forecast_run(db, run_id)


@router.get(
    "/runs/{run_id}/buckets",
    response_model=ForecastBucketListResponse,
    responses=error_responses(400, 404, 422),
)
def get_forecast_run_buckets(
    run_id: UUID,
    granularity: Optional[Literal["daily", "weekly", "monthly"]] = Query(default=None),
    currency: Optional[str] = Query(default=None, min_length=3, max_length=3),
    db: Session = Depends(get_db),
) -> ForecastBucketListResponse:
    """Retrieve time-bucketed cash-inflow projections for a forecast run."""
    return list_forecast_buckets(db, run_id=run_id, granularity=granularity, currency=currency)


@router.get(
    "/runs/{run_id}/invoices",
    response_model=ForecastInvoiceListResponse,
    responses=error_responses(400, 404, 422),
)
def get_forecast_run_invoices(
    run_id: UUID,
    eligible_only: Optional[bool] = Query(default=None),
    currency: Optional[str] = Query(default=None, min_length=3, max_length=3),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ForecastInvoiceListResponse:
    """Retrieve immutable invoice-level snapshots, exclusions, and inflow contributions for a run."""
    return list_forecast_invoices(
        db,
        run_id=run_id,
        eligible_only=eligible_only,
        currency=currency,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/runs/{run_id}/customers",
    response_model=ForecastCustomerListResponse,
    responses=error_responses(400, 404, 422),
)
def get_forecast_run_customers(
    run_id: UUID,
    currency: Optional[str] = Query(default=None, min_length=3, max_length=3),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ForecastCustomerListResponse:
    """Retrieve customer-level single-currency expected inflow summaries for a forecast run."""
    return list_forecast_customers(
        db,
        run_id=run_id,
        currency=currency,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/backtest",
    response_model=ForecastEvaluationListResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 422),
)
def trigger_forecast_backtest(
    payload: ForecastBacktestRequest,
    db: Session = Depends(get_db),
) -> ForecastEvaluationListResponse:
    """Execute point-in-time historical backtesting and persist forecast-vs-actual evaluation metrics."""
    return run_and_persist_backtest(db, payload)


@router.get(
    "/evaluations",
    response_model=ForecastEvaluationListResponse,
    responses=error_responses(400, 422),
)
def get_forecast_evaluations(
    model_name: Optional[str] = Query(default=None),
    currency: Optional[str] = Query(default=None, min_length=3, max_length=3),
    horizon_days: Optional[int] = Query(default=None, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ForecastEvaluationListResponse:
    """Retrieve persisted forecast-versus-actual evaluation records."""
    return list_forecast_evaluations(
        db,
        model_name=model_name,
        currency=currency,
        horizon_days=horizon_days,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/metadata",
    response_model=ForecastMetadataResponse,
    responses=error_responses(400, 422),
)
def read_forecast_metadata(
    snapshot_as_of: Optional[date] = Query(default=None),
    currency_filter: Optional[str] = Query(default=None, min_length=3, max_length=3),
    db: Session = Depends(get_db),
) -> ForecastMetadataResponse:
    """Inspect model metadata, data sufficiency, and exclusion summary at a valuation date."""
    return get_forecast_metadata(
        db,
        snapshot_as_of=snapshot_as_of,
        currency_filter=currency_filter,
    )
