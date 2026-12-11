"""Safe, reproducible enrichment pipeline for the HighRadius AR CSV.

Preserves all 19 original raw CSV columns verbatim, derives only genuinely
computable timing and aging fields as of an explicit ``snapshot_date``, and
marks unavailable or unresolved financial fields as ``None`` with explicit
data-quality reasons.

Important constraints enforced by this module:
- Never modifies ``sample_data/dataset.csv``.
- Never treats ``total_open_amount`` as a verified original invoice amount,
  payment amount, or confirmed outstanding balance.
- Never generates ``PaymentEvent`` or ``PaymentAllocation`` rows from
  ``clear_date``.
- Never invents partial-payment counts or default/write-off labels.
"""

from __future__ import annotations

from collections import Counter
import csv
from datetime import date
from decimal import Decimal
import hashlib
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .canonical import DataOrigin, DatasetPartition
from .preparation import (
    DEFAULT_HIGHRADIUS_RELATIVE_PATH,
    EXPECTED_COLUMNS,
    parse_raw_date,
    parse_strict_decimal,
    resolve_dataset_path,
    to_repo_relative_display,
)

HIGHRADIUS_OBSERVATION_CUTOFF = date(2020, 5, 22)
HIGHRADIUS_SPLIT_ARTIFACT_DATE = date(2020, 2, 27)


class RawHighRadiusRow(BaseModel):
    """Exact 19-column raw CSV representation preserved verbatim."""

    model_config = ConfigDict(frozen=True)

    business_code: str
    cust_number: str
    name_customer: str
    clear_date: str
    buisness_year: str
    doc_id: str
    posting_date: str
    document_create_date: str
    document_create_date_1: str
    due_in_date: str
    invoice_currency: str
    document_type: str
    posting_id: str
    area_business: str
    total_open_amount: str
    baseline_create_date: str
    cust_payment_terms: str
    invoice_id: str
    isOpen: str

    def to_raw_column_dict(self) -> dict[str, str]:
        """Return exact original 19 CSV header keys mapped to raw string values."""
        return {
            "business_code": self.business_code,
            "cust_number": self.cust_number,
            "name_customer": self.name_customer,
            "clear_date": self.clear_date,
            "buisness_year": self.buisness_year,
            "doc_id": self.doc_id,
            "posting_date": self.posting_date,
            "document_create_date": self.document_create_date,
            "document_create_date.1": self.document_create_date_1,
            "due_in_date": self.due_in_date,
            "invoice_currency": self.invoice_currency,
            "document type": self.document_type,
            "posting_id": self.posting_id,
            "area_business": self.area_business,
            "total_open_amount": self.total_open_amount,
            "baseline_create_date": self.baseline_create_date,
            "cust_payment_terms": self.cust_payment_terms,
            "invoice_id": self.invoice_id,
            "isOpen": self.isOpen,
        }


class EnrichedHighRadiusRecord(BaseModel):
    """Enriched AR record preserving raw columns alongside explicitly derived fields.

    Provenance separation:
    - ``raw`` and ``parsed_*`` hold ``OBSERVED`` fields from the CSV.
    - Derived timing/aging fields hold ``DERIVED`` calculations under explicit
      ``snapshot_date`` semantics.
    - Unavailable canonical quantities remain ``None`` with explicit entries
      in ``data_quality_reasons``.
    """

    model_config = ConfigDict(frozen=True)

    source_dataset: str = "highradius_h2h_ar"
    dataset_partition: DatasetPartition = "highradius_observed"
    raw_origin: DataOrigin = "OBSERVED"
    derived_origin: DataOrigin = "DERIVED"
    source_row_id: int = Field(ge=2)
    snapshot_date: date
    is_exact_duplicate_clone: bool = False
    document_type_cohort: Literal["RV", "X2"]

    # Preserved 19 raw CSV columns
    raw: RawHighRadiusRow

    # Observed parsed fields
    parsed_posting_date: date
    parsed_document_create_date: date
    parsed_document_create_date_1: date
    parsed_baseline_create_date: date
    parsed_due_in_date: date
    parsed_clear_date: Optional[date] = None
    parsed_total_open_amount: Decimal
    total_open_amount_semantics: Literal["UNRESOLVED"] = "UNRESOLVED"

    # Genuinely derivable timing & aging fields as of ``snapshot_date``
    is_cleared: bool
    payment_delay_days: Optional[int] = None
    days_to_payment: Optional[int] = None
    invoice_age_at_snapshot: Optional[int] = None
    days_past_due_at_snapshot: Optional[int] = None
    signed_days_from_due_at_snapshot: Optional[int] = None
    credit_term_days: int
    creation_to_posting_lag_days: int

    # Explicitly unavailable canonical fields (NEVER fabricated)
    original_amount: Optional[Decimal] = None
    confirmed_paid_amount: Optional[Decimal] = None
    confirmed_outstanding_amount: Optional[Decimal] = None
    partial_payment_count: Optional[int] = None
    default_or_writeoff_outcome: Optional[str] = None

    data_quality_reasons: dict[str, str] = Field(default_factory=dict)


