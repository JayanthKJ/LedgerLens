"""Phase 2.4.2–2.4.4 collection-timing probability engine, scenarios, and cash aggregation."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
import math
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .features import PointInTimeFeatureStore
from .inflow_snapshot import PointInTimeInvoiceState, PointInTimePortfolioSnapshot
from .schemas import ForecastingInvoiceRecord
from .snapshot import (
    DelayedEntryCustomerClearanceBaseline,
    OutstandingInvoiceAgingBaseline,
    fit_delayed_entry_kaplan_meier_survival,
    lookup_conditional_delayed_entry_prob,
)

ZERO = Decimal("0.00")
MODEL_NAME = "ledgerlens_delayed_entry_cash_inflow_v1"
MODEL_VERSION = "2.4.0"

ScenarioType = Literal["conservative", "expected", "optimistic"]


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"))


def _q6(val: float) -> Decimal:
    bounded = min(max(val, 0.0), 1.0)
    return Decimal(f"{bounded:.6f}")


def _logistic_due_survival(delay_days: float, *, scale: float = 14.0) -> float:
    """Smooth parametric survival S(t) = P(T > t) centered on due_date (delay=0) for cold-start fallback."""
    z = max(-40.0, min(40.0, delay_days / scale))
    return 1.0 / (1.0 + math.exp(z))


def _cold_start_conditional_prob(
    elapsed_from_due: int,
    horizon_days: int,
    *,
    timing_shift_days: int = 0,
) -> float:
    """Compute conditional collection probability P(T <= e+eff_h | T > e) strictly in [0, 1]."""
    eff_h = max(0, horizon_days + timing_shift_days)
    if eff_h <= 0:
        return 0.0
    s_start = _logistic_due_survival(float(elapsed_from_due))
    if s_start <= 1e-9:
        return 1.0
    s_end = _logistic_due_survival(float(elapsed_from_due + eff_h))
    return min(max(1.0 - (s_end / s_start), 0.0), 1.0)


def _enforce_monotonic_daily_curve(raw_probs: list[float]) -> list[float]:
    """Ensure F(0)=0 and 0 <= F(d1) <= F(d2) <= 1 for all d1 <= d2."""
    out: list[float] = []
    running = 0.0
    for p in raw_probs:
        clamped = min(max(float(p), 0.0), 1.0)
        if clamped < running:
            clamped = running
        running = clamped
        out.append(clamped)
    return out


class InvoiceForecastContribution(BaseModel):
    """Invoice-level point-in-time snapshot + cumulative/daily expected inflow contributions."""

    model_config = ConfigDict(frozen=True)

    snapshot: PointInTimeInvoiceState
    probability_source: str
    cumulative_probability_horizon: Decimal
    expected_collected_in_horizon: Decimal
    daily_expected_inflows: dict[date, Decimal] = Field(default_factory=dict)
    daily_cumulative_probabilities: dict[date, Decimal] = Field(default_factory=dict)


class TimeBucketForecast(BaseModel):
    """Aggregated cash inflow bucket per currency & granularity."""

    model_config = ConfigDict(frozen=True)

    granularity: Literal["daily", "weekly", "monthly"]
    currency: str
    bucket_start_date: date
    bucket_end_date: date
    bucket_label: str
    expected_inflow: Decimal
    cumulative_expected_inflow: Decimal
    invoice_count: int


class CustomerForecastSummary(BaseModel):
    """Customer-scoped receivables forecast rollup (strictly single currency)."""

    model_config = ConfigDict(frozen=True)

    customer_party_id: Optional[UUID] = None
    customer_name: str
    currency: str
    eligible_invoice_count: int
    total_confirmed_outstanding: Decimal
    total_expected_inflow: Decimal
    weighted_collection_probability: Decimal
    max_customer_prior_cleared_count: int


class CurrencyForecastSummary(BaseModel):
    """Currency-isolated portfolio cash-inflow summary."""

    model_config = ConfigDict(frozen=True)

    currency: str
    eligible_invoice_count: int
    excluded_invoice_count: int
    total_confirmed_outstanding: Decimal
    total_pending_review_amount: Decimal
    expected_inflow_7d: Decimal
    expected_inflow_14d: Decimal
    expected_inflow_30d: Decimal
    expected_inflow_60d: Decimal
    expected_inflow_horizon: Decimal
    implied_horizon_collection_rate: Decimal


class CashInflowForecastResult(BaseModel):
    """Complete reproducible Phase 2.4 receivables cash-inflow forecast output."""

    model_config = ConfigDict(frozen=True)

    snapshot_as_of: date
    horizon_days: int
    scenario: ScenarioType
    model_name: str = MODEL_NAME
    model_version: str = MODEL_VERSION
    data_sufficiency: Literal[
        "sufficient_customer_history",
        "sufficient_portfolio_history",
        "insufficient_history",
    ]
    uncertainty_calibrated: bool
    eligible_invoice_count: int
    excluded_invoice_count: int
    exclusion_counts: dict[str, int]
    currency_summaries: tuple[CurrencyForecastSummary, ...]
    invoice_contributions: tuple[InvoiceForecastContribution, ...]
    daily_buckets: tuple[TimeBucketForecast, ...]
    weekly_buckets: tuple[TimeBucketForecast, ...]
    monthly_buckets: tuple[TimeBucketForecast, ...]
    customer_summaries: tuple[CustomerForecastSummary, ...]
    model_metadata: dict[str, object]
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]


def _scenario_timing_shift(
    scenario: ScenarioType,
    cleared_delays: list[int],
) -> tuple[int, bool, str]:
    """Return ``(timing_shift_days, uncertainty_calibrated, scenario_method)``.

    Positive ``timing_shift_days`` accelerates collection probabilities; negative delays them.
    Empirical IQR shifts represent in-sample scenario sensitivity, NOT out-of-sample calibrated
    prediction intervals (so ``uncertainty_calibrated`` remains ``False``).
    """
    if len(cleared_delays) >= 20:
        sorted_d = sorted(cleared_delays)
        n = len(sorted_d)
        q25 = sorted_d[max(0, int(0.25 * (n - 1)))]
        q50 = sorted_d[max(0, int(0.50 * (n - 1)))]
        q75 = sorted_d[max(0, int(0.75 * (n - 1)))]
        early_shift = max(1, int(round(q50 - q25)))
        late_shift = max(1, int(round(q75 - q50)))
        if scenario == "optimistic":
            return early_shift, False, "empirical_delay_iqr_sensitivity"
        if scenario == "conservative":
            return -late_shift, False, "empirical_delay_iqr_sensitivity"
        return 0, False, "empirical_delay_iqr_sensitivity"

    # Prior sensitivity shifts when observed history is insufficient for empirical sensitivity
    if scenario == "optimistic":
        return 7, False, "prior_timing_sensitivity"
    if scenario == "conservative":
        return -14, False, "prior_timing_sensitivity"
    return 0, False, "prior_timing_sensitivity"


def generate_cash_inflow_forecast(
    snapshot: PointInTimePortfolioSnapshot,
    *,
    horizon_days: int = 90,
    scenario: ScenarioType = "expected",
    min_portfolio_cleared: int = 5,
    min_customer_cleared: int = 3,
    min_risk_at_cutoff: int = 2,
) -> CashInflowForecastResult:
    """Compute monotonic timing probabilities, scenario shifts, and Decimal cash-inflow buckets."""
    if horizon_days < 1 or horizon_days > 365:
        raise ValueError(f"horizon_days must be between 1 and 365, got {horizon_days}.")

    snapshot_date = snapshot.snapshot_as_of
    timing_records = list(snapshot.timing_history_records)
    cleared_recs = [r for r in timing_records if r.actualClearDate is not None and r.actualClearDate <= snapshot_date]
    cleared_delays = [
        (r.actualClearDate - r.dueDate).days
        for r in cleared_recs
        if r.actualClearDate is not None
    ]
    timing_shift_days, uncertainty_calibrated, scenario_method = _scenario_timing_shift(
        scenario, cleared_delays
    )

    has_portfolio_history = len(cleared_recs) >= min_portfolio_cleared

    km_model: Optional[DelayedEntryCustomerClearanceBaseline] = None
    aging_model: Optional[OutstandingInvoiceAgingBaseline] = None
    feature_store: Optional[PointInTimeFeatureStore] = None
    rec_by_id: dict[str, ForecastingInvoiceRecord] = {}

    if has_portfolio_history:
        max_aging_h = max(horizon_days, horizon_days + timing_shift_days)
        horizons_grid = tuple(range(1, max_aging_h + 1))
        km_model = DelayedEntryCustomerClearanceBaseline(
            min_customer_cleared=min_customer_cleared,
            min_risk_at_cutoff=min_risk_at_cutoff,
        ).fit(timing_records, snapshot_date, horizons=tuple(range(1, horizon_days + 1)))
        aging_model = OutstandingInvoiceAgingBaseline().fit(
            timing_records, snapshot_date, horizons=horizons_grid
        )
        feature_store = PointInTimeFeatureStore(timing_records)
        rec_by_id = {str(r.invoiceId): r for r in timing_records if r.invoiceId}

    used_customer_km = False
    used_portfolio_aging = False
    used_cold_start = False

    contributions: list[InvoiceForecastContribution] = []
    excluded_states = list(snapshot.excluded_invoices)

    for state in snapshot.eligible_invoices:
        inv_key = str(state.invoice_record_id)
        outstanding = state.confirmed_outstanding
        assert state.due_date is not None and state.currency is not None

        elapsed_from_due = (snapshot_date - state.due_date).days
        raw_curve: list[float] = []
        prob_source = "due_date_cold_start_prior"

        rec = rec_by_id.get(inv_key)
        if has_portfolio_history and km_model is not None and feature_store is not None and rec is not None:
            feats = feature_store.build_features(rec, snapshot_date, clear_cutoff_inclusive=True)
            # Determine if customer KM risk set actually satisfies thresholds without target
            target_key = (rec.sourceDataset, rec.sourceRowId, rec.sourceDocumentId)
            n_cust_cleared, km_times, _s, km_risk, km_events, spans = km_model._get_customer_km_without_target(
                rec.scopedCustomerKey, target_key
            )
            n_risk = sum(1 for entry_t, exit_t in spans if entry_t <= elapsed_from_due < exit_t)

            if n_cust_cleared >= min_customer_cleared and km_times and n_risk >= min_risk_at_cutoff:
                prob_source = "delayed_entry_customer_km"
                used_customer_km = True
                assert aging_model is not None
                weight = n_risk / (n_risk + km_model.shrinkage_k)
                # Evaluate portfolio aging curve at shifted horizon end
                base_curve = aging_model.predict_clearing_probabilities(
                    rec,
                    feats,
                    snapshot_date,
                    horizons=tuple(max(1, d + timing_shift_days) for d in range(1, horizon_days + 1)),
                )
                for d in range(1, horizon_days + 1):
                    eff_h = max(0, d + timing_shift_days)
                    if eff_h == 0:
                        raw_curve.append(0.0)
                        continue
                    raw_bp = base_curve.get(eff_h)
                    base_p = float(raw_bp) if raw_bp is not None else 0.5
                    p_km = lookup_conditional_delayed_entry_prob(
                        km_times, km_risk, km_events, elapsed_from_due, elapsed_from_due + eff_h
                    )
                    blended = weight * p_km + (1.0 - weight) * base_p
                    raw_curve.append(min(max(blended, km_model.prob_eps), 1.0 - km_model.prob_eps))
            else:
                prob_source = "portfolio_aging_fallback"
                used_portfolio_aging = True
                assert aging_model is not None
                eff_horizons = tuple({max(1, d + timing_shift_days) for d in range(1, horizon_days + 1)})
                aging_curve = aging_model.predict_clearing_probabilities(
                    rec, feats, snapshot_date, horizons=eff_horizons
                )
                for d in range(1, horizon_days + 1):
                    eff_h = max(0, d + timing_shift_days)
                    if eff_h == 0:
                        raw_curve.append(0.0)
                        continue
                    ap = aging_curve.get(eff_h)
                    raw_curve.append(float(ap) if ap is not None else 0.5)
        else:
            used_cold_start = True
            for d in range(1, horizon_days + 1):
                raw_curve.append(
                    _cold_start_conditional_prob(
                        elapsed_from_due,
                        d,
                        timing_shift_days=timing_shift_days,
                    )
                )

        mono_curve = _enforce_monotonic_daily_curve(raw_curve)
        daily_inflows: dict[date, Decimal] = {}
        daily_probs: dict[date, Decimal] = {}
        prev_cum_cash = ZERO
        for d in range(1, horizon_days + 1):
            day_dt = snapshot_date + timedelta(days=d)
            p_d = mono_curve[d - 1]
            cum_cash = _q2(outstanding * Decimal(f"{p_d:.8f}"))
            if cum_cash > outstanding:
                cum_cash = outstanding
            if cum_cash < prev_cum_cash:
                cum_cash = prev_cum_cash
            inc = _q2(cum_cash - prev_cum_cash)
            prev_cum_cash = cum_cash
            daily_inflows[day_dt] = inc
            daily_probs[day_dt] = _q6(p_d)

        contributions.append(
            InvoiceForecastContribution(
                snapshot=state,
                probability_source=prob_source,
                cumulative_probability_horizon=_q6(mono_curve[-1]),
                expected_collected_in_horizon=prev_cum_cash,
                daily_expected_inflows=daily_inflows,
                daily_cumulative_probabilities=daily_probs,
            )
        )

    # Also keep excluded records as zero-contribution snapshots for full traceability
    for ex_state in excluded_states:
        contributions.append(
            InvoiceForecastContribution(
                snapshot=ex_state,
                probability_source="excluded_ineligible",
                cumulative_probability_horizon=Decimal("0.000000"),
                expected_collected_in_horizon=ZERO,
                daily_expected_inflows={},
                daily_cumulative_probabilities={},
            )
        )

    if used_customer_km:
        data_sufficiency: Literal[
            "sufficient_customer_history",
            "sufficient_portfolio_history",
            "insufficient_history",
        ] = "sufficient_customer_history"
    elif used_portfolio_aging:
        data_sufficiency = "sufficient_portfolio_history"
    else:
        data_sufficiency = "insufficient_history"

    # Build time buckets per currency (daily, weekly, monthly)
    daily_buckets = _aggregate_buckets(contributions, snapshot_date, horizon_days, granularity="daily")
    weekly_buckets = _aggregate_buckets(contributions, snapshot_date, horizon_days, granularity="weekly")
    monthly_buckets = _aggregate_buckets(contributions, snapshot_date, horizon_days, granularity="monthly")

    # Build currency summaries cleanly without mixing currencies
    curr_eligible: dict[str, list[InvoiceForecastContribution]] = defaultdict(list)
    curr_excluded_count: dict[str, int] = defaultdict(int)
    curr_pending: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for c in contributions:
        curr = c.snapshot.currency
        if not curr:
            continue
        curr_pending[curr] = _q2(curr_pending[curr] + c.snapshot.pending_payment)
        if c.snapshot.is_eligible:
            curr_eligible[curr].append(c)
        else:
            curr_excluded_count[curr] += 1

    all_currencies = sorted(set(curr_eligible.keys()) | set(curr_excluded_count.keys()))
    currency_summaries: list[CurrencyForecastSummary] = []

    def _sum_through(items: list[InvoiceForecastContribution], target_days: int) -> Decimal:
        eff_days = min(target_days, horizon_days)
        target_dt = snapshot_date + timedelta(days=eff_days)
        total = ZERO
        for it in items:
            # Sum daily inflows up to target_dt
            for dt, amt in it.daily_expected_inflows.items():
                if dt <= target_dt:
                    total += amt
        return _q2(total)

    for curr in all_currencies:
        el_items = curr_eligible.get(curr, [])
        tot_out = _q2(sum((it.snapshot.confirmed_outstanding for it in el_items), ZERO))
        exp_h = _q2(sum((it.expected_collected_in_horizon for it in el_items), ZERO))
        rate = (
            (exp_h / tot_out).quantize(Decimal("0.0001"))
            if tot_out > ZERO
            else Decimal("0.0000")
        )
        currency_summaries.append(
            CurrencyForecastSummary(
                currency=curr,
                eligible_invoice_count=len(el_items),
                excluded_invoice_count=curr_excluded_count.get(curr, 0),
                total_confirmed_outstanding=tot_out,
                total_pending_review_amount=curr_pending.get(curr, ZERO),
                expected_inflow_7d=_sum_through(el_items, 7),
                expected_inflow_14d=_sum_through(el_items, 14),
                expected_inflow_30d=_sum_through(el_items, 30),
                expected_inflow_60d=_sum_through(el_items, 60),
                expected_inflow_horizon=exp_h,
                implied_horizon_collection_rate=rate,
            )
        )

    # Customer summaries scoped by (customer_name, customer_party_id, currency)
    cust_groups: dict[tuple[Optional[UUID], str, str], list[InvoiceForecastContribution]] = defaultdict(list)
    for it in contributions:
        if it.snapshot.is_eligible and it.snapshot.currency:
            cust_groups[(it.snapshot.customer_party_id, it.snapshot.customer_name, it.snapshot.currency)].append(it)

    customer_summaries: list[CustomerForecastSummary] = []
    for (party_id, cname, curr), items in sorted(cust_groups.items(), key=lambda x: (x[0][2], x[0][1])):
        tot_out = _q2(sum((it.snapshot.confirmed_outstanding for it in items), ZERO))
        tot_exp = _q2(sum((it.expected_collected_in_horizon for it in items), ZERO))
        weighted_p = (
            (tot_exp / tot_out).quantize(Decimal("0.000001"))
            if tot_out > ZERO
            else Decimal("0.000000")
        )
        customer_summaries.append(
            CustomerForecastSummary(
                customer_party_id=party_id,
                customer_name=cname,
                currency=curr,
                eligible_invoice_count=len(items),
                total_confirmed_outstanding=tot_out,
                total_expected_inflow=tot_exp,
                weighted_collection_probability=weighted_p,
                max_customer_prior_cleared_count=max(it.snapshot.customer_prior_cleared_count for it in items),
            )
        )

    assumptions = [
        "Forecast covers verified confirmed outstanding receivables only (net of confirmed credits, waivers, write-offs, and confirmed payments).",
        "Pending allocations (pending_review) do not reduce current confirmed_outstanding until approved.",
        f"Scenario '{scenario}' applies timing-shift sensitivity of {timing_shift_days:+d} days (method={scenario_method}, uncertainty_calibrated={uncertainty_calibrated}); balances B_i are never scaled by arbitrary multipliers.",
        "Distinct currencies are strictly isolated; no implicit FX conversion is applied.",
    ]
    limitations = [
        "Forecasts gross receivables-based cash inflows only; verified cash-outflow schedules are unavailable so total net cash flow is not forecasted.",
        "HighRadius public CSV is never used for original invoice amounts or synthetic payment fabrication.",
        "Conservative/optimistic timing shifts represent scenario sensitivity (empirical delay IQR or prior bounds), not statistically calibrated prediction intervals with guaranteed coverage.",
    ]
    if used_cold_start or data_sufficiency == "insufficient_history":
        limitations.append(
            f"Observed cleared PostgreSQL invoice count ({len(cleared_recs)}) is below threshold ({min_portfolio_cleared}); "
            "cold-start due-date timing prior used and uncertainty intervals remain uncalibrated."
        )

    return CashInflowForecastResult(
        snapshot_as_of=snapshot_date,
        horizon_days=horizon_days,
        scenario=scenario,
        model_name=MODEL_NAME,
        model_version=MODEL_VERSION,
        data_sufficiency=data_sufficiency,
        uncertainty_calibrated=uncertainty_calibrated,
        eligible_invoice_count=len(snapshot.eligible_invoices),
        excluded_invoice_count=len(snapshot.excluded_invoices),
        exclusion_counts=snapshot.exclusion_counts,
        currency_summaries=tuple(currency_summaries),
        invoice_contributions=tuple(contributions),
        daily_buckets=daily_buckets,
        weekly_buckets=weekly_buckets,
        monthly_buckets=monthly_buckets,
        customer_summaries=tuple(customer_summaries),
        model_metadata={
            "observed_cleared_history_count": len(cleared_recs),
            "observed_total_timing_records": len(timing_records),
            "timing_shift_days": timing_shift_days,
            "scenario_method": scenario_method,
            "min_portfolio_cleared": min_portfolio_cleared,
            "min_customer_cleared": min_customer_cleared,
            "min_risk_at_cutoff": min_risk_at_cutoff,
            "reused_phase2_1_models": [
                DelayedEntryCustomerClearanceBaseline.name,
                OutstandingInvoiceAgingBaseline.name,
            ],
        },
        assumptions=tuple(assumptions),
        limitations=tuple(limitations),
    )


def _aggregate_buckets(
    contributions: list[InvoiceForecastContribution],
    snapshot_date: date,
    horizon_days: int,
    *,
    granularity: Literal["daily", "weekly", "monthly"],
) -> tuple[TimeBucketForecast, ...]:
    eligible = [c for c in contributions if c.snapshot.is_eligible and c.snapshot.currency]
    if not eligible:
        return ()

    buckets_by_key: dict[tuple[str, date], dict[str, object]] = {}
    for c in eligible:
        curr = c.snapshot.currency
        assert curr is not None
        for d in range(1, horizon_days + 1):
            day_dt = snapshot_date + timedelta(days=d)
            amt = c.daily_expected_inflows.get(day_dt, ZERO)
            if granularity == "daily":
                b_start = day_dt
                b_end = day_dt
                b_label = day_dt.isoformat()
            elif granularity == "weekly":
                b_start = day_dt - timedelta(days=day_dt.weekday())
                b_end = b_start + timedelta(days=6)
                b_label = f"Week of {b_start.isoformat()}"
            else:
                b_start = day_dt.replace(day=1)
                if b_start.month == 12:
                    next_m = b_start.replace(year=b_start.year + 1, month=1, day=1)
                else:
                    next_m = b_start.replace(month=b_start.month + 1, day=1)
                b_end = next_m - timedelta(days=1)
                b_label = b_start.strftime("%Y-%m")

            key = (curr, b_start)
            entry = buckets_by_key.get(key)
            if entry is None:
                buckets_by_key[key] = {
                    "end": b_end,
                    "label": b_label,
                    "inflow": ZERO,
                    "inv_ids": set(),
                }
                entry = buckets_by_key[key]
            entry["inflow"] = _q2(Decimal(entry["inflow"]) + amt)  # type: ignore[arg-type]
            inv_set: set[UUID] = entry["inv_ids"]  # type: ignore[assignment]
            inv_set.add(c.snapshot.invoice_record_id)

    result: list[TimeBucketForecast] = []
    running_by_curr: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for (curr, b_start) in sorted(buckets_by_key.keys()):
        data = buckets_by_key[(curr, b_start)]
        inflow: Decimal = data["inflow"]  # type: ignore[assignment]
        running_by_curr[curr] = _q2(running_by_curr[curr] + inflow)
        result.append(
            TimeBucketForecast(
                granularity=granularity,
                currency=curr,
                bucket_start_date=b_start,
                bucket_end_date=data["end"],  # type: ignore[arg-type]
                bucket_label=data["label"],  # type: ignore[arg-type]
                expected_inflow=inflow,
                cumulative_expected_inflow=running_by_curr[curr],
                invoice_count=len(data["inv_ids"]),  # type: ignore[arg-type]
            )
        )
    return tuple(result)
