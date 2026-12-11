"""Targeted statistical tests for Kaplan-Meier survival and finalized customer baseline."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.services.forecasting import (
    CensoringAwareCustomerClearanceBaseline,
    ForecastingInvoiceRecord,
    HistoricalCustomerClearanceBaseline,
    OutstandingInvoiceAgingBaseline,
    PointInTimeFeatureStore,
    fit_kaplan_meier_survival,
    lookup_km_survival,
    sanitize_records_as_of,
)


def _rec(
    *,
    row_id: int,
    business_id: str = "U001",
    cust_id: str = "CUST-1",
    currency: str = "USD",
    posting: date,
    due: date,
    clear: date | None,
) -> ForecastingInvoiceRecord:
    did = f"193700{row_id:04d}"
    return ForecastingInvoiceRecord(
        businessId=business_id,
        customerId=cust_id,
        customerName="ANON",
        invoiceId=did,
        sourceDocumentId=did,
        documentType="RV",
        currency=currency,
        sourceAmount=Decimal("2500.00"),
        postingDate=posting,
        documentCreatedDate=posting,
        dueDate=due,
        actualClearDate=clear,
        paymentTermsCode="NAA8",
        sourceDataset="km_test",
        sourceRowId=row_id,
    )


def test_hand_calculated_kaplan_meier_curve_and_ties() -> None:
    """Verify exact KM product-limit values against hand calculation including ties."""
    # 4 observations:
    # - t=2: 1 event, 1 censoring (event processed BEFORE censoring at t=2 -> n_risk=4)
    #   S(2) = 1 * (1 - 1/4) = 0.75; then n_risk drops to 2
    # - t=5: 1 event (n_risk=2 -> S(5) = 0.75 * (1 - 1/2) = 0.375); n_risk drops to 1
    # - t=8: 1 censoring (S(8) = 0.375); n_risk drops to 0
    events = [(2, True), (2, False), (5, True), (8, False)]
    km_t, km_s = fit_kaplan_meier_survival(events)

    assert km_t == (2, 5, 8)
    assert km_s[0] == pytest.approx(0.75)
    assert km_s[1] == pytest.approx(0.375)
    assert km_s[2] == pytest.approx(0.375)

    assert lookup_km_survival(km_t, km_s, 1) == pytest.approx(1.0)
    assert lookup_km_survival(km_t, km_s, 2) == pytest.approx(0.75)
    assert lookup_km_survival(km_t, km_s, 4) == pytest.approx(0.75)
    assert lookup_km_survival(km_t, km_s, 5) == pytest.approx(0.375)
    assert lookup_km_survival(km_t, km_s, 10) == pytest.approx(0.375)


def test_right_censored_invoices_affect_km_baseline_but_not_legacy() -> None:
    """Unpaid-at-T0 overdue invoices reduce KM hazard while legacy ignores them."""
    t0 = date(2019, 8, 31)
    # 3 fast cleared invoices (delay = +2, +3, +4)
    # + 2 currently overdue unpaid invoices at T0 (censored at +15, +20)
    # Target at T0 has due=2019-08-30 -> elapsed_from_due = +1, H=7 -> window (1, 8]
    # Legacy only sees {+2, +3, +4} -> 3/3 = 1.0
    # KM sees {+2, +3, +4} events + {+15, +20} censored -> S(1)=1.0, S(8)=2/5=0.4 -> p_km = 0.6!
    records = [
        _rec(row_id=2, posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 18)),  # +2
        _rec(row_id=3, posting=date(2019, 6, 5), due=date(2019, 6, 20), clear=date(2019, 6, 23)),  # +3
        _rec(row_id=4, posting=date(2019, 6, 10), due=date(2019, 6, 25), clear=date(2019, 6, 29)), # +4
        _rec(row_id=5, posting=date(2019, 8, 1), due=date(2019, 8, 16), clear=date(2019, 9, 15)),  # open at T0 (+15)
        _rec(row_id=6, posting=date(2019, 7, 25), due=date(2019, 8, 11), clear=date(2019, 9, 20)), # open at T0 (+20)
        _rec(row_id=7, posting=date(2019, 8, 15), due=date(2019, 8, 30), clear=date(2019, 9, 5)),  # target (+1)
    ]

    san = sanitize_records_as_of(records, t0)
    store = PointInTimeFeatureStore(san)
    legacy = HistoricalCustomerClearanceBaseline(shrinkage_k=5.0).fit(san, t0, horizons=(7,))
    km = CensoringAwareCustomerClearanceBaseline(
        shrinkage_k=5.0, min_customer_cleared=3, min_risk_at_cutoff=2
    ).fit(san, t0, horizons=(7,))

    target = san[5]
    feat = store.build_features(target, t0, clear_cutoff_inclusive=True)
    p_leg = legacy.predict_clearing_probabilities(target, feat, t0, horizons=(7,))[7]
    p_km = km.predict_clearing_probabilities(target, feat, t0, horizons=(7,))[7]
    p_base = km._aging_fallback.predict_clearing_probabilities(target, feat, t0, horizons=(7,))[7]

    assert p_leg is not None and p_km is not None and p_base is not None
    # Legacy: n_surv=3, cust_p=1.0 -> (3/8)*1.0 + (5/8)*base
    assert p_leg == pytest.approx((3 / 8) * 1.0 + (5 / 8) * p_base, abs=1e-6)
    # KM: n_risk=5 (+2,+3,+4,+15,+20), p_km = 1 - 2/5 = 0.6 -> (5/10)*0.6 + (5/10)*base
    assert p_km == pytest.approx(0.5 * 0.6 + 0.5 * p_base, abs=1e-6)
    assert p_km < p_leg


def test_same_day_clearing_boundary_target_exclusion_and_no_leakage() -> None:
    """Verify same-day clearing at T0, target exclusion, and post-T0 invariance."""
    t0 = date(2019, 8, 31)
    records = [
        _rec(row_id=2, posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 16)),   # same-day-as-due (0)
        _rec(row_id=3, posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 19)),   # +3
        _rec(row_id=4, posting=date(2019, 8, 10), due=date(2019, 8, 25), clear=t0),                 # same-day-as-T0 (+6, event!)
        _rec(row_id=5, posting=date(2019, 8, 15), due=date(2019, 8, 30), clear=date(2019, 9, 4)),   # target (+1)
        _rec(row_id=6, posting=date(2019, 8, 15), due=date(2019, 8, 30), clear=date(2019, 9, 10)),  # open at T0 (+1)
    ]
    mutated = list(records)
    mutated[3] = _rec(row_id=5, posting=date(2019, 8, 15), due=date(2019, 8, 30), clear=date(2019, 12, 20))
    mutated[4] = _rec(row_id=6, posting=date(2019, 8, 15), due=date(2019, 8, 30), clear=date(2019, 11, 20))
    mutated.append(_rec(row_id=7, posting=date(2019, 9, 5), due=date(2019, 9, 20), clear=date(2019, 9, 25)))

    san_a = sanitize_records_as_of(records, t0)
    san_b = sanitize_records_as_of(mutated, t0)
    store_a = PointInTimeFeatureStore(san_a)
    store_b = PointInTimeFeatureStore(san_b)

    km_a = CensoringAwareCustomerClearanceBaseline(min_customer_cleared=3, min_risk_at_cutoff=2).fit(
        san_a, t0, horizons=(7, 30)
    )
    km_b = CensoringAwareCustomerClearanceBaseline(min_customer_cleared=3, min_risk_at_cutoff=2).fit(
        san_b, t0, horizons=(7, 30)
    )

    target_a = san_a[3]
    target_b = san_b[3]
    p_a = km_a.predict_clearing_probabilities(
        target_a, store_a.build_features(target_a, t0, clear_cutoff_inclusive=True), t0, horizons=(7, 30)
    )
    p_b = km_b.predict_clearing_probabilities(
        target_b, store_b.build_features(target_b, t0, clear_cutoff_inclusive=True), t0, horizons=(7, 30)
    )
    assert p_a == p_b

    # Verify target itself (row_id=5, entry (+1, False)) was excluded from its own curve,
    # leaving only row_id=6 (+1, False) at elapsed=+1 -> n_risk past +1 is {+3, +6} = 2!
    target_key = (target_a.sourceDataset, target_a.sourceRowId, target_a.sourceDocumentId)
    n_clr, _, _, sorted_times = km_a._get_customer_km_without_target(
        target_a.scopedCustomerKey, target_key
    )
    assert n_clr == 3
    assert sorted_times == (0, 1, 3, 6)  # only ONE +1 (row_id=6), not two!


def test_cold_start_single_observation_and_probability_bounds() -> None:
    """Empty and single-observation customers fall back cleanly to aging; outputs stay in (0, 1)."""
    t0 = date(2019, 8, 31)
    records = [
        # Single-observation customer (below min_customer_cleared=3)
        _rec(row_id=2, cust_id="SINGLE", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 16)),
        _rec(row_id=3, cust_id="SINGLE", posting=date(2019, 8, 25), due=date(2019, 9, 9), clear=None),
        # Cold-start customer (0 prior invoices)
        _rec(row_id=4, cust_id="COLD", posting=date(2019, 8, 25), due=date(2019, 9, 9), clear=None),
    ]
    san = sanitize_records_as_of(records, t0)
    store = PointInTimeFeatureStore(san)
    aging = OutstandingInvoiceAgingBaseline().fit(san, t0, horizons=(7, 30, 60))
    km = CensoringAwareCustomerClearanceBaseline(
        min_customer_cleared=3, min_risk_at_cutoff=2
    ).fit(san, t0, horizons=(7, 30, 60))

    for target in (san[1], san[2]):
        feat = store.build_features(target, t0, clear_cutoff_inclusive=True)
        p_age = aging.predict_clearing_probabilities(target, feat, t0, horizons=(7, 30, 60))
        p_km = km.predict_clearing_probabilities(target, feat, t0, horizons=(7, 30, 60))
        for h in (7, 30, 60):
            assert p_km[h] == pytest.approx(p_age[h])
            assert 0.0 < float(p_km[h]) < 1.0


def test_customer_business_currency_isolation_and_determinism() -> None:
    """Verify strict isolation across customerId, businessId, and currency, plus determinism."""
    t0 = date(2019, 8, 31)
    records = [
        # U001 / USD / C1: slow (+20d)
        _rec(row_id=2, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 7, 6)),
        _rec(row_id=3, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 6, 15), due=date(2019, 6, 30), clear=date(2019, 7, 20)),
        _rec(row_id=4, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 8, 5)),
        _rec(row_id=5, business_id="U001", cust_id="C1", currency="USD", posting=date(2019, 8, 25), due=date(2019, 9, 1), clear=None),
        # U013 / USD / C1 (same customerId, different businessId): fast (0d)
        _rec(row_id=6, business_id="U013", cust_id="C1", currency="USD", posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 16)),
        _rec(row_id=7, business_id="U013", cust_id="C1", currency="USD", posting=date(2019, 6, 15), due=date(2019, 6, 30), clear=date(2019, 6, 30)),
        _rec(row_id=8, business_id="U013", cust_id="C1", currency="USD", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 16)),
        _rec(row_id=9, business_id="U013", cust_id="C1", currency="USD", posting=date(2019, 8, 25), due=date(2019, 9, 1), clear=None),
        # U001 / CAD / C1 (same customerId & businessId, different currency): fast (-2d)
        _rec(row_id=10, business_id="U001", cust_id="C1", currency="CAD", posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 14)),
        _rec(row_id=11, business_id="U001", cust_id="C1", currency="CAD", posting=date(2019, 6, 15), due=date(2019, 6, 30), clear=date(2019, 6, 28)),
        _rec(row_id=12, business_id="U001", cust_id="C1", currency="CAD", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 14)),
        _rec(row_id=13, business_id="U001", cust_id="C1", currency="CAD", posting=date(2019, 8, 25), due=date(2019, 9, 1), clear=None),
        # U001 / USD / C2 (different customerId): fast (0d)
        _rec(row_id=14, business_id="U001", cust_id="C2", currency="USD", posting=date(2019, 6, 1), due=date(2019, 6, 16), clear=date(2019, 6, 16)),
        _rec(row_id=15, business_id="U001", cust_id="C2", currency="USD", posting=date(2019, 6, 15), due=date(2019, 6, 30), clear=date(2019, 6, 30)),
        _rec(row_id=16, business_id="U001", cust_id="C2", currency="USD", posting=date(2019, 7, 1), due=date(2019, 7, 16), clear=date(2019, 7, 16)),
        _rec(row_id=17, business_id="U001", cust_id="C2", currency="USD", posting=date(2019, 8, 25), due=date(2019, 9, 1), clear=None),
    ]

    san = sanitize_records_as_of(records, t0)
    store = PointInTimeFeatureStore(san)
    m1 = CensoringAwareCustomerClearanceBaseline(min_customer_cleared=3, min_risk_at_cutoff=2).fit(
        san, t0, horizons=(7,)
    )
    m2 = CensoringAwareCustomerClearanceBaseline(min_customer_cleared=3, min_risk_at_cutoff=2).fit(
        san, t0, horizons=(7,)
    )

    p_u001_usd_c1 = m1.predict_clearing_probabilities(
        san[3], store.build_features(san[3], t0, clear_cutoff_inclusive=True), t0, horizons=(7,)
    )[7]
    p_u013_usd_c1 = m1.predict_clearing_probabilities(
        san[7], store.build_features(san[7], t0, clear_cutoff_inclusive=True), t0, horizons=(7,)
    )[7]
    p_u001_cad_c1 = m1.predict_clearing_probabilities(
        san[11], store.build_features(san[11], t0, clear_cutoff_inclusive=True), t0, horizons=(7,)
    )[7]
    p_u001_usd_c2 = m1.predict_clearing_probabilities(
        san[15], store.build_features(san[15], t0, clear_cutoff_inclusive=True), t0, horizons=(7,)
    )[7]

    assert p_u001_usd_c1 is not None and p_u013_usd_c1 is not None
    assert p_u001_cad_c1 is not None and p_u001_usd_c2 is not None
    assert p_u013_usd_c1 > p_u001_usd_c1
    assert p_u001_cad_c1 > p_u001_usd_c1
    assert p_u001_usd_c2 > p_u001_usd_c1
    assert p_u001_usd_c1 == m2.predict_clearing_probabilities(
        san[3], store.build_features(san[3], t0, clear_cutoff_inclusive=True), t0, horizons=(7,)
    )[7]