class EnrichmentSummary(BaseModel):
    """Machine-readable data-quality and derivation summary for HighRadius enrichment."""

    source_dataset: str
    source_path: str
    sha256: str
    snapshot_date: date
    deduplicate_exact_clones: bool
    raw_row_count: int
    raw_column_count: int
    exact_duplicate_extra_rows: int
    enriched_row_count: int
    rv_row_count: int
    x2_row_count: int
    cleared_count: int
    unclear_or_censored_count: int
    not_yet_posted_at_snapshot_count: int
    missing_payment_delay_reasons: dict[str, int]
    missing_age_reasons: dict[str, int]
    unresolved_amount_count: int
    fabricated_payment_events_count: int = 0
    fabricated_allocations_count: int = 0
    fabricated_partial_counts_count: int = 0
    fabricated_default_labels_count: int = 0
    derived_field_formulas: dict[str, str]
    data_quality_flag_counts: dict[str, int]


class EnrichedHighRadiusDataset(BaseModel):
    """Container pairing enriched records with reproducible quality telemetry."""

    model_config = ConfigDict(frozen=True)

    records: tuple[EnrichedHighRadiusRecord, ...]
    summary: EnrichmentSummary


def derive_highradius_enrichment_row(
    raw_row: SequenceLikeRow,  # internal helper signature handled via dict/RawHighRadiusRow
    *,
    source_row_id: int,
    snapshot_date: date,
    source_dataset_name: str,
    is_exact_duplicate_clone: bool,
) -> EnrichedHighRadiusRecord:
    """Derive a single enriched record deterministically from 19 raw CSV columns."""
    raw = raw_row
    posting_dt, _ = parse_raw_date(raw.posting_date, column_name="posting_date")
    created_dt, _ = parse_raw_date(raw.document_create_date, column_name="document_create_date")
    created1_dt, _ = parse_raw_date(
        raw.document_create_date_1, column_name="document_create_date.1"
    )
    baseline_dt, _ = parse_raw_date(raw.baseline_create_date, column_name="baseline_create_date")
    due_dt, _ = parse_raw_date(raw.due_in_date, column_name="due_in_date")
    clear_dt, _ = parse_raw_date(raw.clear_date, column_name="clear_date", allow_empty=True)

    assert posting_dt is not None
    assert created_dt is not None
    assert created1_dt is not None
    assert baseline_dt is not None
    assert due_dt is not None

    amount = parse_strict_decimal(raw.total_open_amount, column_name="total_open_amount")
    doc_type = raw.document_type.strip()
    if doc_type not in {"RV", "X2"}:
        raise ValueError(f"Unexpected document type {doc_type!r} at row {source_row_id}.")
    cohort: Literal["RV", "X2"] = "RV" if doc_type == "RV" else "X2"

    reasons: dict[str, str] = {
        "total_open_amount": "unresolved_financial_semantics_original_vs_pre_clearing",
        "original_amount": "unavailable_total_open_amount_semantics_unresolved",
        "confirmed_paid_amount": "unavailable_no_payment_events_or_allocations_in_source",
        "confirmed_outstanding_amount": "unavailable_no_payment_events_or_allocations_in_source",
        "partial_payment_count": "unavailable_no_payment_events_or_allocations_in_source",
        "default_or_writeoff_outcome": "unavailable_no_default_or_writeoff_evidence_in_source",
    }

    if not raw.area_business.strip():
        reasons["area_business"] = "empty_in_100pct_of_source_rows"
    if cohort == "X2" and not raw.invoice_id.strip():
        reasons["invoice_id"] = "empty_on_non_standard_X2_adjustment_item"
    if raw.posting_date.strip() != raw.posting_date or raw.name_customer.strip() != raw.name_customer:
        reasons["name_customer"] = "trailing_whitespace_and_synthetic_suffix_obfuscation"

    # Derived snapshot clearing status (causally bounded by snapshot_date)
    is_cleared = bool(
        clear_dt is not None
        and posting_dt <= snapshot_date
        and clear_dt <= snapshot_date
    )

    if posting_dt > snapshot_date:
        reasons["invoice_age_at_snapshot"] = "not_yet_posted_at_snapshot"
        reasons["days_past_due_at_snapshot"] = "not_yet_posted_at_snapshot"
        reasons["payment_delay_days"] = "not_yet_posted_at_snapshot"
        reasons["days_to_payment"] = "not_yet_posted_at_snapshot"
        reasons["is_cleared"] = "not_yet_posted_at_snapshot"
        invoice_age: Optional[int] = None
        dpd: Optional[int] = None
        signed_due: Optional[int] = None
        delay_days: Optional[int] = None
        tt_payment: Optional[int] = None
    else:
        invoice_age = (snapshot_date - posting_dt).days
        signed_due = (snapshot_date - due_dt).days
        dpd = max(0, signed_due)

        if is_cleared and clear_dt is not None:
            delay_days = (clear_dt - due_dt).days
            tt_payment = (clear_dt - posting_dt).days
        elif clear_dt is None:
            delay_days = None
            tt_payment = None
            gap_reason = (
                "missing_clear_date_post_split_holdout_unlabeled"
                if posting_dt >= HIGHRADIUS_SPLIT_ARTIFACT_DATE
                else "missing_clear_date_open_unknown_outcome"
            )
            reasons["payment_delay_days"] = gap_reason
            reasons["days_to_payment"] = gap_reason
        else:
            # clear_dt > snapshot_date: right-censored at snapshot_date
            delay_days = None
            tt_payment = None
            reasons["payment_delay_days"] = "right_censored_cleared_after_snapshot"
            reasons["days_to_payment"] = "right_censored_cleared_after_snapshot"

    return EnrichedHighRadiusRecord(
        source_dataset=source_dataset_name,
        source_row_id=source_row_id,
        snapshot_date=snapshot_date,
        is_exact_duplicate_clone=is_exact_duplicate_clone,
        document_type_cohort=cohort,
        raw=raw,
        parsed_posting_date=posting_dt,
        parsed_document_create_date=created_dt,
        parsed_document_create_date_1=created1_dt,
        parsed_baseline_create_date=baseline_dt,
        parsed_due_in_date=due_dt,
        parsed_clear_date=clear_dt,
        parsed_total_open_amount=amount,
        is_cleared=is_cleared,
        payment_delay_days=delay_days,
        days_to_payment=tt_payment,
        invoice_age_at_snapshot=invoice_age,
        days_past_due_at_snapshot=dpd,
        signed_days_from_due_at_snapshot=signed_due,
        credit_term_days=(due_dt - baseline_dt).days,
        creation_to_posting_lag_days=(posting_dt - created_dt).days,
        original_amount=None,
        confirmed_paid_amount=None,
        confirmed_outstanding_amount=None,
        partial_payment_count=None,
        default_or_writeoff_outcome=None,
        data_quality_reasons=reasons,
    )


