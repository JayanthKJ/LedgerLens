"""Portfolio-level snapshot backtesting with right-censoring and calibration."""

from __future__ import annotations

from abc import ABC, abstractmethod
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, timedelta
import math
import random
from typing import Callable, Iterable, Literal, Optional, Sequence

from pydantic import BaseModel, ConfigDict

from .features import CustomerHistoryFeatures, PointInTimeFeatureStore
from .metrics import (
    CalibrationBucket,
    ProbabilityDefinition,
    compute_brier_score,
    compute_calibration_metrics,
    compute_log_loss,
    compute_roc_auc,
)
from .outcomes import compute_payment_delay_days, is_paid_within_horizon
from .schemas import ForecastingInvoiceRecord

SnapshotHorizonStatus = Literal["valid", "insufficiently_observed"]

DEFAULT_SNAPSHOT_DATES: tuple[date, ...] = (
    date(2019, 6, 30),
    date(2019, 8, 31),
    date(2019, 10, 31),
    date(2019, 12, 31),
    date(2020, 1, 31),
    date(2020, 2, 26),
    # Diagnostic boundary/post-split snapshots to demonstrate censoring detection:
    date(2020, 2, 27),
    date(2020, 3, 31),
    date(2020, 4, 30),
)


def sanitize_records_as_of(
    records: Iterable[ForecastingInvoiceRecord],
    snapshot_date: date,
) -> list[ForecastingInvoiceRecord]:
    """Return records visible at ``snapshot_date`` with future clear dates masked.

    - Records with ``postingDate > snapshot_date`` are excluded completely.
    - Records with ``actualClearDate > snapshot_date`` have ``actualClearDate``
      masked to ``None`` so predictors cannot observe post-snapshot clearances.
    """
    sanitized: list[ForecastingInvoiceRecord] = []
    for rec in records:
        if rec.postingDate > snapshot_date:
            continue
        if rec.actualClearDate is not None and rec.actualClearDate > snapshot_date:
            sanitized.append(rec.model_copy(update={"actualClearDate": None}))
        else:
            sanitized.append(rec)
    return sanitized


def _aging_bucket(signed_days_from_due: int) -> str:
    if signed_days_from_due <= -15:
        return "due_gt_14d"
    if signed_days_from_due <= -1:
        return "due_1_to_14d"
    if signed_days_from_due == 0:
        return "due_today"
    if signed_days_from_due <= 7:
        return "past_due_1_to_7d"
    if signed_days_from_due <= 30:
        return "past_due_8_to_30d"
    return "past_due_gt_30d"


def _historical_reference_dates(
    min_post: date,
    snapshot_date: date,
    horizon_days: int,
    *,
    step_days: int = 14,
) -> list[date]:
    """Generate historical evaluation dates ``t_ref`` whose H-day follow-up completes by ``snapshot_date``."""
    last_ref = snapshot_date - timedelta(days=horizon_days)
    first_ref = min_post + timedelta(days=14)
    if last_ref < first_ref:
        return []
    refs: list[date] = []
    cur = first_ref
    while cur <= last_ref:
        refs.append(cur)
        cur += timedelta(days=step_days)
    if refs and refs[-1] != last_ref:
        refs.append(last_ref)
    return refs


def _laplace_rate(hits: int, total: int, prior_prob: float = 0.5, prior_weight: float = 1.0) -> float:
    return float((hits + prior_weight * prior_prob) / (total + prior_weight))


