"""Evaluation metrics for payment-delay regression, quantiles, and censored probabilities."""

from __future__ import annotations

import math
import statistics
from typing import Literal, Optional, Sequence

from pydantic import BaseModel, ConfigDict

ProbabilityDefinition = Literal[
    "conditional_on_eventual_clearing",
    "horizon_clearing_within_snapshot",
    "eventual_clearing",
]


class CalibrationBucket(BaseModel):
    """Calibration statistics for a single predicted-probability bin."""

    model_config = ConfigDict(frozen=True)

    bucketLabel: str
    lowerBound: float
    upperBound: float
    count: int
    meanPredictedProbability: float
    observedRate: float
    absCalibrationError: float


class DelayMetricReport(BaseModel):
    """Aggregate error and probability metrics for a cohort slice."""

    model_config = ConfigDict(frozen=True)

    count: int
    mae: float
    rmse: float
    medae: float
    pinballQ10: float
    pinballQ50: float
    pinballQ90: float
    horizonMetrics: dict[int, "HorizonProbabilityMetrics"]


class HorizonProbabilityMetrics(BaseModel):
    """Censoring-aware binary probability metrics at a fixed horizon."""

    model_config = ConfigDict(frozen=True)

    horizonDays: int
    probabilityDefinition: ProbabilityDefinition = "conditional_on_eventual_clearing"
    validLabelCount: int
    censoredExcludedCount: int
    positiveRate: Optional[float] = None
    brierScore: Optional[float] = None
    logLoss: Optional[float] = None
    rocAuc: Optional[float] = None


DelayMetricReport.model_rebuild()