SequenceLikeRow = RawHighRadiusRow


def enrich_highradius_dataset(
    csv_path: str | Path = DEFAULT_HIGHRADIUS_RELATIVE_PATH,
    *,
    snapshot_date: date = HIGHRADIUS_OBSERVATION_CUTOFF,
    deduplicate_exact_clones: bool = True,
    source_dataset_name: str = "highradius_h2h_ar",
) -> EnrichedHighRadiusDataset:
    """Safely enrich the HighRadius CSV without modifying the source file or fabricating values."""
    resolved_path = resolve_dataset_path(csv_path)
    if not resolved_path.is_file():
        raise FileNotFoundError(f"Forecasting source CSV not found: {resolved_path}")

    raw_bytes = resolved_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest().upper()

    records: list[EnrichedHighRadiusRecord] = []
    seen_rows: set[tuple[str, ...]] = set()
    raw_row_count = 0
    exact_duplicate_extra_rows = 0

    delay_missing_reasons: Counter[str] = Counter()
    age_missing_reasons: Counter[str] = Counter()
    dq_flag_counts: Counter[str] = Counter()

    with resolved_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError(f"CSV file is empty: {resolved_path}") from exc

        if tuple(header) != EXPECTED_COLUMNS:
            raise ValueError(
                f"Unexpected CSV header. Expected {EXPECTED_COLUMNS}, got {tuple(header)}"
            )

        idx = {name: i for i, name in enumerate(header)}

        for line_num, row in enumerate(reader, start=2):
            if len(row) != len(EXPECTED_COLUMNS):
                raise ValueError(
                    f"Ragged CSV row at line {line_num}: expected {len(EXPECTED_COLUMNS)}, "
                    f"got {len(row)}"
                )
            raw_row_count += 1
            row_key = tuple(row)
            is_dup = row_key in seen_rows
            if is_dup:
                exact_duplicate_extra_rows += 1
                if deduplicate_exact_clones:
                    continue
            else:
                seen_rows.add(row_key)

            raw_model = RawHighRadiusRow(
                business_code=row[idx["business_code"]],
                cust_number=row[idx["cust_number"]],
                name_customer=row[idx["name_customer"]],
                clear_date=row[idx["clear_date"]],
                buisness_year=row[idx["buisness_year"]],
                doc_id=row[idx["doc_id"]],
                posting_date=row[idx["posting_date"]],
                document_create_date=row[idx["document_create_date"]],
                document_create_date_1=row[idx["document_create_date.1"]],
                due_in_date=row[idx["due_in_date"]],
                invoice_currency=row[idx["invoice_currency"]],
                document_type=row[idx["document type"]],
                posting_id=row[idx["posting_id"]],
                area_business=row[idx["area_business"]],
                total_open_amount=row[idx["total_open_amount"]],
                baseline_create_date=row[idx["baseline_create_date"]],
                cust_payment_terms=row[idx["cust_payment_terms"]],
                invoice_id=row[idx["invoice_id"]],
                isOpen=row[idx["isOpen"]],
            )

            enriched = derive_highradius_enrichment_row(
                raw_model,
                source_row_id=line_num,
                snapshot_date=snapshot_date,
                source_dataset_name=source_dataset_name,
                is_exact_duplicate_clone=is_dup,
            )
            records.append(enriched)

            if enriched.payment_delay_days is None:
                reason = enriched.data_quality_reasons.get("payment_delay_days", "unknown")
                delay_missing_reasons[reason] += 1
            if enriched.invoice_age_at_snapshot is None:
                reason = enriched.data_quality_reasons.get("invoice_age_at_snapshot", "unknown")
                age_missing_reasons[reason] += 1
            for field_key, reason_val in enriched.data_quality_reasons.items():
                dq_flag_counts[f"{field_key}:{reason_val}"] += 1

    not_posted = sum(1 for r in records if r.invoice_age_at_snapshot is None)
    cleared_count = sum(1 for r in records if r.is_cleared)
    rv_count = sum(1 for r in records if r.document_type_cohort == "RV")
    x2_count = sum(1 for r in records if r.document_type_cohort == "X2")

    summary = EnrichmentSummary(
        source_dataset=source_dataset_name,
        source_path=to_repo_relative_display(resolved_path),
        sha256=sha256,
        snapshot_date=snapshot_date,
        deduplicate_exact_clones=deduplicate_exact_clones,
        raw_row_count=raw_row_count,
        raw_column_count=len(EXPECTED_COLUMNS),
        exact_duplicate_extra_rows=exact_duplicate_extra_rows,
        enriched_row_count=len(records),
        rv_row_count=rv_count,
        x2_row_count=x2_count,
        cleared_count=cleared_count,
        unclear_or_censored_count=len(records) - cleared_count,
        not_yet_posted_at_snapshot_count=not_posted,
        missing_payment_delay_reasons=dict(sorted(delay_missing_reasons.items())),
        missing_age_reasons=dict(sorted(age_missing_reasons.items())),
        unresolved_amount_count=len(records),
        derived_field_formulas={
            "is_cleared": "parsed_clear_date is not None and parsed_posting_date <= snapshot_date and parsed_clear_date <= snapshot_date",
            "payment_delay_days": "(parsed_clear_date - parsed_due_in_date).days if is_cleared else None",
            "days_to_payment": "(parsed_clear_date - parsed_posting_date).days if is_cleared else None",
            "invoice_age_at_snapshot": "(snapshot_date - parsed_posting_date).days if parsed_posting_date <= snapshot_date else None",
            "days_past_due_at_snapshot": "max(0, (snapshot_date - parsed_due_in_date).days) if parsed_posting_date <= snapshot_date else None",
            "credit_term_days": "(parsed_due_in_date - parsed_baseline_create_date).days",
            "creation_to_posting_lag_days": "(parsed_posting_date - parsed_document_create_date).days",
        },
        data_quality_flag_counts=dict(sorted(dq_flag_counts.items())),
    )
    return EnrichedHighRadiusDataset(records=tuple(records), summary=summary)
