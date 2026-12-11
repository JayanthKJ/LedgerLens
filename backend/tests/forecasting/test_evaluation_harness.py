"""Tests for chronological backtest boundaries, baselines, metrics, and reproducibility."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.services.forecasting import (
    CustomerHistoricalMedianDelayBaseline,
    DueDateBaseline,
    EmpiricalBayesDelayBaseline,
    ForecastingInvoiceRecord,
    PortfolioMedianDelayBaseline,
    RollingOriginFold,
    WALMAR_CUSTOMER_ID,
    compute_mae,
    compute_medae,
    compute_pinball_loss,
    compute_rmse,
    compute_roc_auc,
    run_rolling_origin_backtest,
)


def _synthetic_cohort() -> list[ForecastingInvoiceRecord]:
    records: list[ForecastingInvoiceRecord] = []
    row_id = 2

    # Build 2019-06 to 2019-10 cleared records + 2020-03 open records
    specs = [
        ("U001", WALMAR_CUSTOMER_ID, "USD", 2),
        ("U001", "200726979", "USD", -3),
        ("CA02", "140105686", "CAD", 8),
    ]
    for month in (6, 7, 8, 9, 10):
        for biz, cust, curr, delay in specs:
            post = date(2019, month, 5)
            due = post + timedelta(days=15)
            clear = due + timedelta(days=delay)
            did = f"1930{month:02d}{row_id:04d}"
            records.append(
                ForecastingInvoiceRecord(
                    businessId=biz,
                    customerId=cust,
                    customerName="ANON",
                    invoiceId=did,
                    sourceDocumentId=did,
                    documentType="RV",
                    currency=curr,
                    sourceAmount=Decimal("2500.00"),
                    postingDate=post,
                    documentCreatedDate=post,
                    dueDate=due,
                    actualClearDate=clear,
                    paymentTermsCode="NAA8",
                    sourceDataset="synth",
                    sourceRowId=row_id,
                )
            )
            row_id += 1

    # Add open records with no clear date (must be excluded from accuracy/prob denominators)
    for idx in range(3):
        post = date(2020, 3, 1 + idx)
        due = post + timedelta(days=15)
        did = f"193999{row_id:04d}"
        records.append(
            ForecastingInvoiceRecord(
                businessId="U001",
                customerId=WALMAR_CUSTOMER_ID,
                customerName="ANON",
                invoiceId=did,
                sourceDocumentId=did,
                documentType="RV",
                currency="USD",
                sourceAmount=Decimal("9000.00"),
                postingDate=post,
                documentCreatedDate=post,
                dueDate=due,
                actualClearDate=None,
                paymentTermsCode="NAH4",
                sourceDataset="synth",
                sourceRowId=row_id,
            )
        )
        row_id += 1

    return records


def test_chronological_fold_validation() -> None:
    """Overlapping or backward chronological folds raise ValueError."""
    bad_fold = RollingOriginFold(
        foldName="leaky_fold",
        originDate=date(2019, 9, 1),
        testStartDate=date(2019, 9, 1),
        testEndDate=date(2019, 9, 30),
    )
    with pytest.raises(ValueError):
        run_rolling_origin_backtest(_synthetic_cohort(), [DueDateBaseline], folds=[bad_fold])


def test_metric_calculations() -> None:
    """Verify exact regression, pinball, and ROC-AUC metric math."""
    y_true = [0.0, 2.0, -4.0]
    y_pred = [0.0, 0.0, 0.0]
    assert compute_mae(y_true, y_pred) == pytest.approx(2.0)
    assert compute_rmse(y_true, y_pred) == pytest.approx((20.0 / 3.0) ** 0.5)
    assert compute_medae(y_true, y_pred) == pytest.approx(2.0)
    assert compute_pinball_loss([10.0, 0.0], [5.0, 5.0], 0.5) == pytest.approx(2.5)
    assert compute_roc_auc([False, True, True], [0.1, 0.4, 0.9]) == pytest.approx(1.0)
    assert compute_roc_auc([True, True], [0.5, 0.8]) is None


def test_rolling_origin_backtest_baselines_stratification_and_reproducibility() -> None:
    """Backtest runs deterministically, excludes open rows, and reports all required slices."""
    cohort = _synthetic_cohort()
    folds = (
        RollingOriginFold(
            foldName="fold_sep",
            originDate=date(2019, 8, 31),
            testStartDate=date(2019, 9, 1),
            testEndDate=date(2019, 9, 30),
        ),
        RollingOriginFold(
            foldName="fold_oct",
            originDate=date(2019, 9, 30),
            testStartDate=date(2019, 10, 1),
            testEndDate=date(2019, 10, 31),
        ),
    )
    factories = [
        DueDateBaseline,
        PortfolioMedianDelayBaseline,
        CustomerHistoricalMedianDelayBaseline,
        EmpiricalBayesDelayBaseline,
    ]

    rep_a = run_rolling_origin_backtest(cohort, factories, folds=folds, horizons=(7, 30))
    rep_b = run_rolling_origin_backtest(cohort, factories, folds=folds, horizons=(7, 30))

    assert rep_a == rep_b
    assert rep_a.excludedOpenUnknownCount == 3

    cust_med = rep_a.models["customer_historical_median_baseline"]
    assert cust_med.totalEvaluatedCount == 6  # 3 records * 2 folds; open rows excluded
    assert cust_med.overall.mae == pytest.approx(0.0)
    assert set(cust_med.byCurrency.keys()) == {"CAD", "USD"}
    assert set(cust_med.byBusinessCode.keys()) == {"CA02", "U001"}
    assert set(cust_med.walmarComparison.keys()) == {"with_walmar", "without_walmar", "walmar_only"}
    assert "1-4" in cust_med.byHistoryVolume

    due_base = rep_a.models["due_date_baseline"]
    assert due_base.overall.mae > cust_med.overall.mae
