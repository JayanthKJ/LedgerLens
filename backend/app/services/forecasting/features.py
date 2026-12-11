"""Strictly causal point-in-time feature engineering for payment timing.

Every feature for a target invoice at ``as_of_date`` uses strictly information
known on or before ``as_of_date`` (never future ``actualClearDate`` values, and
never the ``isOpen`` column). Customer history and portfolio fallback statistics
are scoped strictly by ``(businessId, customerId, currency)`` and
``(businessId, currency)`` respectively so distinct entities and currencies are
never mixed.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date
import math
import statistics
from typing import Iterable, Optional

from pydantic import BaseModel, ConfigDict

from .outcomes import compute_payment_delay_days
from .schemas import ForecastingInvoiceRecord


class CustomerHistoryFeatures(BaseModel):
    """Point-in-time causal feature vector for one invoice at ``asOfDate``."""

    model_config = ConfigDict(frozen=True)

    scopeKey: tuple[str, str, str]
    portfolioScopeKey: tuple[str, str]
    asOfDate: date
    clearCutoffInclusive: bool
    priorClearedCount: int
    historicalMedianDelayDays: Optional[float] = None
    historicalMeanDelayDays: Optional[float] = None
    historicalEarlyRate: Optional[float] = None
    historicalOnTimeRate: Optional[float] = None
    historicalLateRate: Optional[float] = None
    historicalDelayStdDays: Optional[float] = None
    portfolioPriorClearedCount: int
    portfolioFallbackMedianDelayDays: Optional[float] = None
    portfolioFallbackMeanDelayDays: Optional[float] = None
    daysPastDueAtCutoff: int
    signedDaysFromDueAtCutoff: int
    priorOpenCountAtCutoff: int


def _is_cleared_before(clear_date: Optional[date], as_of_date: date, inclusive: bool) -> bool:
    if clear_date is None:
        return False
    return clear_date <= as_of_date if inclusive else clear_date < as_of_date


def _is_open_at(record: ForecastingInvoiceRecord, as_of_date: date, clear_inclusive: bool) -> bool:
    if record.postingDate > as_of_date:
        return False
    if record.actualClearDate is None:
        return True
    if clear_inclusive:
        return record.actualClearDate > as_of_date
    return record.actualClearDate >= as_of_date


def _summarize_delays(delays: list[int]) -> tuple[Optional[float], Optional[float], Optional[float], Optional[float], Optional[float], Optional[float]]:
    n = len(delays)
    if n == 0:
        return None, None, None, None, None, None
    med = float(statistics.median(delays))
    mean = float(sum(delays) / n)
    early = float(sum(1 for d in delays if d < 0) / n)
    ontime = float(sum(1 for d in delays if d == 0) / n)
    late = float(sum(1 for d in delays if d > 0) / n)
    if n >= 2:
        var = sum((d - mean) ** 2 for d in delays) / (n - 1)
        std = float(math.sqrt(var))
    else:
        std = None
    return med, mean, early, ontime, late, std


def build_point_in_time_features(
    record: ForecastingInvoiceRecord,
    history_records: Iterable[ForecastingInvoiceRecord],
    as_of_date: date,
    *,
    clear_cutoff_inclusive: bool = False,
) -> CustomerHistoryFeatures:
    """Compute strictly causal point-in-time features for ``record`` at ``as_of_date``.

    Args:
        record: Target invoice record being scored.
        history_records: Historical pool (may contain future rows; filtered strictly
            by ``as_of_date`` to prevent leakage).
        as_of_date: Prediction timestamp/date.
        clear_cutoff_inclusive: If ``False`` (default when predicting at
            ``postingDate``), only clearances with ``actualClearDate < as_of_date``
            are treated as known. If ``True`` (end-of-day snapshot ``T_0``),
            ``actualClearDate <= as_of_date`` is treated as known.
    """
    cust_scope = record.scopedCustomerKey
    port_scope = (record.businessId, record.currency)

    cust_delays: list[int] = []
    port_delays: list[int] = []
    prior_open_count = 0

    for item in history_records:
        # Never treat the target invoice itself as prior open/cleared history
        is_same_record = (
            item.sourceDataset == record.sourceDataset
            and item.sourceRowId == record.sourceRowId
            and item.sourceDocumentId == record.sourceDocumentId
        )
        if is_same_record:
            continue

        if (item.businessId, item.currency) == port_scope and _is_cleared_before(
            item.actualClearDate, as_of_date, clear_cutoff_inclusive
        ):
            delay = compute_payment_delay_days(item)
            if delay is not None:
                port_delays.append(delay)
                if item.scopedCustomerKey == cust_scope:
                    cust_delays.append(delay)

        if item.scopedCustomerKey == cust_scope and _is_open_at(
            item, as_of_date, clear_cutoff_inclusive
        ):
            prior_open_count += 1

    c_med, c_mean, c_early, c_ontime, c_late, c_std = _summarize_delays(cust_delays)
    p_med = float(statistics.median(port_delays)) if port_delays else None
    p_mean = float(sum(port_delays) / len(port_delays)) if port_delays else None

    signed_from_due = (as_of_date - record.dueDate).days
    days_past_due = max(0, signed_from_due)

    return CustomerHistoryFeatures(
        scopeKey=cust_scope,
        portfolioScopeKey=port_scope,
        asOfDate=as_of_date,
        clearCutoffInclusive=clear_cutoff_inclusive,
        priorClearedCount=len(cust_delays),
        historicalMedianDelayDays=c_med,
        historicalMeanDelayDays=c_mean,
        historicalEarlyRate=c_early,
        historicalOnTimeRate=c_ontime,
        historicalLateRate=c_late,
        historicalDelayStdDays=c_std,
        portfolioPriorClearedCount=len(port_delays),
        portfolioFallbackMedianDelayDays=p_med,
        portfolioFallbackMeanDelayDays=p_mean,
        daysPastDueAtCutoff=days_past_due,
        signedDaysFromDueAtCutoff=signed_from_due,
        priorOpenCountAtCutoff=prior_open_count,
    )


class PointInTimeFeatureStore:
    """Indexed store accelerating causal feature extraction across large backtests.

    Produces identical results to :func:`build_point_in_time_features` while
    avoiding quadratic scans over tens of thousands of records.
    """

    def __init__(self, records: Iterable[ForecastingInvoiceRecord]) -> None:
        self._records = list(records)
        # Cleared records sorted by actualClearDate per customer scope & portfolio scope
        self._cust_cleared_dates: dict[tuple[str, str, str], list[date]] = defaultdict(list)
        self._cust_cleared_delays: dict[tuple[str, str, str], list[int]] = defaultdict(list)
        self._cust_cleared_ids: dict[
            tuple[str, str, str], list[tuple[str, int, str]]
        ] = defaultdict(list)

        self._port_cleared_dates: dict[tuple[str, str], list[date]] = defaultdict(list)
        self._port_cleared_delays: dict[tuple[str, str], list[int]] = defaultdict(list)
        self._port_cleared_ids: dict[tuple[str, str], list[tuple[str, int, str]]] = defaultdict(list)

        # All records grouped by customer scope, sorted by postingDate for priorOpenCount
        self._cust_all_by_post: dict[
            tuple[str, str, str], list[tuple[date, Optional[date], tuple[str, int, str]]]
        ] = defaultdict(list)
        self._cust_post_dates: dict[tuple[str, str, str], list[date]] = {}

        cleared_sorted = sorted(
            (r for r in self._records if r.actualClearDate is not None),
            key=lambda r: (r.actualClearDate or date.min, r.sourceRowId),
        )
        for rec in cleared_sorted:
            assert rec.actualClearDate is not None
            delay = (rec.actualClearDate - rec.dueDate).days
            rec_key = (rec.sourceDataset, rec.sourceRowId, rec.sourceDocumentId)

            cs = rec.scopedCustomerKey
            self._cust_cleared_dates[cs].append(rec.actualClearDate)
            self._cust_cleared_delays[cs].append(delay)
            self._cust_cleared_ids[cs].append(rec_key)

            ps = (rec.businessId, rec.currency)
            self._port_cleared_dates[ps].append(rec.actualClearDate)
            self._port_cleared_delays[ps].append(delay)
            self._port_cleared_ids[ps].append(rec_key)

        for rec in sorted(self._records, key=lambda r: (r.postingDate, r.sourceRowId)):
            rec_key = (rec.sourceDataset, rec.sourceRowId, rec.sourceDocumentId)
            self._cust_all_by_post[rec.scopedCustomerKey].append(
                (rec.postingDate, rec.actualClearDate, rec_key)
            )

        for cs, items in self._cust_all_by_post.items():
            self._cust_post_dates[cs] = [it[0] for it in items]

        # Lookup table of cleared dates by record key for O(1) self-exclusion checks
        self._cleared_date_by_key: dict[tuple[str, int, str], date] = {
            (r.sourceDataset, r.sourceRowId, r.sourceDocumentId): r.actualClearDate
            for r in self._records
            if r.actualClearDate is not None
        }
        # Memoize (port_scope, p_end) -> (count, median, mean) when target is not in prefix
        self._port_prefix_cache: dict[tuple[tuple[str, str], int], tuple[int, Optional[float], Optional[float]]] = {}
        self._cust_prefix_cache: dict[
            tuple[tuple[str, str, str], int],
            tuple[int, Optional[float], Optional[float], Optional[float], Optional[float], Optional[float], Optional[float]],
        ] = {}

    def build_features(
        self,
        record: ForecastingInvoiceRecord,
        as_of_date: date,
        *,
        clear_cutoff_inclusive: bool = False,
    ) -> CustomerHistoryFeatures:
        """Return causal point-in-time features identical to ``build_point_in_time_features``."""
        cust_scope = record.scopedCustomerKey
        port_scope = (record.businessId, record.currency)
        target_key = (record.sourceDataset, record.sourceRowId, record.sourceDocumentId)
        target_clear = self._cleared_date_by_key.get(target_key)
        target_in_cleared_prefix = target_clear is not None and (
            target_clear <= as_of_date if clear_cutoff_inclusive else target_clear < as_of_date
        )

        c_dates = self._cust_cleared_dates.get(cust_scope, [])
        c_end = (
            bisect_right(c_dates, as_of_date)
            if clear_cutoff_inclusive
            else bisect_left(c_dates, as_of_date)
        )
        c_delays_raw = self._cust_cleared_delays.get(cust_scope, [])
        if not target_in_cleared_prefix:
            c_cache_key = (cust_scope, c_end)
            cached_c = self._cust_prefix_cache.get(c_cache_key)
            if cached_c is None:
                c_med, c_mean, c_early, c_ontime, c_late, c_std = _summarize_delays(
                    c_delays_raw[:c_end]
                )
                cached_c = (c_end, c_med, c_mean, c_early, c_ontime, c_late, c_std)
                self._cust_prefix_cache[c_cache_key] = cached_c
            c_count, c_med, c_mean, c_early, c_ontime, c_late, c_std = cached_c
        else:
            c_ids = self._cust_cleared_ids.get(cust_scope, [])
            cust_delays = [
                c_delays_raw[i] for i in range(c_end) if c_ids[i] != target_key
            ]
            c_count = len(cust_delays)
            c_med, c_mean, c_early, c_ontime, c_late, c_std = _summarize_delays(cust_delays)

        p_dates = self._port_cleared_dates.get(port_scope, [])
        p_end = (
            bisect_right(p_dates, as_of_date)
            if clear_cutoff_inclusive
            else bisect_left(p_dates, as_of_date)
        )
        p_delays_raw = self._port_cleared_delays.get(port_scope, [])
        if not target_in_cleared_prefix:
            p_cache_key = (port_scope, p_end)
            cached_p = self._port_prefix_cache.get(p_cache_key)
            if cached_p is None:
                p_slice = p_delays_raw[:p_end]
                p_med = float(statistics.median(p_slice)) if p_slice else None
                p_mean = float(sum(p_slice) / p_end) if p_end else None
                cached_p = (p_end, p_med, p_mean)
                self._port_prefix_cache[p_cache_key] = cached_p
            p_count, p_med, p_mean = cached_p
        else:
            p_ids = self._port_cleared_ids.get(port_scope, [])
            port_delays = [
                p_delays_raw[i] for i in range(p_end) if p_ids[i] != target_key
            ]
            p_count = len(port_delays)
            p_med = float(statistics.median(port_delays)) if port_delays else None
            p_mean = float(sum(port_delays) / p_count) if port_delays else None

        post_dates = self._cust_post_dates.get(cust_scope, [])
        post_end = bisect_right(post_dates, as_of_date)
        cust_items = self._cust_all_by_post.get(cust_scope, [])
        prior_open_count = 0
        for idx in range(post_end):
            _, c_dt, rec_key = cust_items[idx]
            if rec_key == target_key:
                continue
            if c_dt is None:
                prior_open_count += 1
            elif clear_cutoff_inclusive and c_dt > as_of_date:
                prior_open_count += 1
            elif not clear_cutoff_inclusive and c_dt >= as_of_date:
                prior_open_count += 1

        signed_from_due = (as_of_date - record.dueDate).days
        days_past_due = max(0, signed_from_due)

        return CustomerHistoryFeatures(
            scopeKey=cust_scope,
            portfolioScopeKey=port_scope,
            asOfDate=as_of_date,
            clearCutoffInclusive=clear_cutoff_inclusive,
            priorClearedCount=c_count,
            historicalMedianDelayDays=c_med,
            historicalMeanDelayDays=c_mean,
            historicalEarlyRate=c_early,
            historicalOnTimeRate=c_ontime,
            historicalLateRate=c_late,
            historicalDelayStdDays=c_std,
            portfolioPriorClearedCount=p_count,
            portfolioFallbackMedianDelayDays=p_med,
            portfolioFallbackMeanDelayDays=p_mean,
            daysPastDueAtCutoff=days_past_due,
            signedDaysFromDueAtCutoff=signed_from_due,
            priorOpenCountAtCutoff=prior_open_count,
        )