def compute_mae(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """Mean Absolute Error."""
    if not y_true or len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must be non-empty and equal length.")
    return float(sum(abs(t - p) for t, p in zip(y_true, y_pred)) / len(y_true))


def compute_rmse(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """Root Mean Squared Error."""
    if not y_true or len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must be non-empty and equal length.")
    mse = sum((t - p) ** 2 for t, p in zip(y_true, y_pred)) / len(y_true)
    return float(math.sqrt(mse))


def compute_medae(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """Median Absolute Error."""
    if not y_true or len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred must be non-empty and equal length.")
    return float(statistics.median(abs(t - p) for t, p in zip(y_true, y_pred)))


def compute_pinball_loss(
    y_true: Sequence[float],
    y_pred_q: Sequence[float],
    quantile: float,
) -> float:
    """Mean pinball (quantile) loss for ``quantile`` in ``(0, 1)``."""
    if not (0.0 < quantile < 1.0):
        raise ValueError(f"quantile must be in (0, 1), got {quantile}")
    if not y_true or len(y_true) != len(y_pred_q):
        raise ValueError("y_true and y_pred_q must be non-empty and equal length.")
    total = 0.0
    for t, q_hat in zip(y_true, y_pred_q):
        err = t - q_hat
        if err >= 0:
            total += quantile * err
        else:
            total += (quantile - 1.0) * err
    return float(total / len(y_true))


def compute_brier_score(y_true: Sequence[bool], y_prob: Sequence[float]) -> float:
    """Brier score over non-censored binary labels."""
    if not y_true or len(y_true) != len(y_prob):
        raise ValueError("y_true and y_prob must be non-empty and equal length.")
    return float(
        sum(((1.0 if t else 0.0) - p) ** 2 for t, p in zip(y_true, y_prob)) / len(y_true)
    )


def compute_log_loss(
    y_true: Sequence[bool],
    y_prob: Sequence[float],
    *,
    eps: float = 1e-6,
) -> float:
    """Binary cross-entropy loss with safe probability clipping."""
    if not y_true or len(y_true) != len(y_prob):
        raise ValueError("y_true and y_prob must be non-empty and equal length.")
    total = 0.0
    for t, p in zip(y_true, y_prob):
        pc = min(max(float(p), eps), 1.0 - eps)
        total -= math.log(pc) if t else math.log(1.0 - pc)
    return float(total / len(y_true))


def compute_roc_auc(y_true: Sequence[bool], y_prob: Sequence[float]) -> Optional[float]:
    """Compute ROC-AUC using average-rank Mann-Whitney U statistic.

    Returns ``None`` when only one class is present in ``y_true``.
    """
    if not y_true or len(y_true) != len(y_prob):
        raise ValueError("y_true and y_prob must be non-empty and equal length.")
    n_pos = sum(1 for t in y_true if t)
    n_neg = len(y_true) - n_pos
    if n_pos == 0 or n_neg == 0:
        return None

    indexed = sorted(enumerate(y_prob), key=lambda item: item[1])
    ranks = [0.0] * len(y_prob)
    i = 0
    while i < len(indexed):
        j = i + 1
        while j < len(indexed) and indexed[j][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        for k in range(i, j):
            ranks[indexed[k][0]] = avg_rank
        i = j

    pos_rank_sum = sum(ranks[idx] for idx, t in enumerate(y_true) if t)
    auc = (pos_rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return float(auc)


def compute_calibration_metrics(
    y_true: Sequence[bool],
    y_prob: Sequence[float],
    *,
    num_bins: int = 10,
) -> tuple[float, tuple[CalibrationBucket, ...]]:
    """Compute Expected Calibration Error (ECE) and per-bucket calibration stats."""
    if num_bins < 1:
        raise ValueError(f"num_bins must be >= 1, got {num_bins}")
    if not y_true or len(y_true) != len(y_prob):
        raise ValueError("y_true and y_prob must be non-empty and equal length.")

    n_total = len(y_true)
    bin_preds: list[list[float]] = [[] for _ in range(num_bins)]
    bin_obs: list[list[float]] = [[] for _ in range(num_bins)]

    for lbl, pr in zip(y_true, y_prob):
        p = min(max(float(pr), 0.0), 1.0)
        idx = min(int(p * num_bins), num_bins - 1)
        bin_preds[idx].append(p)
        bin_obs[idx].append(1.0 if lbl else 0.0)

    buckets: list[CalibrationBucket] = []
    ece = 0.0
    for idx in range(num_bins):
        cnt = len(bin_preds[idx])
        if cnt == 0:
            continue
        lo = round(idx / num_bins, 4)
        hi = round((idx + 1) / num_bins, 4)
        mean_p = float(sum(bin_preds[idx]) / cnt)
        obs_r = float(sum(bin_obs[idx]) / cnt)
        abs_err = abs(obs_r - mean_p)
        ece += (cnt / n_total) * abs_err
        buckets.append(
            CalibrationBucket(
                bucketLabel=f"[{lo:.1f}, {hi:.1f}{']' if idx == num_bins - 1 else ')'}",
                lowerBound=lo,
                upperBound=hi,
                count=cnt,
                meanPredictedProbability=mean_p,
                observedRate=obs_r,
                absCalibrationError=abs_err,
            )
        )

    return float(ece), tuple(buckets)


def compute_horizon_probability_metrics(
    labels: Sequence[Optional[bool]],
    probs: Sequence[float],
    horizon_days: int,
    *,
    probability_definition: ProbabilityDefinition = "conditional_on_eventual_clearing",
) -> HorizonProbabilityMetrics:
    """Compute probability metrics strictly on non-censored (non-None) labels."""
    if len(labels) != len(probs):
        raise ValueError("labels and probs must have equal length.")
    valid_labels: list[bool] = []
    valid_probs: list[float] = []
    censored = 0
    for lbl, pr in zip(labels, probs):
        if lbl is None:
            censored += 1
        else:
            valid_labels.append(lbl)
            valid_probs.append(float(pr))

    if not valid_labels:
        return HorizonProbabilityMetrics(
            horizonDays=horizon_days,
            probabilityDefinition=probability_definition,
            validLabelCount=0,
            censoredExcludedCount=censored,
        )

    return HorizonProbabilityMetrics(
        horizonDays=horizon_days,
        probabilityDefinition=probability_definition,
        validLabelCount=len(valid_labels),
        censoredExcludedCount=censored,
        positiveRate=float(sum(1 for x in valid_labels if x) / len(valid_labels)),
        brierScore=compute_brier_score(valid_labels, valid_probs),
        logLoss=compute_log_loss(valid_labels, valid_probs),
        rocAuc=compute_roc_auc(valid_labels, valid_probs),
    )
