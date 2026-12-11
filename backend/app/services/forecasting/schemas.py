"""Forecasting-specific schemas and amount-forecasting restrictions.

These models are intentionally separate from ``NormalizedFinancialRecord`` and
the frozen MVP schemas in ``app/schemas/``. In particular, ``sourceAmount``
retains the unresolved financial semantics of HighRadius ``total_open_amount``
and must never be presented as a verified original invoice amount or used as
an amount-forecasting target.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .canonical import (
    AllocationMethod,
    AllocationStatus,
    DataOrigin,
    DatasetPartition,
    InvoiceStatus,
)

AmountSemanticsTag = Literal["unresolved_total_open_amount"]
ObservationStatus = Literal["cleared_historical", "open_unknown_outcome"]
CutoffObservationStatus = Literal[
    "not_yet_posted",
    "cleared_historical",
    "open_at_cutoff_cleared_later",
    "open_unknown_outcome",
]


class AmountForecastingRestrictedError(RuntimeError):
    """Raised when code attempts to train an amount model on unresolved amounts."""


class ForecastingInvoiceRecord(BaseModel):
    """Normalized AR record tailored for payment-timing research and backtesting.

    Note:
        ``sourceAmount`` maps directly from raw ``total_open_amount`` whose
        financial semantics (original invoice total vs pre-clearing open item
        balance) remain unresolved. ``isOpen`` is intentionally excluded as a
        model field because it is 100% redundant with ``actualClearDate is None``.
    """

    model_config = ConfigDict(frozen=True)

    businessId: str
    customerId: str
    customerName: str
    invoiceId: Optional[str] = None
    sourceDocumentId: str
    documentType: str
    currency: str
    sourceAmount: Decimal
    sourceAmountSemantics: AmountSemanticsTag = "unresolved_total_open_amount"
    postingDate: date
    documentCreatedDate: date
    dueDate: date
    actualClearDate: Optional[date] = None
    paymentTermsCode: str
    sourceDataset: str
    sourceRowId: int = Field(ge=2)

    @property
    def scopedCustomerKey(self) -> tuple[str, str, str]:
        """Return business- and currency-scoped customer identity key."""
        return (self.businessId, self.customerId, self.currency)

    @property
    def observationStatus(self) -> ObservationStatus:
        """Return whether an eventual clearing date is observed in the dataset."""
        return "cleared_historical" if self.actualClearDate is not None else "open_unknown_outcome"

    @property
    def paymentDelayDays(self) -> Optional[int]:
        """Signed payment delay in days (``actualClearDate - dueDate``), unclipped."""
        if self.actualClearDate is None:
            return None
        return (self.actualClearDate - self.dueDate).days

    @property
    def timeToClearDays(self) -> Optional[int]:
        """Signed days from posting to clearing (``actualClearDate - postingDate``)."""
        if self.actualClearDate is None:
            return None
        return (self.actualClearDate - self.postingDate).days


class DataPreparationSummary(BaseModel):
    """Reproducible summary of raw ingestion, deduplication, and cohort split."""

    sourceDataset: str
    sourcePath: str
    sha256: str
    rawRowCount: int
    columnCount: int
    exactDuplicateGroups: int
    exactDuplicateExtraRowsRemoved: int
    deduplicatedRowCount: int
    rvRecordCount: int
    x2RecordCount: int
    clearedRvCount: int
    openRvCount: int
    clearedX2Count: int
    openX2Count: int
    uniqueCustomerCount: int
    uniqueScopedCustomerCount: int
    currencies: dict[str, int]
    businessCodes: dict[str, int]
    postingDateMin: date
    postingDateMax: date
    clearDateMin: Optional[date] = None
    clearDateMax: Optional[date] = None
    closedMaxPostingDate: Optional[date] = None
    openMinPostingDate: Optional[date] = None
    dateFormatsObserved: dict[str, dict[str, int]]
    amountSemanticsWarning: str


class PreparedForecastingDataset(BaseModel):
    """Output of the deterministic dataset preparation pipeline."""

    model_config = ConfigDict(frozen=True)

    rv_records: tuple[ForecastingInvoiceRecord, ...]
    x2_records: tuple[ForecastingInvoiceRecord, ...]
    summary: DataPreparationSummary

    @property
    def all_records(self) -> tuple[ForecastingInvoiceRecord, ...]:
        """Return all deduplicated records (RV + X2)."""
        return self.rv_records + self.x2_records

    @property
    def cleared_rv_records(self) -> tuple[ForecastingInvoiceRecord, ...]:
        """Return deduplicated RV records with an observed actualClearDate."""
        return tuple(r for r in self.rv_records if r.actualClearDate is not None)

    @property
    def open_rv_records(self) -> tuple[ForecastingInvoiceRecord, ...]:
        """Return deduplicated RV records with no observed clearing label."""
        return tuple(r for r in self.rv_records if r.actualClearDate is None)


class VerifiedInvoiceAmountInput(BaseModel):
    """Point-in-time feature input contract constructed strictly from verified canonical data.

    Contains ONLY information observable on or before ``asOfDate``. HighRadius
    ``total_open_amount`` and ``highradius_observed`` partitions are explicitly
    disallowed because their financial semantics remain unresolved.
    """

    model_config = ConfigDict(frozen=True)

    invoiceRecordId: str
    businessId: str
    customerId: str
    currency: str
    issueDate: date
    dueDate: date
    asOfDate: Optional[date] = None
    invoiceStatusAtCutoff: InvoiceStatus = "issued"
    verifiedOriginalAmount: Decimal
    verifiedCreditNoteAmountToDate: Decimal = Decimal("0.00")
    verifiedDebitNoteAmountToDate: Decimal = Decimal("0.00")
    verifiedFeeWaiverAmountToDate: Decimal = Decimal("0.00")
    verifiedFxRoundingAmountToDate: Decimal = Decimal("0.00")
    verifiedWriteOffAmountToDate: Decimal = Decimal("0.00")
    verifiedRecoveryAmountToDate: Decimal = Decimal("0.00")
    netCollectibleAmountToDate: Optional[Decimal] = None
    confirmedPaidToDate: Decimal = Decimal("0.00")
    confirmedOutstanding: Decimal
    pendingPaymentAmount: Decimal = Decimal("0.00")
    projectedOutstandingIfPendingApproved: Optional[Decimal] = None
    overpaymentAmountToDate: Decimal = Decimal("0.00")
    daysPastDueAtCutoff: int = Field(default=0, ge=0)
    invoiceAgeAtCutoff: int = Field(default=0, ge=0)
    isDisputedAtCutoff: bool = False
    customerPriorSettledInvoiceCount: int = Field(default=0, ge=0)
    customerPriorOpenInvoiceCount: int = Field(default=0, ge=0)
    amountSource: Literal["canonical_financial_record", "synthetic_canonical_ledger"] = (
        "canonical_financial_record"
    )
    origin: DataOrigin = "OBSERVED"
    datasetPartition: DatasetPartition = "canonical_observed"

    @field_validator("verifiedOriginalAmount", mode="before")
    @classmethod
    def _val_orig_amt(cls, v: Decimal) -> Decimal:
        dec = Decimal(str(v)).quantize(Decimal("0.01"))
        if dec <= Decimal("0.00"):
            raise ValueError("verifiedOriginalAmount must be strictly > 0.00.")
        return dec

    @model_validator(mode="after")
    def _validate_provenance_and_causality(self) -> "VerifiedInvoiceAmountInput":
        if self.datasetPartition == "highradius_observed":
            raise AmountForecastingRestrictedError(
                "HighRadius records have unresolved total_open_amount semantics and cannot "
                "populate VerifiedInvoiceAmountInput."
            )
        if self.asOfDate is not None and self.asOfDate < self.issueDate:
            raise ValueError(
                f"Point-in-time violation: asOfDate ({self.asOfDate}) precedes issueDate ({self.issueDate})."
            )
        if self.origin == "SYNTHETIC" and self.datasetPartition != "synthetic_event_lab":
            raise ValueError("SYNTHETIC input must declare datasetPartition='synthetic_event_lab'.")
        return self


class PaymentEventTarget(BaseModel):
    """Realized future cash-allocation target contract for collection-amount forecasting."""

    model_config = ConfigDict(frozen=True)

    invoiceRecordId: str
    allocationId: Optional[str] = None
    paymentId: str
    transactionDate: date
    allocationDate: Optional[date] = None
    allocatedAmount: Decimal
    cumulativeConfirmedPaidAfterEvent: Optional[Decimal] = None
    remainingOutstandingAfterEvent: Optional[Decimal] = None
    currency: str
    matchStatus: AllocationStatus
    allocationMethod: AllocationMethod = "exact_reference"
    isFinalSettlement: bool = False
    isPostWriteoffRecovery: bool = False
    isOverpayment: bool = False
    origin: DataOrigin = "OBSERVED"
    datasetPartition: DatasetPartition = "canonical_observed"

    @field_validator("allocatedAmount", mode="before")
    @classmethod
    def _val_alloc_amt(cls, v: Decimal) -> Decimal:
        dec = Decimal(str(v)).quantize(Decimal("0.01"))
        if dec <= Decimal("0.00"):
            raise ValueError("allocatedAmount must be strictly > 0.00.")
        return dec


class PaymentTimingTarget(BaseModel):
    """Separated payment-timing target as of ``asOfDate`` over ``horizonDays``."""

    model_config = ConfigDict(frozen=True)

    invoiceRecordId: str
    asOfDate: date
    horizonDays: int = Field(ge=0)
    observationCutoff: date
    firstPaymentDateAfterCutoff: Optional[date] = None
    finalSettlementDateAfterCutoff: Optional[date] = None
    daysToFinalSettlementFromAsOf: Optional[int] = None
    paymentDelayFromDueDays: Optional[int] = None
    settledWithinHorizon: Optional[bool] = None
    isRightCensored: bool
    origin: DataOrigin
    datasetPartition: DatasetPartition


class DefaultRiskTarget(BaseModel):
    """Separated default / write-off / dispute / recovery target contract."""

    model_config = ConfigDict(frozen=True)

    invoiceRecordId: str
    asOfDate: date
    horizonDays: int = Field(ge=0)
    observationCutoff: date
    isWrittenOffWithinHorizon: Optional[bool] = None
    isDisputedWithinHorizon: Optional[bool] = None
    writeOffDateAfterCutoff: Optional[date] = None
    netWrittenOffAmountAtHorizon: Decimal = Decimal("0.00")
    recoveredAfterWriteOffAmount: Decimal = Decimal("0.00")
    isRightCensored: bool
    origin: DataOrigin
    datasetPartition: DatasetPartition


class SeparatedForecastingBundle(BaseModel):
    """Clean separation of point-in-time inputs from timing, amount, and default targets."""

    model_config = ConfigDict(frozen=True)

    datasetId: str
    datasetPartition: DatasetPartition
    origin: DataOrigin
    asOfDate: date
    horizonDays: int
    observationCutoff: date
    inputs: tuple[VerifiedInvoiceAmountInput, ...]
    paymentAmountTargets: tuple[PaymentEventTarget, ...]
    paymentTimingTargets: tuple[PaymentTimingTarget, ...]
    defaultRiskTargets: tuple[DefaultRiskTarget, ...]


class AmountForecastingInterface(ABC):
    """Abstract interface for future Phase 2.2+ collection-amount models.

    Subclasses must consume ``VerifiedInvoiceAmountInput`` and
    ``PaymentEventTarget`` from canonical financial records and confirmed
    ``payment_matches`` allocations. Training on HighRadius ``total_open_amount``
    / ``sourceAmount`` is explicitly disallowed.
    """

    @abstractmethod
    def fit(
        self,
        invoices: list[VerifiedInvoiceAmountInput],
        payment_events: list[PaymentEventTarget],
        as_of_date: date,
    ) -> "AmountForecastingInterface":
        """Fit a collection-amount model on verified canonical data."""

    @abstractmethod
    def predict_expected_collection(
        self,
        invoice: VerifiedInvoiceAmountInput,
        horizon_days: int,
        as_of_date: date,
    ) -> Decimal:
        """Predict expected collected amount within ``horizon_days``."""


def assert_amount_training_allowed(source_dataset_name: str, has_verified_amounts: bool) -> None:
    """Guardrail preventing accidental amount-target training on HighRadius CSV."""
    if not has_verified_amounts:
        raise AmountForecastingRestrictedError(
            f"Amount-target training is disabled for '{source_dataset_name}': "
            "total_open_amount has unresolved financial semantics and no payment "
            "event or allocation targets exist. Supply VerifiedInvoiceAmountInput "
            "and PaymentEventTarget from canonical records in Phase 2.2+."
        )
