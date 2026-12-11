"""Tests for delayed-entry (left-truncated) Kaplan-Meier survival and customer baseline."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.services.forecasting import (
    CensoringAwareCustomerClearanceBaseline,
    DelayedEntryCustomerClearanceBaseline,
    ForecastingInvoiceRecord,
    PointInTimeFeatureStore,
    fit_delayed_entry_kaplan_meier_survival,
    lookup_conditional_delayed_entry_prob,
    sanitize_records_as_of,
)


def _rec(
    *,
    row_id: int,
    business_id: str = "U001",
    cust_id: str = "CUST-DE",
    currency: str = "USD",
    posting: date,
    due: date,
    clear: date | None,
) -> ForecastingInvoiceRecord:
    did = f"193800{row_id:04d}"
    return ForecastingInvoiceRecord(
        businessId=business_id,
        customerId=cust_id,
        customerName="ANON",
        invoiceId=did,
        sourceDocumentId=did,
        documentType="RV",
        currency=currency,
        sourceAmount=Decimal("3000.00"),
        postingDate=posting,
        documentCreatedDate=posting,
        dueDate=due,
        actualClearDate=clear,
        paymentTermsCode="NAA8",
        sourceDataset="de_test",
        sourceRowId=row_id,
    )


def test_hand_calculated_delayed_entry_km_with_ties_and_same_day_payment() -> None:
    """Verify exact risk sets, survival curve, and conditional prob against hand calculation."""
    # Intervals (entry_t, exit_t, is_event):
    # 1) (-15, -5, True): enters at -15, clears at -5
    # 2) (-10, +2, True): enters at -10, clears at +2
    # 3) (-5, -5, True): same-day payment at -5 (enters at -5, clears at -5!)
    # 4) (0, 0, False): enters at 0, censored at 0
    # 5) (-10, +10, False): enters at -10, censored at +10
    # 6) (0, +15, True): enters at 0, clears at +15
    #
    # Hand trace:
    # t=-15: entries=1 -> R=1, d=0, S(-15)=1.0, exit=0 -> R=1
    # t=-10: entries=2 -> R=3, d=0, S(-10)=1.0, exit=0 -> R=3
    # t=-5:  entries=1 -> R=4, d=2 -> S(-5)=1*(1 - 2/4)=0.5, exit=2 -> R=2
    # t=0:   entries=2 -> R=4, d=0, S(0)=0.5, c=1 -> exit=1 -> R=3
    # t=+2:  entries=0 -> R=3, d=1 -> S(+2)=0.5*(1 - 1/3)=1/3, exit=1 -> R=2
    # t=+10: entries=0 -> R=2, d=0, S(+10)=1/3, c=1 -> exit=1 -> R=1
    # t=+15: entries=0 -> R=1, d=1 -> S(+15)=(1/3)*(1 - 1/1)=0.0, exit=1 -> R=0
    intervals = [
        (-15, -5, True),
        (-10, 2, True),
        (-5, -5, True),
        (0, 0, False),
        (-10, 10, False),
        (0, 15, True),
    ]
    times, surv, risk, events = fit_delayed_entry_kaplan_meier_survival(intervals)
    assert times == (-15, -10, -5, 0, 2, 10, 15)
    assert risk == (1, 3, 4, 4, 3, 2, 1)
    assert events == (0, 0, 2, 0, 1, 0, 1)
    assert surv[0] == pytest.approx(1.0)
    assert surv[2] == pytest.approx(0.5)
    assert surv[4] == pytest.approx(1.0 / 3.0)
    assert surv[6] == pytest.approx(0.0)

    # Conditional P(T <= 5 | T > -10): u in {-5, 0, 2} -> (1 - 2/4)*(1 - 1/3) = 1/3 -> 2/3
    assert lookup_conditional_delayed_entry_prob(times, risk, events, -10, 5) == pytest.approx(
        2.0 / 3.0
    )
    # Conditional P(T <= 15 | T > 0): u in {2, 10, 15} -> (1 - 1/3)*(1 - 1/1) = 0 -> 1.0
    assert lookup_conditional_delayed_entry_prob(times, risk, events, 0, 15) == pytest.approx(1.0)


def test_delayed_entry_excludes_invoices_before_posting_date() -> None:
    """Different posting dates with identical due dates yield distinct entry times and risk sets."""
    t0 = date(2019, 8, 31)
    # Common dueDate = 2019-07-31 for history; posted at different dates:
    # - Inv A: posted Jul 1 (entry=-30), cleared Jul 21 (exit=-10)
    # - Inv B: posted Jul 26 (entry=-5), cleared Aug 10 (exit=+10)
    # - Inv C: posted Jul 26 (entry=-5), cleared Aug 12 (exit=+12)
    # - Inv D: posted Jul 26 (entry=-5), cleared Aug 15 (exit=+15)
    # Target posted Aug 19, due Sep 3 (elapsed at T0 = -3, H=7 -> window (-3, +4])
    # Wait: let's test window (-15, -8] where Inv A clears at -10 while Inv B/C/D have NOT entered yet (entry=-5)!
    # Target posted Aug 16, due Sep 15 -> at T0=Aug 31, elapsed = -15, H=7 -> (-15, -8]
    # Add 2 more early-entry open/slow records so min_risk_at_cutoff=2 at -15:
    # - Inv E: posted Jul 1 (entry=-30), cleared Aug 20 (exit=+20)
    # - Inv F: posted Jul 1 (entry=-30), open at T0 (exit=+31)
    due_hist = date(2019, 7, 31)
    records = [
        _rec(row_id=2, posting=date(2019, 7, 1), due=due_hist, clear=date(2019, 7, 21)),  # (-30, -10, True)
        _rec(row_id=3, posting=date(2019, 7, 1), due=due_hist, clear=date(2019, 8, 20)),  # (-30, +20, True)
        _rec(row_id=4, posting=date(2019, 7, 1), due=due_hist, clear=date(2019, 9, 10)),  # (-30, +31, False at T0)
        _rec(row_id=5, posting=date(2019, 7, 26), due=due_hist, clear=date(2019, 8, 10)), # (-5, +10, True)
        _rec(row_id=6, posting=date(2019, 7, 26), due=due_hist, clear=date(2019, 8, 12)), # (-5, +12, True)
        _rec(row_id=7, posting=date(2019, 7, 26), due=due_hist, clear=date(2019, 8, 15)), # (-5, +15, True)
        _rec(row_id=8, posting=date(2019, 8, 16), due=date(2019, 9, 15), clear=date(2019, 9, 10)), # target elapsed=-15
    ]

    san = sanitize_records_as_of(records, t0)
    store = PointInTimeFeatureStore(san)
    km_naive = CensoringAwareCustomerClearanceBaseline(
        shrinkage_k=5.0, min_customer_cleared=3, min_risk_at_cutoff=2
    ).fit(san, t0, horizons=(7,))
    km_de = DelayedEntryCustomerClearanceBaseline(
        shrinkage_k=5.0, min_customer_cleared=3, min_risk_at_cutoff=2
    ).fit(san, t0, horizons=(7,))

    target = san[6]
    feat = store.build_features(target, t0, clear_cutoff_inclusive=True)
    p_naive = km_naive.predict_clearing_probabilities(target, feat, t0, horizons=(7,))[7]
    p_de = km_de.predict_clearing_probabilities(target, feat, t0, horizons=(7,))[7]
    p_base = km_de._aging_fallback.predict_clearing_probabilities(target, feat, t0, horizons=(7,))[7]

    assert p_naive is not None and p_de is not None and p_base is not None
    # Naive KM puts ALL 6 non-target rows in R(-10): p_km_naive = 1/6, n_risk = 6
    assert p_naive == pytest.approx((6 / 11) * (1 / 6) + (5 / 11) * p_base, abs=1e-6)
    # Delayed-entry KM excludes rows 5,6,7 (entry=-5) at t=-10! Only rows 2,3,4 (entry=-30) are in R(-10):
    # p_km_de = 1/3, and active at -15 are rows 2,3,4 -> n_risk = 3!
    assert p_de == pytest.approx((3 / 8) * (1 / 3) + (5 / 8) * p_base, abs=1e-6)
    assert p_de > p_naive


def test_different_due_dates_identical_posting_dates_and_empty_gap_safety() -> None:
    """Different due dates with identical posting dates separate entry times cleanly."""
    t0 = date(2019, 8, 31)
    post = date(2019, 7, 1)
    records = [
        # Early short-term cluster (-5, -2, True) that depletes S(-2)=0
        _rec(row_id=2, posting=post, due=date(2019, 7, 6), clear=date(2019, 7, 4)),     # entry=-5, exit=-2
        # Later long-term cluster (entry=-30): 2 cleared, 1 open at T0 -> active past -20!
        _rec(row_id=3, posting=post, due=date(2019, 7, 31), clear=date(2019, 7, 16)),   # entry=-30, exit=-15
        _rec(row_id=4, posting=post, due=date(2019, 7, 31), clear=date(2019, 7, 20)),   # entry=-30, exit=-11
        _rec(row_id=5, posting=post, due=date(2019, 7, 31), clear=date(2019, 9, 5)),    # entry=-30, exit=+31 (censored)
        # Target at T0=Aug 31, due Sep 20 -> elapsed=-20, H=10 -> (-20, -10]
        _rec(row_id=6, posting=date(2019, 8, 21), due=date(2019, 9, 20), clear=None),
    ]
    san = sanitize_records_as_of(records, t0)
    store = PointInTimeFeatureStore(san)
    km_de = DelayedEntryCustomerClearanceBaseline(
        shrinkage_k=5.0, min_customer_cleared=3, min_risk_at_cutoff=2
    ).fit(san, t0, horizons=(10,))

    target = san[4]
    feat = store.build_features(target, t0, clear_cutoff_inclusive=True)
    p_de = km_de.predict_clearing_probabilities(target, feat, t0, horizons=(10,))[10]
    p_base = km_de._aging_fallback.predict_clearing_probabilities(target, feat, t0, horizons=(10,))[10]

    # At elapsed=-20, rows 3,4,5 are active (-30 <= -20 < exit), and in (-20, -10] 2 of 3 clear!
    assert p_de == pytest.approx((3 / 8) * (2 / 3) + (5 / 8) * float(p_base), abs=1e-6)


def test_delayed_entry_target_exclusion_no_leakage_and_isolation() -> None:
    """Target excluded from own risk set, post-T0 mutations ignored, business/currency isolated."""
    t0 = date(2019, 8, 31)
    records = [
        # U001 / USD / C1
        _rec(row_id=2, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 20)),
        _rec(row_id=3, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 25)),
        _rec(row_id=4, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 8, 1), due=date(2019, 8, 16), clear=date(2019, 8, 25)),
        _rec(row_id=5, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 8, 15), due=date(2019, 8, 30), clear=date(2019, 9, 10)),
        _rec(row_id=6, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 8, 20), due=date(2019, 9, 4), clear=date(2019, 9, 15)),
        # U013 / USD / C1 (different business)
        _rec(row_id=7, business_id="U013", cust_id="C1", currency="USD", posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 16)),
        _rec(row_id=8, business_id="U013", cust_id="C1", currency="USD", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 16)),
        _rec(row_id=9, business_id="U013", cust_id="C1", currency="USD", posting=date(2019, 8, 1), due=date(2019, 8, 16), clear=date(2019, 8, 16)),
        # U001 / CAD / C1 (different currency)
        _rec(row_id=10, business_id="U001", cust_id="C1", currency="CAD", posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 14)),
        _rec(row_id=11, business_id="U001", cust_id="C1", currency="CAD", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 14)),
        _rec(row_id=12, business_id="U001", cust_id="C1", currency="CAD", posting=date(2019, 8, 1), due=date(2019, 8, 16), clear=date(2019, 8, 14)),
    ]
    mutated = list(records)
    mutated[3] = _rec(row_id=5, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 8, 15), due=date(2019, 8, 30), clear=date(2019, 12, 1))
    mutated[4] = _rec(row_id=6, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 8, 20), due=date(2019, 9, 4), clear=date(2019, 12, 5))
    mutated.append(_rec(row_id=13, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 9, 1), due=date(2019, 9, 16), clear=date(2019, 9, 20)))

    san_a = sanitize_records_as_of(records, t0)
    san_b = sanitize_records_as_of(mutated, t0)
    store_a = PointInTimeFeatureStore(san_a)
    store_b = PointInTimeFeatureStore(san_b)

    m_a = DelayedEntryCustomerClearanceBaseline(min_customer_cleared=3, min_risk_at_cutoff=2).fit(
        san_a, t0, horizons=(7, 30)
    )
    m_b = DelayedEntryCustomerClearanceBaseline(min_customer_cleared=3, min_risk_at_cutoff=2).fit(
        san_b, t0, horizons=(7, 30)
    )

    t_a = san_a[3]
    t_b = san_b[3]
    assert m_a.predict_clearing_probabilities(
        t_a, store_a.build_features(t_a, t0, clear_cutoff_inclusive=True), t0, horizons=(7, 30)
    ) == m_b.predict_clearing_probabilities(
        t_b, store_b.build_features(t_b, t0, clear_cutoff_inclusive=True), t0, horizons=(7, 30)
    )

    # Target (row 5: interval (-15, 1, False)) must be excluded from its own spans
    t_key = (t_a.sourceDataset, t_a.sourceRowId, t_a.sourceDocumentId)
    n_clr, _, _, _, _, spans = m_a._get_customer_km_without_target(t_a.scopedCustomerKey, t_key)
    assert n_clr == 3
    assert len(spans) == 4  # 5 total in U001/USD/C1 minus target itself = 4
    assert (-15, 1) not in spans  # row 5's (-15, +1) removed, row 6's (-15, -4) kept
