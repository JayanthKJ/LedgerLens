"""Chronological rolling-origin backtesting harness for payment-timing models."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Callable, Iterable, Optional, Sequence

from pydantic import BaseModel, ConfigDict

from .baselines import DelayPrediction, PaymentDelayPredictor
from .features import CustomerHistoryFeatures, PointInTimeFeatureStore
from .metrics import (
    DelayMetricReport,
    ProbabilityDefinition,
    compute_horizon_probability_metrics,
    compute_mae,
    compute_medae,
    compute_pinball_loss,
    compute_rmse,
)
from .outcomes import compute_payment_delay_days, is_paid_within_horizon
from .schemas import ForecastingInvoiceRecord

WALMAR_CUSTOMER_ID = "200769623"


class RollingOriginFold(BaseModel):
    """Definition of one chronological expanding-window backtest fold."""

    model_config = ConfigDict(frozen=True)

    foldName: str
    originDate: date
    testStartDate: date
    testEndDate: date

    def validate_chronology(self) -> None:
        """Ensure strict temporal separation between training origin and test window."""
        if self.testStartDate <= self.originDate:
            raise ValueError(
                f"Fold '{self.foldName}' violates causality: testStartDate "
                f"({self.testStartDate}) must be strictly after originDate ({self.originDate})."
            )
        if self.testEndDate < self.testStartDate:
            raise ValueError(
                f"Fold '{self.foldName}' has testEndDate ({self.testEndDate}) "
                f"before testStartDate ({self.testStartDate})."
            )


DEFAULT_HIGHRADIUS_FOLDS: tuple[RollingOriginFold, ...] = (
    RollingOriginFold(
        foldName="fold_1_sep_oct_2019",
        originDate=date(2019, 8, 31),
        testStartDate=date(2019, 9, 1),
        testEndDate=date(2019, 10, 31),
    ),
    RollingOriginFold(
        foldName="fold_2_nov_dec_2019",
        originDate=date(2019, 10, 31),
        testStartDate=date(2019, 11, 1),
        testEndDate=date(2019, 12, 31),
    ),
    RollingOriginFold(
        foldName="fold_3_jan_feb_2020",
        originDate=date(2019, 12, 31),
        testStartDate=date(2020, 1, 1),
        testEndDate=date(2020, 2, 27),
    ),
)


class _ScoredPredictionRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    foldName: str
    businessId: str
    customerId: str
    currency: str
    priorClearedCount: int
    actualDelayDays: float
    prediction: DelayPrediction
    horizonLabels: dict[int, Optional[bool]]


class ModelEvaluationSummary(BaseModel):
    """Pooled and stratified evaluation metrics for a single baseline/model."""

    model_config = ConfigDict(frozen=True)

    modelName: str
    totalEvaluatedCount: int
    overall: DelayMetricReport
    byFold: dict[str, DelayMetricReport]
    byHistoryVolume: dict[str, DelayMetricReport]
    byCurrency: dict[str, DelayMetricReport]
    byBusinessCode: dict[str, DelayMetricReport]
    walmarComparison: dict[str, DelayMetricReport]


class BacktestReport(BaseModel):
    """Full chronological backtest report across models."""

    model_config = ConfigDict(frozen=True)

    folds: tuple[RollingOriginFold, ...]
    horizons: tuple[int, ...]
    probabilityDefinition: ProbabilityDefinition = "conditional_on_eventual_clearing"
    probabilityDefinitionNote: str = (
        "Rolling-origin horizon metrics exclude open records with unknown clearing "
        "dates and therefore measure P(cleared <= dueDate + H | eventually cleared), "
        "not unconditional collection probability."
    )
    excludedOpenUnknownCount: int
    models: dict[str, ModelEvaluationSummary]


def _history_bucket(prior_cleared: int) -> str:
    if prior_cleared == 0:
        return "0"
    if prior_cleared <= 4:
        return "1-4"
    if prior_cleared <= 19:
        return "5-19"
    return "20+"


def _aggregate_scored_rows(
    rows: Sequence[_ScoredPredictionRow],
    horizons: Sequence[int],
) -> DelayMetricReport:
    y_true = [r.actualDelayDays for r in rows]
    y_pred = [r.prediction.predictedDelayDays for r in rows]
    q10 = [r.prediction.quantileQ10Days for r in rows]
    q50 = [r.prediction.quantileQ50Days for r in rows]
    q90 = [r.prediction.quantileQ90Days for r in rows]

    horizon_metrics = {
        h: compute_horizon_probability_metrics(
            [r.horizonLabels[h] for r in rows],
            [r.prediction.horizonProbabilities[h] for r in rows],
            h,
        )
        for h in horizons
    }

    return DelayMetricReport(
        count=len(rows),
        mae=compute_mae(y_true, y_pred),
        rmse=compute_rmse(y_true, y_pred),
        medae=compute_medae(y_true, y_pred),
        pinballQ10=compute_pinball_loss(y_true, q10, 0.1),
        pinballQ50=compute_pinball_loss(y_true, q50, 0.5),
        pinballQ90=compute_pinball_loss(y_true, q90, 0.9),
        horizonMetrics=horizon_metrics,
    )


def _group_and_aggregate(
    rows: Sequence[_ScoredPredictionRow],
    key_fn: Callable[[_ScoredPredictionRow], str],
    horizons: Sequence[int],
) -> dict[str, DelayMetricReport]:
    grouped: dict[str, list[_ScoredPredictionRow]] = defaultdict(list)
    for row in rows:
        grouped[key_fn(row)].append(row)
    return {
        k: _aggregate_scored_rows(v, horizons)
        for k, v in sorted(grouped.items())
    }


def run_rolling_origin_backtest(
    records: Iterable[ForecastingInvoiceRecord],
    model_factories: Sequence[Callable[[], PaymentDelayPredictor]],
    *,
    folds: Sequence[RollingOriginFold] = DEFAULT_HIGHRADIUS_FOLDS,
    horizons: tuple[int, ...] = (7, 30, 60),
    observation_cutoff: Optional[date] = None,
) -> BacktestReport:
    """Execute strict chronological rolling-origin backtesting.

    At each fold ``originDate``:
    - Training records contain only cleared invoices with
      ``postingDate <= originDate`` AND ``actualClearDate <= originDate``.
    - Test records contain cleared invoices posted in ``[testStartDate, testEndDate]``.
      Open records with ``actualClearDate is None`` are counted in
      ``excludedOpenUnknownCount`` and never turned into negative labels.
    - Causal features for each test record are computed strictly as of
      ``record.postingDate`` (``actualClearDate < record.postingDate``).
    """
    if not folds:
        raise ValueError("At least one RollingOriginFold must be provided.")
    for fold in folds:
        fold.validate_chronology()

    all_records = list(records)
    open_unknown_count = sum(1 for r in all_records if r.actualClearDate is None)
    feature_store = PointInTimeFeatureStore(all_records)

    # Precompute test rows & causal features per fold once
    fold_test_pairs: list[
        tuple[RollingOriginFold, list[ForecastingInvoiceRecord], list[tuple[ForecastingInvoiceRecord, CustomerHistoryFeatures]]]
    ] = []
    for fold in folds:
        train_recs = [
            r
            for r in all_records
            if r.postingDate <= fold.originDate
            and r.actualClearDate is not None
            and r.actualClearDate <= fold.originDate
        ]
        test_recs = [
            r
            for r in all_records
            if fold.testStartDate <= r.postingDate <= fold.testEndDate
            and r.actualClearDate is not None
        ]
        test_with_features = [
            (
                rec,
                feature_store.build_features(
                    rec,
                    rec.postingDate,
                    clear_cutoff_inclusive=False,
                ),
            )
            for rec in test_recs
        ]
        fold_test_pairs.append((fold, train_recs, test_with_features))

    model_summaries: dict[str, ModelEvaluationSummary] = {}

    for factory in model_factories:
        probe_model = factory()
        model_name = probe_model.name
        scored_rows: list[_ScoredPredictionRow] = []

        for fold, train_recs, test_with_features in fold_test_pairs:
            model = factory()
            model.fit(train_recs, fold.originDate, horizons=horizons)

            for rec, feat in test_with_features:
                delay = compute_payment_delay_days(rec)
                if delay is None:
                    continue
                pred = model.predict(rec, feat, horizons=horizons)
                h_labels = {
                    h: is_paid_within_horizon(
                        rec,
                        rec.dueDate,
                        h,
                        observation_cutoff=observation_cutoff,
                    )
                    for h in horizons
                }
                scored_rows.append(
                    _ScoredPredictionRow(
                        foldName=fold.foldName,
                        businessId=rec.businessId,
                        customerId=rec.customerId,
                        currency=rec.currency,
                        priorClearedCount=feat.priorClearedCount,
                        actualDelayDays=float(delay),
                        prediction=pred,
                        horizonLabels=h_labels,
                    )
                )

        if not scored_rows:
            raise ValueError(f"No cleared test records matched folds for model '{model_name}'.")

        overall = _aggregate_scored_rows(scored_rows, horizons)
        by_fold = _group_and_aggregate(scored_rows, lambda r: r.foldName, horizons)
        by_history = _group_and_aggregate(
            scored_rows, lambda r: _history_bucket(r.priorClearedCount), horizons
        )
        by_currency = _group_and_aggregate(scored_rows, lambda r: r.currency, horizons)
        by_biz = _group_and_aggregate(scored_rows, lambda r: r.businessId, horizons)

        walmar_rows = [r for r in scored_rows if r.customerId == WALMAR_CUSTOMER_ID]
        non_walmar_rows = [r for r in scored_rows if r.customerId != WALMAR_CUSTOMER_ID]
        walmar_cmp: dict[str, DelayMetricReport] = {"with_walmar": overall}
        if non_walmar_rows:
            walmar_cmp["without_walmar"] = _aggregate_scored_rows(non_walmar_rows, horizons)
        if walmar_rows:
            walmar_cmp["walmar_only"] = _aggregate_scored_rows(walmar_rows, horizons)

        model_summaries[model_name] = ModelEvaluationSummary(
            modelName=model_name,
            totalEvaluatedCount=len(scored_rows),
            overall=overall,
            byFold=by_fold,
            byHistoryVolume=by_history,
            byCurrency=by_currency,
            byBusinessCode=by_biz,
            walmarComparison=walmar_cmp,
        )

    return BacktestReport(
        folds=tuple(folds),
        horizons=horizons,
        excludedOpenUnknownCount=open_unknown_count,
        models=model_summaries,
    )
