"""Canonical Phase 2.2 financial entities, balance math, and MVP adapters.

This module defines LedgerLens's canonical AR event & state model alongside
the frozen ``v1.0-mvp`` persistence schemas without duplicating or breaking the
existing API/DB contracts:

- ``Invoice``: canonical receivable obligation with verified ``original_amount``
- ``PaymentEvent``: incoming/outgoing bank transaction or receipt event
- ``PaymentAllocation``: N:M link allocating payment amounts to invoices
- ``InvoiceStatusHistory``: append-only invoice lifecycle timeline
- ``InvoiceAdjustment``: credit notes, debit notes, write-offs, fee waivers,
  FX rounding, and post-write-off recoveries

Every entity enforces:
- Strict ``Decimal`` monetary precision (``NUMERIC(14,2)`` quantized to ``0.01``)
- ISO-3 uppercase currency codes reusing ``normalize_currency_code``
- Explicit provenance (``OBSERVED`` / ``DERIVED`` / ``SYNTHETIC``) and
  dataset partition isolation so synthetic data never contaminates observed runs
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Iterable, Literal, Optional, Sequence
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.extraction.schemas import (
    NormalizedBankTransaction,
    NormalizedFinancialRecord,
    normalize_currency_code,
    parse_money_value,
)
from app.services.reconciliation.schemas import ExistingPaymentMatch

ZERO = Decimal("0.00")

DataOrigin = Literal["OBSERVED", "DERIVED", "SYNTHETIC"]
DatasetPartition = Literal[
    "highradius_observed",
    "canonical_observed",
    "synthetic_event_lab",
]
VerificationStatus = Literal[
    "extracted",
    "needs_review",
    "pending_review",
    "verified",
    "confirmed",
    "rejected",
    "synthetic_oracle",
]
InvoiceStatus = Literal[
    "issued",
    "partially_paid",
    "paid",
    "overpaid",
    "disputed",
    "written_off",
    "partially_recovered",
    "cancelled",
]
PaymentMethod = Literal[
    "ach",
    "wire",
    "neft",
    "rtgs",
    "imps",
    "check",
    "card",
    "cash",
    "other",
    "unknown",
]
AllocationStatus = Literal[
    "pending_review",
    "confirmed",
    "rejected",
    "unmatched",
    "reversed",
]
AllocationMethod = Literal[
    "exact_reference",
    "manual_review",
    "fuzzy_matched",
    "remittance_advice",
    "synthetic_oracle",
]
AdjustmentType = Literal[
    "credit_note",
    "debit_note",
    "write_off",
    "fee_waiver",
    "fx_rounding",
    "recovery_adjustment",
]


class CanonicalIntegrityError(RuntimeError):
    """Raised when canonical PK/FK, currency, balance, chronology, or provenance fails."""


class ProvenanceContaminationError(CanonicalIntegrityError):
    """Raised when SYNTHETIC records attempt to enter an observed evaluation path."""


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


def _require_non_empty_id(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must be a non-empty string identifier.")
    return cleaned


def _require_currency(value: str) -> str:
    norm = normalize_currency_code(value)
    if norm is None:
        raise ValueError("Canonical financial entity requires a valid 3-letter ISO currency.")
    return norm


def _require_positive_money(value: Decimal | str | int, field_name: str) -> Decimal:
    parsed = parse_money_value(value)
    if parsed is None or parsed <= ZERO:
        raise ValueError(f"{field_name} must be strictly greater than 0.00, got {value!r}.")
    return _quantize_money(parsed)


def _normalize_utc_datetime(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def assert_no_synthetic_contamination(
    records: Iterable[object],
    *,
    context: str = "real_world_evaluation",
) -> None:
    """Reject any record tagged ``origin='SYNTHETIC'`` or ``synthetic_event_lab`` partition."""
    for idx, rec in enumerate(records):
        origin = getattr(rec, "origin", None)
        partition = getattr(rec, "dataset_partition", getattr(rec, "datasetPartition", None))
        if origin == "SYNTHETIC" or partition == "synthetic_event_lab":
            raise ProvenanceContaminationError(
                f"Synthetic record at index {idx} cannot enter observed context '{context}'."
            )


class Invoice(BaseModel):
    """Canonical invoice obligation with verified original amount and status."""

    model_config = ConfigDict(frozen=True)

    invoice_id: str
    customer_id: str
    issue_date: date
    due_date: date
    original_amount: Decimal
    currency: str
    invoice_status: InvoiceStatus = "issued"
    seller_id: Optional[str] = None
    invoice_number: Optional[str] = None
    source_record_id: Optional[UUID] = None
    source_document_id: Optional[str] = None
    payment_terms_code: Optional[str] = None
    verification_status: VerificationStatus = "verified"
    origin: DataOrigin = "OBSERVED"
    dataset_partition: DatasetPartition = "canonical_observed"
    scenario_tag: Optional[str] = None

    @field_validator("invoice_id", "customer_id", mode="before")
    @classmethod
    def _val_ids(cls, v: str, info) -> str:  # type: ignore[no-untyped-def]
        return _require_non_empty_id(str(v), info.field_name)

    @field_validator("original_amount", mode="before")
    @classmethod
    def _val_amount(cls, v: Decimal | str | int) -> Decimal:
        return _require_positive_money(v, "original_amount")

    @field_validator("currency", mode="before")
    @classmethod
    def _val_currency(cls, v: str) -> str:
        return _require_currency(v)

    @model_validator(mode="after")
    def _validate_invariants(self) -> "Invoice":
        if self.due_date < self.issue_date:
            raise ValueError(
                f"Invoice {self.invoice_id} due_date ({self.due_date}) precedes "
                f"issue_date ({self.issue_date})."
            )
        if self.origin == "SYNTHETIC" and self.dataset_partition != "synthetic_event_lab":
            raise ValueError("SYNTHETIC Invoice must use dataset_partition='synthetic_event_lab'.")
        if self.origin != "SYNTHETIC" and self.dataset_partition == "synthetic_event_lab":
            raise ValueError("Observed/Derived Invoice cannot use synthetic_event_lab partition.")
        return self

    @classmethod
    def from_normalized_financial_record(
        cls,
        record: NormalizedFinancialRecord,
        *,
        customer_id: str,
        seller_id: Optional[str] = None,
        invoice_status: InvoiceStatus = "issued",
        origin: DataOrigin = "OBSERVED",
        dataset_partition: DatasetPartition = "canonical_observed",
    ) -> "Invoice":
        """Adapt a validated MVP ``NormalizedFinancialRecord`` without duplicating schemas."""
        if record.record_type != "invoice":
            raise ValueError(
                f"Expected record_type='invoice', got {record.record_type!r}."
            )
        if record.issue_date is None or record.due_date is None:
            raise ValueError("Canonical Invoice requires non-null issue_date and due_date.")
        if record.total_amount is None or record.currency is None:
            raise ValueError("Canonical Invoice requires verified total_amount and currency.")

        inv_id = str(record.record_id or record.record_number or "")
        if not inv_id:
            raise ValueError("NormalizedFinancialRecord requires record_id or record_number.")

        return cls(
            invoice_id=inv_id,
            customer_id=customer_id,
            seller_id=seller_id or record.seller_name,
            invoice_number=record.record_number,
            source_record_id=record.record_id,
            source_document_id=str(record.document_id) if record.document_id else record.source_file,
            issue_date=record.issue_date,
            due_date=record.due_date,
            original_amount=record.total_amount,
            currency=record.currency,
            invoice_status=invoice_status,
            verification_status=record.extraction_status,
            origin=origin,
            dataset_partition=dataset_partition,
        )


class PaymentEvent(BaseModel):
    """Canonical bank transaction or payment receipt event."""

    model_config = ConfigDict(frozen=True)

    payment_id: str
    transaction_date: date
    transaction_amount: Decimal
    currency: str
    payment_reference: Optional[str] = None
    external_reference: Optional[str] = None
    payer_id: Optional[str] = None
    payee_id: Optional[str] = None
    payment_method: PaymentMethod = "unknown"
    source_document_id: Optional[str] = None
    source_payment_uuid: Optional[UUID] = None
    verification_status: VerificationStatus = "verified"
    direction: Literal["credit", "debit", "unknown"] = "credit"
    is_duplicate: bool = False
    duplicate_of_payment_id: Optional[str] = None
    origin: DataOrigin = "OBSERVED"
    dataset_partition: DatasetPartition = "canonical_observed"
    scenario_tag: Optional[str] = None

    @field_validator("payment_id", mode="before")
    @classmethod
    def _val_pid(cls, v: str) -> str:
        return _require_non_empty_id(str(v), "payment_id")

    @field_validator("transaction_amount", mode="before")
    @classmethod
    def _val_amt(cls, v: Decimal | str | int) -> Decimal:
        return _require_positive_money(v, "transaction_amount")

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: str) -> str:
        return _require_currency(v)

    @model_validator(mode="after")
    def _validate_duplicate_link(self) -> "PaymentEvent":
        if self.is_duplicate and not self.duplicate_of_payment_id:
            raise ValueError("Duplicate PaymentEvent must reference duplicate_of_payment_id.")
        if self.duplicate_of_payment_id == self.payment_id:
            raise ValueError("duplicate_of_payment_id cannot reference the payment itself.")
        return self

    @classmethod
    def from_normalized_bank_transaction(
        cls,
        tx: NormalizedBankTransaction,
        *,
        payer_id: Optional[str] = None,
        payee_id: Optional[str] = None,
        payment_method: PaymentMethod = "unknown",
        origin: DataOrigin = "OBSERVED",
        dataset_partition: DatasetPartition = "canonical_observed",
    ) -> "PaymentEvent":
        """Adapt an MVP ``NormalizedBankTransaction`` into a canonical ``PaymentEvent``."""
        if tx.transaction_date is None:
            raise ValueError("Canonical PaymentEvent requires non-null transaction_date.")
        if tx.amount is None or tx.currency is None:
            raise ValueError("Canonical PaymentEvent requires amount and currency.")
        pid = str(tx.payment_id or tx.external_reference or "")
        if not pid:
            raise ValueError("NormalizedBankTransaction requires payment_id or external_reference.")

        return cls(
            payment_id=pid,
            source_payment_uuid=tx.payment_id,
            transaction_date=tx.transaction_date,
            transaction_amount=tx.amount,
            currency=tx.currency,
            payment_reference=tx.reference_text,
            external_reference=tx.external_reference,
            payer_id=payer_id or tx.sender_name,
            payee_id=payee_id or tx.receiver_name,
            payment_method=payment_method,
            source_document_id=str(tx.document_id) if tx.document_id else tx.source_file,
            verification_status=tx.extraction_status,
            direction=tx.direction,
            origin=origin,
            dataset_partition=dataset_partition,
        )


class PaymentAllocation(BaseModel):
    """Canonical many-to-many allocation linking a PaymentEvent to an Invoice."""

    model_config = ConfigDict(frozen=True)

    allocation_id: str
    payment_id: str
    invoice_id: str
    allocated_amount: Decimal
    currency: str
    allocation_date: date
    allocation_status: AllocationStatus = "pending_review"
    allocation_method: AllocationMethod = "exact_reference"
    evidence_reference: Optional[str] = None
    verified_at: Optional[datetime] = None
    is_overpayment: bool = False
    is_post_writeoff_recovery: bool = False
    origin: DataOrigin = "OBSERVED"
    dataset_partition: DatasetPartition = "canonical_observed"
    scenario_tag: Optional[str] = None

    @field_validator("allocation_id", "payment_id", "invoice_id", mode="before")
    @classmethod
    def _val_ids(cls, v: str, info) -> str:  # type: ignore[no-untyped-def]
        return _require_non_empty_id(str(v), info.field_name)

    @field_validator("allocated_amount", mode="before")
    @classmethod
    def _val_amt(cls, v: Decimal | str | int) -> Decimal:
        return _require_positive_money(v, "allocated_amount")

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: str) -> str:
        return _require_currency(v)

    @field_validator("verified_at", mode="before")
    @classmethod
    def _val_verified_at(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is None:
            return None
        return _normalize_utc_datetime(v)

    @classmethod
    def from_existing_payment_match(
        cls,
        match: ExistingPaymentMatch,
        *,
        currency: str,
        allocation_date: date,
        allocation_method: AllocationMethod = "manual_review",
        evidence_reference: Optional[str] = None,
        verified_at: Optional[datetime] = None,
        origin: DataOrigin = "OBSERVED",
        dataset_partition: DatasetPartition = "canonical_observed",
    ) -> "PaymentAllocation":
        """Adapt an MVP ``ExistingPaymentMatch`` into a canonical ``PaymentAllocation``."""
        resolved_currency = match.currency or currency
        return cls(
            allocation_id=str(match.id),
            payment_id=str(match.payment_id),
            invoice_id=str(match.invoice_record_id),
            allocated_amount=match.allocated_amount,
            currency=resolved_currency,
            allocation_date=allocation_date,
            allocation_status=match.match_status,
            allocation_method=allocation_method,
            evidence_reference=evidence_reference or "; ".join(match.match_reasons) or None,
            verified_at=verified_at,
            origin=origin,
            dataset_partition=dataset_partition,
        )


class InvoiceStatusHistory(BaseModel):
    """Append-only canonical invoice lifecycle state change."""

    model_config = ConfigDict(frozen=True)

    status_event_id: str
    invoice_id: str
    status: InvoiceStatus
    effective_at: datetime
    source_document_id: Optional[str] = None
    verification_status: VerificationStatus = "verified"
    reason: Optional[str] = None
    origin: DataOrigin = "OBSERVED"
    dataset_partition: DatasetPartition = "canonical_observed"
    scenario_tag: Optional[str] = None

    @field_validator("status_event_id", "invoice_id", mode="before")
    @classmethod
    def _val_ids(cls, v: str, info) -> str:  # type: ignore[no-untyped-def]
        return _require_non_empty_id(str(v), info.field_name)

    @field_validator("effective_at", mode="before")
    @classmethod
    def _val_dt(cls, v: datetime) -> datetime:
        return _normalize_utc_datetime(v)


class InvoiceAdjustment(BaseModel):
    """Canonical adjustment (credit note, debit note, write-off, waiver, recovery)."""

    model_config = ConfigDict(frozen=True)

    adjustment_id: str
    invoice_id: str
    adjustment_type: AdjustmentType
    adjustment_amount: Decimal
    currency: str
    effective_date: date
    source_document_id: Optional[str] = None
    verification_status: VerificationStatus = "verified"
    notes: Optional[str] = None
    origin: DataOrigin = "OBSERVED"
    dataset_partition: DatasetPartition = "canonical_observed"
    scenario_tag: Optional[str] = None

    @field_validator("adjustment_id", "invoice_id", mode="before")
    @classmethod
    def _val_ids(cls, v: str, info) -> str:  # type: ignore[no-untyped-def]
        return _require_non_empty_id(str(v), info.field_name)

    @field_validator("adjustment_amount", mode="before")
    @classmethod
    def _val_amt(cls, v: Decimal | str | int) -> Decimal:
        return _require_positive_money(v, "adjustment_amount")

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: str) -> str:
        return _require_currency(v)


class CanonicalInvoiceBalanceSummary(BaseModel):
    """Exact Decimal balance reconciliation for an invoice as of a point in time."""

    model_config = ConfigDict(frozen=True)

    invoice_id: str
    as_of_date: Optional[date] = None
    currency: str
    original_amount: Decimal
    debit_adjustments: Decimal
    credit_adjustments: Decimal
    fee_waiver_adjustments: Decimal
    fx_rounding_adjustments: Decimal
    gross_write_off_amount: Decimal
    post_writeoff_recovery_adjustments: Decimal
    net_written_off_amount: Decimal
    net_collectible_amount: Decimal
    confirmed_paid: Decimal
    pending_payment: Decimal
    overpayment_amount: Decimal
    confirmed_outstanding: Decimal
    projected_outstanding_if_pending_approved: Decimal


def is_verified_status(status: VerificationStatus) -> bool:
    """Return True if a verification_status counts as verified/confirmed in ledger math."""
    return status in {"verified", "confirmed", "synthetic_oracle"}


def compute_invoice_ledger_balance(
    invoice: Invoice,
    allocations: Sequence[PaymentAllocation],
    adjustments: Sequence[InvoiceAdjustment] = (),
    *,
    as_of_date: Optional[date] = None,
    payment_dates: Optional[dict[str, date]] = None,
) -> CanonicalInvoiceBalanceSummary:
    """Reconcile an invoice's exact Decimal balances using only events ``<= as_of_date``.

    Accounting identity satisfied cleanly for every scenario:
        ``net_collectible = original_amount + debits - credits - fee_waivers - fx_rounding``
        ``net_written_off = max(0, write_offs - recoveries)``
        ``net_payable_obligation = net_collectible - net_written_off``
        ``overpayment_amount = max(0, confirmed_paid - net_payable_obligation)``
        ``confirmed_outstanding = max(0, net_payable_obligation - confirmed_paid)``
    """
    debits = ZERO
    credits = ZERO
    waivers = ZERO
    fx_round = ZERO
    write_offs = ZERO
    recoveries = ZERO

    for adj in adjustments:
        if adj.invoice_id != invoice.invoice_id:
            continue
        if not is_verified_status(adj.verification_status):
            continue
        if as_of_date is not None and adj.effective_date > as_of_date:
            continue
        if adj.currency != invoice.currency:
            raise CanonicalIntegrityError(
                f"Adjustment {adj.adjustment_id} currency {adj.currency} != invoice {invoice.currency}."
            )
        amt = adj.adjustment_amount
        if adj.adjustment_type == "debit_note":
            debits += amt
        elif adj.adjustment_type == "credit_note":
            credits += amt
        elif adj.adjustment_type == "fee_waiver":
            waivers += amt
        elif adj.adjustment_type == "fx_rounding":
            fx_round += amt
        elif adj.adjustment_type == "write_off":
            write_offs += amt
        elif adj.adjustment_type == "recovery_adjustment":
            recoveries += amt

    debits = _quantize_money(debits)
    credits = _quantize_money(credits)
    waivers = _quantize_money(waivers)
    fx_round = _quantize_money(fx_round)
    write_offs = _quantize_money(write_offs)
    recoveries = _quantize_money(recoveries)

    if recoveries > write_offs:
        raise CanonicalIntegrityError(
            f"Invoice {invoice.invoice_id} recovery adjustments ({recoveries}) exceed "
            f"write-offs ({write_offs})."
        )

    net_collectible = _quantize_money(
        invoice.original_amount + debits - credits - waivers - fx_round
    )
    if net_collectible < ZERO:
        raise CanonicalIntegrityError(
            f"Invoice {invoice.invoice_id} net collectible amount cannot be negative ({net_collectible})."
        )

    net_written_off = _quantize_money(write_offs - recoveries)
    net_payable_obligation = _quantize_money(net_collectible - net_written_off)
    if net_payable_obligation < ZERO:
        raise CanonicalIntegrityError(
            f"Invoice {invoice.invoice_id} write-offs ({net_written_off}) exceed net collectible "
            f"amount ({net_collectible})."
        )

    confirmed_paid = ZERO
    pending_payment = ZERO
    has_overpayment_flag = False
    for alloc in allocations:
        if alloc.invoice_id != invoice.invoice_id:
            continue
        if alloc.currency != invoice.currency:
            raise CanonicalIntegrityError(
                f"Allocation {alloc.allocation_id} currency {alloc.currency} != invoice {invoice.currency}."
            )
        event_date = (
            payment_dates.get(alloc.payment_id, alloc.allocation_date)
            if payment_dates is not None
            else alloc.allocation_date
        )
        if as_of_date is not None and event_date > as_of_date:
            continue
        if alloc.allocation_status == "confirmed":
            confirmed_paid += alloc.allocated_amount
            if alloc.is_overpayment:
                has_overpayment_flag = True
        elif alloc.allocation_status == "pending_review":
            pending_payment += alloc.allocated_amount

    confirmed_paid = _quantize_money(confirmed_paid)
    pending_payment = _quantize_money(pending_payment)

    if confirmed_paid > net_payable_obligation and not has_overpayment_flag:
        raise CanonicalIntegrityError(
            f"Invoice {invoice.invoice_id} confirmed_paid ({confirmed_paid}) exceeds "
            f"net_payable_obligation ({net_payable_obligation}) without an explicit overpayment flag."
        )

    overpayment = _quantize_money(max(ZERO, confirmed_paid - net_payable_obligation))
    confirmed_outstanding = _quantize_money(max(ZERO, net_payable_obligation - confirmed_paid))
    projected_outstanding = _quantize_money(
        max(ZERO, net_payable_obligation - confirmed_paid - pending_payment)
    )

    return CanonicalInvoiceBalanceSummary(
        invoice_id=invoice.invoice_id,
        as_of_date=as_of_date,
        currency=invoice.currency,
        original_amount=_quantize_money(invoice.original_amount),
        debit_adjustments=debits,
        credit_adjustments=credits,
        fee_waiver_adjustments=waivers,
        fx_rounding_adjustments=fx_round,
        gross_write_off_amount=write_offs,
        post_writeoff_recovery_adjustments=recoveries,
        net_written_off_amount=net_written_off,
        net_collectible_amount=net_collectible,
        confirmed_paid=confirmed_paid,
        pending_payment=pending_payment,
        overpayment_amount=overpayment,
        confirmed_outstanding=confirmed_outstanding,
        projected_outstanding_if_pending_approved=projected_outstanding,
    )


class CanonicalFinancialDataset(BaseModel):
    """Referentially intact, provenance-isolated canonical financial dataset."""

    model_config = ConfigDict(frozen=True)

    dataset_id: str
    dataset_partition: DatasetPartition
    origin: DataOrigin
    observation_cutoff: date
    invoices: tuple[Invoice, ...]
    payment_events: tuple[PaymentEvent, ...] = ()
    payment_allocations: tuple[PaymentAllocation, ...] = ()
    status_history: tuple[InvoiceStatusHistory, ...] = ()
    invoice_adjustments: tuple[InvoiceAdjustment, ...] = ()

    @model_validator(mode="after")
    def _validate_referential_and_accounting_integrity(self) -> "CanonicalFinancialDataset":
        # 1. Partition / provenance homogeneity (never mix synthetic & observed silently)
        expected_origins = (
            {"SYNTHETIC"}
            if self.dataset_partition == "synthetic_event_lab"
            else {"OBSERVED", "DERIVED"}
        )
        all_entities: list[object] = [
            *self.invoices,
            *self.payment_events,
            *self.payment_allocations,
            *self.status_history,
            *self.invoice_adjustments,
        ]
        for entity in all_entities:
            e_origin = getattr(entity, "origin")
            e_part = getattr(entity, "dataset_partition")
            if e_part != self.dataset_partition or e_origin not in expected_origins:
                raise ProvenanceContaminationError(
                    f"Entity {type(entity).__name__} provenance ({e_origin}, {e_part}) violates "
                    f"dataset partition ({self.origin}, {self.dataset_partition})."
                )

        # 2. Primary key uniqueness
        inv_map: dict[str, Invoice] = {}
        for inv in self.invoices:
            if inv.invoice_id in inv_map:
                raise CanonicalIntegrityError(f"Duplicate invoice_id: {inv.invoice_id}")
            inv_map[inv.invoice_id] = inv

        pay_map: dict[str, PaymentEvent] = {}
        for pay in self.payment_events:
            if pay.payment_id in pay_map:
                raise CanonicalIntegrityError(f"Duplicate payment_id: {pay.payment_id}")
            pay_map[pay.payment_id] = pay

        alloc_ids: set[str] = set()
        active_pair_keys: set[tuple[str, str]] = set()
        for alloc in self.payment_allocations:
            if alloc.allocation_id in alloc_ids:
                raise CanonicalIntegrityError(f"Duplicate allocation_id: {alloc.allocation_id}")
            alloc_ids.add(alloc.allocation_id)
            if alloc.allocation_status in {"pending_review", "confirmed"}:
                pair = (alloc.payment_id, alloc.invoice_id)
                if pair in active_pair_keys:
                    raise CanonicalIntegrityError(
                        f"Duplicate active allocation for (payment_id={alloc.payment_id}, "
                        f"invoice_id={alloc.invoice_id})."
                    )
                active_pair_keys.add(pair)

        status_ids: set[str] = set()
        for st in self.status_history:
            if st.status_event_id in status_ids:
                raise CanonicalIntegrityError(f"Duplicate status_event_id: {st.status_event_id}")
            status_ids.add(st.status_event_id)

        adj_ids: set[str] = set()
        for adj in self.invoice_adjustments:
            if adj.adjustment_id in adj_ids:
                raise CanonicalIntegrityError(f"Duplicate adjustment_id: {adj.adjustment_id}")
            adj_ids.add(adj.adjustment_id)

        # 3. PaymentEvent duplicate self-references & foreign keys
        for pay in self.payment_events:
            if pay.duplicate_of_payment_id is not None and pay.duplicate_of_payment_id not in pay_map:
                raise CanonicalIntegrityError(
                    f"Payment {pay.payment_id} references unknown duplicate_of_payment_id "
                    f"'{pay.duplicate_of_payment_id}'."
                )

        # 4. PaymentAllocation FK, currency compatibility, chronology, and payment cap
        confirmed_by_payment: dict[str, Decimal] = defaultdict(lambda: ZERO)
        allocs_by_invoice: dict[str, list[PaymentAllocation]] = defaultdict(list)

        for alloc in self.payment_allocations:
            if alloc.payment_id not in pay_map:
                raise CanonicalIntegrityError(
                    f"Allocation {alloc.allocation_id} references missing payment_id '{alloc.payment_id}'."
                )
            if alloc.invoice_id not in inv_map:
                raise CanonicalIntegrityError(
                    f"Allocation {alloc.allocation_id} references missing invoice_id '{alloc.invoice_id}'."
                )
            pay = pay_map[alloc.payment_id]
            inv = inv_map[alloc.invoice_id]
            if alloc.currency != pay.currency or alloc.currency != inv.currency:
                raise CanonicalIntegrityError(
                    f"Currency mismatch on allocation {alloc.allocation_id}: "
                    f"alloc={alloc.currency}, payment={pay.currency}, invoice={inv.currency}."
                )
            if alloc.allocation_date < pay.transaction_date:
                raise CanonicalIntegrityError(
                    f"Allocation {alloc.allocation_id} allocation_date ({alloc.allocation_date}) "
                    f"precedes payment transaction_date ({pay.transaction_date})."
                )
            if alloc.verified_at is not None and alloc.verified_at.date() < pay.transaction_date:
                raise CanonicalIntegrityError(
                    f"Allocation {alloc.allocation_id} verified_at ({alloc.verified_at.date()}) "
                    f"precedes payment transaction_date ({pay.transaction_date})."
                )
            if pay.is_duplicate and alloc.allocation_status == "confirmed":
                raise CanonicalIntegrityError(
                    f"Duplicate payment {pay.payment_id} cannot have confirmed allocation "
                    f"{alloc.allocation_id}."
                )
            if alloc.allocation_status == "confirmed":
                confirmed_by_payment[pay.payment_id] += alloc.allocated_amount
            allocs_by_invoice[inv.invoice_id].append(alloc)

        for pid, total_alloc in confirmed_by_payment.items():
            pay = pay_map[pid]
            if _quantize_money(total_alloc) > _quantize_money(pay.transaction_amount):
                raise CanonicalIntegrityError(
                    f"Confirmed allocations ({total_alloc}) exceed transaction_amount "
                    f"({pay.transaction_amount}) for payment {pid}."
                )

        # 5. InvoiceAdjustments FK, currency, chronology
        adjs_by_invoice: dict[str, list[InvoiceAdjustment]] = defaultdict(list)
        for adj in self.invoice_adjustments:
            if adj.invoice_id not in inv_map:
                raise CanonicalIntegrityError(
                    f"Adjustment {adj.adjustment_id} references missing invoice_id '{adj.invoice_id}'."
                )
            inv = inv_map[adj.invoice_id]
            if adj.currency != inv.currency:
                raise CanonicalIntegrityError(
                    f"Adjustment {adj.adjustment_id} currency {adj.currency} != invoice {inv.currency}."
                )
            if adj.effective_date < inv.issue_date:
                raise CanonicalIntegrityError(
                    f"Adjustment {adj.adjustment_id} effective_date ({adj.effective_date}) "
                    f"precedes invoice issue_date ({inv.issue_date})."
                )
            adjs_by_invoice[inv.invoice_id].append(adj)

        # 6. InvoiceStatusHistory FK and monotonic chronology per invoice
        history_by_invoice: dict[str, list[InvoiceStatusHistory]] = defaultdict(list)
        for st in self.status_history:
            if st.invoice_id not in inv_map:
                raise CanonicalIntegrityError(
                    f"Status event {st.status_event_id} references missing invoice_id '{st.invoice_id}'."
                )
            inv = inv_map[st.invoice_id]
            if st.effective_at.date() < inv.issue_date:
                raise CanonicalIntegrityError(
                    f"Status event {st.status_event_id} ({st.effective_at.date()}) precedes "
                    f"invoice {inv.invoice_id} issue_date ({inv.issue_date})."
                )
            history_by_invoice[inv.invoice_id].append(st)

        for iid, events in history_by_invoice.items():
            seen_ts_status: set[tuple[datetime, InvoiceStatus]] = set()
            for idx, ev in enumerate(events):
                key = (ev.effective_at, ev.status)
                if key in seen_ts_status:
                    raise CanonicalIntegrityError(
                        f"Duplicate status event ({ev.status} at {ev.effective_at}) on invoice {iid}."
                    )
                seen_ts_status.add(key)
                if idx > 0 and ev.effective_at < events[idx - 1].effective_at:
                    raise CanonicalIntegrityError(
                        f"Non-monotonic InvoiceStatusHistory on invoice {iid}: "
                        f"{events[idx - 1].effective_at} -> {ev.effective_at}."
                    )

        # 7. Per-invoice balance reconciliation check at observation_cutoff
        payment_dates = {p.payment_id: p.transaction_date for p in self.payment_events}
        for inv in self.invoices:
            compute_invoice_ledger_balance(
                inv,
                allocs_by_invoice.get(inv.invoice_id, ()),
                adjs_by_invoice.get(inv.invoice_id, ()),
                payment_dates=payment_dates,
            )

        return self

    def get_invoice_balance(
        self,
        invoice_id: str,
        *,
        as_of_date: Optional[date] = None,
    ) -> CanonicalInvoiceBalanceSummary:
        """Compute exact point-in-time balance summary for ``invoice_id``."""
        inv = next((i for i in self.invoices if i.invoice_id == invoice_id), None)
        if inv is None:
            raise KeyError(f"Unknown invoice_id: {invoice_id!r}")
        payment_dates = {p.payment_id: p.transaction_date for p in self.payment_events}
        return compute_invoice_ledger_balance(
            inv,
            [a for a in self.payment_allocations if a.invoice_id == invoice_id],
            [adj for adj in self.invoice_adjustments if adj.invoice_id == invoice_id],
            as_of_date=as_of_date,
            payment_dates=payment_dates,
        )

    def get_payment_unallocated_amount(
        self,
        payment_id: str,
        *,
        as_of_date: Optional[date] = None,
    ) -> Decimal:
        """Return confirmed unallocated cash remaining on ``payment_id``."""
        pay = next((p for p in self.payment_events if p.payment_id == payment_id), None)
        if pay is None:
            raise KeyError(f"Unknown payment_id: {payment_id!r}")
        if as_of_date is not None and pay.transaction_date > as_of_date:
            return ZERO
        allocated = ZERO
        for alloc in self.payment_allocations:
            if alloc.payment_id != payment_id:
                continue
            if alloc.allocation_status != "confirmed":
                continue
            if as_of_date is not None and alloc.allocation_date > as_of_date:
                continue
            allocated += alloc.allocated_amount
        return _quantize_money(pay.transaction_amount - allocated)