class PortfolioSnapshotPredictor(ABC):
    """Interface for portfolio-level snapshot clearing probability models."""

    name: str

    @abstractmethod
    def fit(
        self,
        as_of_records: Iterable[ForecastingInvoiceRecord],
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "PortfolioSnapshotPredictor":
        """Fit strictly on records sanitized as of ``snapshot_date``."""

    @abstractmethod
    def predict_clearing_probabilities(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> dict[int, Optional[float]]:
        """Return clearing probabilities P(clear <= snapshot_date + H | open at snapshot_date)."""


class HistoricalPortfolioClearanceRateBaseline(PortfolioSnapshotPredictor):
    """Scoped ``(businessId, currency)`` historical portfolio base rate per horizon."""

    name = "historical_portfolio_clearance_rate"

    def __init__(self, *, reference_step_days: int = 14) -> None:
        self.reference_step_days = reference_step_days
        self._scope_horizon_probs: dict[tuple[str, str, int], float] = {}
        self._global_horizon_probs: dict[int, float] = {}

    def fit(
        self,
        as_of_records: Iterable[ForecastingInvoiceRecord],
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "HistoricalPortfolioClearanceRateBaseline":
        recs = sanitize_records_as_of(as_of_records, snapshot_date)
        self._scope_horizon_probs = {}
        self._global_horizon_probs = {}
        if not recs:
            return self

        min_post = min(r.postingDate for r in recs)
        for h in horizons:
            refs = _historical_reference_dates(
                min_post, snapshot_date, h, step_days=self.reference_step_days
            )
            scope_counts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
            global_hits = 0
            global_total = 0

            for t_ref in refs:
                h_end = t_ref + timedelta(days=h)
                for r in recs:
                    if r.postingDate > t_ref:
                        continue
                    if r.actualClearDate is not None and r.actualClearDate <= t_ref:
                        continue
                    cleared_in_h = r.actualClearDate is not None and r.actualClearDate <= h_end
                    sc = (r.businessId, r.currency)
                    scope_counts[sc][1] += 1
                    global_total += 1
                    if cleared_in_h:
                        scope_counts[sc][0] += 1
                        global_hits += 1

            g_prob = _laplace_rate(global_hits, global_total) if global_total > 0 else 0.5
            self._global_horizon_probs[h] = g_prob
            for sc, (hits, tot) in scope_counts.items():
                self._scope_horizon_probs[(sc[0], sc[1], h)] = _laplace_rate(
                    hits, tot, prior_prob=g_prob, prior_weight=2.0
                )
        return self

    def predict_clearing_probabilities(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> dict[int, Optional[float]]:
        return {
            h: self._scope_horizon_probs.get(
                (record.businessId, record.currency, h),
                self._global_horizon_probs.get(h, 0.5),
            )
            for h in horizons
        }


class OutstandingInvoiceAgingBaseline(PortfolioSnapshotPredictor):
    """Scoped ``(businessId, currency)`` + aging-bucket baseline (no customer ID)."""

    name = "outstanding_invoice_aging_baseline"

    def __init__(self, *, reference_step_days: int = 14) -> None:
        self.reference_step_days = reference_step_days
        self._bucket_probs: dict[tuple[str, str, str, int], float] = {}
        self._scope_probs: dict[tuple[str, str, int], float] = {}
        self._global_probs: dict[int, float] = {}

    def fit(
        self,
        as_of_records: Iterable[ForecastingInvoiceRecord],
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "OutstandingInvoiceAgingBaseline":
        recs = sanitize_records_as_of(as_of_records, snapshot_date)
        self._bucket_probs = {}
        self._scope_probs = {}
        self._global_probs = {}
        if not recs:
            return self

        min_post = min(r.postingDate for r in recs)
        for h in horizons:
            refs = _historical_reference_dates(
                min_post, snapshot_date, h, step_days=self.reference_step_days
            )
            bucket_counts: dict[tuple[str, str, str], list[int]] = defaultdict(lambda: [0, 0])
            scope_counts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
            global_hits = 0
            global_total = 0

            for t_ref in refs:
                h_end = t_ref + timedelta(days=h)
                for r in recs:
                    if r.postingDate > t_ref:
                        continue
                    if r.actualClearDate is not None and r.actualClearDate <= t_ref:
                        continue
                    bucket = _aging_bucket((t_ref - r.dueDate).days)
                    cleared_in_h = r.actualClearDate is not None and r.actualClearDate <= h_end
                    sc = (r.businessId, r.currency)
                    bk = (r.businessId, r.currency, bucket)
                    bucket_counts[bk][1] += 1
                    scope_counts[sc][1] += 1
                    global_total += 1
                    if cleared_in_h:
                        bucket_counts[bk][0] += 1
                        scope_counts[sc][0] += 1
                        global_hits += 1

            g_prob = _laplace_rate(global_hits, global_total) if global_total > 0 else 0.5
            self._global_probs[h] = g_prob
            for sc, (hits, tot) in scope_counts.items():
                self._scope_probs[(sc[0], sc[1], h)] = _laplace_rate(
                    hits, tot, prior_prob=g_prob, prior_weight=2.0
                )
            for bk, (hits, tot) in bucket_counts.items():
                sc_prob = self._scope_probs.get((bk[0], bk[1], h), g_prob)
                self._bucket_probs[(bk[0], bk[1], bk[2], h)] = _laplace_rate(
                    hits, tot, prior_prob=sc_prob, prior_weight=5.0
                )
        return self

    def predict_clearing_probabilities(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> dict[int, Optional[float]]:
        bucket = _aging_bucket(features.signedDaysFromDueAtCutoff)
        return {
            h: self._bucket_probs.get(
                (record.businessId, record.currency, bucket, h),
                self._scope_probs.get(
                    (record.businessId, record.currency, h),
                    self._global_probs.get(h, 0.5),
                ),
            )
            for h in horizons
        }


class HistoricalCustomerClearanceBaseline(PortfolioSnapshotPredictor):
    """Legacy Phase 2.1.1 cleared-only customer conditional clearance baseline.

    Preserved unchanged for reproducibility and comparison against
    :class:`CensoringAwareCustomerClearanceBaseline`. Note: this legacy
    estimator omits unpaid-at-cutoff invoices from its survival denominator.
    """

    name = "historical_customer_clearance_baseline"

    def __init__(self, *, shrinkage_k: float = 5.0, reference_step_days: int = 14) -> None:
        if shrinkage_k <= 0:
            raise ValueError(f"shrinkage_k must be positive, got {shrinkage_k}")
        self.shrinkage_k = shrinkage_k
        self._aging_fallback = OutstandingInvoiceAgingBaseline(
            reference_step_days=reference_step_days
        )
        self._cust_sorted_delays: dict[tuple[str, str, str], list[int]] = {}

    def fit(
        self,
        as_of_records: Iterable[ForecastingInvoiceRecord],
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "HistoricalCustomerClearanceBaseline":
        recs = sanitize_records_as_of(as_of_records, snapshot_date)
        self._aging_fallback.fit(recs, snapshot_date, horizons=horizons)

        cust_delays: dict[tuple[str, str, str], list[int]] = defaultdict(list)
        for rec in recs:
            if rec.actualClearDate is None or rec.actualClearDate > snapshot_date:
                continue
            delay = compute_payment_delay_days(rec)
            if delay is not None:
                cust_delays[rec.scopedCustomerKey].append(delay)
        for key in cust_delays:
            cust_delays[key].sort()
        self._cust_sorted_delays = dict(cust_delays)
        return self

    def predict_clearing_probabilities(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> dict[int, Optional[float]]:
        fallback_probs = self._aging_fallback.predict_clearing_probabilities(
            record, features, snapshot_date, horizons=horizons
        )
        delays = self._cust_sorted_delays.get(record.scopedCustomerKey, [])
        if not delays:
            return fallback_probs

        elapsed_from_due = features.signedDaysFromDueAtCutoff
        idx_gt_elapsed = bisect_right(delays, elapsed_from_due)
        n_surv = len(delays) - idx_gt_elapsed
        if n_surv <= 0:
            return fallback_probs

        out: dict[int, Optional[float]] = {}
        weight = n_surv / (n_surv + self.shrinkage_k)
        for h in horizons:
            base_p = fallback_probs[h]
            assert base_p is not None
            idx_le_end = bisect_right(delays, elapsed_from_due + h)
            n_cleared_in_window = max(0, idx_le_end - idx_gt_elapsed)
            cust_p = n_cleared_in_window / n_surv
            blended = weight * cust_p + (1.0 - weight) * base_p
            out[h] = min(max(float(blended), 1e-4), 1.0 - 1e-4)
        return out


def fit_kaplan_meier_survival(
    events: Sequence[tuple[int, bool]],
) -> tuple[tuple[int, ...], tuple[float, ...]]:
    """Compute discrete right-continuous Kaplan-Meier survival curve ``S(t) = P(T > t)``.

    Args:
        events: Sequence of ``(time_days, is_observed_payment)`` where
            ``time_days = actualClearDate - dueDate`` when ``is_observed_payment``
            is ``True``, and ``time_days = snapshot_date - dueDate`` when right-censored.

    Returns:
        Sorted distinct event/censoring times and corresponding survival values ``S(t)``.
        At any discrete time ``t``, observed payment events are processed before
        right-censorings per standard Kaplan-Meier convention.
    """
    if not events:
        return (), ()

    counts_by_time: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for t_val, is_event in events:
        if is_event:
            counts_by_time[t_val][0] += 1
        else:
            counts_by_time[t_val][1] += 1

    n_at_risk = len(events)
    surv = 1.0
    km_times: list[int] = []
    km_surv: list[float] = []

    for t_val in sorted(counts_by_time):
        d_events, c_censored = counts_by_time[t_val]
        if n_at_risk > 0 and d_events > 0:
            surv *= 1.0 - (d_events / n_at_risk)
        km_times.append(t_val)
        km_surv.append(surv)
        n_at_risk -= d_events + c_censored

    return tuple(km_times), tuple(km_surv)


def lookup_km_survival(
    km_times: Sequence[int],
    km_surv: Sequence[float],
    t_val: int,
) -> float:
    """Evaluate right-continuous Kaplan-Meier survival ``S(t_val) = P(T > t_val)``."""
    if not km_times:
        return 1.0
    idx = bisect_right(km_times, t_val) - 1
    return 1.0 if idx < 0 else float(km_surv[idx])


class CensoringAwareCustomerClearanceBaseline(PortfolioSnapshotPredictor):
    """Phase 2.1.3 censoring-aware Kaplan-Meier baseline (assumes common entry).

    Preserved for comparison against :class:`DelayedEntryCustomerClearanceBaseline`.
    Includes cleared events and unpaid right-censored invoices observed on/before
    ``snapshot_date``, but initializes the risk set at ``len(events)`` without
    left-truncation filtering by ``postingDate - dueDate``.
    """

    name = "censoring_aware_customer_clearance_baseline"

    def __init__(
        self,
        *,
        shrinkage_k: float = 5.0,
        min_customer_cleared: int = 3,
        min_risk_at_cutoff: int = 2,
        reference_step_days: int = 14,
        prob_eps: float = 1e-4,
    ) -> None:
        if shrinkage_k <= 0:
            raise ValueError(f"shrinkage_k must be positive, got {shrinkage_k}")
        if min_customer_cleared < 1:
            raise ValueError(f"min_customer_cleared must be >= 1, got {min_customer_cleared}")
        if min_risk_at_cutoff < 1:
            raise ValueError(f"min_risk_at_cutoff must be >= 1, got {min_risk_at_cutoff}")
        if not (0.0 < prob_eps < 0.5):
            raise ValueError(f"prob_eps must be in (0, 0.5), got {prob_eps}")

        self.shrinkage_k = shrinkage_k
        self.min_customer_cleared = min_customer_cleared
        self.min_risk_at_cutoff = min_risk_at_cutoff
        self.prob_eps = prob_eps
        self._aging_fallback = OutstandingInvoiceAgingBaseline(
            reference_step_days=reference_step_days
        )
        self._cust_records: dict[
            tuple[str, str, str], list[tuple[tuple[str, int, str], int, bool]]
        ] = {}
        self._cust_entry_lookup: dict[tuple[str, int, str], tuple[int, bool]] = {}
        self._km_cache: dict[
            tuple[tuple[str, str, str], Optional[tuple[int, bool]]],
            tuple[int, tuple[int, ...], tuple[float, ...], tuple[int, ...]],
        ] = {}

    def fit(
        self,
        as_of_records: Iterable[ForecastingInvoiceRecord],
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "CensoringAwareCustomerClearanceBaseline":
        recs = sanitize_records_as_of(as_of_records, snapshot_date)
        self._aging_fallback.fit(recs, snapshot_date, horizons=horizons)

        cust_records: dict[
            tuple[str, str, str], list[tuple[tuple[str, int, str], int, bool]]
        ] = defaultdict(list)
        entry_lookup: dict[tuple[str, int, str], tuple[int, bool]] = {}

        for rec in recs:
            rec_key = (rec.sourceDataset, rec.sourceRowId, rec.sourceDocumentId)
            if rec.actualClearDate is not None and rec.actualClearDate <= snapshot_date:
                t_val = (rec.actualClearDate - rec.dueDate).days
                is_event = True
            else:
                t_val = (snapshot_date - rec.dueDate).days
                is_event = False
            cust_records[rec.scopedCustomerKey].append((rec_key, t_val, is_event))
            entry_lookup[rec_key] = (t_val, is_event)

        self._cust_records = dict(cust_records)
        self._cust_entry_lookup = entry_lookup
        self._km_cache = {}
        return self

    def _get_customer_km_without_target(
        self,
        cust_scope: tuple[str, str, str],
        target_key: tuple[str, int, str],
    ) -> tuple[int, tuple[int, ...], tuple[float, ...], tuple[int, ...]]:
        all_items = self._cust_records.get(cust_scope, [])
        if not all_items:
            return 0, (), (), ()

        excluded_entry = self._cust_entry_lookup.get(target_key)
        cache_key = (cust_scope, excluded_entry)
        cached = self._km_cache.get(cache_key)
        if cached is not None:
            return cached

        events: list[tuple[int, bool]] = []
        skipped_one = False
        n_cleared = 0
        all_times: list[int] = []
        for _, t_val, is_event in all_items:
            if not skipped_one and excluded_entry is not None and (t_val, is_event) == excluded_entry:
                # Skip strictly one matching (t_val, is_event) entry for target exclusion
                skipped_one = True
                continue
            events.append((t_val, is_event))
            all_times.append(t_val)
            if is_event:
                n_cleared += 1

        all_times.sort()
        km_times, km_surv = fit_kaplan_meier_survival(events)
        result = (n_cleared, km_times, km_surv, tuple(all_times))
        self._km_cache[cache_key] = result
        return result

    def predict_clearing_probabilities(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> dict[int, Optional[float]]:
        fallback_probs = self._aging_fallback.predict_clearing_probabilities(
            record, features, snapshot_date, horizons=horizons
        )
        bounded_fallback = {
            h: min(max(float(fallback_probs[h] if fallback_probs[h] is not None else 0.5), self.prob_eps), 1.0 - self.prob_eps)
            for h in horizons
        }

        target_key = (record.sourceDataset, record.sourceRowId, record.sourceDocumentId)
        n_cleared, km_times, km_surv, sorted_times = self._get_customer_km_without_target(
            record.scopedCustomerKey, target_key
        )
        if n_cleared < self.min_customer_cleared or not km_times:
            return bounded_fallback

        elapsed_from_due = (snapshot_date - record.dueDate).days
        n_risk = len(sorted_times) - bisect_right(sorted_times, elapsed_from_due)
        if n_risk < self.min_risk_at_cutoff:
            return bounded_fallback

        s_el = lookup_km_survival(km_times, km_surv, elapsed_from_due)
        if s_el <= 1e-6:
            return bounded_fallback

        out: dict[int, Optional[float]] = {}
        weight = n_risk / (n_risk + self.shrinkage_k)
        for h in horizons:
            base_p = bounded_fallback[h]
            s_end = lookup_km_survival(km_times, km_surv, elapsed_from_due + h)
            p_km = min(max(1.0 - (s_end / s_el), 0.0), 1.0)
            blended = weight * p_km + (1.0 - weight) * base_p
            out[h] = min(max(float(blended), self.prob_eps), 1.0 - self.prob_eps)
        return out


def fit_delayed_entry_kaplan_meier_survival(
    intervals: Sequence[tuple[int, int, bool]],
) -> tuple[tuple[int, ...], tuple[float, ...], tuple[int, ...], tuple[int, ...]]:
    """Compute delayed-entry (left-truncated) Kaplan-Meier survival curve.

    Each observation is ``(entry_time, exit_time, is_observed_payment)`` where:
    - ``entry_time = postingDate - dueDate``
    - ``exit_time = actualClearDate - dueDate`` when ``is_observed_payment`` is ``True``
    - ``exit_time = snapshot_date - dueDate`` when right-censored (``False``)

    The risk set at discrete time ``t`` is ``{j : entry_time_j <= t <= exit_time_j}``:
    entries at ``t`` enter before payment events at ``t``, payment events are
    processed before right-censorings at ``t``, and all exits at ``t`` leave the
    risk set immediately after ``t``.

    Returns:
        ``(times, surv_probs, risk_counts, event_counts)`` at distinct sorted times.
    """
    if not intervals:
        return (), (), (), ()

    entries_by_t: dict[int, int] = defaultdict(int)
    events_by_t: dict[int, int] = defaultdict(int)
    censors_by_t: dict[int, int] = defaultdict(int)
    all_t: set[int] = set()

    for entry_t, exit_t, is_event in intervals:
        if entry_t > exit_t:
            raise ValueError(
                f"Invalid survival interval: entry_time ({entry_t}) > exit_time ({exit_t})."
            )
        entries_by_t[entry_t] += 1
        all_t.add(entry_t)
        all_t.add(exit_t)
        if is_event:
            events_by_t[exit_t] += 1
        else:
            censors_by_t[exit_t] += 1

    n_at_risk = 0
    surv = 1.0
    km_times: list[int] = []
    km_surv: list[float] = []
    km_risk: list[int] = []
    km_events: list[int] = []

    for t_val in sorted(all_t):
        n_at_risk += entries_by_t.get(t_val, 0)
        d_events = events_by_t.get(t_val, 0)
        c_censored = censors_by_t.get(t_val, 0)

        if n_at_risk > 0 and d_events > 0:
            surv *= 1.0 - (d_events / n_at_risk)

        km_times.append(t_val)
        km_surv.append(surv)
        km_risk.append(n_at_risk)
        km_events.append(d_events)

        n_at_risk -= d_events + c_censored

    return tuple(km_times), tuple(km_surv), tuple(km_risk), tuple(km_events)


def lookup_conditional_delayed_entry_prob(
    km_times: Sequence[int],
    km_risk: Sequence[int],
    km_events: Sequence[int],
    start_time: int,
    end_time: int,
) -> float:
    """Compute conditional clearing probability ``P(T <= end_time | T > start_time)``.

    Evaluates ``1 - prod_{start_time < u <= end_time} (1 - d_u / n_u)`` directly over
    the delayed-entry risk set so earlier empty-risk-set depletion cannot poison
    ``S(start_time)`` via division by zero.
    """
    if end_time <= start_time or not km_times:
        return 0.0

    idx = bisect_right(km_times, start_time)
    end_idx = bisect_right(km_times, end_time)
    cond_surv = 1.0
    for pos in range(idx, end_idx):
        n_u = km_risk[pos]
        d_u = km_events[pos]
        if n_u > 0 and d_u > 0:
            cond_surv *= 1.0 - (d_u / n_u)
    return min(max(1.0 - cond_surv, 0.0), 1.0)


class DelayedEntryCustomerClearanceBaseline(PortfolioSnapshotPredictor):
    """Delayed-entry (left-truncated) censoring-aware Kaplan-Meier customer baseline.

    Correctly enforces ``entryTime = postingDate - dueDate <= t <= exitTime``
    so historical invoices never enter the risk set prior to their posting date.
    Excludes the target invoice from its own risk set and falls back to
    :class:`OutstandingInvoiceAgingBaseline` when customer history is below
    ``min_customer_cleared`` or ``min_risk_at_cutoff``.
    """

    name = "delayed_entry_customer_clearance_baseline"

    def __init__(
        self,
        *,
        shrinkage_k: float = 5.0,
        min_customer_cleared: int = 3,
        min_risk_at_cutoff: int = 2,
        reference_step_days: int = 14,
        prob_eps: float = 1e-4,
    ) -> None:
        if shrinkage_k <= 0:
            raise ValueError(f"shrinkage_k must be positive, got {shrinkage_k}")
        if min_customer_cleared < 1:
            raise ValueError(f"min_customer_cleared must be >= 1, got {min_customer_cleared}")
        if min_risk_at_cutoff < 1:
            raise ValueError(f"min_risk_at_cutoff must be >= 1, got {min_risk_at_cutoff}")
        if not (0.0 < prob_eps < 0.5):
            raise ValueError(f"prob_eps must be in (0, 0.5), got {prob_eps}")

        self.shrinkage_k = shrinkage_k
        self.min_customer_cleared = min_customer_cleared
        self.min_risk_at_cutoff = min_risk_at_cutoff
        self.prob_eps = prob_eps
        self._aging_fallback = OutstandingInvoiceAgingBaseline(
            reference_step_days=reference_step_days
        )
        self._cust_intervals: dict[
            tuple[str, str, str], list[tuple[int, int, bool]]
        ] = {}
        self._entry_lookup: dict[tuple[str, int, str], tuple[int, int, bool]] = {}
        self._km_cache: dict[
            tuple[tuple[str, str, str], Optional[tuple[int, int, bool]]],
            tuple[
                int,
                tuple[int, ...],
                tuple[float, ...],
                tuple[int, ...],
                tuple[int, ...],
                tuple[tuple[int, int], ...],
            ],
        ] = {}

    def fit(
        self,
        as_of_records: Iterable[ForecastingInvoiceRecord],
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "DelayedEntryCustomerClearanceBaseline":
        recs = sanitize_records_as_of(as_of_records, snapshot_date)
        self._aging_fallback.fit(recs, snapshot_date, horizons=horizons)

        cust_intervals: dict[tuple[str, str, str], list[tuple[int, int, bool]]] = defaultdict(
            list
        )
        entry_lookup: dict[tuple[str, int, str], tuple[int, int, bool]] = {}

        for rec in recs:
            rec_key = (rec.sourceDataset, rec.sourceRowId, rec.sourceDocumentId)
            entry_t = (rec.postingDate - rec.dueDate).days
            if rec.actualClearDate is not None and rec.actualClearDate <= snapshot_date:
                exit_t = (rec.actualClearDate - rec.dueDate).days
                is_event = True
            else:
                exit_t = (snapshot_date - rec.dueDate).days
                is_event = False
            interval = (entry_t, exit_t, is_event)
            cust_intervals[rec.scopedCustomerKey].append(interval)
            entry_lookup[rec_key] = interval

        self._cust_intervals = dict(cust_intervals)
        self._entry_lookup = entry_lookup
        self._km_cache = {}
        return self

    def _get_customer_km_without_target(
        self,
        cust_scope: tuple[str, str, str],
        target_key: tuple[str, int, str],
    ) -> tuple[
        int,
        tuple[int, ...],
        tuple[float, ...],
        tuple[int, ...],
        tuple[int, ...],
        tuple[tuple[int, int], ...],
    ]:
        all_items = self._cust_intervals.get(cust_scope, [])
        if not all_items:
            return 0, (), (), (), (), ()

        excluded_entry = self._entry_lookup.get(target_key)
        cache_key = (cust_scope, excluded_entry)
        cached = self._km_cache.get(cache_key)
        if cached is not None:
            return cached

        filtered: list[tuple[int, int, bool]] = []
        skipped_one = False
        n_cleared = 0
        span_list: list[tuple[int, int]] = []
        for interval in all_items:
            if not skipped_one and excluded_entry is not None and interval == excluded_entry:
                skipped_one = True
                continue
            filtered.append(interval)
            span_list.append((interval[0], interval[1]))
            if interval[2]:
                n_cleared += 1

        km_times, km_surv, km_risk, km_events = fit_delayed_entry_kaplan_meier_survival(filtered)
        result = (n_cleared, km_times, km_surv, km_risk, km_events, tuple(span_list))
        self._km_cache[cache_key] = result
        return result

    def predict_clearing_probabilities(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        snapshot_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> dict[int, Optional[float]]:
        fallback_probs = self._aging_fallback.predict_clearing_probabilities(
            record, features, snapshot_date, horizons=horizons
        )
        bounded_fallback = {
            h: min(
                max(
                    float(fallback_probs[h] if fallback_probs[h] is not None else 0.5),
                    self.prob_eps,
                ),
                1.0 - self.prob_eps,
            )
            for h in horizons
        }

        target_key = (record.sourceDataset, record.sourceRowId, record.sourceDocumentId)
        (
            n_cleared,
            km_times,
            _km_surv,
            km_risk,
            km_events,
            spans,
        ) = self._get_customer_km_without_target(record.scopedCustomerKey, target_key)
        if n_cleared < self.min_customer_cleared or not km_times:
            return bounded_fallback

        elapsed_from_due = (snapshot_date - record.dueDate).days
        # Historical observations genuinely active in the risk set immediately past elapsed_from_due:
        # entry_time <= elapsed_from_due < exit_time
        n_risk = sum(
            1 for entry_t, exit_t in spans if entry_t <= elapsed_from_due < exit_t
        )
        if n_risk < self.min_risk_at_cutoff:
            return bounded_fallback

        out: dict[int, Optional[float]] = {}
        weight = n_risk / (n_risk + self.shrinkage_k)
        for h in horizons:
            base_p = bounded_fallback[h]
            p_km = lookup_conditional_delayed_entry_prob(
                km_times, km_risk, km_events, elapsed_from_due, elapsed_from_due + h
            )
            blended = weight * p_km + (1.0 - weight) * base_p
            out[h] = min(max(float(blended), self.prob_eps), 1.0 - self.prob_eps)
        return out


class MetricConfidenceInterval(BaseModel):
    """Percentile confidence interval from invoice-level clustered bootstrap."""

    model_config = ConfigDict(frozen=True)

    pointEstimate: Optional[float] = None
    bootstrapMean: Optional[float] = None
    bootstrapStdError: Optional[float] = None
    ciLower95: Optional[float] = None
    ciUpper95: Optional[float] = None
    validBootstrapDraws: int = 0


class HorizonClusteredBootstrapCI(BaseModel):
    """95% clustered bootstrap confidence intervals for a horizon."""

    model_config = ConfigDict(frozen=True)

    horizonDays: int
    nObservations: int
    nUniqueInvoices: int
    nBootstrap: int
    seed: int
    brierScore: MetricConfidenceInterval
    rocAuc: MetricConfidenceInterval
    expectedCalibrationError: MetricConfidenceInterval


class SnapshotIndependenceSummary(BaseModel):
    """Invoice-level clustering and repeated-observation diagnostics."""

    model_config = ConfigDict(frozen=True)

    totalObservations: int
    uniqueInvoiceCount: int
    uniqueCustomerCount: int
    uniqueScopedCustomerCount: int
    observationsPerInvoiceDistribution: dict[int, int]
    multiSnapshotInvoiceCount: int
    repeatedObservationCount: int
    snapshotSampleSizes: dict[str, int]


class SnapshotHorizonResult(BaseModel):
    """Evaluation metrics for one ``(snapshotDate, horizonDays)`` cell."""

    model_config = ConfigDict(frozen=True)

    snapshotDate: date
    horizonDays: int
    status: SnapshotHorizonStatus
    insufficiencyReason: Optional[str] = None
    probabilityDefinition: ProbabilityDefinition = "horizon_clearing_within_snapshot"
    followUpDaysAvailable: int
    totalPostedBySnapshot: int
    totalOutstandingAtSnapshot: int
    unknownOutcomeCount: int
    validLabelCount: int
    censoredExcludedCount: int
    labelCoverage: float
    predictedCount: int
    predictionCoverage: float
    actualClearedCount: Optional[int] = None
    predictedExpectedClearedCount: Optional[float] = None
    collectionCountError: Optional[float] = None
    observedClearanceRate: Optional[float] = None
    predictedClearanceRate: Optional[float] = None
    brierScore: Optional[float] = None
    logLoss: Optional[float] = None
    rocAuc: Optional[float] = None
    expectedCalibrationError: Optional[float] = None
    calibrationBuckets: tuple[CalibrationBucket, ...] = ()


class PortfolioSnapshotModelSummary(BaseModel):
    """Aggregated portfolio snapshot performance across valid snapshots for one model."""

    model_config = ConfigDict(frozen=True)

    modelName: str
    probabilityDefinition: ProbabilityDefinition = "horizon_clearing_within_snapshot"
    bySnapshotHorizon: tuple[SnapshotHorizonResult, ...]
    pooledValidByHorizon: dict[int, SnapshotHorizonResult]
    pooledByHistoryVolume: dict[str, dict[int, SnapshotHorizonResult]] = {}
    clusteredBootstrapCIs: dict[int, HorizonClusteredBootstrapCI] = {}


class PortfolioSnapshotBacktestReport(BaseModel):
    """Full portfolio snapshot backtest report."""

    model_config = ConfigDict(frozen=True)

    snapshotDates: tuple[date, ...]
    horizons: tuple[int, ...]
    observationCutoff: date
    minLabelCoverage: float
    independenceSummaryByHorizon: dict[int, SnapshotIndependenceSummary] = {}
    probabilityDefinitionNote: str = (
        "Measures P(actualClearDate <= T0 + H | outstanding at T0) strictly for "
        "snapshots with sufficient follow-up (T0 + H <= observationCutoff) and "
        "complete/non-contaminated outcome labels. Snapshots contaminated by the "
        "2020-02-27 open-record holdout or truncated follow-up are marked "
        "insufficiently_observed."
    )
    models: dict[str, PortfolioSnapshotModelSummary]


def _evaluate_snapshot_horizon_cell(
    *,
    snapshot_date: date,
    horizon_days: int,
    observation_cutoff: date,
    total_posted: int,
    records: Sequence[ForecastingInvoiceRecord],
    preds: Sequence[Optional[float]],
    min_label_coverage: float,
    num_calibration_bins: int,
) -> SnapshotHorizonResult:
    n_out = len(records)
    follow_up_days = (observation_cutoff - snapshot_date).days
    unknown_count = sum(1 for r in records if r.actualClearDate is None)
    predicted_count = sum(1 for p in preds if p is not None)
    pred_cov = float(predicted_count / n_out) if n_out > 0 else 0.0

    labels = [
        is_paid_within_horizon(
            rec,
            snapshot_date,
            horizon_days,
            observation_cutoff=observation_cutoff,
        )
        for rec in records
    ]

    valid_pairs = [
        (lbl, float(pr))
        for lbl, pr in zip(labels, preds)
        if lbl is not None and pr is not None
    ]
    valid_label_count = sum(1 for lbl in labels if lbl is not None)
    censored_count = n_out - valid_label_count
    label_cov = float(valid_label_count / n_out) if n_out > 0 else 0.0

    reason: Optional[str] = None
    if n_out == 0:
        reason = "No outstanding invoices at snapshot date."
    elif snapshot_date + timedelta(days=horizon_days) > observation_cutoff:
        reason = (
            f"Insufficient follow-up window: {follow_up_days}d available "
            f"< {horizon_days}d horizon before observationCutoff ({observation_cutoff})."
        )
    elif label_cov < min_label_coverage:
        reason = (
            f"Label coverage {label_cov:.2%} is below min_label_coverage "
            f"{min_label_coverage:.0%} ({unknown_count} unknown-outcome / "
            f"{censored_count} censored outstanding records)."
        )

    if reason is not None or not valid_pairs:
        return SnapshotHorizonResult(
            snapshotDate=snapshot_date,
            horizonDays=horizon_days,
            status="insufficiently_observed",
            insufficiencyReason=reason or "No valid predictions/labels available.",
            followUpDaysAvailable=follow_up_days,
            totalPostedBySnapshot=total_posted,
            totalOutstandingAtSnapshot=n_out,
            unknownOutcomeCount=unknown_count,
            validLabelCount=valid_label_count,
            censoredExcludedCount=censored_count,
            labelCoverage=label_cov,
            predictedCount=predicted_count,
            predictionCoverage=pred_cov,
        )

    v_labels = [pair[0] for pair in valid_pairs]
    v_probs = [pair[1] for pair in valid_pairs]
    actual_cleared = sum(1 for x in v_labels if x)
    expected_cleared = float(sum(v_probs))
    ece, cal_buckets = compute_calibration_metrics(
        v_labels, v_probs, num_bins=num_calibration_bins
    )

    return SnapshotHorizonResult(
        snapshotDate=snapshot_date,
        horizonDays=horizon_days,
        status="valid",
        followUpDaysAvailable=follow_up_days,
        totalPostedBySnapshot=total_posted,
        totalOutstandingAtSnapshot=n_out,
        unknownOutcomeCount=unknown_count,
        validLabelCount=valid_label_count,
        censoredExcludedCount=censored_count,
        labelCoverage=label_cov,
        predictedCount=predicted_count,
        predictionCoverage=pred_cov,
        actualClearedCount=actual_cleared,
        predictedExpectedClearedCount=expected_cleared,
        collectionCountError=expected_cleared - float(actual_cleared),
        observedClearanceRate=float(actual_cleared / len(v_labels)),
        predictedClearanceRate=float(expected_cleared / len(v_labels)),
        brierScore=compute_brier_score(v_labels, v_probs),
        logLoss=compute_log_loss(v_labels, v_probs),
        rocAuc=compute_roc_auc(v_labels, v_probs),
        expectedCalibrationError=ece,
        calibrationBuckets=cal_buckets,
    )


def _history_bucket(prior_cleared: int) -> str:
    if prior_cleared == 0:
        return "0"
    if prior_cleared <= 4:
        return "1-4"
    if prior_cleared <= 19:
        return "5-19"
    return "20+"


def _linear_percentile(sorted_vals: Sequence[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = q * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def _summarize_bootstrap_draws(
    point_est: Optional[float],
    draws: list[float],
) -> MetricConfidenceInterval:
    if not draws:
        return MetricConfidenceInterval(pointEstimate=point_est, validBootstrapDraws=0)
    s_draws = sorted(draws)
    mean_v = float(sum(s_draws) / len(s_draws))
    if len(s_draws) > 1:
        var_v = sum((x - mean_v) ** 2 for x in s_draws) / (len(s_draws) - 1)
        std_v = float(math.sqrt(var_v))
    else:
        std_v = 0.0
    return MetricConfidenceInterval(
        pointEstimate=point_est,
        bootstrapMean=mean_v,
        bootstrapStdError=std_v,
        ciLower95=_linear_percentile(s_draws, 0.025),
        ciUpper95=_linear_percentile(s_draws, 0.975),
        validBootstrapDraws=len(s_draws),
    )


def compute_clustered_bootstrap_cis(
    observations: Sequence[tuple[str, bool, float]],
    *,
    horizon_days: int,
    n_bootstrap: int = 1000,
    seed: int = 42,
    num_calibration_bins: int = 10,
) -> HorizonClusteredBootstrapCI:
    """Compute 95% CIs by resampling invoice IDs and keeping all snapshot rows per invoice.

    Args:
        observations: Sequence of ``(invoice_cluster_key, label, predicted_prob)``.
    """
    if n_bootstrap < 1:
        raise ValueError(f"n_bootstrap must be >= 1, got {n_bootstrap}")
    if not observations:
        raise ValueError("observations must be non-empty.")

    # Pre-index distinct probabilities in ascending order so bootstrap AUC runs in O(K)
    # without sorting inside the bootstrap loop while matching Mann-Whitney U exactly.
    distinct_probs = sorted({min(max(float(pr), 0.0), 1.0) for _, _, pr in observations})
    prob_to_rank = {p: idx for idx, p in enumerate(distinct_probs)}
    num_ranks = len(distinct_probs)

    clusters: dict[str, list[tuple[bool, float, float, int, int]]] = defaultdict(list)
    all_y: list[bool] = []
    all_p: list[float] = []
    for inv_key, lbl, pr in observations:
        p = min(max(float(pr), 0.0), 1.0)
        sq_err = ((1.0 if lbl else 0.0) - p) ** 2
        b_idx = min(int(p * num_calibration_bins), num_calibration_bins - 1)
        r_idx = prob_to_rank[p]
        clusters[inv_key].append((lbl, p, sq_err, b_idx, r_idx))
        all_y.append(lbl)
        all_p.append(p)

    point_brier = compute_brier_score(all_y, all_p)
    point_auc = compute_roc_auc(all_y, all_p)
    point_ece, _ = compute_calibration_metrics(all_y, all_p, num_bins=num_calibration_bins)

    cluster_list = list(clusters.values())
    m_clusters = len(cluster_list)
    rng = random.Random(seed)

    brier_draws: list[float] = []
    auc_draws: list[float] = []
    ece_draws: list[float] = []

    for _ in range(n_bootstrap):
        chosen = rng.choices(cluster_list, k=m_clusters)
        n_obs = 0
        sum_sq = 0.0
        bin_p = [0.0] * num_calibration_bins
        bin_y = [0] * num_calibration_bins
        rank_pos = [0] * num_ranks
        rank_tot = [0] * num_ranks
        n_pos = 0

        for inv_rows in chosen:
            for lbl, p, sq_err, b_idx, r_idx in inv_rows:
                n_obs += 1
                sum_sq += sq_err
                bin_p[b_idx] += p
                rank_tot[r_idx] += 1
                if lbl:
                    bin_y[b_idx] += 1
                    rank_pos[r_idx] += 1
                    n_pos += 1

        brier_draws.append(sum_sq / n_obs)

        ece_val = 0.0
        for bi in range(num_calibration_bins):
            if bin_y[bi] or bin_p[bi]:
                ece_val += abs(bin_y[bi] - bin_p[bi]) / n_obs
        ece_draws.append(ece_val)

        n_neg = n_obs - n_pos
        if n_pos > 0 and n_neg > 0:
            cum_before = 0
            pos_rank_sum = 0.0
            for r_idx in range(num_ranks):
                tot = rank_tot[r_idx]
                if tot == 0:
                    continue
                pos = rank_pos[r_idx]
                if pos > 0:
                    avg_rank = cum_before + (tot + 1) / 2.0
                    pos_rank_sum += pos * avg_rank
                cum_before += tot
            auc_val = (pos_rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
            auc_draws.append(auc_val)

    return HorizonClusteredBootstrapCI(
        horizonDays=horizon_days,
        nObservations=len(observations),
        nUniqueInvoices=m_clusters,
        nBootstrap=n_bootstrap,
        seed=seed,
        brierScore=_summarize_bootstrap_draws(point_brier, brier_draws),
        rocAuc=_summarize_bootstrap_draws(point_auc, auc_draws),
        expectedCalibrationError=_summarize_bootstrap_draws(point_ece, ece_draws),
    )


def compute_snapshot_independence_summary(
    records_by_snapshot: Sequence[tuple[date, Sequence[ForecastingInvoiceRecord]]],
) -> SnapshotIndependenceSummary:
    """Measure invoice-level and customer-level repetition across snapshots."""
    obs_per_inv: Counter[str] = Counter()
    cust_ids: set[str] = set()
    scoped_custs: set[tuple[str, str, str]] = set()
    snap_sizes: dict[str, int] = {}
    total_obs = 0

    for t0, recs in records_by_snapshot:
        snap_sizes[t0.isoformat()] = len(recs)
        total_obs += len(recs)
        for rec in recs:
            obs_per_inv[rec.sourceDocumentId] += 1
            cust_ids.add(rec.customerId)
            scoped_custs.add(rec.scopedCustomerKey)

    obs_dist = dict(sorted(Counter(obs_per_inv.values()).items()))
    multi_count = sum(1 for c in obs_per_inv.values() if c >= 2)
    return SnapshotIndependenceSummary(
        totalObservations=total_obs,
        uniqueInvoiceCount=len(obs_per_inv),
        uniqueCustomerCount=len(cust_ids),
        uniqueScopedCustomerCount=len(scoped_custs),
        observationsPerInvoiceDistribution=obs_dist,
        multiSnapshotInvoiceCount=multi_count,
        repeatedObservationCount=total_obs - len(obs_per_inv),
        snapshotSampleSizes=snap_sizes,
    )


def _aggregate_pooled_records(
    *,
    horizon_days: int,
    snapshot_date: date,
    follow_up_days: int,
    total_posted: int,
    labels: Sequence[bool],
    probs: Sequence[float],
    num_calibration_bins: int,
) -> SnapshotHorizonResult:
    actual_cleared = sum(1 for x in labels if x)
    expected_cleared = float(sum(probs))
    ece, cal_buckets = compute_calibration_metrics(
        labels, probs, num_bins=num_calibration_bins
    )
    return SnapshotHorizonResult(
        snapshotDate=snapshot_date,
        horizonDays=horizon_days,
        status="valid",
        followUpDaysAvailable=follow_up_days,
        totalPostedBySnapshot=total_posted,
        totalOutstandingAtSnapshot=len(labels),
        unknownOutcomeCount=0,
        validLabelCount=len(labels),
        censoredExcludedCount=0,
        labelCoverage=1.0,
        predictedCount=len(probs),
        predictionCoverage=1.0,
        actualClearedCount=actual_cleared,
        predictedExpectedClearedCount=expected_cleared,
        collectionCountError=expected_cleared - float(actual_cleared),
        observedClearanceRate=float(actual_cleared / len(labels)),
        predictedClearanceRate=float(expected_cleared / len(labels)),
        brierScore=compute_brier_score(labels, probs),
        logLoss=compute_log_loss(labels, probs),
        rocAuc=compute_roc_auc(labels, probs),
        expectedCalibrationError=ece,
        calibrationBuckets=cal_buckets,
    )


def run_portfolio_snapshot_backtest(
    records: Iterable[ForecastingInvoiceRecord],
    model_factories: Sequence[Callable[[], PortfolioSnapshotPredictor]],
    *,
    snapshot_dates: Sequence[date] = DEFAULT_SNAPSHOT_DATES,
    horizons: tuple[int, ...] = (7, 30, 60),
    observation_cutoff: date = date(2020, 5, 22),
    min_label_coverage: float = 0.95,
    num_calibration_bins: int = 10,
    bootstrap_iterations: int = 1000,
    bootstrap_seed: int = 42,
) -> PortfolioSnapshotBacktestReport:
    """Evaluate portfolio-level snapshot predictions with strict causal sanitization."""
    if not snapshot_dates:
        raise ValueError("At least one snapshot date must be provided.")
    all_records = list(records)
    sorted_snapshots = tuple(sorted(snapshot_dates))

    snapshot_contexts: list[
        tuple[
            date,
            int,
            list[ForecastingInvoiceRecord],
            list[ForecastingInvoiceRecord],
            list[CustomerHistoryFeatures],
        ]
    ] = []
    for t0 in sorted_snapshots:
        sanitized = sanitize_records_as_of(all_records, t0)
        sanitized_store = PointInTimeFeatureStore(sanitized)
        outstanding = [
            r
            for r in all_records
            if r.postingDate <= t0 and (r.actualClearDate is None or r.actualClearDate > t0)
        ]
        feats = [
            sanitized_store.build_features(
                r.model_copy(update={"actualClearDate": None})
                if (r.actualClearDate is not None and r.actualClearDate > t0)
                else r,
                t0,
                clear_cutoff_inclusive=True,
            )
            for r in outstanding
        ]
        snapshot_contexts.append((t0, len(sanitized), sanitized, outstanding, feats))

    model_summaries: dict[str, PortfolioSnapshotModelSummary] = {}
    valid_snaps_by_h: dict[int, list[tuple[date, Sequence[ForecastingInvoiceRecord]]]] = {
        h: [] for h in horizons
    }
    captured_independence_snaps = False

    for factory in model_factories:
        model_name = factory().name
        cell_results: list[SnapshotHorizonResult] = []
        pooled_valid: dict[
            int,
            tuple[
                list[ForecastingInvoiceRecord],
                list[float],
                list[bool],
                list[str],
            ],
        ] = {h: ([], [], [], []) for h in horizons}

        for t0, total_posted, sanitized, outstanding, feats in snapshot_contexts:
            model = factory()
            model.fit(sanitized, t0, horizons=horizons)

            preds_by_h: dict[int, list[Optional[float]]] = {h: [] for h in horizons}
            for rec, feat in zip(outstanding, feats):
                masked_rec = (
                    rec.model_copy(update={"actualClearDate": None})
                    if (rec.actualClearDate is not None and rec.actualClearDate > t0)
                    else rec
                )
                prob_map = model.predict_clearing_probabilities(
                    masked_rec, feat, t0, horizons=horizons
                )
                for h in horizons:
                    preds_by_h[h].append(prob_map.get(h))

            for h in horizons:
                cell = _evaluate_snapshot_horizon_cell(
                    snapshot_date=t0,
                    horizon_days=h,
                    observation_cutoff=observation_cutoff,
                    total_posted=total_posted,
                    records=outstanding,
                    preds=preds_by_h[h],
                    min_label_coverage=min_label_coverage,
                    num_calibration_bins=num_calibration_bins,
                )
                cell_results.append(cell)

                if cell.status == "valid":
                    valid_recs_here: list[ForecastingInvoiceRecord] = []
                    for rec, feat, pr in zip(outstanding, feats, preds_by_h[h]):
                        lbl = is_paid_within_horizon(
                            rec, t0, h, observation_cutoff=observation_cutoff
                        )
                        if lbl is not None and pr is not None:
                            pooled_valid[h][0].append(rec)
                            pooled_valid[h][1].append(float(pr))
                            pooled_valid[h][2].append(bool(lbl))
                            pooled_valid[h][3].append(_history_bucket(feat.priorClearedCount))
                            valid_recs_here.append(rec)
                    if not captured_independence_snaps:
                        valid_snaps_by_h[h].append((t0, valid_recs_here))

        captured_independence_snaps = True

        pooled_reports: dict[int, SnapshotHorizonResult] = {}
        pooled_by_history: dict[str, dict[int, SnapshotHorizonResult]] = defaultdict(dict)
        bootstrap_cis: dict[int, HorizonClusteredBootstrapCI] = {}

        for h in horizons:
            p_recs, p_probs, p_lbls, p_hist = pooled_valid[h]
            if not p_recs:
                pooled_reports[h] = SnapshotHorizonResult(
                    snapshotDate=sorted_snapshots[-1],
                    horizonDays=h,
                    status="insufficiently_observed",
                    insufficiencyReason="No valid snapshots available for pooled evaluation.",
                    followUpDaysAvailable=0,
                    totalPostedBySnapshot=0,
                    totalOutstandingAtSnapshot=0,
                    unknownOutcomeCount=0,
                    validLabelCount=0,
                    censoredExcludedCount=0,
                    labelCoverage=0.0,
                    predictedCount=0,
                    predictionCoverage=0.0,
                )
            else:
                min_fu = min(
                    (observation_cutoff - c.snapshotDate).days
                    for c in cell_results
                    if c.horizonDays == h and c.status == "valid"
                )
                tot_post = sum(
                    c.totalPostedBySnapshot
                    for c in cell_results
                    if c.horizonDays == h and c.status == "valid"
                )
                pooled_reports[h] = _aggregate_pooled_records(
                    horizon_days=h,
                    snapshot_date=sorted_snapshots[-1],
                    follow_up_days=min_fu,
                    total_posted=tot_post,
                    labels=p_lbls,
                    probs=p_probs,
                    num_calibration_bins=num_calibration_bins,
                )

                for bucket in ("0", "1-4", "5-19", "20+"):
                    b_lbls = [l for l, hb in zip(p_lbls, p_hist) if hb == bucket]
                    b_probs = [pr for pr, hb in zip(p_probs, p_hist) if hb == bucket]
                    if b_lbls:
                        pooled_by_history[bucket][h] = _aggregate_pooled_records(
                            horizon_days=h,
                            snapshot_date=sorted_snapshots[-1],
                            follow_up_days=min_fu,
                            total_posted=tot_post,
                            labels=b_lbls,
                            probs=b_probs,
                            num_calibration_bins=num_calibration_bins,
                        )

                if bootstrap_iterations > 0:
                    obs_tuples = [
                        (rec.sourceDocumentId, lbl, pr)
                        for rec, lbl, pr in zip(p_recs, p_lbls, p_probs)
                    ]
                    bootstrap_cis[h] = compute_clustered_bootstrap_cis(
                        obs_tuples,
                        horizon_days=h,
                        n_bootstrap=bootstrap_iterations,
                        seed=bootstrap_seed,
                        num_calibration_bins=num_calibration_bins,
                    )

        model_summaries[model_name] = PortfolioSnapshotModelSummary(
            modelName=model_name,
            bySnapshotHorizon=tuple(cell_results),
            pooledValidByHorizon=pooled_reports,
            pooledByHistoryVolume=dict(pooled_by_history),
            clusteredBootstrapCIs=bootstrap_cis,
        )

    independence_by_h = {
        h: compute_snapshot_independence_summary(valid_snaps_by_h[h])
        for h in horizons
        if valid_snaps_by_h[h]
    }

    return PortfolioSnapshotBacktestReport(
        snapshotDates=sorted_snapshots,
        horizons=horizons,
        observationCutoff=observation_cutoff,
        minLabelCoverage=min_label_coverage,
        independenceSummaryByHorizon=independence_by_h,
        models=model_summaries,
    )
