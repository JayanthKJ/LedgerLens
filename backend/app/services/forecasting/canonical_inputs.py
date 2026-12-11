"""Strictly causal point-in-time feature and separated target builders (Task 5).

Constructs ``VerifiedInvoiceAmountInput`` and the three separated targets
(``PaymentEventTarget``, ``PaymentTimingTarget``, ``DefaultRiskTarget``) from
a validated :class:`CanonicalFinancialDataset`.

Leakage guarantees:
- Invoices with ``issue_date > as_of_date`` are invisible.
- Feature inputs inspect ONLY payments, allocations, status changes, and
  adjustments whose effective/transaction date is ``<= as_of_date``.
- Adding, modifying, or deleting events after ``as_of_date`` leaves every
  ``VerifiedInvoiceAmountInput`` byte-for-byte identical.
- Future horizons extending past ``dataset.observation_cutoff`` mark unresolved
  targets as right-censored instead of fabricating negative outcomes.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

from .canonical import (
    ZERO,
    CanonicalFinancialDataset,
    Invoice,
    InvoiceStatus,
    assert_no_synthetic_contamination,
    compute_invoice_ledger_balance,
    is_verified_status,
)
from .schemas import (
    AmountForecastingRestrictedError,
    DefaultRiskTarget,
    PaymentEventTarget,
    PaymentTimingTarget,
    SeparatedForecastingBundle,
    VerifiedInvoiceAmountInput,
)


def _quantize_zero():
    return ZERO


def _status_as_of(
    dataset: CanonicalFinancialDataset,
    invoice_id: str,
    as_of_date: date,
) -> InvoiceStatus:
    events = [
        ev
        for ev in dataset.status_history
        if ev.invoice_id == invoice_id and ev.effective_at.date() <= as_of_date
    ]
    if not events:
        return "issued"
    events.sort(key=lambda e: e.effective_at)
    return events[-1].status


def build_verified_invoice_amount_inputs(
    dataset: CanonicalFinancialDataset,
    as_of_date: date,
    *,
    include_settled: bool = True,
    allow_synthetic: bool = True,
) -> tuple[VerifiedInvoiceAmountInput, ...]:
    """Build strictly causal ``VerifiedInvoiceAmountInput`` records as of ``as_of_date``."""
    if dataset.dataset_partition == "highradius_observed":
        raise AmountForecastingRestrictedError(
            "HighRadius CSV cannot supply VerifiedInvoiceAmountInput (unresolved amount semantics)."
        )
    if not allow_synthetic:
        assert_no_synthetic_contamination([dataset], context="build_verified_invoice_amount_inputs")

    payment_dates = {p.payment_id: p.transaction_date for p in dataset.payment_events}
    allocs_by_inv = defaultdict(list)
    for alloc in dataset.payment_allocations:
        allocs_by_inv[alloc.invoice_id].append(alloc)
    adjs_by_inv = defaultdict(list)
    for adj in dataset.invoice_adjustments:
        adjs_by_inv[adj.invoice_id].append(adj)

    visible_invoices: list[Invoice] = [
        inv for inv in dataset.invoices if inv.issue_date <= as_of_date
    ]

    # Pre-compute point-in-time balance and status per visible invoice
    balances_as_of = {
        inv.invoice_id: compute_invoice_ledger_balance(
            inv,
            allocs_by_inv.get(inv.invoice_id, ()),
            adjs_by_inv.get(inv.invoice_id, ()),
            as_of_date=as_of_date,
            payment_dates=payment_dates,
        )
        for inv in visible_invoices
    }
    statuses_as_of = {
        inv.invoice_id: _status_as_of(dataset, inv.invoice_id, as_of_date)
        for inv in visible_invoices
    }

    # Customer prior counts strictly as of as_of_date excluding target invoice
    by_cust_scope: dict[tuple[Optional[str], str, str], list[Invoice]] = defaultdict(list)
    for inv in visible_invoices:
        by_cust_scope[(inv.seller_id, inv.customer_id, inv.currency)].append(inv)

    amount_source = (
        "synthetic_canonical_ledger"
        if dataset.origin == "SYNTHETIC"
        else "canonical_financial_record"
    )

    results: list[VerifiedInvoiceAmountInput] = []
    for inv in sorted(visible_invoices, key=lambda r: (r.issue_date, r.invoice_id)):
        bal = balances_as_of[inv.invoice_id]
        st = statuses_as_of[inv.invoice_id]
        if not include_settled and bal.confirmed_outstanding == ZERO and st in {
            "paid",
            "overpaid",
            "written_off",
            "cancelled",
        }:
            continue

        peers = by_cust_scope[(inv.seller_id, inv.customer_id, inv.currency)]
        prior_settled = 0
        prior_open = 0
        for peer in peers:
            if peer.invoice_id == inv.invoice_id:
                continue
            peer_bal = balances_as_of[peer.invoice_id]
            peer_st = statuses_as_of[peer.invoice_id]
            if peer_bal.confirmed_outstanding == ZERO and peer_st in {"paid", "overpaid"}:
                prior_settled += 1
            elif peer_st not in {"paid", "overpaid", "written_off", "cancelled"} and peer_bal.confirmed_outstanding > ZERO:
                prior_open += 1

        results.append(
            VerifiedInvoiceAmountInput(
                invoiceRecordId=inv.invoice_id,
                businessId=inv.seller_id or "UNKNOWN_SELLER",
                customerId=inv.customer_id,
                currency=inv.currency,
                issueDate=inv.issue_date,
                dueDate=inv.due_date,
                asOfDate=as_of_date,
                invoiceStatusAtCutoff=st,
                verifiedOriginalAmount=bal.original_amount,
                verifiedCreditNoteAmountToDate=bal.credit_adjustments,
                verifiedDebitNoteAmountToDate=bal.debit_adjustments,
                verifiedFeeWaiverAmountToDate=bal.fee_waiver_adjustments,
                verifiedFxRoundingAmountToDate=bal.fx_rounding_adjustments,
                verifiedWriteOffAmountToDate=bal.gross_write_off_amount,
                verifiedRecoveryAmountToDate=bal.post_writeoff_recovery_adjustments,
                netCollectibleAmountToDate=bal.net_collectible_amount,
                confirmedPaidToDate=bal.confirmed_paid,
                confirmedOutstanding=bal.confirmed_outstanding,
                pendingPaymentAmount=bal.pending_payment,
                projectedOutstandingIfPendingApproved=bal.projected_outstanding_if_pending_approved,
                overpaymentAmountToDate=bal.overpayment_amount,
                daysPastDueAtCutoff=max(0, (as_of_date - inv.due_date).days),
                invoiceAgeAtCutoff=(as_of_date - inv.issue_date).days,
                isDisputedAtCutoff=(st == "disputed"),
                customerPriorSettledInvoiceCount=prior_settled,
                customerPriorOpenInvoiceCount=prior_open,
                amountSource=amount_source,
                origin=dataset.origin,
                datasetPartition=dataset.dataset_partition,
            )
        )
    return tuple(results)


def build_payment_event_targets(
    dataset: CanonicalFinancialDataset,
    as_of_date: date,
    *,
    horizon_days: Optional[int] = None,
    include_rejected: bool = False,
) -> tuple[PaymentEventTarget, ...]:
    """Extract future realized cash-allocation targets strictly in ``(as_of_date, window_end]``."""
    window_end = dataset.observation_cutoff
    if horizon_days is not None:
        if horizon_days < 0:
            raise ValueError(f"horizon_days must be >= 0, got {horizon_days}.")
        window_end = min(dataset.observation_cutoff, as_of_date + timedelta(days=horizon_days))

    inv_map = {inv.invoice_id: inv for inv in dataset.invoices if inv.issue_date <= as_of_date}
    pay_map = {p.payment_id: p for p in dataset.payment_events}

    allocs_by_inv = defaultdict(list)
    for alloc in dataset.payment_allocations:
        if alloc.invoice_id in inv_map:
            allocs_by_inv[alloc.invoice_id].append(alloc)

    adjs_by_inv = defaultdict(list)
    for adj in dataset.invoice_adjustments:
        if adj.invoice_id in inv_map:
            adjs_by_inv[adj.invoice_id].append(adj)

    payment_dates = {p.payment_id: p.transaction_date for p in dataset.payment_events}
    targets: list[PaymentEventTarget] = []

    for inv_id, inv in sorted(inv_map.items()):
        inv_allocs = sorted(
            allocs_by_inv.get(inv_id, ()),
            key=lambda a: (payment_dates[a.payment_id], a.allocation_id),
        )
        inv_adjs = adjs_by_inv.get(inv_id, ())

        for alloc in inv_allocs:
            pay = pay_map[alloc.payment_id]
            tx_date = pay.transaction_date
            if tx_date <= as_of_date or tx_date > window_end:
                continue
            if not include_rejected and alloc.allocation_status == "rejected":
                continue

            bal_after = compute_invoice_ledger_balance(
                inv,
                inv_allocs,
                inv_adjs,
                as_of_date=tx_date,
                payment_dates=payment_dates,
            )
            is_final = (
                alloc.allocation_status == "confirmed"
                and bal_after.confirmed_outstanding == ZERO
                and bal_after.net_written_off_amount == ZERO
            )
            targets.append(
                PaymentEventTarget(
                    invoiceRecordId=inv.invoice_id,
                    allocationId=alloc.allocation_id,
                    paymentId=pay.payment_id,
                    transactionDate=tx_date,
                    allocationDate=alloc.allocation_date,
                    allocatedAmount=alloc.allocated_amount,
                    cumulativeConfirmedPaidAfterEvent=bal_after.confirmed_paid,
                    remainingOutstandingAfterEvent=bal_after.confirmed_outstanding,
                    currency=alloc.currency,
                    matchStatus=alloc.allocation_status,
                    allocationMethod=alloc.allocation_method,
                    isFinalSettlement=is_final,
                    isPostWriteoffRecovery=alloc.is_post_writeoff_recovery,
                    isOverpayment=alloc.is_overpayment,
                    origin=alloc.origin,
                    datasetPartition=alloc.dataset_partition,
                )
            )
    return tuple(targets)


def build_payment_timing_targets(
    dataset: CanonicalFinancialDataset,
    as_of_date: date,
    horizon_days: int,
    *,
    invoice_ids: Optional[set[str]] = None,
) -> tuple[PaymentTimingTarget, ...]:
    """Extract censoring-safe payment-timing targets separated from amount/default targets."""
    if horizon_days < 0:
        raise ValueError(f"horizon_days must be >= 0, got {horizon_days}.")

    horizon_end = as_of_date + timedelta(days=horizon_days)
    payment_dates = {p.payment_id: p.transaction_date for p in dataset.payment_events}
    allocs_by_inv = defaultdict(list)
    for alloc in dataset.payment_allocations:
        allocs_by_inv[alloc.invoice_id].append(alloc)
    adjs_by_inv = defaultdict(list)
    for adj in dataset.invoice_adjustments:
        adjs_by_inv[adj.invoice_id].append(adj)

    targets: list[PaymentTimingTarget] = []
    for inv in sorted(dataset.invoices, key=lambda i: (i.issue_date, i.invoice_id)):
        if inv.issue_date > as_of_date:
            continue
        if invoice_ids is not None and inv.invoice_id not in invoice_ids:
            continue

        confirmed_after = sorted(
            (
                payment_dates[a.payment_id]
                for a in allocs_by_inv.get(inv.invoice_id, ())
                if a.allocation_status == "confirmed"
                and as_of_date < payment_dates[a.payment_id] <= dataset.observation_cutoff
            )
        )
        first_after = confirmed_after[0] if confirmed_after else None

        # Determine final settlement date after cutoff (if full collectible balance reached <= obs cutoff)
        final_dt: Optional[date] = None
        bal_obs = compute_invoice_ledger_balance(
            inv,
            allocs_by_inv.get(inv.invoice_id, ()),
            adjs_by_inv.get(inv.invoice_id, ()),
            as_of_date=dataset.observation_cutoff,
            payment_dates=payment_dates,
        )
        if (
            bal_obs.confirmed_outstanding == ZERO
            and bal_obs.net_written_off_amount == ZERO
            and confirmed_after
        ):
            bal_at_cutoff = compute_invoice_ledger_balance(
                inv,
                allocs_by_inv.get(inv.invoice_id, ()),
                adjs_by_inv.get(inv.invoice_id, ()),
                as_of_date=as_of_date,
                payment_dates=payment_dates,
            )
            if bal_at_cutoff.confirmed_outstanding > ZERO:
                for cand_dt in confirmed_after:
                    bal_c = compute_invoice_ledger_balance(
                        inv,
                        allocs_by_inv.get(inv.invoice_id, ()),
                        adjs_by_inv.get(inv.invoice_id, ()),
                        as_of_date=cand_dt,
                        payment_dates=payment_dates,
                    )
                    if bal_c.confirmed_outstanding == ZERO and bal_c.net_written_off_amount == ZERO:
                        final_dt = cand_dt
                        break

        if final_dt is not None:
            settled_within: Optional[bool] = final_dt <= horizon_end
            censored = False
            days_to_final = (final_dt - as_of_date).days
            delay_due = (final_dt - inv.due_date).days
        else:
            # Not settled within observed window [as_of_date, observation_cutoff]
            if horizon_end > dataset.observation_cutoff:
                settled_within = None
                censored = True
            else:
                settled_within = False
                censored = False
            days_to_final = None
            delay_due = None

        targets.append(
            PaymentTimingTarget(
                invoiceRecordId=inv.invoice_id,
                asOfDate=as_of_date,
                horizonDays=horizon_days,
                observationCutoff=dataset.observation_cutoff,
                firstPaymentDateAfterCutoff=first_after,
                finalSettlementDateAfterCutoff=final_dt,
                daysToFinalSettlementFromAsOf=days_to_final,
                paymentDelayFromDueDays=delay_due,
                settledWithinHorizon=settled_within,
                isRightCensored=censored,
                origin=inv.origin,
                datasetPartition=inv.dataset_partition,
            )
        )
    return tuple(targets)


def build_default_risk_targets(
    dataset: CanonicalFinancialDataset,
    as_of_date: date,
    horizon_days: int,
    *,
    invoice_ids: Optional[set[str]] = None,
) -> tuple[DefaultRiskTarget, ...]:
    """Extract censoring-safe default / write-off / dispute / recovery targets."""
    if horizon_days < 0:
        raise ValueError(f"horizon_days must be >= 0, got {horizon_days}.")

    horizon_end = as_of_date + timedelta(days=horizon_days)
    eval_end = min(horizon_end, dataset.observation_cutoff)
    payment_dates = {p.payment_id: p.transaction_date for p in dataset.payment_events}

    allocs_by_inv = defaultdict(list)
    for alloc in dataset.payment_allocations:
        allocs_by_inv[alloc.invoice_id].append(alloc)
    adjs_by_inv = defaultdict(list)
    for adj in dataset.invoice_adjustments:
        adjs_by_inv[adj.invoice_id].append(adj)
    status_by_inv = defaultdict(list)
    for st in dataset.status_history:
        status_by_inv[st.invoice_id].append(st)

    targets: list[DefaultRiskTarget] = []
    for inv in sorted(dataset.invoices, key=lambda i: (i.issue_date, i.invoice_id)):
        if inv.issue_date > as_of_date:
            continue
        if invoice_ids is not None and inv.invoice_id not in invoice_ids:
            continue

        wo_dates = sorted(
            adj.effective_date
            for adj in adjs_by_inv.get(inv.invoice_id, ())
            if adj.adjustment_type == "write_off"
            and is_verified_status(adj.verification_status)
            and as_of_date < adj.effective_date <= dataset.observation_cutoff
        )
        wo_date = wo_dates[0] if wo_dates else None

        disputed_within = any(
            st.status == "disputed" and as_of_date < st.effective_at.date() <= eval_end
            for st in status_by_inv.get(inv.invoice_id, ())
        )

        bal_eval = compute_invoice_ledger_balance(
            inv,
            allocs_by_inv.get(inv.invoice_id, ()),
            adjs_by_inv.get(inv.invoice_id, ()),
            as_of_date=eval_end,
            payment_dates=payment_dates,
        )

        if wo_date is not None:
            is_wo_within: Optional[bool] = wo_date <= horizon_end
            censored = False
        elif horizon_end > dataset.observation_cutoff:
            is_wo_within = None
            censored = True
        else:
            is_wo_within = False
            censored = False

        recovered = sum(
            (
                alloc.allocated_amount
                for alloc in allocs_by_inv.get(inv.invoice_id, ())
                if alloc.allocation_status == "confirmed"
                and alloc.is_post_writeoff_recovery
                and as_of_date < payment_dates[alloc.payment_id] <= eval_end
            ),
            ZERO,
        )

        targets.append(
            DefaultRiskTarget(
                invoiceRecordId=inv.invoice_id,
                asOfDate=as_of_date,
                horizonDays=horizon_days,
                observationCutoff=dataset.observation_cutoff,
                isWrittenOffWithinHorizon=is_wo_within,
                isDisputedWithinHorizon=disputed_within if not censored else None,
                writeOffDateAfterCutoff=wo_date if (wo_date and wo_date <= eval_end) else None,
                netWrittenOffAmountAtHorizon=bal_eval.net_written_off_amount,
                recoveredAfterWriteOffAmount=recovered,
                isRightCensored=censored,
                origin=inv.origin,
                datasetPartition=inv.dataset_partition,
            )
        )
    return tuple(targets)


def build_separated_forecasting_bundle(
    dataset: CanonicalFinancialDataset,
    as_of_date: date,
    horizon_days: int,
    *,
    include_already_settled_invoices: bool = False,
    allow_synthetic: bool = True,
) -> SeparatedForecastingBundle:
    """Build point-in-time inputs cleanly separated from timing, amount, and default targets."""
    inputs = build_verified_invoice_amount_inputs(
        dataset,
        as_of_date,
        include_settled=include_already_settled_invoices,
        allow_synthetic=allow_synthetic,
    )
    selected_ids = {item.invoiceRecordId for item in inputs}
    amount_targets = tuple(
        t
        for t in build_payment_event_targets(dataset, as_of_date, horizon_days=horizon_days)
        if t.invoiceRecordId in selected_ids
    )
    timing_targets = build_payment_timing_targets(
        dataset, as_of_date, horizon_days, invoice_ids=selected_ids
    )
    default_targets = build_default_risk_targets(
        dataset, as_of_date, horizon_days, invoice_ids=selected_ids
    )
    return SeparatedForecastingBundle(
        datasetId=dataset.dataset_id,
        datasetPartition=dataset.dataset_partition,
        origin=dataset.origin,
        asOfDate=as_of_date,
        horizonDays=horizon_days,
        observationCutoff=dataset.observation_cutoff,
        inputs=inputs,
        paymentAmountTargets=amount_targets,
        paymentTimingTargets=timing_targets,
        defaultRiskTargets=default_targets,
    )
