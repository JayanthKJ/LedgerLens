"""Outcome definitions and right-censoring helpers for AR payment timing."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from .schemas import CutoffObservationStatus, ForecastingInvoiceRecord


def compute_payment_delay_days(record: ForecastingInvoiceRecord) -> Optional[int]:
    """Return signed ``actualClearDate - dueDate`` in days without clipping.

    Negative values represent early payments; zero represents on-time payment;
    positive values represent late payments. Returns ``None`` for open records.
    """
    return record.paymentDelayDays


def compute_time_to_clear_days(record: ForecastingInvoiceRecord) -> Optional[int]:
    """Return signed ``actualClearDate - postingDate`` in days without clipping."""
    return record.timeToClearDays


def classify_record_at_cutoff(
    record: ForecastingInvoiceRecord,
    cutoff_date: date,
) -> CutoffObservationStatus:
    """Classify an invoice's observability status as of a historical cutoff date.

    Distinguishes:
    - ``not_yet_posted``: invoice was posted after ``cutoff_date``.
    - ``cleared_historical``: invoice cleared on or before ``cutoff_date``.
    - ``open_at_cutoff_cleared_later``: invoice was posted on/before ``cutoff_date``,
      still unpaid as of ``cutoff_date``, and observed to clear later.
    - ``open_unknown_outcome``: invoice has no observed clearing date in the dataset.
    """
    if record.postingDate > cutoff_date:
        return "not_yet_posted"
    if record.actualClearDate is None:
        return "open_unknown_outcome"
    if record.actualClearDate <= cutoff_date:
        return "cleared_historical"
    return "open_at_cutoff_cleared_later"


def is_paid_within_horizon(
    record: ForecastingInvoiceRecord,
    anchor_date: date,
    horizon_days: int,
    *,
    observation_cutoff: Optional[date] = None,
) -> Optional[bool]:
    """Return censoring-safe binary indicator for payment within ``horizon_days``.

    Returns ``None`` whenever the outcome is unknown or right-censored:
    - ``actualClearDate is None`` (never manufactures negative labels from open records).
    - ``observation_cutoff`` is supplied, the horizon extends beyond
      ``observation_cutoff``, and the invoice had not cleared by ``observation_cutoff``.
    """
    if horizon_days < 0:
        raise ValueError(f"horizon_days must be non-negative, got {horizon_days}")

    horizon_end = anchor_date + timedelta(days=horizon_days)

    if record.actualClearDate is None:
        return None

    if observation_cutoff is not None:
        if record.actualClearDate <= observation_cutoff:
            return record.actualClearDate <= horizon_end
        if horizon_end > observation_cutoff:
            return None

    return record.actualClearDate <= horizon_end
