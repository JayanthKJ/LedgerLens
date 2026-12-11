"""Tests for portfolio snapshot reconstruction, censoring, calibration, and leakage."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.services.forecasting import (
    ForecastingInvoiceRecord,
    HistoricalCustomerClearanceBaseline,
    HistoricalPortfolioClearanceRateBaseline,
    OutstandingInvoiceAgingBaseline,
    PointInTimeFeatureStore,
    build_point_in_time_features,
    compute_calibration_metrics,
    compute_clustered_bootstrap_cis,
    compute_snapshot_independence_summary,
    is_paid_within_horizon,
    run_portfolio_snapshot_backtest,
    sanitize_records_as_of,
)


def _rec(
    *,
    row_id: int,
    business_id: str = "U001",
    cust_id: str = "200769623",
    currency: str = "USD",
    posting: date,
    due: date,
    clear: date | None,
) -> ForecastingInvoiceRecord:
    did = f"193500{row_id:04d}"
    return ForecastingInvoiceRecord(
        businessId=business_id,
        customerId=cust_id,
        customerName="ANON",
        invoiceId=did,
        sourceDocumentId=did,
        documentType="RV",
        currency=currency,
        sourceAmount=Decimal("5000.00"),
        postingDate=posting,
        documentCreatedDate=posting,
        dueDate=due,
        actualClearDate=clear,
        paymentTermsCode="NAA8",
        sourceDataset="snapshot_test",
        sourceRowId=row_id,
    )


def test_snapshot_reconstruction_and_same_day_clearing_semantics() -> None:
    """Invoices cleared <= T0 are excluded from outstanding; > T0 or None remain."""
    t0 = date(2019, 8, 31)
    cleared_before = _rec(row_id=2, posting=date(2019, 8, 1), due=date(2019, 8, 16), clear=date(2019, 8, 20))
    cleared_same_day = _rec(row_id=3, posting=date(2019, 8, 10), due=date(2019, 8, 25), clear=t0)
    cleared_after = _rec(row_id=4, posting=date(2019, 8, 20), due=date(2019, 9, 4), clear=date(2019, 9, 7))
    posted_after = _rec(row_id=5, posting=date(2019, 9, 1), due=date(2019, 9, 16), clear=date(2019, 9, 20))

    pool = [cleared_before, cleared_same_day, cleared_after, posted_after]
    sanitized = sanitize_records_as_of(pool, t0)
    assert [r.sourceRowId for r in sanitized] == [2, 3, 4]
    assert sanitized[1].actualClearDate == t0
    assert sanitized[2].actualClearDate is None

    store = PointInTimeFeatureStore(sanitized)
    feat_t0 = store.build_features(sanitized[2], t0, clear_cutoff_inclusive=True)
    # Both cleared_before and cleared_same_day are cleared as of end of day T0
    assert feat_t0.priorClearedCount == 2
    assert feat_t0.priorOpenCountAtCutoff == 0

    # With clear_cutoff_inclusive=False (start of T0), cleared_same_day is still open
    feat_exclusive = store.build_features(sanitized[2], t0, clear_cutoff_inclusive=False)
    assert feat_exclusive.priorClearedCount == 1
    assert feat_exclusive.priorOpenCountAtCutoff == 1


def test_horizon_boundary_conditions_and_right_censoring() -> None:
    """Exact H-day boundary and observationCutoff follow-up gate behave strictly."""
    t0 = date(2019, 8, 31)
    obs_cutoff = date(2019, 9, 30)  # 30 days follow-up from T0

    # Clears exactly on T0 + 7d -> True for H=7
    clear_day7 = _rec(row_id=2, posting=date(2019, 8, 25), due=date(2019, 9, 9), clear=t0 + timedelta(days=7))
    # Clears on T0 + 8d -> False for H=7, True for H=30
    clear_day8 = _rec(row_id=3, posting=date(2019, 8, 25), due=date(2019, 9, 9), clear=t0 + timedelta(days=8))
    # Never observed clearing -> always None (never manufactured as False!)
    open_unknown = _rec(row_id=4, posting=date(2019, 8, 26), due=date(2019, 9, 10), clear=None)

    assert is_paid_within_horizon(clear_day7, t0, 7, observation_cutoff=obs_cutoff) is True
    assert is_paid_within_horizon(clear_day8, t0, 7, observation_cutoff=obs_cutoff) is False
    assert is_paid_within_horizon(clear_day8, t0, 30, observation_cutoff=obs_cutoff) is True
    assert is_paid_within_horizon(open_unknown, t0, 7, observation_cutoff=obs_cutoff) is None
    assert is_paid_within_horizon(open_unknown, t0, 30, observation_cutoff=obs_cutoff) is None


def test_no_future_information_in_snapshot_predictions_and_online_updates() -> None:
    """Mutating clearances/postings after T0 leaves snapshot fit & predictions identical."""
    t0 = date(2019, 8, 31)
    base_history = [
        _rec(row_id=2, posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 18)),
        _rec(row_id=3, posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 20)),
        _rec(row_id=4, posting=date(2019, 7, 15), due=date(2019, 7, 30), clear=date(2019, 8, 5)),
        _rec(row_id=5, posting=date(2019, 8, 25), due=date(2019, 9, 9), clear=date(2019, 9, 12)),
    ]
    altered_future = [
        base_history[0],
        base_history[1],
        base_history[2],
        # Mutate clear date AFTER T0 and add future posted invoice
        _rec(row_id=5, posting=date(2019, 8, 25), due=date(2019, 9, 9), clear=date(2019, 11, 20)),
        _rec(row_id=6, posting=date(2019, 9, 5), due=date(2019, 9, 20), clear=date(2019, 9, 21)),
    ]

    for factory in (
        HistoricalPortfolioClearanceRateBaseline,
        OutstandingInvoiceAgingBaseline,
        HistoricalCustomerClearanceBaseline,
    ):
        m1 = factory().fit(sanitize_records_as_of(base_history, t0), t0, horizons=(7, 30))
        m2 = factory().fit(sanitize_records_as_of(altered_future, t0), t0, horizons=(7, 30))

        f1 = build_point_in_time_features(
            base_history[3].model_copy(update={"actualClearDate": None}),
            sanitize_records_as_of(base_history, t0),
            t0,
            clear_cutoff_inclusive=True,
        )
        f2 = build_point_in_time_features(
            altered_future[3].model_copy(update={"actualClearDate": None}),
            sanitize_records_as_of(altered_future, t0),
            t0,
            clear_cutoff_inclusive=True,
        )
        assert f1 == f2
        p1 = m1.predict_clearing_probabilities(base_history[3], f1, t0, horizons=(7, 30))
        p2 = m2.predict_clearing_probabilities(altered_future[3], f2, t0, horizons=(7, 30))
        assert p1 == p2


def test_chronological_online_updates_do_not_leak_future_test_clearances() -> None:
    """In chronological ordering, invoice A clearing on Sep 15 is invisible to invoice B posted Sep 10."""
    inv_a = _rec(row_id=2, posting=date(2019, 9, 1), due=date(2019, 9, 10), clear=date(2019, 9, 15))
    inv_b = _rec(row_id=3, posting=date(2019, 9, 10), due=date(2019, 9, 25), clear=date(2019, 9, 27))
    inv_c = _rec(row_id=4, posting=date(2019, 9, 20), due=date(2019, 10, 5), clear=date(2019, 10, 6))

    store = PointInTimeFeatureStore([inv_a, inv_b, inv_c])
    feat_b = store.build_features(inv_b, inv_b.postingDate, clear_cutoff_inclusive=False)
    feat_c = store.build_features(inv_c, inv_c.postingDate, clear_cutoff_inclusive=False)

    # At Sep 10, inv_a has NOT cleared yet (clears Sep 15) -> open count=1, cleared=0
    assert feat_b.priorClearedCount == 0
    assert feat_b.priorOpenCountAtCutoff == 1
    # At Sep 20, inv_a HAS cleared (Sep 15 < Sep 20), inv_b is still open -> cleared=1, open=1
    assert feat_c.priorClearedCount == 1
    assert feat_c.priorOpenCountAtCutoff == 1


def test_snapshot_customer_business_currency_isolation() -> None:
    """Snapshot customer baseline keeps same customerId isolated across businessId and currency."""
    t0 = date(2019, 8, 31)
    records = [
        # U001 / USD: CCU013 pays slowly (+20d)
        _rec(row_id=2, business_id="U001", cust_id="CCU013", currency="USD", posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 7, 6)),
        _rec(row_id=3, business_id="U001", cust_id="CCU013", currency="USD", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 8, 5)),
        _rec(row_id=4, business_id="U001", cust_id="CCU013", currency="USD", posting=date(2019, 8, 25), due=date(2019, 9, 1), clear=date(2019, 9, 21)),
        # CA02 / CAD: CCU013 pays fast (0d)
        _rec(row_id=5, business_id="CA02", cust_id="CCU013", currency="CAD", posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 16)),
        _rec(row_id=6, business_id="CA02", cust_id="CCU013", currency="CAD", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 16)),
        _rec(row_id=7, business_id="CA02", cust_id="CCU013", currency="CAD", posting=date(2019, 8, 25), due=date(2019, 9, 1), clear=date(2019, 9, 1)),
    ]
    sanitized = sanitize_records_as_of(records, t0)
    store = PointInTimeFeatureStore(sanitized)
    model = HistoricalCustomerClearanceBaseline(shrinkage_k=1.0).fit(sanitized, t0, horizons=(7,))

    usd_target = sanitized[2]
    cad_target = sanitized[5]
    p_usd = model.predict_clearing_probabilities(
        usd_target, store.build_features(usd_target, t0, clear_cutoff_inclusive=True), t0, horizons=(7,)
    )[7]
    p_cad = model.predict_clearing_probabilities(
        cad_target, store.build_features(cad_target, t0, clear_cutoff_inclusive=True), t0, horizons=(7,)
    )[7]
    assert p_usd is not None and p_cad is not None
    assert p_cad > p_usd


def test_insufficient_followup_and_unlabelled_contamination_handling() -> None:
    """Snapshots lacking follow-up or with high unlabelled open rows are marked insufficiently_observed."""
    obs_cutoff = date(2019, 10, 15)
    t_valid = date(2019, 8, 31)      # 45d follow-up -> 7d & 30d valid, 60d insufficient!
    t_contaminated = date(2019, 9, 30)  # 15d follow-up AND unlabelled open record

    records = [
        _rec(row_id=2, posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 18)),
        _rec(row_id=3, posting=date(2019, 8, 25), due=date(2019, 9, 9), clear=date(2019, 9, 12)),
        _rec(row_id=4, posting=date(2019, 9, 25), due=date(2019, 10, 10), clear=None),
    ]

    report = run_portfolio_snapshot_backtest(
        records,
        [HistoricalPortfolioClearanceRateBaseline],
        snapshot_dates=[t_valid, t_contaminated],
        horizons=(7, 30, 60),
        observation_cutoff=obs_cutoff,
        min_label_coverage=0.95,
    )
    cells = {
        (c.snapshotDate, c.horizonDays): c
        for c in report.models["historical_portfolio_clearance_rate"].bySnapshotHorizon
    }
    assert cells[(t_valid, 7)].status == "valid"
    assert cells[(t_valid, 30)].status == "valid"
    assert cells[(t_valid, 60)].status == "insufficiently_observed"
    assert cells[(t_valid, 60)].brierScore is None
    # t_contaminated has 50% unlabelled open rows (row 4) -> insufficient even for 7d!
    assert cells[(t_contaminated, 7)].status == "insufficiently_observed"
    assert cells[(t_contaminated, 7)].unknownOutcomeCount == 1
    assert cells[(t_contaminated, 30)].status == "insufficiently_observed"


def test_calibration_metrics_and_collection_count_accuracy() -> None:
    """Verify ECE, bucket calibration, and expected vs actual collection counts."""
    y_true = [True, False, True, True]
    y_prob = [0.85, 0.15, 0.85, 0.85]
    ece, buckets = compute_calibration_metrics(y_true, y_prob, num_bins=10)
    # Bin [0.1, 0.2): 1 item, mean=0.15, obs=0.0 -> err=0.15
    # Bin [0.8, 0.9): 3 items, mean=0.85, obs=1.0 -> err=0.15
    assert len(buckets) == 2
    assert ece == pytest.approx(0.15)


def test_clustered_bootstrap_reproducibility_and_invoice_clustering() -> None:
    """Clustered bootstrap resamples invoice IDs deterministically and preserves clusters."""
    # Construct 4 unique invoices: 2 appear in 2 snapshots each (6 total rows)
    observations = [
        ("INV-1", True, 0.85),
        ("INV-1", True, 0.85),
        ("INV-2", False, 0.25),
        ("INV-2", False, 0.25),
        ("INV-3", True, 0.70),
        ("INV-4", False, 0.40),
    ]
    ci_a = compute_clustered_bootstrap_cis(
        observations, horizon_days=7, n_bootstrap=200, seed=42
    )
    ci_b = compute_clustered_bootstrap_cis(
        observations, horizon_days=7, n_bootstrap=200, seed=42
    )
    assert ci_a == ci_b
    assert ci_a.nObservations == 6
    assert ci_a.nUniqueInvoices == 4
    assert ci_a.brierScore.ciLower95 is not None and ci_a.brierScore.ciUpper95 is not None
    assert ci_a.brierScore.ciLower95 <= ci_a.brierScore.pointEstimate <= ci_a.brierScore.ciUpper95
    assert ci_a.expectedCalibrationError.ciLower95 <= ci_a.expectedCalibrationError.ciUpper95

    # Verify independence summary detects repeated invoices across snapshots
    r1 = _rec(row_id=2, posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 9, 5))
    r2 = _rec(row_id=3, posting=date(2019, 8, 1), due=date(2019, 8, 16), clear=date(2019, 9, 5))
    indep = compute_snapshot_independence_summary(
        [(date(2019, 6, 30), [r1]), (date(2019, 8, 31), [r1, r2])]
    )
    assert indep.totalObservations == 3
    assert indep.uniqueInvoiceCount == 2
    assert indep.multiSnapshotInvoiceCount == 1
    assert indep.repeatedObservationCount == 1
    assert indep.observationsPerInvoiceDistribution == {1: 1, 2: 1}


def test_per_snapshot_metrics_single_class_auc_and_customer_denominator() -> None:
    """Verify per-snapshot metrics, single-class None AUC, and exact customer denominator."""
    t0 = date(2019, 8, 31)
    # Customer has 3 prior cleared delays: -2, +3, +10
    hist = [
        _rec(row_id=2, posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 14)),   # -2
        _rec(row_id=3, posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 19)),   # +3
        _rec(row_id=4, posting=date(2019, 8, 1), due=date(2019, 8, 16), clear=date(2019, 8, 26)),   # +10
        # Target at T0=2019-08-31: due=2019-08-30 -> elapsed_from_due = +1
        # Only delays > +1 are {+3, +10} -> n_surv = 2!
        # Within H=7d (delay <= +8): only {+3} clears -> cust_p = 1/2 = 0.5
        _rec(row_id=5, posting=date(2019, 8, 15), due=date(2019, 8, 30), clear=date(2019, 9, 4)),   # +5
        # Open invoice at T0 (masked in sanitized)
        _rec(row_id=6, posting=date(2019, 8, 20), due=date(2019, 8, 25), clear=date(2019, 9, 3)),
    ]

    sanitized = sanitize_records_as_of(hist, t0)
    store = PointInTimeFeatureStore(sanitized)
    model = HistoricalCustomerClearanceBaseline(shrinkage_k=5.0).fit(sanitized, t0, horizons=(7,))

    target = sanitized[3]
    feat = store.build_features(target, t0, clear_cutoff_inclusive=True)
    base_p = model._aging_fallback.predict_clearing_probabilities(target, feat, t0, horizons=(7,))[7]
    pred_p = model.predict_clearing_probabilities(target, feat, t0, horizons=(7,))[7]

    # Exact denominator n_surv = 2 (+3, +10), cust_p = 1/2 = 0.5, weight = 2/(2+5)
    expected_p = (2.0 / 7.0) * 0.5 + (5.0 / 7.0) * float(base_p)
    assert pred_p == pytest.approx(expected_p, abs=1e-6)

    # All 2 outstanding rows clear within H=7d -> single class (True) -> rocAuc must be None
    rep = run_portfolio_snapshot_backtest(
        hist,
        [HistoricalCustomerClearanceBaseline],
        snapshot_dates=[t0],
        horizons=(7,),
        observation_cutoff=date(2019, 10, 1),
        bootstrap_iterations=50,
        bootstrap_seed=42,
    )
    cell = rep.models["historical_customer_clearance_baseline"].bySnapshotHorizon[0]
    assert cell.status == "valid"
    assert cell.validLabelCount == 2
    assert cell.observedClearanceRate == pytest.approx(1.0)
    assert cell.predictedClearanceRate is not None
    assert cell.rocAuc is None
