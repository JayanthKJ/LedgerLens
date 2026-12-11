"""Database orchestration & immutable persistence for Phase 2.4 receivables cash-inflow forecasting."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from typing import Optional
from uuid import UUID

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, ValidationAppError
from app.models import (
    ForecastEvaluation,
    ForecastInvoiceSnapshot,
    ForecastRun,
    ForecastTimeBucket,
)
from app.schemas.forecasting import (
    ForecastBacktestRequest,
    ForecastBucketListResponse,
    ForecastBucketSchema,
    ForecastCurrencySummarySchema,
    ForecastCustomerListResponse,
    ForecastCustomerSummarySchema,
    ForecastEvaluationListResponse,
    ForecastEvaluationSchema,
    ForecastInvoiceContributionSchema,
    ForecastInvoiceListResponse,
    ForecastMetadataResponse,
    ForecastRunCreateRequest,
    ForecastRunDetailResponse,
    ForecastRunListResponse,
    ForecastRunSummarySchema,
)
from app.services.forecasting.inflow_backtest import run_cash_inflow_backtest
from app.services.forecasting.inflow_engine import (
    MODEL_NAME,
    MODEL_VERSION,
    _q2,
    generate_cash_inflow_forecast,
)
from app.services.forecasting.inflow_snapshot import build_point_in_time_snapshot

ZERO = Decimal("0.00")


class ForecastRunNotFoundError(AppError):
    def __init__(self, message: str = "The requested forecast run was not found.") -> None:
        super().__init__("FORECAST_RUN_NOT_FOUND", message, status_code=status.HTTP_404_NOT_FOUND)


def _normalize_currency(currency: Optional[str]) -> Optional[str]:
    if currency is None:
        return None
    cleaned = currency.strip().upper()
    if len(cleaned) != 3 or not cleaned.isalpha():
        raise ValidationAppError("currency_filter must be a 3-letter ISO-4217 currency code.")
    return cleaned


def _compute_idempotency_key(
    *,
    snapshot_as_of: date,
    horizon_days: int,
    scenario: str,
    currency_filter: Optional[str],
) -> str:
    payload = json.dumps(
        {
            "snapshot_as_of": snapshot_as_of.isoformat(),
            "horizon_days": horizon_days,
            "scenario": scenario,
            "currency_filter": currency_filter,
            "model_name": MODEL_NAME,
            "model_version": MODEL_VERSION,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _orm_run_to_summary(run: ForecastRun) -> ForecastRunSummarySchema:
    summaries = [
        ForecastCurrencySummarySchema(
            currency=s["currency"],
            eligible_invoice_count=int(s["eligible_invoice_count"]),
            excluded_invoice_count=int(s["excluded_invoice_count"]),
            total_confirmed_outstanding=Decimal(str(s["total_confirmed_outstanding"])),
            total_pending_review_amount=Decimal(str(s["total_pending_review_amount"])),
            expected_inflow_7d=Decimal(str(s["expected_inflow_7d"])),
            expected_inflow_14d=Decimal(str(s["expected_inflow_14d"])),
            expected_inflow_30d=Decimal(str(s["expected_inflow_30d"])),
            expected_inflow_60d=Decimal(str(s["expected_inflow_60d"])),
            expected_inflow_horizon=Decimal(str(s["expected_inflow_horizon"])),
            implied_horizon_collection_rate=Decimal(str(s["implied_horizon_collection_rate"])),
        )
        for s in (run.currency_summaries or [])
    ]
    return ForecastRunSummarySchema(
        id=run.id,
        idempotency_key=run.idempotency_key,
        snapshot_as_of=run.snapshot_as_of,
        generated_at=run.generated_at,
        horizon_days=run.horizon_days,
        scenario=run.scenario,
        model_name=run.model_name,
        model_version=run.model_version,
        data_sufficiency=run.data_sufficiency,
        uncertainty_calibrated=run.uncertainty_calibrated,
        eligible_invoice_count=run.eligible_invoice_count,
        excluded_invoice_count=run.excluded_invoice_count,
        currency_summaries=summaries,
        model_metadata=dict(run.model_metadata or {}),
        assumptions=list(run.assumptions or []),
        limitations=list(run.limitations or []),
    )


def _orm_bucket_to_schema(b: ForecastTimeBucket) -> ForecastBucketSchema:
    return ForecastBucketSchema(
        id=b.id,
        forecast_run_id=b.forecast_run_id,
        granularity=b.granularity,  # type: ignore[arg-type]
        currency=b.currency,
        bucket_start_date=b.bucket_start_date,
        bucket_end_date=b.bucket_end_date,
        bucket_label=b.bucket_label,
        expected_inflow=b.expected_inflow,
        cumulative_expected_inflow=b.cumulative_expected_inflow,
        invoice_count=b.invoice_count,
    )


def _orm_snapshot_to_schema(s: ForecastInvoiceSnapshot) -> ForecastInvoiceContributionSchema:
    return ForecastInvoiceContributionSchema(
        id=s.id,
        forecast_run_id=s.forecast_run_id,
        invoice_record_id=s.invoice_record_id,
        invoice_number=s.invoice_number,
        customer_party_id=s.customer_party_id,
        customer_name=s.customer_name,
        snapshot_as_of=s.snapshot_as_of,
        currency=s.currency,
        issue_date=s.issue_date,
        due_date=s.due_date,
        invoice_age_days=s.invoice_age_days,
        days_past_due=s.days_past_due,
        is_eligible=s.is_eligible,
        exclusion_reason=s.exclusion_reason,
        original_amount=s.original_amount,
        net_collectible_amount=s.net_collectible_amount,
        confirmed_paid=s.confirmed_paid,
        pending_payment=s.pending_payment,
        confirmed_outstanding=s.confirmed_outstanding,
        expected_collected_in_horizon=s.expected_collected_in_horizon,
        cumulative_probability_horizon=s.cumulative_probability_horizon,
        probability_source=s.probability_source,
        customer_prior_cleared_count=s.customer_prior_cleared_count,
        partial_payment_count=s.partial_payment_count,
        write_off_recovery_state=s.write_off_recovery_state,
        adjustment_summary=dict(s.adjustment_summary or {}),
        feature_metadata=dict(s.feature_metadata or {}),
    )


def _orm_evaluation_to_schema(e: ForecastEvaluation) -> ForecastEvaluationSchema:
    return ForecastEvaluationSchema(
        id=e.id,
        forecast_run_id=e.forecast_run_id,
        cutoff_date=e.cutoff_date,
        observation_cutoff=e.observation_cutoff,
        horizon_days=e.horizon_days,
        currency=e.currency,
        model_name=e.model_name,
        evaluation_status=e.evaluation_status,
        eligible_invoice_count=e.eligible_invoice_count,
        observed_settled_count=e.observed_settled_count,
        actual_collected_amount=e.actual_collected_amount,
        forecast_expected_amount=e.forecast_expected_amount,
        cash_collection_error=e.cash_collection_error,
        mae=e.mae,
        wape=e.wape,
        brier_score=e.brier_score,
        interval_coverage=e.interval_coverage,
        metrics_detail=dict(e.metrics_detail or {}),
        created_at=e.created_at,
    )


def _build_detail_response(db: Session, run: ForecastRun, *, replayed: bool) -> ForecastRunDetailResponse:
    buckets = list(
        db.scalars(
            select(ForecastTimeBucket)
            .where(ForecastTimeBucket.forecast_run_id == run.id)
            .order_by(
                ForecastTimeBucket.granularity,
                ForecastTimeBucket.currency,
                ForecastTimeBucket.bucket_start_date,
            )
        ).all()
    )
    daily = [_orm_bucket_to_schema(b) for b in buckets if b.granularity == "daily"]
    weekly = [_orm_bucket_to_schema(b) for b in buckets if b.granularity == "weekly"]
    monthly = [_orm_bucket_to_schema(b) for b in buckets if b.granularity == "monthly"]

    raw_ex = (run.model_metadata or {}).get("exclusion_counts") or {}
    exclusion_counts = {str(k): int(v) for k, v in raw_ex.items()}

    return ForecastRunDetailResponse(
        run=_orm_run_to_summary(run),
        daily_buckets=daily,
        weekly_buckets=weekly,
        monthly_buckets=monthly,
        exclusion_counts=exclusion_counts,
        idempotent_replay=replayed,
    )


def create_or_get_forecast_run(
    db: Session,
    payload: ForecastRunCreateRequest,
) -> ForecastRunDetailResponse:
    """Create and persist an immutable forecast run, or replay an identical existing run idempotently."""
    snapshot_as_of = payload.snapshot_as_of or datetime.now(timezone.utc).date()
    curr_filter = _normalize_currency(payload.currency_filter)
    idem_key = _compute_idempotency_key(
        snapshot_as_of=snapshot_as_of,
        horizon_days=payload.horizon_days,
        scenario=payload.scenario,
        currency_filter=curr_filter,
    )

    existing = db.scalar(select(ForecastRun).where(ForecastRun.idempotency_key == idem_key))
    if existing is not None:
        return _build_detail_response(db, existing, replayed=True)

    snapshot = build_point_in_time_snapshot(db, snapshot_as_of, currency_filter=curr_filter)
    result = generate_cash_inflow_forecast(
        snapshot,
        horizon_days=payload.horizon_days,
        scenario=payload.scenario,
    )

    serialized_summaries = [
        {
            "currency": cs.currency,
            "eligible_invoice_count": cs.eligible_invoice_count,
            "excluded_invoice_count": cs.excluded_invoice_count,
            "total_confirmed_outstanding": str(cs.total_confirmed_outstanding),
            "total_pending_review_amount": str(cs.total_pending_review_amount),
            "expected_inflow_7d": str(cs.expected_inflow_7d),
            "expected_inflow_14d": str(cs.expected_inflow_14d),
            "expected_inflow_30d": str(cs.expected_inflow_30d),
            "expected_inflow_60d": str(cs.expected_inflow_60d),
            "expected_inflow_horizon": str(cs.expected_inflow_horizon),
            "implied_horizon_collection_rate": str(cs.implied_horizon_collection_rate),
        }
        for cs in result.currency_summaries
    ]
    model_meta = dict(result.model_metadata)
    model_meta["currency_filter"] = curr_filter
    model_meta["exclusion_counts"] = dict(result.exclusion_counts)

    run_row = ForecastRun(
        idempotency_key=idem_key,
        snapshot_as_of=result.snapshot_as_of,
        horizon_days=result.horizon_days,
        scenario=result.scenario,
        model_name=result.model_name,
        model_version=result.model_version,
        data_sufficiency=result.data_sufficiency,
        uncertainty_calibrated=result.uncertainty_calibrated,
        eligible_invoice_count=result.eligible_invoice_count,
        excluded_invoice_count=result.excluded_invoice_count,
        currency_summaries=serialized_summaries,
        model_metadata=model_meta,
        assumptions=list(result.assumptions),
        limitations=list(result.limitations),
    )

    try:
        db.add(run_row)
        db.flush()

        for c in result.invoice_contributions:
            st = c.snapshot
            meta = dict(st.feature_metadata or {})
            meta["daily_expected_inflows"] = {
                dt.isoformat(): str(amt) for dt, amt in sorted(c.daily_expected_inflows.items())
            }
            db.add(
                ForecastInvoiceSnapshot(
                    forecast_run_id=run_row.id,
                    invoice_record_id=st.invoice_record_id,
                    invoice_number=st.invoice_number,
                    customer_party_id=st.customer_party_id,
                    customer_name=st.customer_name,
                    snapshot_as_of=st.snapshot_as_of,
                    currency=st.currency,
                    issue_date=st.issue_date,
                    due_date=st.due_date,
                    invoice_age_days=st.invoice_age_days,
                    days_past_due=st.days_past_due,
                    is_eligible=st.is_eligible,
                    exclusion_reason=st.exclusion_reason,
                    original_amount=st.original_amount,
                    net_collectible_amount=st.net_collectible_amount,
                    confirmed_paid=st.confirmed_paid,
                    pending_payment=st.pending_payment,
                    confirmed_outstanding=st.confirmed_outstanding,
                    expected_collected_in_horizon=c.expected_collected_in_horizon,
                    cumulative_probability_horizon=c.cumulative_probability_horizon,
                    probability_source=c.probability_source,
                    customer_prior_cleared_count=st.customer_prior_cleared_count,
                    partial_payment_count=st.partial_payment_count,
                    write_off_recovery_state=st.write_off_recovery_state,
                    adjustment_summary=dict(st.adjustment_summary),
                    feature_metadata=meta,
                )
            )

        for bucket in (*result.daily_buckets, *result.weekly_buckets, *result.monthly_buckets):
            db.add(
                ForecastTimeBucket(
                    forecast_run_id=run_row.id,
                    granularity=bucket.granularity,
                    currency=bucket.currency,
                    bucket_start_date=bucket.bucket_start_date,
                    bucket_end_date=bucket.bucket_end_date,
                    bucket_label=bucket.bucket_label,
                    expected_inflow=bucket.expected_inflow,
                    cumulative_expected_inflow=bucket.cumulative_expected_inflow,
                    invoice_count=bucket.invoice_count,
                )
            )

        db.commit()
        db.refresh(run_row)
    except IntegrityError:
        db.rollback()
        replayed_row = db.scalar(select(ForecastRun).where(ForecastRun.idempotency_key == idem_key))
        if replayed_row is None:
            raise
        return _build_detail_response(db, replayed_row, replayed=True)

    return _build_detail_response(db, run_row, replayed=False)


def _get_run_or_404(db: Session, run_id: UUID) -> ForecastRun:
    row = db.scalar(select(ForecastRun).where(ForecastRun.id == run_id))
    if row is None:
        raise ForecastRunNotFoundError(f"Forecast run {run_id} was not found.")
    return row


def get_forecast_run(db: Session, run_id: UUID) -> ForecastRunDetailResponse:
    run = _get_run_or_404(db, run_id)
    return _build_detail_response(db, run, replayed=False)


def list_forecast_runs(
    db: Session,
    *,
    scenario: Optional[str] = None,
    snapshot_as_of: Optional[date] = None,
    limit: int = 50,
    offset: int = 0,
) -> ForecastRunListResponse:
    stmt = select(ForecastRun)
    count_stmt = select(func.count(ForecastRun.id))
    if scenario is not None:
        stmt = stmt.where(ForecastRun.scenario == scenario)
        count_stmt = count_stmt.where(ForecastRun.scenario == scenario)
    if snapshot_as_of is not None:
        stmt = stmt.where(ForecastRun.snapshot_as_of == snapshot_as_of)
        count_stmt = count_stmt.where(ForecastRun.snapshot_as_of == snapshot_as_of)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(ForecastRun.generated_at.desc(), ForecastRun.id)
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return ForecastRunListResponse(
        items=[_orm_run_to_summary(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def list_forecast_buckets(
    db: Session,
    *,
    run_id: UUID,
    granularity: Optional[str] = None,
    currency: Optional[str] = None,
) -> ForecastBucketListResponse:
    _get_run_or_404(db, run_id)
    norm_curr = _normalize_currency(currency)
    stmt = select(ForecastTimeBucket).where(ForecastTimeBucket.forecast_run_id == run_id)
    if granularity is not None:
        stmt = stmt.where(ForecastTimeBucket.granularity == granularity)
    if norm_curr is not None:
        stmt = stmt.where(ForecastTimeBucket.currency == norm_curr)

    rows = list(
        db.scalars(
            stmt.order_by(
                ForecastTimeBucket.granularity,
                ForecastTimeBucket.currency,
                ForecastTimeBucket.bucket_start_date,
            )
        ).all()
    )
    return ForecastBucketListResponse(
        forecast_run_id=run_id,
        granularity=granularity,
        currency=norm_curr,
        items=[_orm_bucket_to_schema(b) for b in rows],
        total=len(rows),
    )


def list_forecast_invoices(
    db: Session,
    *,
    run_id: UUID,
    eligible_only: Optional[bool] = None,
    currency: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> ForecastInvoiceListResponse:
    _get_run_or_404(db, run_id)
    norm_curr = _normalize_currency(currency)
    stmt = select(ForecastInvoiceSnapshot).where(ForecastInvoiceSnapshot.forecast_run_id == run_id)
    count_stmt = select(func.count(ForecastInvoiceSnapshot.id)).where(
        ForecastInvoiceSnapshot.forecast_run_id == run_id
    )
    if eligible_only is not None:
        stmt = stmt.where(ForecastInvoiceSnapshot.is_eligible == eligible_only)
        count_stmt = count_stmt.where(ForecastInvoiceSnapshot.is_eligible == eligible_only)
    if norm_curr is not None:
        stmt = stmt.where(ForecastInvoiceSnapshot.currency == norm_curr)
        count_stmt = count_stmt.where(ForecastInvoiceSnapshot.currency == norm_curr)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(
                ForecastInvoiceSnapshot.is_eligible.desc(),
                ForecastInvoiceSnapshot.confirmed_outstanding.desc(),
                ForecastInvoiceSnapshot.id,
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return ForecastInvoiceListResponse(
        forecast_run_id=run_id,
        items=[_orm_snapshot_to_schema(s) for s in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def list_forecast_customers(
    db: Session,
    *,
    run_id: UUID,
    currency: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> ForecastCustomerListResponse:
    _get_run_or_404(db, run_id)
    norm_curr = _normalize_currency(currency)
    stmt = select(ForecastInvoiceSnapshot).where(
        ForecastInvoiceSnapshot.forecast_run_id == run_id,
        ForecastInvoiceSnapshot.is_eligible.is_(True),
    )
    if norm_curr is not None:
        stmt = stmt.where(ForecastInvoiceSnapshot.currency == norm_curr)

    rows = list(db.scalars(stmt).all())
    grouped: dict[tuple[Optional[UUID], str, str], list[ForecastInvoiceSnapshot]] = defaultdict(list)
    for row in rows:
        if not row.currency:
            continue
        grouped[(row.customer_party_id, row.customer_name, row.currency)].append(row)

    summaries: list[ForecastCustomerSummarySchema] = []
    for (party_id, cust_name, curr), items in grouped.items():
        tot_out = _q2(sum((Decimal(i.confirmed_outstanding) for i in items), ZERO))
        tot_exp = _q2(sum((Decimal(i.expected_collected_in_horizon) for i in items), ZERO))
        w_prob = (
            Decimal(f"{float(tot_exp / tot_out):.6f}")
            if tot_out > ZERO
            else Decimal("0.000000")
        )
        max_prior = max(int(i.customer_prior_cleared_count) for i in items)
        summaries.append(
            ForecastCustomerSummarySchema(
                customer_party_id=party_id,
                customer_name=cust_name,
                currency=curr,
                eligible_invoice_count=len(items),
                total_confirmed_outstanding=tot_out,
                total_expected_inflow=tot_exp,
                weighted_collection_probability=w_prob,
                max_customer_prior_cleared_count=max_prior,
            )
        )

    summaries.sort(key=lambda c: (-c.total_confirmed_outstanding, c.currency, c.customer_name))
    total = len(summaries)
    paged = summaries[offset : offset + limit]
    return ForecastCustomerListResponse(
        forecast_run_id=run_id,
        items=paged,
        total=total,
        limit=limit,
        offset=offset,
    )


def run_and_persist_backtest(
    db: Session,
    payload: ForecastBacktestRequest,
) -> ForecastEvaluationListResponse:
    """Execute point-in-time backtest across cutoffs & horizons and persist ForecastEvaluation rows."""
    curr_filter = _normalize_currency(payload.currency_filter)
    invalid_h = [h for h in payload.horizons if h < 1 or h > 365]
    if invalid_h:
        raise ValidationAppError("All horizons must be integers between 1 and 365.")

    bt = run_cash_inflow_backtest(
        db,
        cutoff_dates=payload.cutoff_dates,
        observation_cutoff=payload.observation_cutoff,
        horizons=tuple(payload.horizons),
        currency_filter=curr_filter,
    )

    persisted_rows: list[ForecastEvaluation] = []
    for rec in bt.records:
        detail = dict(rec.metrics_detail or {})
        detail["model_version"] = rec.model_version
        detail["data_sufficiency"] = rec.data_sufficiency
        detail["uncertainty_calibrated"] = rec.uncertainty_calibrated
        detail["limitations"] = list(bt.limitations)

        ev = ForecastEvaluation(
            forecast_run_id=None,
            cutoff_date=rec.cutoff_date,
            observation_cutoff=rec.observation_cutoff,
            horizon_days=rec.horizon_days,
            currency=rec.currency,
            model_name=rec.model_name,
            evaluation_status=rec.evaluation_status,
            eligible_invoice_count=rec.eligible_invoice_count,
            observed_settled_count=rec.observed_settled_count,
            actual_collected_amount=rec.actual_collected_amount,
            forecast_expected_amount=rec.forecast_expected_amount,
            cash_collection_error=rec.cash_collection_error,
            mae=rec.mae,
            wape=rec.wape,
            brier_score=rec.brier_score,
            interval_coverage=rec.interval_coverage,
            metrics_detail=detail,
        )
        db.add(ev)
        persisted_rows.append(ev)

    db.commit()
    for ev in persisted_rows:
        db.refresh(ev)

    return ForecastEvaluationListResponse(
        items=[_orm_evaluation_to_schema(e) for e in persisted_rows],
        total=len(persisted_rows),
        limit=max(len(persisted_rows), 1),
        offset=0,
    )


def list_forecast_evaluations(
    db: Session,
    *,
    model_name: Optional[str] = None,
    currency: Optional[str] = None,
    horizon_days: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
) -> ForecastEvaluationListResponse:
    norm_curr = _normalize_currency(currency)
    stmt = select(ForecastEvaluation)
    count_stmt = select(func.count(ForecastEvaluation.id))
    if model_name is not None:
        stmt = stmt.where(ForecastEvaluation.model_name == model_name)
        count_stmt = count_stmt.where(ForecastEvaluation.model_name == model_name)
    if norm_curr is not None:
        stmt = stmt.where(ForecastEvaluation.currency == norm_curr)
        count_stmt = count_stmt.where(ForecastEvaluation.currency == norm_curr)
    if horizon_days is not None:
        stmt = stmt.where(ForecastEvaluation.horizon_days == horizon_days)
        count_stmt = count_stmt.where(ForecastEvaluation.horizon_days == horizon_days)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(
                ForecastEvaluation.cutoff_date.desc(),
                ForecastEvaluation.horizon_days,
                ForecastEvaluation.currency,
                ForecastEvaluation.model_name,
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return ForecastEvaluationListResponse(
        items=[_orm_evaluation_to_schema(e) for e in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_forecast_metadata(
    db: Session,
    *,
    snapshot_as_of: Optional[date] = None,
    currency_filter: Optional[str] = None,
) -> ForecastMetadataResponse:
    """Inspect current ledger data sufficiency and forecast engine metadata without mutating DB."""
    cutoff = snapshot_as_of or datetime.now(timezone.utc).date()
    curr_filter = _normalize_currency(currency_filter)
    snapshot = build_point_in_time_snapshot(db, cutoff, currency_filter=curr_filter)
    preview = generate_cash_inflow_forecast(snapshot, horizon_days=90, scenario="expected")

    return ForecastMetadataResponse(
        model_name=preview.model_name,
        model_version=preview.model_version,
        scope="receivables_cash_inflow_only",
        supported_scenarios=["conservative", "expected", "optimistic"],
        supported_granularities=["daily", "weekly", "monthly"],
        supported_horizons_backtest=[7, 14, 30, 60, 90],
        reused_phase2_1_models=list(preview.model_metadata.get("reused_phase2_1_models", [])),
        current_data_sufficiency=preview.data_sufficiency,
        current_uncertainty_calibrated=preview.uncertainty_calibrated,
        observed_cleared_history_count=int(
            preview.model_metadata.get("observed_cleared_history_count", 0)
        ),
        current_eligible_invoice_count=preview.eligible_invoice_count,
        current_excluded_invoice_count=preview.excluded_invoice_count,
        currencies_present=list(snapshot.currencies_present),
        exclusion_counts=dict(snapshot.exclusion_counts),
        assumptions=list(preview.assumptions),
        limitations=list(preview.limitations),
    )
