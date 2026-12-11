"""Deterministic synthetic AR financial event generator for Phase 2.2.

Generates a completely self-contained, referentially intact synthetic dataset
in the ``synthetic_event_lab`` partition covering all 12 complex AR scenarios:

1. ``fully_paid_single_payment``
2. ``multiple_partial_payments``
3. ``single_payment_split_across_invoices``
4. ``late_payment``
5. ``overpayment``
6. ``unallocated_bank_transaction``
7. ``duplicate_payment``
8. ``disputed_invoice``
9. ``credit_note_adjustment``
10. ``written_off_invoice``
11. ``partial_recovery_after_writeoff``
12. ``unpaid_right_censored``

All generated entities carry ``origin='SYNTHETIC'`` and
``dataset_partition='synthetic_event_lab'``. Synthetic records never mix with
real-world observed datasets.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import random
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .canonical import (
    ZERO,
    CanonicalFinancialDataset,
    Invoice,
    InvoiceAdjustment,
    InvoiceStatus,
    InvoiceStatusHistory,
    PaymentAllocation,
    PaymentEvent,
    PaymentMethod,
)

SyntheticScenarioName = Literal[
    "fully_paid_single_payment",
    "multiple_partial_payments",
    "single_payment_split_across_invoices",
    "late_payment",
    "overpayment",
    "unallocated_bank_transaction",
    "duplicate_payment",
    "disputed_invoice",
    "credit_note_adjustment",
    "written_off_invoice",
    "partial_recovery_after_writeoff",
    "unpaid_right_censored",
]

ALL_SYNTHETIC_SCENARIOS: tuple[SyntheticScenarioName, ...] = (
    "fully_paid_single_payment",
    "multiple_partial_payments",
    "single_payment_split_across_invoices",
    "late_payment",
    "overpayment",
    "unallocated_bank_transaction",
    "duplicate_payment",
    "disputed_invoice",
    "credit_note_adjustment",
    "written_off_invoice",
    "partial_recovery_after_writeoff",
    "unpaid_right_censored",
)


def default_scenario_counts() -> dict[SyntheticScenarioName, int]:
    """Return balanced default scenario counts for the Phase 2.2 synthetic lab."""
    return {
        "fully_paid_single_payment": 10,
        "multiple_partial_payments": 6,
        "single_payment_split_across_invoices": 4,
        "late_payment": 6,
        "overpayment": 3,
        "unallocated_bank_transaction": 4,
        "duplicate_payment": 3,
        "disputed_invoice": 3,
        "credit_note_adjustment": 4,
        "written_off_invoice": 3,
        "partial_recovery_after_writeoff": 3,
        "unpaid_right_censored": 6,
    }


class SyntheticGeneratorConfig(BaseModel):
    """Configuration for deterministic synthetic AR event generation."""

    model_config = ConfigDict(frozen=True)

    seed: int = 20261211
    dataset_id: str = "LL-SYNTH-PHASE22-001"
    start_date: date = date(2026, 1, 5)
    observation_cutoff: date = date(2026, 10, 31)
    currencies: tuple[str, ...] = ("INR", "USD")
    num_customers: int = Field(default=12, ge=2, le=200)
    scenario_counts: dict[SyntheticScenarioName, int] = Field(
        default_factory=default_scenario_counts
    )


class SyntheticGenerationSummary(BaseModel):
    """Machine-readable audit summary for a generated synthetic dataset."""

    dataset_id: str
    dataset_partition: str
    origin: str
    observation_cutoff: date
    invoice_count: int
    payment_event_count: int
    payment_allocation_count: int
    status_history_count: int
    invoice_adjustment_count: int
    invoices_by_scenario: dict[str, int]
    payments_by_scenario: dict[str, int]
    invoices_by_status: dict[str, int]
    allocations_by_status: dict[str, int]
    adjustments_by_type: dict[str, int]
    currencies: dict[str, int]
    total_confirmed_paid_by_currency: dict[str, str]
    total_confirmed_outstanding_by_currency: dict[str, str]
    total_net_written_off_by_currency: dict[str, str]
    total_overpayment_by_currency: dict[str, str]
    unallocated_payment_count: int
    duplicate_payment_count: int


def _q(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"))


def _dt_utc(d: date, hour: int = 9, minute: int = 0) -> datetime:
    return datetime.combine(d, time(hour, minute), tzinfo=timezone.utc)


def _clamp_date(d: date, lo: date, hi: date) -> date:
    if d < lo:
        return lo
    if d > hi:
        return hi
    return d


def _round_amount_for_currency(rng: random.Random, currency: str) -> Decimal:
    if currency == "INR":
        base = rng.randint(25, 250) * 1000
    else:
        base = rng.randint(15, 180) * 250
    cents = rng.choice([0, 0, 25, 50, 75])
    return _q(Decimal(base) + Decimal(cents) / Decimal(100))


def generate_synthetic_financial_dataset(
    config: Optional[SyntheticGeneratorConfig] = None,
) -> CanonicalFinancialDataset:
    """Deterministically synthesize a full multi-scenario canonical AR dataset."""
    cfg = config or SyntheticGeneratorConfig()
    if cfg.observation_cutoff <= cfg.start_date + timedelta(days=90):
        raise ValueError(
            "observation_cutoff must be at least 91 days after start_date for scenario chronology."
        )

    rng = random.Random(cfg.seed)
    methods: tuple[PaymentMethod, ...] = ("ach", "wire", "neft", "rtgs")

    # Fixed customer roster partitioned cleanly by (seller_id, currency)
    customers: list[tuple[str, str, str]] = []
    for idx in range(cfg.num_customers):
        cust_id = f"CUST-SYNTH-{idx + 1:03d}"
        curr = cfg.currencies[idx % len(cfg.currencies)]
        seller_id = "SELLER-SYNTH-IN" if curr == "INR" else "SELLER-SYNTH-US"
        customers.append((cust_id, seller_id, curr))

    invoices: list[Invoice] = []
    payments: list[PaymentEvent] = []
    allocations: list[PaymentAllocation] = []
    status_history: list[InvoiceStatusHistory] = []
    adjustments: list[InvoiceAdjustment] = []

    inv_seq = 0
    pay_seq = 0
    alloc_seq = 0
    st_seq = 0
    adj_seq = 0

    def next_inv_id() -> str:
        nonlocal inv_seq
        inv_seq += 1
        return f"SYNTH-INV-{inv_seq:04d}"

    def next_pay_id() -> str:
        nonlocal pay_seq
        pay_seq += 1
        return f"SYNTH-PAY-{pay_seq:04d}"

    def next_alloc_id() -> str:
        nonlocal alloc_seq
        alloc_seq += 1
        return f"SYNTH-ALLOC-{alloc_seq:04d}"

    def next_st_id() -> str:
        nonlocal st_seq
        st_seq += 1
        return f"SYNTH-ST-{st_seq:05d}"

    def next_adj_id() -> str:
        nonlocal adj_seq
        adj_seq += 1
        return f"SYNTH-ADJ-{adj_seq:04d}"

    def add_status(
        invoice_id: str,
        status: InvoiceStatus,
        eff_dt: datetime,
        scenario: SyntheticScenarioName,
        reason: str,
        source_doc_id: str,
    ) -> None:
        status_history.append(
            InvoiceStatusHistory(
                status_event_id=next_st_id(),
                invoice_id=invoice_id,
                status=status,
                effective_at=eff_dt,
                source_document_id=source_doc_id,
                verification_status="synthetic_oracle",
                reason=reason,
                origin="SYNTHETIC",
                dataset_partition="synthetic_event_lab",
                scenario_tag=scenario,
            )
        )

    horizon_span_days = (cfg.observation_cutoff - cfg.start_date).days
    settled_max_issue_offset = max(30, horizon_span_days - 85)

    def pick_customer(idx_hint: int) -> tuple[str, str, str]:
        return customers[(idx_hint + rng.randint(0, len(customers) - 1)) % len(customers)]

    def make_issue_due(offset_max: int, min_terms: int = 15, max_terms: int = 30) -> tuple[date, date, int]:
        issue_dt = cfg.start_date + timedelta(days=rng.randint(0, max(1, offset_max)))
        terms = rng.choice([min_terms, 20, max_terms])
        return issue_dt, issue_dt + timedelta(days=terms), terms

    # Scenario execution in canonical scenario order
    for scenario in ALL_SYNTHETIC_SCENARIOS:
        count = cfg.scenario_counts.get(scenario, 0)
        for item_idx in range(count):
            cust_id, seller_id, curr = pick_customer(item_idx)
            method = rng.choice(methods)

            if scenario == "fully_paid_single_payment":
                issue_dt, due_dt, terms = make_issue_due(settled_max_issue_offset)
                amt = _round_amount_for_currency(rng, curr)
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                pay_lag = rng.randint(2, terms)
                pay_dt = _clamp_date(issue_dt + timedelta(days=pay_lag), issue_dt, cfg.observation_cutoff)
                pid = next_pay_id()
                doc_bank = f"SYNTH-STMT-{pay_dt.strftime('%Y%m')}"

                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status="paid",
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "issued", _dt_utc(issue_dt, 8, 0), scenario, "Invoice issued", doc_inv)
                payments.append(
                    PaymentEvent(
                        payment_id=pid,
                        transaction_date=pay_dt,
                        transaction_amount=amt,
                        currency=curr,
                        payment_reference=f"{method.upper()} {iid}",
                        external_reference=f"SYNTH-UTR-{pid}",
                        payer_id=cust_id,
                        payee_id=seller_id,
                        payment_method=method,
                        source_document_id=doc_bank,
                        verification_status="synthetic_oracle",
                        direction="credit",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                allocations.append(
                    PaymentAllocation(
                        allocation_id=next_alloc_id(),
                        payment_id=pid,
                        invoice_id=iid,
                        allocated_amount=amt,
                        currency=curr,
                        allocation_date=pay_dt,
                        allocation_status="confirmed",
                        allocation_method="synthetic_oracle",
                        evidence_reference=f"Exact reference {iid} in synthetic statement",
                        verified_at=_dt_utc(pay_dt, 14, 0),
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "paid", _dt_utc(pay_dt, 14, 0), scenario, "Full single settlement", doc_bank)

            elif scenario == "multiple_partial_payments":
                issue_dt, due_dt, terms = make_issue_due(settled_max_issue_offset)
                amt = _round_amount_for_currency(rng, curr)
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                # Alternate between fully settled via 2-3 partials vs open partial balance
                fully_settled = (item_idx % 2 == 0)
                if fully_settled:
                    part1 = _q(amt * Decimal("0.40"))
                    part2 = _q(amt * Decimal("0.35"))
                    part3 = _q(amt - part1 - part2)
                    parts = [part1, part2, part3]
                    final_status: InvoiceStatus = "paid"
                else:
                    part1 = _q(amt * Decimal("0.35"))
                    part2 = _q(amt * Decimal("0.30"))
                    parts = [part1, part2]
                    final_status = "partially_paid"

                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status=final_status,
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "issued", _dt_utc(issue_dt, 8, 0), scenario, "Invoice issued", doc_inv)

                prev_dt = issue_dt
                for leg_idx, part_amt in enumerate(parts):
                    step_dt = _clamp_date(
                        prev_dt + timedelta(days=rng.randint(5, 14)),
                        prev_dt + timedelta(days=1),
                        cfg.observation_cutoff,
                    )
                    prev_dt = step_dt
                    pid = next_pay_id()
                    doc_bank = f"SYNTH-STMT-{step_dt.strftime('%Y%m')}"
                    payments.append(
                        PaymentEvent(
                            payment_id=pid,
                            transaction_date=step_dt,
                            transaction_amount=part_amt,
                            currency=curr,
                            payment_reference=f"{method.upper()} {iid} PART {leg_idx + 1}",
                            external_reference=f"SYNTH-UTR-{pid}",
                            payer_id=cust_id,
                            payee_id=seller_id,
                            payment_method=method,
                            source_document_id=doc_bank,
                            verification_status="synthetic_oracle",
                            direction="credit",
                            origin="SYNTHETIC",
                            dataset_partition="synthetic_event_lab",
                            scenario_tag=scenario,
                        )
                    )
                    allocations.append(
                        PaymentAllocation(
                            allocation_id=next_alloc_id(),
                            payment_id=pid,
                            invoice_id=iid,
                            allocated_amount=part_amt,
                            currency=curr,
                            allocation_date=step_dt,
                            allocation_status="confirmed",
                            allocation_method="synthetic_oracle",
                            evidence_reference=f"Partial instalment {leg_idx + 1} for {iid}",
                            verified_at=_dt_utc(step_dt, 14, 0),
                            origin="SYNTHETIC",
                            dataset_partition="synthetic_event_lab",
                            scenario_tag=scenario,
                        )
                    )
                    if leg_idx == 0:
                        add_status(
                            iid,
                            "partially_paid",
                            _dt_utc(step_dt, 14, 0),
                            scenario,
                            "First partial payment confirmed",
                            doc_bank,
                        )
                    elif fully_settled and leg_idx == len(parts) - 1:
                        add_status(
                            iid,
                            "paid",
                            _dt_utc(step_dt, 14, 0),
                            scenario,
                            "Final partial payment settled invoice",
                            doc_bank,
                        )

            elif scenario == "single_payment_split_across_invoices":
                issue_dt1, due_dt1, terms = make_issue_due(settled_max_issue_offset)
                issue_dt2 = _clamp_date(issue_dt1 + timedelta(days=3), issue_dt1, cfg.observation_cutoff)
                due_dt2 = issue_dt2 + timedelta(days=terms)
                amt1 = _round_amount_for_currency(rng, curr)
                amt2 = _round_amount_for_currency(rng, curr)
                iid1 = next_inv_id()
                iid2 = next_inv_id()
                pay_dt = _clamp_date(
                    issue_dt2 + timedelta(days=rng.randint(5, terms)),
                    issue_dt2 + timedelta(days=1),
                    cfg.observation_cutoff,
                )
                pid = next_pay_id()
                doc_bank = f"SYNTH-STMT-{pay_dt.strftime('%Y%m')}"
                total_split = _q(amt1 + amt2)

                for iid, iss, due, amt in (
                    (iid1, issue_dt1, due_dt1, amt1),
                    (iid2, issue_dt2, due_dt2, amt2),
                ):
                    doc_inv = f"SYNTH-DOC-{iid}"
                    invoices.append(
                        Invoice(
                            invoice_id=iid,
                            customer_id=cust_id,
                            seller_id=seller_id,
                            invoice_number=iid,
                            source_document_id=doc_inv,
                            issue_date=iss,
                            due_date=due,
                            original_amount=amt,
                            currency=curr,
                            invoice_status="paid",
                            payment_terms_code=f"NET{terms}",
                            verification_status="synthetic_oracle",
                            origin="SYNTHETIC",
                            dataset_partition="synthetic_event_lab",
                            scenario_tag=scenario,
                        )
                    )
                    add_status(iid, "issued", _dt_utc(iss, 8, 0), scenario, "Invoice issued", doc_inv)

                payments.append(
                    PaymentEvent(
                        payment_id=pid,
                        transaction_date=pay_dt,
                        transaction_amount=total_split,
                        currency=curr,
                        payment_reference=f"SPLIT {iid1}:{amt1} {iid2}:{amt2}",
                        external_reference=f"SYNTH-UTR-{pid}",
                        payer_id=cust_id,
                        payee_id=seller_id,
                        payment_method=method,
                        source_document_id=doc_bank,
                        verification_status="synthetic_oracle",
                        direction="credit",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                for iid, amt in ((iid1, amt1), (iid2, amt2)):
                    allocations.append(
                        PaymentAllocation(
                            allocation_id=next_alloc_id(),
                            payment_id=pid,
                            invoice_id=iid,
                            allocated_amount=amt,
                            currency=curr,
                            allocation_date=pay_dt,
                            allocation_status="confirmed",
                            allocation_method="remittance_advice",
                            evidence_reference=f"Remittance split allocation for {iid}",
                            verified_at=_dt_utc(pay_dt, 14, 0),
                            origin="SYNTHETIC",
                            dataset_partition="synthetic_event_lab",
                            scenario_tag=scenario,
                        )
                    )
                    add_status(
                        iid,
                        "paid",
                        _dt_utc(pay_dt, 14, 0),
                        scenario,
                        f"Settled via split payment {pid}",
                        doc_bank,
                    )

            elif scenario == "late_payment":
                issue_dt, due_dt, terms = make_issue_due(settled_max_issue_offset)
                amt = _round_amount_for_currency(rng, curr)
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                late_days = rng.randint(6, 35)
                pay_dt = _clamp_date(due_dt + timedelta(days=late_days), due_dt + timedelta(days=1), cfg.observation_cutoff)
                pid = next_pay_id()
                doc_bank = f"SYNTH-STMT-{pay_dt.strftime('%Y%m')}"

                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status="paid",
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "issued", _dt_utc(issue_dt, 8, 0), scenario, "Invoice issued", doc_inv)
                payments.append(
                    PaymentEvent(
                        payment_id=pid,
                        transaction_date=pay_dt,
                        transaction_amount=amt,
                        currency=curr,
                        payment_reference=f"{method.upper()} LATE {iid}",
                        external_reference=f"SYNTH-UTR-{pid}",
                        payer_id=cust_id,
                        payee_id=seller_id,
                        payment_method=method,
                        source_document_id=doc_bank,
                        verification_status="synthetic_oracle",
                        direction="credit",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                allocations.append(
                    PaymentAllocation(
                        allocation_id=next_alloc_id(),
                        payment_id=pid,
                        invoice_id=iid,
                        allocated_amount=amt,
                        currency=curr,
                        allocation_date=pay_dt,
                        allocation_status="confirmed",
                        allocation_method="synthetic_oracle",
                        evidence_reference=f"Late payment settled {(pay_dt - due_dt).days}d past due",
                        verified_at=_dt_utc(pay_dt, 14, 0),
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "paid", _dt_utc(pay_dt, 14, 0), scenario, "Settled after due date", doc_bank)

            elif scenario == "overpayment":
                issue_dt, due_dt, terms = make_issue_due(settled_max_issue_offset)
                amt = _round_amount_for_currency(rng, curr)
                over_delta = _q(amt * Decimal("0.08"))
                pay_amt = _q(amt + over_delta)
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                pay_dt = _clamp_date(issue_dt + timedelta(days=rng.randint(5, terms)), issue_dt + timedelta(days=1), cfg.observation_cutoff)
                pid = next_pay_id()
                doc_bank = f"SYNTH-STMT-{pay_dt.strftime('%Y%m')}"

                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status="overpaid",
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "issued", _dt_utc(issue_dt, 8, 0), scenario, "Invoice issued", doc_inv)
                payments.append(
                    PaymentEvent(
                        payment_id=pid,
                        transaction_date=pay_dt,
                        transaction_amount=pay_amt,
                        currency=curr,
                        payment_reference=f"{method.upper()} OVERPAY {iid}",
                        external_reference=f"SYNTH-UTR-{pid}",
                        payer_id=cust_id,
                        payee_id=seller_id,
                        payment_method=method,
                        source_document_id=doc_bank,
                        verification_status="synthetic_oracle",
                        direction="credit",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                allocations.append(
                    PaymentAllocation(
                        allocation_id=next_alloc_id(),
                        payment_id=pid,
                        invoice_id=iid,
                        allocated_amount=pay_amt,
                        currency=curr,
                        allocation_date=pay_dt,
                        allocation_status="confirmed",
                        allocation_method="manual_review",
                        evidence_reference=f"Explicit overpayment +{over_delta} approved as customer credit",
                        verified_at=_dt_utc(pay_dt, 16, 0),
                        is_overpayment=True,
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "overpaid", _dt_utc(pay_dt, 16, 0), scenario, "Overpayment received", doc_bank)

            elif scenario == "unallocated_bank_transaction":
                tx_dt = cfg.start_date + timedelta(days=rng.randint(15, horizon_span_days - 5))
                amt = _round_amount_for_currency(rng, curr)
                pid = next_pay_id()
                doc_bank = f"SYNTH-STMT-{tx_dt.strftime('%Y%m')}"
                payments.append(
                    PaymentEvent(
                        payment_id=pid,
                        transaction_date=tx_dt,
                        transaction_amount=amt,
                        currency=curr,
                        payment_reference=f"UNREF SETTLEMENT BATCH {rng.randint(1000, 9999)}",
                        external_reference=f"SYNTH-UTR-{pid}",
                        payer_id=cust_id,
                        payee_id=seller_id,
                        payment_method=method,
                        source_document_id=doc_bank,
                        verification_status="needs_review",
                        direction="credit",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )

            elif scenario == "duplicate_payment":
                issue_dt, due_dt, terms = make_issue_due(settled_max_issue_offset)
                amt = _round_amount_for_currency(rng, curr)
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                pay_dt = _clamp_date(issue_dt + timedelta(days=rng.randint(5, terms)), issue_dt + timedelta(days=1), cfg.observation_cutoff - timedelta(days=2))
                dup_dt = _clamp_date(pay_dt + timedelta(days=1), pay_dt, cfg.observation_cutoff)
                pid_orig = next_pay_id()
                pid_dup = next_pay_id()
                doc_bank = f"SYNTH-STMT-{pay_dt.strftime('%Y%m')}"
                ext_ref = f"SYNTH-UTR-{pid_orig}"

                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status="paid",
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "issued", _dt_utc(issue_dt, 8, 0), scenario, "Invoice issued", doc_inv)
                payments.append(
                    PaymentEvent(
                        payment_id=pid_orig,
                        transaction_date=pay_dt,
                        transaction_amount=amt,
                        currency=curr,
                        payment_reference=f"{method.upper()} {iid}",
                        external_reference=ext_ref,
                        payer_id=cust_id,
                        payee_id=seller_id,
                        payment_method=method,
                        source_document_id=doc_bank,
                        verification_status="synthetic_oracle",
                        direction="credit",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                allocations.append(
                    PaymentAllocation(
                        allocation_id=next_alloc_id(),
                        payment_id=pid_orig,
                        invoice_id=iid,
                        allocated_amount=amt,
                        currency=curr,
                        allocation_date=pay_dt,
                        allocation_status="confirmed",
                        allocation_method="synthetic_oracle",
                        evidence_reference=f"Original confirmed payment {pid_orig}",
                        verified_at=_dt_utc(pay_dt, 14, 0),
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "paid", _dt_utc(pay_dt, 14, 0), scenario, "Settled by original payment", doc_bank)

                # Duplicate payment event + rejected allocation so invoice is never double-credited
                payments.append(
                    PaymentEvent(
                        payment_id=pid_dup,
                        transaction_date=dup_dt,
                        transaction_amount=amt,
                        currency=curr,
                        payment_reference=f"{method.upper()} {iid} DUP-IMPORT",
                        external_reference=f"{ext_ref}-DUP",
                        payer_id=cust_id,
                        payee_id=seller_id,
                        payment_method=method,
                        source_document_id=f"{doc_bank}-DUP",
                        verification_status="rejected",
                        direction="credit",
                        is_duplicate=True,
                        duplicate_of_payment_id=pid_orig,
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                allocations.append(
                    PaymentAllocation(
                        allocation_id=next_alloc_id(),
                        payment_id=pid_dup,
                        invoice_id=iid,
                        allocated_amount=amt,
                        currency=curr,
                        allocation_date=dup_dt,
                        allocation_status="rejected",
                        allocation_method="exact_reference",
                        evidence_reference=f"Rejected duplicate of {pid_orig}",
                        verified_at=_dt_utc(dup_dt, 15, 0),
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )

            elif scenario == "disputed_invoice":
                issue_dt, due_dt, terms = make_issue_due(settled_max_issue_offset)
                amt = _round_amount_for_currency(rng, curr)
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                dispute_dt = _clamp_date(issue_dt + timedelta(days=rng.randint(5, terms)), issue_dt + timedelta(days=1), cfg.observation_cutoff)
                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status="disputed",
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "issued", _dt_utc(issue_dt, 8, 0), scenario, "Invoice issued", doc_inv)
                add_status(
                    iid,
                    "disputed",
                    _dt_utc(dispute_dt, 11, 30),
                    scenario,
                    "Customer raised quantity/pricing dispute",
                    f"SYNTH-DISPUTE-{iid}",
                )

            elif scenario == "credit_note_adjustment":
                issue_dt, due_dt, terms = make_issue_due(settled_max_issue_offset)
                amt = _round_amount_for_currency(rng, curr)
                credit_amt = _q(amt * Decimal("0.20"))
                net_payable = _q(amt - credit_amt)
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                cn_dt = _clamp_date(issue_dt + timedelta(days=4), issue_dt + timedelta(days=1), cfg.observation_cutoff - timedelta(days=2))
                pay_dt = _clamp_date(issue_dt + timedelta(days=rng.randint(8, terms)), cn_dt + timedelta(days=1), cfg.observation_cutoff)
                pid = next_pay_id()
                doc_cn = f"SYNTH-CN-{iid}"
                doc_bank = f"SYNTH-STMT-{pay_dt.strftime('%Y%m')}"

                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status="paid",
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "issued", _dt_utc(issue_dt, 8, 0), scenario, "Invoice issued", doc_inv)
                adjustments.append(
                    InvoiceAdjustment(
                        adjustment_id=next_adj_id(),
                        invoice_id=iid,
                        adjustment_type="credit_note",
                        adjustment_amount=credit_amt,
                        currency=curr,
                        effective_date=cn_dt,
                        source_document_id=doc_cn,
                        verification_status="synthetic_oracle",
                        notes="20% damaged-goods credit memo",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                payments.append(
                    PaymentEvent(
                        payment_id=pid,
                        transaction_date=pay_dt,
                        transaction_amount=net_payable,
                        currency=curr,
                        payment_reference=f"{method.upper()} {iid} NET OF CN",
                        external_reference=f"SYNTH-UTR-{pid}",
                        payer_id=cust_id,
                        payee_id=seller_id,
                        payment_method=method,
                        source_document_id=doc_bank,
                        verification_status="synthetic_oracle",
                        direction="credit",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                allocations.append(
                    PaymentAllocation(
                        allocation_id=next_alloc_id(),
                        payment_id=pid,
                        invoice_id=iid,
                        allocated_amount=net_payable,
                        currency=curr,
                        allocation_date=pay_dt,
                        allocation_status="confirmed",
                        allocation_method="synthetic_oracle",
                        evidence_reference=f"Settled net balance {net_payable} after credit note {credit_amt}",
                        verified_at=_dt_utc(pay_dt, 14, 0),
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "paid", _dt_utc(pay_dt, 14, 0), scenario, "Net payable settled after credit note", doc_bank)

            elif scenario == "written_off_invoice":
                issue_dt, due_dt, terms = make_issue_due(max(15, settled_max_issue_offset - 30), min_terms=15, max_terms=15)
                amt = _round_amount_for_currency(rng, curr)
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                wo_dt = _clamp_date(due_dt + timedelta(days=rng.randint(45, 70)), due_dt + timedelta(days=1), cfg.observation_cutoff)
                doc_wo = f"SYNTH-WO-{iid}"

                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status="written_off",
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "issued", _dt_utc(issue_dt, 8, 0), scenario, "Invoice issued", doc_inv)
                adjustments.append(
                    InvoiceAdjustment(
                        adjustment_id=next_adj_id(),
                        invoice_id=iid,
                        adjustment_type="write_off",
                        adjustment_amount=amt,
                        currency=curr,
                        effective_date=wo_dt,
                        source_document_id=doc_wo,
                        verification_status="synthetic_oracle",
                        notes="Uncollectible receivable written off",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "written_off", _dt_utc(wo_dt, 17, 0), scenario, "Receivable written off", doc_wo)

            elif scenario == "partial_recovery_after_writeoff":
                issue_dt = cfg.start_date + timedelta(days=rng.randint(0, max(10, horizon_span_days - 120)))
                terms = 15
                due_dt = issue_dt + timedelta(days=terms)
                amt = _round_amount_for_currency(rng, curr)
                rec_amt = _q(amt * Decimal("0.35"))
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                wo_dt = _clamp_date(due_dt + timedelta(days=45), due_dt + timedelta(days=1), cfg.observation_cutoff - timedelta(days=15))
                rec_dt = _clamp_date(wo_dt + timedelta(days=rng.randint(15, 35)), wo_dt + timedelta(days=1), cfg.observation_cutoff)
                pid = next_pay_id()
                doc_wo = f"SYNTH-WO-{iid}"
                doc_rec = f"SYNTH-REC-{iid}"

                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status="partially_recovered",
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "issued", _dt_utc(issue_dt, 8, 0), scenario, "Invoice issued", doc_inv)
                adjustments.append(
                    InvoiceAdjustment(
                        adjustment_id=next_adj_id(),
                        invoice_id=iid,
                        adjustment_type="write_off",
                        adjustment_amount=amt,
                        currency=curr,
                        effective_date=wo_dt,
                        source_document_id=doc_wo,
                        verification_status="synthetic_oracle",
                        notes="Initial bad-debt write-off",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(iid, "written_off", _dt_utc(wo_dt, 17, 0), scenario, "Receivable written off", doc_wo)
                adjustments.append(
                    InvoiceAdjustment(
                        adjustment_id=next_adj_id(),
                        invoice_id=iid,
                        adjustment_type="recovery_adjustment",
                        adjustment_amount=rec_amt,
                        currency=curr,
                        effective_date=rec_dt,
                        source_document_id=doc_rec,
                        verification_status="synthetic_oracle",
                        notes="Partial post-write-off collection recovery reinstatement",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                payments.append(
                    PaymentEvent(
                        payment_id=pid,
                        transaction_date=rec_dt,
                        transaction_amount=rec_amt,
                        currency=curr,
                        payment_reference=f"RECOVERY {iid}",
                        external_reference=f"SYNTH-UTR-{pid}",
                        payer_id=cust_id,
                        payee_id=seller_id,
                        payment_method=method,
                        source_document_id=doc_rec,
                        verification_status="synthetic_oracle",
                        direction="credit",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                allocations.append(
                    PaymentAllocation(
                        allocation_id=next_alloc_id(),
                        payment_id=pid,
                        invoice_id=iid,
                        allocated_amount=rec_amt,
                        currency=curr,
                        allocation_date=rec_dt,
                        allocation_status="confirmed",
                        allocation_method="manual_review",
                        evidence_reference=f"Post-write-off recovery cash receipt {rec_amt}",
                        verified_at=_dt_utc(rec_dt, 15, 0),
                        is_post_writeoff_recovery=True,
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(
                    iid,
                    "partially_recovered",
                    _dt_utc(rec_dt, 15, 0),
                    scenario,
                    f"Partial recovery of {rec_amt} confirmed",
                    doc_rec,
                )

            elif scenario == "unpaid_right_censored":
                # Placed near the end of the observation window; zero payments by observation_cutoff
                min_open_dt = max(cfg.start_date, cfg.observation_cutoff - timedelta(days=35))
                issue_dt = min_open_dt + timedelta(days=rng.randint(0, (cfg.observation_cutoff - min_open_dt).days))
                terms = rng.choice([15, 30, 45])
                due_dt = issue_dt + timedelta(days=terms)
                amt = _round_amount_for_currency(rng, curr)
                iid = next_inv_id()
                doc_inv = f"SYNTH-DOC-{iid}"
                invoices.append(
                    Invoice(
                        invoice_id=iid,
                        customer_id=cust_id,
                        seller_id=seller_id,
                        invoice_number=iid,
                        source_document_id=doc_inv,
                        issue_date=issue_dt,
                        due_date=due_dt,
                        original_amount=amt,
                        currency=curr,
                        invoice_status="issued",
                        payment_terms_code=f"NET{terms}",
                        verification_status="synthetic_oracle",
                        origin="SYNTHETIC",
                        dataset_partition="synthetic_event_lab",
                        scenario_tag=scenario,
                    )
                )
                add_status(
                    iid,
                    "issued",
                    _dt_utc(issue_dt, 8, 0),
                    scenario,
                    "Open invoice right-censored at observation cutoff",
                    doc_inv,
                )

    return CanonicalFinancialDataset(
        dataset_id=cfg.dataset_id,
        dataset_partition="synthetic_event_lab",
        origin="SYNTHETIC",
        observation_cutoff=cfg.observation_cutoff,
        invoices=tuple(invoices),
        payment_events=tuple(payments),
        payment_allocations=tuple(allocations),
        status_history=tuple(status_history),
        invoice_adjustments=tuple(adjustments),
    )


def summarize_synthetic_dataset(
    dataset: CanonicalFinancialDataset,
) -> SyntheticGenerationSummary:
    """Produce a reproducible validation and balance summary for a synthetic dataset."""
    paid_by_curr: dict[str, Decimal] = {}
    out_by_curr: dict[str, Decimal] = {}
    wo_by_curr: dict[str, Decimal] = {}
    over_by_curr: dict[str, Decimal] = {}

    for inv in dataset.invoices:
        bal = dataset.get_invoice_balance(inv.invoice_id)
        curr = inv.currency
        paid_by_curr[curr] = _q(paid_by_curr.get(curr, ZERO) + bal.confirmed_paid)
        out_by_curr[curr] = _q(out_by_curr.get(curr, ZERO) + bal.confirmed_outstanding)
        wo_by_curr[curr] = _q(wo_by_curr.get(curr, ZERO) + bal.net_written_off_amount)
        over_by_curr[curr] = _q(over_by_curr.get(curr, ZERO) + bal.overpayment_amount)

    unallocated_count = sum(
        1
        for pay in dataset.payment_events
        if dataset.get_payment_unallocated_amount(pay.payment_id) == pay.transaction_amount
    )

    return SyntheticGenerationSummary(
        dataset_id=dataset.dataset_id,
        dataset_partition=dataset.dataset_partition,
        origin=dataset.origin,
        observation_cutoff=dataset.observation_cutoff,
        invoice_count=len(dataset.invoices),
        payment_event_count=len(dataset.payment_events),
        payment_allocation_count=len(dataset.payment_allocations),
        status_history_count=len(dataset.status_history),
        invoice_adjustment_count=len(dataset.invoice_adjustments),
        invoices_by_scenario=dict(sorted(Counter(i.scenario_tag or "none" for i in dataset.invoices).items())),
        payments_by_scenario=dict(sorted(Counter(p.scenario_tag or "none" for p in dataset.payment_events).items())),
        invoices_by_status=dict(sorted(Counter(i.invoice_status for i in dataset.invoices).items())),
        allocations_by_status=dict(sorted(Counter(a.allocation_status for a in dataset.payment_allocations).items())),
        adjustments_by_type=dict(sorted(Counter(a.adjustment_type for a in dataset.invoice_adjustments).items())),
        currencies=dict(sorted(Counter(i.currency for i in dataset.invoices).items())),
        total_confirmed_paid_by_currency={k: str(v) for k, v in sorted(paid_by_curr.items())},
        total_confirmed_outstanding_by_currency={k: str(v) for k, v in sorted(out_by_curr.items())},
        total_net_written_off_by_currency={k: str(v) for k, v in sorted(wo_by_curr.items())},
        total_overpayment_by_currency={k: str(v) for k, v in sorted(over_by_curr.items())},
        unallocated_payment_count=unallocated_count,
        duplicate_payment_count=sum(1 for p in dataset.payment_events if p.is_duplicate),
    )
