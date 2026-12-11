"""Phase 2.4.5 strictly causal point-in-time backtesting for receivables cash-inflow forecasts."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Optional, Sequence
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import BankTransaction, PaymentMatch

from .features import PointInTimeFeatureStore
from .inflow_engine import (
    MODEL_NAME,
    MODEL_VERSION,
    CashInflowForecastResult,
    _q2,
    generate_cash_inflow_forecast,
)
from .inflow_snapshot import (
    PointInTimeInvoiceState,
    PointInTimePortfolioSnapshot,
    _reconstruct_match_as_of,
    build_point_in_time_snapshot,
)
from .metrics import compute_brier_score, compute_calibration_metrics, compute_mae
from .snapshot import OutstandingInvoiceAgingBaseline

ZERO = Decimal("0.00")
DUE_DATE_BASELINE_NAME = "due_date_cash_baseline"
AGING_BASELINE_NAME = OutstandingInvoiceAgingBaseline.name


class HorizonEvaluationRecord(BaseModel):
    """Evaluation outcome for one (cutoff_date, horizon_days, currency, model_name)."""

    model_config = ConfigDict(frozen=True)

    cutoff_date: date
    observation_cutoff: date
    horizon_days: int
    currency: str
    model_name: str
    model_version: str
    evaluation_status: str  # evaluated | insufficiently_observed | insufficient_history
    data_sufficiency: str
    uncertainty_calibrated: bool
    eligible_invoice_count: int
    observed_settled_count: int
    actual_collected_amount: Decimal
    forecast_expected_amount: Decimal
    cash_collection_error: Decimal
    mae: Optional[Decimal] = None
    wape: Optional[Decimal] = None
    brier_score: Optional[Decimal] = None
    interval_coverage: Optional[Decimal] = None
    metrics_detail: dict[str, Any] = Field(default_factory=dict)


class BacktestResult(BaseModel):
    """Complete Phase 2.4.5 multi-cutoff, multi-horizon, currency-isolated backtest result."""

    model_config = ConfigDict(frozen=True)

    observation_cutoff: date
    cutoff_dates: tuple[date, ...]
    horizons: tuple[int, ...]
    records: tuple[HorizonEvaluationRecord, ...]
    limitations: tuple[str, ...]


def _actual_collections_in_window(
    db: Session,
    eligible_states: Sequence[PointInTimeInvoiceState],
    *,
    cutoff_date: date,
    window_end: date,
) -> tuple[dict[UUID, Decimal], dict[UUID, int]]:
    """Measure verified non-reversed collections strictly within ``(cutoff_date, window_end]``."""
    inv_ids = [s.invoice_record_id for s in eligible_states]
    if not inv_ids:
        return {}, {}

    matches = list(
        db.scalars(
            select(PaymentMatch)
            .where(PaymentMatch.invoice_record_id.in_(inv_ids))
            .options(
                selectinload(PaymentMatch.payment),
                selectinload(PaymentMatch.verification_events),
            )
        ).all()
    )

    state_by_id = {s.invoice_record_id: s for s in eligible_states}
    collected_by_inv: dict[UUID, Decimal] = defaultdict(lambda: ZERO)
    for m in matches:
        rec_pair = _reconstruct_match_as_of(m, snapshot_as_of=window_end)
        if rec_pair is None:
            continue
        ex, settle_dt = rec_pair
        if ex.match_status != "confirmed":
            continue
        if cutoff_date < settle_dt <= window_end:
            collected_by_inv[m.invoice_record_id] = _q2(
                collected_by_inv[m.invoice_record_id] + Decimal(ex.allocated_amount)
            )

    settled_flag: dict[UUID, int] = {}
    capped_collected: dict[UUID, Decimal] = {}
    for inv_id, st in state_by_id.items():
        raw_paid = collected_by_inv.get(inv_id, ZERO)
        capped = min(raw_paid, st.confirmed_outstanding)
        capped_collected[inv_id] = _q2(max(ZERO, capped))
        settled_flag[inv_id] = 1 if raw_paid >= (st.confirmed_outstanding - Decimal("0.01")) else 0

    return capped_collected, settled_flag


def _evaluate_model_at_horizon(
    *,
    cutoff_date: date,
    observation_cutoff: date,
    horizon_days: int,
    currency: str,
    model_name: str,
    model_version: str,
    data_sufficiency: str,
    uncertainty_calibrated: bool,
    inv_rows: list[dict[str, Any]],
    horizon_observed: bool,
) -> HorizonEvaluationRecord:
    """Compute portfolio & invoice-level backtest metrics strictly for one currency and horizon."""
    n = len(inv_rows)
    if n == 0:
        return HorizonEvaluationRecord(
            cutoff_date=cutoff_date,
            observation_cutoff=observation_cutoff,
            horizon_days=horizon_days,
            currency=currency,
            model_name=model_name,
            model_version=model_version,
            evaluation_status="insufficient_history",
            data_sufficiency=data_sufficiency,
            uncertainty_calibrated=False,
            eligible_invoice_count=0,
            observed_settled_count=0,
            actual_collected_amount=ZERO,
            forecast_expected_amount=ZERO,
            cash_collection_error=ZERO,
            metrics_detail={"reason": "No eligible invoices for currency at cutoff_date."},
        )

    forecast_total = _q2(sum((r["expected"] for r in inv_rows), ZERO))
    actual_total = _q2(sum((r["actual"] for r in inv_rows), ZERO))
    settled_count = sum(r["settled"] for r in inv_rows)
    cash_error = _q2(forecast_total - actual_total)

    if not horizon_observed:
        return HorizonEvaluationRecord(
            cutoff_date=cutoff_date,
            observation_cutoff=observation_cutoff,
            horizon_days=horizon_days,
            currency=currency,
            model_name=model_name,
            model_version=model_version,
            evaluation_status="insufficiently_observed",
            data_sufficiency=data_sufficiency,
            uncertainty_calibrated=False,
            eligible_invoice_count=n,
            observed_settled_count=settled_count,
            actual_collected_amount=actual_total,
            forecast_expected_amount=forecast_total,
            cash_collection_error=cash_error,
            mae=None,
            wape=None,
            brier_score=None,
            interval_coverage=None,
            metrics_detail={
                "reason": (
                    f"Right-censored: horizon end {cutoff_date + timedelta(days=horizon_days)} "
                    f"exceeds observation_cutoff {observation_cutoff}."
                )
            },
        )

    y_actual_cash = [float(r["actual"]) for r in inv_rows]
    y_pred_cash = [float(r["expected"]) for r in inv_rows]
    abs_err_sum = sum(abs(p - a) for p, a in zip(y_pred_cash, y_actual_cash))
    mae_val = compute_mae(y_actual_cash, y_pred_cash)
    wape_val: Optional[Decimal] = (
        Decimal(f"{(abs_err_sum / float(actual_total)):.6f}") if actual_total > ZERO else None
    )

    y_settled = [r["settled"] for r in inv_rows]
    p_settled = [float(r["prob"]) for r in inv_rows]
    brier_val = compute_brier_score(y_settled, p_settled)
    ece_val, cal_buckets = compute_calibration_metrics(y_settled, p_settled, num_bins=5)
    mce_val = max((b.absCalibrationError for b in cal_buckets), default=None)

    scenario_band_containment: Optional[float] = None
    if all("cons" in r and "opt" in r for r in inv_rows):
        covered = sum(
            1
            for r in inv_rows
            if r["cons"] - Decimal("0.01") <= r["actual"] <= r["opt"] + Decimal("0.01")
        )
        scenario_band_containment = round(covered / n, 6)

    # Calibrated PI coverage stays None unless out-of-sample calibration is formally established
    interval_cov: Optional[Decimal] = (
        Decimal(f"{scenario_band_containment:.6f}")
        if (uncertainty_calibrated and scenario_band_containment is not None)
        else None
    )

    return HorizonEvaluationRecord(
        cutoff_date=cutoff_date,
        observation_cutoff=observation_cutoff,
        horizon_days=horizon_days,
        currency=currency,
        model_name=model_name,
        model_version=model_version,
        evaluation_status="evaluated",
        data_sufficiency=data_sufficiency,
        uncertainty_calibrated=uncertainty_calibrated,
        eligible_invoice_count=n,
        observed_settled_count=settled_count,
        actual_collected_amount=actual_total,
        forecast_expected_amount=forecast_total,
        cash_collection_error=cash_error,
        mae=Decimal(f"{mae_val:.4f}") if mae_val is not None else None,
        wape=wape_val,
        brier_score=Decimal(f"{brier_val:.6f}") if brier_val is not None else None,
        interval_coverage=interval_cov,
        metrics_detail={
            "ece": round(ece_val, 6) if ece_val is not None else None,
            "mce": round(mce_val, 6) if mce_val is not None else None,
            "scenario_band_containment_rate": scenario_band_containment,
            "calibration_buckets": [
                {
                    "bin_lower": b.lowerBound,
                    "bin_upper": b.upperBound,
                    "count": b.count,
                    "mean_predicted_prob": round(b.meanPredictedProbability, 6),
                    "observed_rate": round(b.observedRate, 6),
                    "abs_calibration_error": round(b.absCalibrationError, 6),
                }
                for b in cal_buckets
            ],
            "note": (
                "WAPE is null when actual_collected_amount is 0.00 during the evaluated window."
                if wape_val is None
                else None
            ),
        },
    )


def _baseline_aging_horizon_prob(
    snapshot: PointInTimePortfolioSnapshot,
    state: PointInTimeInvoiceState,
    *,
    aging_model: Optional[OutstandingInvoiceAgingBaseline],
    feature_store: Optional[PointInTimeFeatureStore],
    rec_by_id: dict[str, Any],
    cutoff_date: date,
    horizon_days: int,
) -> float:
    if aging_model is None or feature_store is None:
        return (
            1.0
            if state.due_date is not None and state.due_date <= cutoff_date + timedelta(days=horizon_days)
            else 0.25
        )
    rec = rec_by_id.get(str(state.invoice_record_id))
    if rec is None:
        return 0.5
    feats = feature_store.build_features(rec, cutoff_date, clear_cutoff_inclusive=True)
    probs = aging_model.predict_clearing_probabilities(
        rec,
        feats,
        cutoff_date,
        horizons=(horizon_days,),
    )
    val = probs.get(horizon_days)
    return float(val) if val is not None else 0.5


def run_cash_inflow_backtest(
    db: Session,
    *,
    cutoff_dates: Optional[Sequence[date]] = None,
    observation_cutoff: Optional[date] = None,
    horizons: tuple[int, ...] = (7, 14, 30, 60, 90),
    currency_filter: Optional[str] = None,
) -> BacktestResult:
    """Execute point-in-time historical backtesting across cutoff dates and horizons."""
    obs_cutoff = observation_cutoff or date.today()
    norm_horizons = tuple(sorted({h for h in horizons if 1 <= h <= 365}))
    if not norm_horizons:
        norm_horizons = (7, 14, 30, 60, 90)
    max_h = max(norm_horizons)

    if cutoff_dates:
        effective_cutoffs = tuple(sorted(set(cutoff_dates)))
    else:
        effective_cutoffs = tuple(
            sorted(
                {
                    obs_cutoff - timedelta(days=90),
                    obs_cutoff - timedelta(days=60),
                    obs_cutoff - timedelta(days=30),
                }
            )
        )

    records: list[HorizonEvaluationRecord] = []
    any_insufficient_obs = False
    any_insufficient_history = False

    for cutoff in effective_cutoffs:
        snapshot = build_point_in_time_snapshot(db, cutoff, currency_filter=currency_filter)
        cleared_recs_count = sum(
            1
            for r in snapshot.timing_history_records
            if r.actualClearDate is not None and r.actualClearDate <= cutoff
        )
        aging_model: Optional[OutstandingInvoiceAgingBaseline] = None
        feature_store: Optional[PointInTimeFeatureStore] = None
        rec_by_id: dict[str, Any] = {}
        if cleared_recs_count >= 5:
            aging_model = OutstandingInvoiceAgingBaseline().fit(
                list(snapshot.timing_history_records), cutoff, horizons=norm_horizons
            )
            feature_store = PointInTimeFeatureStore(list(snapshot.timing_history_records))
            rec_by_id = {str(r.invoiceId): r for r in snapshot.timing_history_records if r.invoiceId}

        fc_expected: CashInflowForecastResult = generate_cash_inflow_forecast(
            snapshot, horizon_days=max_h, scenario="expected"
        )
        fc_cons: CashInflowForecastResult = generate_cash_inflow_forecast(
            snapshot, horizon_days=max_h, scenario="conservative"
        )
        fc_opt: CashInflowForecastResult = generate_cash_inflow_forecast(
            snapshot, horizon_days=max_h, scenario="optimistic"
        )

        if fc_expected.data_sufficiency == "insufficient_history":
            any_insufficient_history = True

        cons_by_id = {c.snapshot.invoice_record_id: c for c in fc_cons.invoice_contributions}
        opt_by_id = {c.snapshot.invoice_record_id: c for c in fc_opt.invoice_contributions}
        exp_eligible = [c for c in fc_expected.invoice_contributions if c.snapshot.is_eligible]

        # Group eligible invoices strictly by currency
        by_curr: dict[str, list[Any]] = defaultdict(list)
        for c in exp_eligible:
            if c.snapshot.currency:
                by_curr[c.snapshot.currency].append(c)

        currencies_to_eval = sorted(by_curr.keys())
        if not currencies_to_eval and currency_filter:
            currencies_to_eval = [currency_filter.upper()]

        for h in norm_horizons:
            h_end = cutoff + timedelta(days=h)
            horizon_observed = h_end <= obs_cutoff
            if not horizon_observed:
                any_insufficient_obs = True
            eval_end = min(obs_cutoff, h_end)

            actual_cash, settled_map = _actual_collections_in_window(
                db, snapshot.eligible_invoices, cutoff_date=cutoff, window_end=eval_end
            )

            for curr in currencies_to_eval:
                curr_contribs = by_curr.get(curr, [])
                main_rows: list[dict[str, Any]] = []
                due_rows: list[dict[str, Any]] = []
                aging_rows: list[dict[str, Any]] = []

                for c in curr_contribs:
                    inv_id = c.snapshot.invoice_record_id
                    outstanding = c.snapshot.confirmed_outstanding
                    act = actual_cash.get(inv_id, ZERO)
                    settled = settled_map.get(inv_id, 0)

                    # Cumulative expected inflow through cutoff + h
                    exp_h = _q2(
                        sum(
                            (
                                c.daily_expected_inflows.get(cutoff + timedelta(days=d), ZERO)
                                for d in range(1, h + 1)
                            ),
                            ZERO,
                        )
                    )
                    prob_h = c.daily_cumulative_probabilities.get(
                        cutoff + timedelta(days=h), c.cumulative_probability_horizon
                    )

                    cc = cons_by_id[inv_id]
                    oc = opt_by_id[inv_id]
                    cons_h = _q2(
                        sum(
                            (
                                cc.daily_expected_inflows.get(cutoff + timedelta(days=d), ZERO)
                                for d in range(1, h + 1)
                            ),
                            ZERO,
                        )
                    )
                    opt_h = _q2(
                        sum(
                            (
                                oc.daily_expected_inflows.get(cutoff + timedelta(days=d), ZERO)
                                for d in range(1, h + 1)
                            ),
                            ZERO,
                        )
                    )
                    main_rows.append(
                        {
                            "expected": exp_h,
                            "actual": act,
                            "settled": settled,
                            "prob": float(prob_h),
                            "cons": cons_h,
                            "opt": opt_h,
                        }
                    )

                    # Due-date baseline: deterministic 100% on or before h_end if due_date <= h_end
                    due_p = 1.0 if (c.snapshot.due_date is not None and c.snapshot.due_date <= h_end) else 0.0
                    due_rows.append(
                        {
                            "expected": outstanding if due_p == 1.0 else ZERO,
                            "actual": act,
                            "settled": settled,
                            "prob": due_p,
                        }
                    )

                    # Aging baseline
                    ag_p = _baseline_aging_horizon_prob(
                        snapshot,
                        c.snapshot,
                        aging_model=aging_model,
                        feature_store=feature_store,
                        rec_by_id=rec_by_id,
                        cutoff_date=cutoff,
                        horizon_days=h,
                    )
                    aging_rows.append(
                        {
                            "expected": _q2(outstanding * Decimal(f"{ag_p:.6f}")),
                            "actual": act,
                            "settled": settled,
                            "prob": ag_p,
                        }
                    )

                records.append(
                    _evaluate_model_at_horizon(
                        cutoff_date=cutoff,
                        observation_cutoff=obs_cutoff,
                        horizon_days=h,
                        currency=curr,
                        model_name=MODEL_NAME,
                        model_version=MODEL_VERSION,
                        data_sufficiency=fc_expected.data_sufficiency,
                        uncertainty_calibrated=fc_expected.uncertainty_calibrated,
                        inv_rows=main_rows,
                        horizon_observed=horizon_observed,
                    )
                )
                records.append(
                    _evaluate_model_at_horizon(
                        cutoff_date=cutoff,
                        observation_cutoff=obs_cutoff,
                        horizon_days=h,
                        currency=curr,
                        model_name=DUE_DATE_BASELINE_NAME,
                        model_version="baseline_v1",
                        data_sufficiency=fc_expected.data_sufficiency,
                        uncertainty_calibrated=False,
                        inv_rows=due_rows,
                        horizon_observed=horizon_observed,
                    )
                )
                records.append(
                    _evaluate_model_at_horizon(
                        cutoff_date=cutoff,
                        observation_cutoff=obs_cutoff,
                        horizon_days=h,
                        currency=curr,
                        model_name=AGING_BASELINE_NAME,
                        model_version="phase2_1_v1",
                        data_sufficiency=fc_expected.data_sufficiency,
                        uncertainty_calibrated=False,
                        inv_rows=aging_rows,
                        horizon_observed=horizon_observed,
                    )
                )

    limitations: list[str] = [
        "Forecasts cover receivables-based cash inflows only; verified cash outflows are not modelled.",
        "Synthetic data and HighRadius total_open_amount records are never included in real-world historical backtesting.",
    ]
    if any_insufficient_obs:
        limitations.append(
            "One or more horizons exceed observation_cutoff and are flagged as insufficiently_observed (right-censored)."
        )
    if any_insufficient_history:
        limitations.append(
            "Observed cleared ledger history at one or more cutoffs is sparse (< 5 cleared invoices); cold-start priors apply."
        )

    return BacktestResult(
        observation_cutoff=obs_cutoff,
        cutoff_dates=effective_cutoffs,
        horizons=norm_horizons,
        records=tuple(records),
        limitations=tuple(limitations),
    )
