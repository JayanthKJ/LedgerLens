"""Extensible payment-delay baseline interfaces and statistical baselines."""

from __future__ import annotations

from abc import ABC, abstractmethod
from bisect import bisect_right
from collections import defaultdict
from datetime import date
import statistics
from typing import Iterable, Sequence

from pydantic import BaseModel, ConfigDict

from .features import CustomerHistoryFeatures
from .outcomes import compute_payment_delay_days
from .schemas import ForecastingInvoiceRecord


class DelayPrediction(BaseModel):
    """Structured prediction returned by any payment-delay model."""

    model_config = ConfigDict(frozen=True)

    modelName: str
    predictedDelayDays: float
    quantileQ10Days: float
    quantileQ50Days: float
    quantileQ90Days: float
    horizonProbabilities: dict[int, float]


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile matching numpy default on sorted values."""
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = q * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def _smoothed_cdf_prob(sorted_vals: Sequence[float], threshold: float) -> float:
    """Laplace-smoothed empirical CDF P(X <= threshold) in (0, 1)."""
    n = len(sorted_vals)
    if n == 0:
        return 0.5
    count_le = bisect_right(sorted_vals, threshold)
    return float((count_le + 0.5) / (n + 1.0))


class PaymentDelayPredictor(ABC):
    """Extensible interface for payment-timing, survival, and ML predictors."""

    name: str

    @abstractmethod
    def fit(
        self,
        train_records: Iterable[ForecastingInvoiceRecord],
        as_of_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "PaymentDelayPredictor":
        """Fit strictly on cleared training records observed on/before ``as_of_date``."""

    @abstractmethod
    def predict(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> DelayPrediction:
        """Predict payment delay (relative to dueDate) and horizon probabilities."""


def _filter_training_delays_by_scope(
    train_records: Iterable[ForecastingInvoiceRecord],
    as_of_date: date,
) -> tuple[dict[tuple[str, str, str], list[float]], dict[tuple[str, str], list[float]], list[float]]:
    """Collect cleared delays observed on/before ``as_of_date`` without leakage."""
    by_cust: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    by_scope: dict[tuple[str, str], list[float]] = defaultdict(list)
    all_delays: list[float] = []

    for rec in train_records:
        if rec.actualClearDate is None or rec.actualClearDate > as_of_date:
            continue
        delay = compute_payment_delay_days(rec)
        if delay is None:
            continue
        f_delay = float(delay)
        by_cust[rec.scopedCustomerKey].append(f_delay)
        by_scope[(rec.businessId, rec.currency)].append(f_delay)
        all_delays.append(f_delay)

    for key in by_cust:
        by_cust[key].sort()
    for key in by_scope:
        by_scope[key].sort()
    all_delays.sort()
    return dict(by_cust), dict(by_scope), all_delays


class DueDateBaseline(PaymentDelayPredictor):
    """Zero-delay baseline predicting ``predictedClearDate == dueDate``."""

    name = "due_date_baseline"

    def __init__(self) -> None:
        self._residual_sorted: list[float] = [0.0]

    def fit(
        self,
        train_records: Iterable[ForecastingInvoiceRecord],
        as_of_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "DueDateBaseline":
        _, _, all_delays = _filter_training_delays_by_scope(train_records, as_of_date)
        self._residual_sorted = all_delays if all_delays else [0.0]
        return self

    def predict(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> DelayPrediction:
        probs = {
            h: _smoothed_cdf_prob(self._residual_sorted, float(h))
            for h in horizons
        }
        return DelayPrediction(
            modelName=self.name,
            predictedDelayDays=0.0,
            quantileQ10Days=0.0,
            quantileQ50Days=0.0,
            quantileQ90Days=0.0,
            horizonProbabilities=probs,
        )


class PortfolioMedianDelayBaseline(PaymentDelayPredictor):
    """Business- and currency-scoped training portfolio median baseline."""

    name = "portfolio_median_baseline"

    def __init__(self) -> None:
        self._scope_sorted: dict[tuple[str, str], list[float]] = {}
        self._global_sorted: list[float] = [0.0]

    def fit(
        self,
        train_records: Iterable[ForecastingInvoiceRecord],
        as_of_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "PortfolioMedianDelayBaseline":
        _, by_scope, all_delays = _filter_training_delays_by_scope(train_records, as_of_date)
        self._scope_sorted = by_scope
        self._global_sorted = all_delays if all_delays else [0.0]
        return self

    def predict(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> DelayPrediction:
        scope_vals = self._scope_sorted.get((record.businessId, record.currency))
        dist = scope_vals if scope_vals else self._global_sorted
        q10 = _percentile(dist, 0.1)
        q50 = _percentile(dist, 0.5)
        q90 = _percentile(dist, 0.9)
        probs = {h: _smoothed_cdf_prob(dist, float(h)) for h in horizons}
        return DelayPrediction(
            modelName=self.name,
            predictedDelayDays=q50,
            quantileQ10Days=q10,
            quantileQ50Days=q50,
            quantileQ90Days=q90,
            horizonProbabilities=probs,
        )


class CustomerHistoricalMedianDelayBaseline(PaymentDelayPredictor):
    """Causal customer historical median with scoped portfolio fallback."""

    name = "customer_historical_median_baseline"

    def __init__(self, *, min_customer_history: int = 1) -> None:
        self.min_customer_history = min_customer_history
        self._scope_sorted: dict[tuple[str, str], list[float]] = {}
        self._global_sorted: list[float] = [0.0]
        self._residual_sorted: list[float] = [0.0]

    def fit(
        self,
        train_records: Iterable[ForecastingInvoiceRecord],
        as_of_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "CustomerHistoricalMedianDelayBaseline":
        records_list = [
            r
            for r in train_records
            if r.actualClearDate is not None and r.actualClearDate <= as_of_date
        ]
        by_cust, by_scope, all_delays = _filter_training_delays_by_scope(records_list, as_of_date)
        self._scope_sorted = by_scope
        self._global_sorted = all_delays if all_delays else [0.0]

        # Precompute medians once per customer & scope to avoid O(N^2) sorting in fit()
        cust_medians = {k: _percentile(v, 0.5) for k, v in by_cust.items()}
        scope_medians = {k: _percentile(v, 0.5) for k, v in by_scope.items()}
        global_median = _percentile(self._global_sorted, 0.5)

        # Estimate empirical residual spread around scope/customer medians in training
        residuals: list[float] = []
        for rec in records_list:
            delay = compute_payment_delay_days(rec)
            if delay is None:
                continue
            cust_vals = by_cust.get(rec.scopedCustomerKey, [])
            if len(cust_vals) >= max(2, self.min_customer_history):
                base = cust_medians[rec.scopedCustomerKey]
            else:
                base = scope_medians.get((rec.businessId, rec.currency), global_median)
            residuals.append(float(delay) - base)
        residuals.sort()
        self._residual_sorted = residuals if residuals else [0.0]
        return self

    def predict(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> DelayPrediction:
        if (
            features.priorClearedCount >= self.min_customer_history
            and features.historicalMedianDelayDays is not None
        ):
            center = features.historicalMedianDelayDays
        elif features.portfolioFallbackMedianDelayDays is not None:
            center = features.portfolioFallbackMedianDelayDays
        else:
            scope_vals = self._scope_sorted.get((record.businessId, record.currency))
            center = _percentile(scope_vals if scope_vals else self._global_sorted, 0.5)

        q10 = center + _percentile(self._residual_sorted, 0.1)
        q50 = center + _percentile(self._residual_sorted, 0.5)
        q90 = center + _percentile(self._residual_sorted, 0.9)
        probs = {
            h: _smoothed_cdf_prob(self._residual_sorted, float(h) - center)
            for h in horizons
        }
        return DelayPrediction(
            modelName=self.name,
            predictedDelayDays=center,
            quantileQ10Days=q10,
            quantileQ50Days=q50,
            quantileQ90Days=q90,
            horizonProbabilities=probs,
        )


class EmpiricalBayesDelayBaseline(PaymentDelayPredictor):
    """Shrinkage baseline blending causal customer median with scoped portfolio median."""

    name = "empirical_bayes_shrinkage_baseline"

    def __init__(self, *, shrinkage_k: float = 5.0) -> None:
        if shrinkage_k <= 0:
            raise ValueError(f"shrinkage_k must be positive, got {shrinkage_k}")
        self.shrinkage_k = shrinkage_k
        self._scope_sorted: dict[tuple[str, str], list[float]] = {}
        self._global_sorted: list[float] = [0.0]
        self._residual_sorted: list[float] = [0.0]

    def fit(
        self,
        train_records: Iterable[ForecastingInvoiceRecord],
        as_of_date: date,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> "EmpiricalBayesDelayBaseline":
        records_list = [
            r
            for r in train_records
            if r.actualClearDate is not None and r.actualClearDate <= as_of_date
        ]
        by_cust, by_scope, all_delays = _filter_training_delays_by_scope(records_list, as_of_date)
        self._scope_sorted = by_scope
        self._global_sorted = all_delays if all_delays else [0.0]

        cust_medians = {k: _percentile(v, 0.5) for k, v in by_cust.items()}
        scope_medians = {k: _percentile(v, 0.5) for k, v in by_scope.items()}
        global_median = _percentile(self._global_sorted, 0.5)

        residuals: list[float] = []
        for rec in records_list:
            delay = compute_payment_delay_days(rec)
            if delay is None:
                continue
            port_med = scope_medians.get((rec.businessId, rec.currency), global_median)
            cust_vals = by_cust.get(rec.scopedCustomerKey, [])
            n = len(cust_vals)
            if n > 0:
                cust_med = cust_medians[rec.scopedCustomerKey]
                w = n / (n + self.shrinkage_k)
                pred = w * cust_med + (1.0 - w) * port_med
            else:
                pred = port_med
            residuals.append(float(delay) - pred)
        residuals.sort()
        self._residual_sorted = residuals if residuals else [0.0]
        return self

    def predict(
        self,
        record: ForecastingInvoiceRecord,
        features: CustomerHistoryFeatures,
        *,
        horizons: tuple[int, ...] = (7, 30, 60),
    ) -> DelayPrediction:
        if features.portfolioFallbackMedianDelayDays is not None:
            port_med = features.portfolioFallbackMedianDelayDays
        else:
            scope_vals = self._scope_sorted.get((record.businessId, record.currency))
            port_med = _percentile(scope_vals if scope_vals else self._global_sorted, 0.5)

        n = features.priorClearedCount
        if n > 0 and features.historicalMedianDelayDays is not None:
            weight = n / (n + self.shrinkage_k)
            center = weight * features.historicalMedianDelayDays + (1.0 - weight) * port_med
        else:
            center = port_med

        q10 = center + _percentile(self._residual_sorted, 0.1)
        q50 = center + _percentile(self._residual_sorted, 0.5)
        q90 = center + _percentile(self._residual_sorted, 0.9)
        probs = {
            h: _smoothed_cdf_prob(self._residual_sorted, float(h) - center)
            for h in horizons
        }
        return DelayPrediction(
            modelName=self.name,
            predictedDelayDays=center,
            quantileQ10Days=q10,
            quantileQ50Days=q50,
            quantileQ90Days=q90,
            horizonProbabilities=probs,
        )
