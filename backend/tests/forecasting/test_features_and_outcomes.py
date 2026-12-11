"""Tests for point-in-time feature causality, entity scoping, early payments, and censoring."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.services.forecasting import (
    ForecastingInvoiceRecord,
    PointInTimeFeatureStore,
    build_point_in_time_features,
    classify_record_at_cutoff,
    compute_horizon_probability_metrics,
    compute_payment_delay_days,
    compute_time_to_clear_days,
    is_paid_within_horizon,
)


def _rec(
    *,
    row_id: int,
    business_id: str = "U001",
    cust_id: str = "200769623",
    cust_name: str = "WAL-MAR corp",
    currency: str = "USD",
    posting: date,
    due: date,
    clear: date | None,
    doc_id: str | None = None,
) -> ForecastingInvoiceRecord:
    did = doc_id or f"193000{row_id:04d}"
    return ForecastingInvoiceRecord(
        businessId=business_id,
        customerId=cust_id,
        customerName=cust_name,
        invoiceId=did,
        sourceDocumentId=did,
        documentType="RV",
        currency=currency,
        sourceAmount=Decimal("1000.00"),
        postingDate=posting,
        documentCreatedDate=posting,
        dueDate=due,
        actualClearDate=clear,
        paymentTermsCode="NAA8",
        sourceDataset="test",
        sourceRowId=row_id,
    )


def test_customer_identity_grouping_ignores_obfuscated_names() -> None:
    """Customer history groups by cust_number despite varying name_customer suffixes."""
    h1 = _rec(
        row_id=2,
        cust_name="WAL-MAR corp",
        posting=date(2019, 5, 1),
        due=date(2019, 5, 16),
        clear=date(2019, 5, 18),  # +2 delay
    )
    h2 = _rec(
        row_id=3,
        cust_name="WAL-MAR foundation",
        posting=date(2019, 6, 1),
        due=date(2019, 6, 16),
        clear=date(2019, 6, 12),  # -4 early
    )
    target = _rec(
        row_id=4,
        cust_name="WAL-MAR llc",
        posting=date(2019, 7, 1),
        due=date(2019, 7, 16),
        clear=None,
    )
    feat = build_point_in_time_features(target, [h1, h2, target], target.postingDate)
    assert feat.priorClearedCount == 2
    assert feat.historicalMedianDelayDays == -1.0
    assert feat.historicalMeanDelayDays == -1.0
    assert feat.historicalEarlyRate == 0.5
    assert feat.historicalLateRate == 0.5
    assert feat.historicalOnTimeRate == 0.0


def test_early_payment_negative_outcomes_preserved_unclipped() -> None:
    """Early payments remain strictly negative delays without clipping to zero."""
    early_rec = _rec(
        row_id=2,
        posting=date(2019, 3, 1),
        due=date(2019, 5, 1),
        clear=date(2019, 3, 20),  # 42 days early
    )
    assert compute_payment_delay_days(early_rec) == -42
    assert compute_time_to_clear_days(early_rec) == 19


def test_point_in_time_leakage_prevention_and_store_equivalence() -> None:
    """Future clear_dates never leak into features; open-at-cutoff counts are exact."""
    # Cleared BEFORE target postingDate (2019-08-01) -> included in priorClearedCount
    past_cleared = _rec(
        row_id=2,
        posting=date(2019, 6, 1),
        due=date(2019, 6, 15),
        clear=date(2019, 6, 20),  # +5
    )
    # Posted before 2019-08-01, cleared AFTER 2019-08-01 -> must be counted as priorOpenCountAtCutoff, NOT cleared!
    open_at_cutoff_cleared_later = _rec(
        row_id=3,
        posting=date(2019, 7, 20),
        due=date(2019, 8, 5),
        clear=date(2019, 8, 25),  # +20 (MUST NOT LEAK!)
    )
    # Same-day clear on 2019-08-01 -> excluded when clear_cutoff_inclusive=False
    same_day_clear = _rec(
        row_id=4,
        posting=date(2019, 7, 15),
        due=date(2019, 7, 30),
        clear=date(2019, 8, 1),
    )
    # Open invoice with unknown outcome posted earlier
    still_open = _rec(
        row_id=5,
        posting=date(2019, 7, 25),
        due=date(2019, 8, 10),
        clear=None,
    )
    # Future posted & cleared invoice
    future_rec = _rec(
        row_id=6,
        posting=date(2019, 9, 1),
        due=date(2019, 9, 15),
        clear=date(2019, 9, 25),
    )
    target = _rec(
        row_id=7,
        posting=date(2019, 8, 1),
        due=date(2019, 7, 25),  # 7 days past due as of 2019-08-01
        clear=date(2019, 8, 10),
    )

    pool = [past_cleared, open_at_cutoff_cleared_later, same_day_clear, still_open, future_rec, target]
    feat_direct = build_point_in_time_features(
        target, pool, date(2019, 8, 1), clear_cutoff_inclusive=False
    )
    store = PointInTimeFeatureStore(pool)
    feat_store = store.build_features(
        target, date(2019, 8, 1), clear_cutoff_inclusive=False
    )
    assert feat_direct == feat_store
    assert feat_direct.priorClearedCount == 1
    assert feat_direct.historicalMedianDelayDays == 5.0
    assert feat_direct.priorOpenCountAtCutoff == 3  # rows 3, 4 (inclusive open since not yet < 8/1), 5
    assert feat_direct.daysPastDueAtCutoff == 7

    # Mutating future clear date of row 3 or 6 must NOT alter features as of 2019-08-01
    mutated_pool = list(pool)
    mutated_pool[1] = _rec(
        row_id=3,
        posting=date(2019, 7, 20),
        due=date(2019, 8, 5),
        clear=date(2019, 12, 31),
    )
    feat_mutated = build_point_in_time_features(
        target, mutated_pool, date(2019, 8, 1), clear_cutoff_inclusive=False
    )
    assert feat_mutated == feat_direct

    # Snapshot inclusive mode (e.g. end of day 2019-08-01) includes same_day_clear
    feat_inc = store.build_features(target, date(2019, 8, 1), clear_cutoff_inclusive=True)
    assert feat_inc == build_point_in_time_features(
        target, pool, date(2019, 8, 1), clear_cutoff_inclusive=True
    )
    assert feat_inc.priorClearedCount == 2
    assert feat_inc.priorOpenCountAtCutoff == 2  # rows 3 and 5


def test_currency_and_business_separation() -> None:
    """Same customerId across U001/USD vs CA02/CAD (e.g. CCU013) never mixes histories."""
    usd_hist = _rec(
        row_id=2,
        business_id="U001",
        cust_id="CCU013",
        currency="USD",
        posting=date(2019, 4, 1),
        due=date(2019, 4, 15),
        clear=date(2019, 4, 25),  # +10
    )
    cad_hist = _rec(
        row_id=3,
        business_id="CA02",
        cust_id="CCU013",
        currency="CAD",
        posting=date(2019, 4, 1),
        due=date(2019, 4, 15),
        clear=date(2019, 4, 12),  # -3
    )
    same_biz_diff_curr = _rec(
        row_id=4,
        business_id="U013",
        cust_id="CCU013",
        currency="CAD",
        posting=date(2019, 4, 1),
        due=date(2019, 4, 15),
        clear=date(2019, 5, 15),  # +30
    )
    target_cad = _rec(
        row_id=5,
        business_id="CA02",
        cust_id="CCU013",
        currency="CAD",
        posting=date(2019, 6, 1),
        due=date(2019, 6, 15),
        clear=None,
    )

    feat = build_point_in_time_features(
        target_cad, [usd_hist, cad_hist, same_biz_diff_curr, target_cad], date(2019, 6, 1)
    )
    assert feat.scopeKey == ("CA02", "CCU013", "CAD")
    assert feat.priorClearedCount == 1
    assert feat.historicalMedianDelayDays == -3.0
    assert feat.portfolioPriorClearedCount == 1
    assert feat.portfolioFallbackMedianDelayDays == -3.0


def test_open_invoice_and_censoring_treatment() -> None:
    """Open records are classified as unknown and excluded from binary probability labels."""
    cleared_in_7d = _rec(
        row_id=2,
        posting=date(2019, 1, 1),
        due=date(2019, 1, 15),
        clear=date(2019, 1, 20),  # +5d
    )
    cleared_in_20d = _rec(
        row_id=3,
        posting=date(2019, 1, 1),
        due=date(2019, 1, 15),
        clear=date(2019, 2, 4),  # +20d
    )
    open_unknown = _rec(
        row_id=4,
        posting=date(2020, 3, 1),
        due=date(2020, 3, 15),
        clear=None,
    )

    assert classify_record_at_cutoff(cleared_in_20d, date(2019, 1, 31)) == "open_at_cutoff_cleared_later"
    assert classify_record_at_cutoff(cleared_in_20d, date(2019, 2, 4)) == "cleared_historical"
    assert classify_record_at_cutoff(open_unknown, date(2020, 5, 22)) == "open_unknown_outcome"
    assert classify_record_at_cutoff(open_unknown, date(2020, 2, 15)) == "not_yet_posted"

    assert is_paid_within_horizon(cleared_in_7d, cleared_in_7d.dueDate, 7) is True
    assert is_paid_within_horizon(cleared_in_20d, cleared_in_20d.dueDate, 7) is False
    # Never manufacture False from open_unknown!
    assert is_paid_within_horizon(open_unknown, open_unknown.dueDate, 7) is None
    # Right-censored at historical observation cutoff
    assert (
        is_paid_within_horizon(
            cleared_in_20d,
            cleared_in_20d.dueDate,
            30,
            observation_cutoff=date(2019, 1, 25),
        )
        is None
    )

    prob_report = compute_horizon_probability_metrics(
        labels=[True, False, None],
        probs=[0.8, 0.2, 0.9],
        horizon_days=7,
    )
    assert prob_report.validLabelCount == 2
    assert prob_report.censoredExcludedCount == 1
    assert prob_report.positiveRate == 0.5
