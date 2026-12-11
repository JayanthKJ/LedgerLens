"""Pydantic request and response schemas for Phase 2.4 cash-inflow forecasting endpoints."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import MoneyNumber, OptionalMoneyNumber, ScoreNumber


class ForecastRunCreateRequest(BaseModel):
    """Request payload to generate or retrieve an idempotent cash-inflow forecast run."""

    snapshot_as_of: Optional[date] = Field(
        default=None,
        description="Point-in-time valuation cutoff date (defaults to today UTC).",
    )
    horizon_days: int = Field(
        default=90,
        ge=1,
        le=365,
        description="Forecast horizon length in calendar days (1 to 365).",
    )
    scenario: Literal["conservative", "expected", "optimistic"] = Field(
        default="expected",
        description="Collection timing scenario assumption.",
    )
    currency_filter: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=3,
        description="Optional ISO-4217 3-letter currency filter (never mixes currencies).",
    )


class ForecastCurrencySummarySchema(BaseModel):
    """Currency-isolated receivables and expected cash-inflow totals."""

    currency: str
    eligible_invoice_count: int
    excluded_invoice_count: int
    total_confirmed_outstanding: MoneyNumber
    total_pending_review_amount: MoneyNumber
    expected_inflow_7d: MoneyNumber
    expected_inflow_14d: MoneyNumber
    expected_inflow_30d: MoneyNumber
    expected_inflow_60d: MoneyNumber
    expected_inflow_horizon: MoneyNumber
    implied_horizon_collection_rate: ScoreNumber


class ForecastRunSummarySchema(BaseModel):
    """Summary metadata for a persisted cash-inflow forecast run."""

    id: UUID
    idempotency_key: str
    snapshot_as_of: date
    generated_at: datetime
    horizon_days: int
    scenario: str
    model_name: str
    model_version: str
    data_sufficiency: str
    uncertainty_calibrated: bool
    eligible_invoice_count: int
    excluded_invoice_count: int
    currency_summaries: list[ForecastCurrencySummarySchema]
    model_metadata: dict[str, Any]
    assumptions: list[str]
    limitations: list[str]


class ForecastRunDetailResponse(BaseModel):
    """Detailed forecast run response with bucketed inflows and invoice exclusions summary."""

    run: ForecastRunSummarySchema
    daily_buckets: list["ForecastBucketSchema"]
    weekly_buckets: list["ForecastBucketSchema"]
    monthly_buckets: list["ForecastBucketSchema"]
    exclusion_counts: dict[str, int]
    idempotent_replay: bool = False


class ForecastRunListResponse(BaseModel):
    """Paginated list of historical forecast runs."""

    items: list[ForecastRunSummarySchema]
    total: int
    limit: int
    offset: int


class ForecastBucketSchema(BaseModel):
    """Aggregated cash inflow forecast bucket per currency."""

    id: UUID
    forecast_run_id: UUID
    granularity: Literal["daily", "weekly", "monthly"]
    currency: str
    bucket_start_date: date
    bucket_end_date: date
    bucket_label: str
    expected_inflow: MoneyNumber
    cumulative_expected_inflow: MoneyNumber
    invoice_count: int


class ForecastBucketListResponse(BaseModel):
    """Response listing bucketed cash-inflow projections for a forecast run."""

    forecast_run_id: UUID
    granularity: Optional[str] = None
    currency: Optional[str] = None
    items: list[ForecastBucketSchema]
    total: int


class ForecastInvoiceContributionSchema(BaseModel):
    """Persisted point-in-time invoice snapshot & forecast contribution."""

    id: UUID
    forecast_run_id: UUID
    invoice_record_id: UUID
    invoice_number: Optional[str] = None
    customer_party_id: Optional[UUID] = None
    customer_name: str
    snapshot_as_of: date
    currency: Optional[str] = None
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    invoice_age_days: Optional[int] = None
    days_past_due: Optional[int] = None
    is_eligible: bool
    exclusion_reason: Optional[str] = None
    original_amount: OptionalMoneyNumber = None
    net_collectible_amount: OptionalMoneyNumber = None
    confirmed_paid: MoneyNumber
    pending_payment: MoneyNumber
    confirmed_outstanding: MoneyNumber
    expected_collected_in_horizon: MoneyNumber
    cumulative_probability_horizon: ScoreNumber
    probability_source: str
    customer_prior_cleared_count: int
    partial_payment_count: int
    write_off_recovery_state: str
    adjustment_summary: dict[str, Any]
    feature_metadata: dict[str, Any]


class ForecastInvoiceListResponse(BaseModel):
    """Paginated list of invoice-level snapshots & contributions for a forecast run."""

    forecast_run_id: UUID
    items: list[ForecastInvoiceContributionSchema]
    total: int
    limit: int
    offset: int


class ForecastCustomerSummarySchema(BaseModel):
    """Customer-scoped single-currency cash-inflow summary derived from a forecast run."""

    customer_party_id: Optional[UUID] = None
    customer_name: str
    currency: str
    eligible_invoice_count: int
    total_confirmed_outstanding: MoneyNumber
    total_expected_inflow: MoneyNumber
    weighted_collection_probability: ScoreNumber
    max_customer_prior_cleared_count: int


class ForecastCustomerListResponse(BaseModel):
    """Paginated customer-level receivables forecast summaries (isolated by currency)."""

    forecast_run_id: UUID
    items: list[ForecastCustomerSummarySchema]
    total: int
    limit: int
    offset: int


class ForecastBacktestRequest(BaseModel):
    """Request payload to run and persist point-in-time cash-inflow backtesting."""

    cutoff_dates: Optional[list[date]] = Field(
        default=None,
        description="Historical cutoff dates T0 to evaluate. Defaults to T-90, T-60, T-30 from observation_cutoff.",
    )
    observation_cutoff: Optional[date] = Field(
        default=None,
        description="End date of observed confirmation history (defaults to today UTC).",
    )
    horizons: list[int] = Field(
        default_factory=lambda: [7, 14, 30, 60, 90],
        description="Horizons (days) to evaluate.",
    )
    currency_filter: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=3,
        description="Optional ISO-4217 currency filter.",
    )


class ForecastEvaluationSchema(BaseModel):
    """Persisted forecast-versus-actual backtest evaluation metric row."""

    id: UUID
    forecast_run_id: Optional[UUID] = None
    cutoff_date: date
    observation_cutoff: date
    horizon_days: int
    currency: str
    model_name: str
    evaluation_status: str
    eligible_invoice_count: int
    observed_settled_count: int
    actual_collected_amount: MoneyNumber
    forecast_expected_amount: MoneyNumber
    cash_collection_error: MoneyNumber
    mae: ScoreNumber = None
    wape: ScoreNumber = None
    brier_score: ScoreNumber = None
    interval_coverage: ScoreNumber = None
    metrics_detail: dict[str, Any]
    created_at: datetime


class ForecastEvaluationListResponse(BaseModel):
    """Paginated list of forecast-versus-actual evaluation records."""

    items: list[ForecastEvaluationSchema]
    total: int
    limit: int
    offset: int


class ForecastMetadataResponse(BaseModel):
    """Current model metadata, reused Phase 2.1 components, and ledger data sufficiency report."""

    model_name: str
    model_version: str
    scope: str
    supported_scenarios: list[str]
    supported_granularities: list[str]
    supported_horizons_backtest: list[int]
    reused_phase2_1_models: list[str]
    current_data_sufficiency: str
    current_uncertainty_calibrated: bool
    observed_cleared_history_count: int
    current_eligible_invoice_count: int
    current_excluded_invoice_count: int
    currencies_present: list[str]
    exclusion_counts: dict[str, int]
    assumptions: list[str]
    limitations: list[str]
