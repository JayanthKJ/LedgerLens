"""Read-only, deterministic preparation pipeline for HighRadius AR CSV inputs."""

from __future__ import annotations

from collections import Counter
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import re
from typing import Optional

from app.core.config import REPO_ROOT

from .schemas import (
    DataPreparationSummary,
    ForecastingInvoiceRecord,
    PreparedForecastingDataset,
)

DEFAULT_HIGHRADIUS_RELATIVE_PATH = Path("sample_data/dataset.csv")

EXPECTED_COLUMNS: tuple[str, ...] = (
    "business_code",
    "cust_number",
    "name_customer",
    "clear_date",
    "buisness_year",
    "doc_id",
    "posting_date",
    "document_create_date",
    "document_create_date.1",
    "due_in_date",
    "invoice_currency",
    "document type",
    "posting_id",
    "area_business",
    "total_open_amount",
    "baseline_create_date",
    "cust_payment_terms",
    "invoice_id",
    "isOpen",
)

_MDY_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_MDY_TIME_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2})$")
_YYYYMMDD_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def resolve_dataset_path(csv_path: str | Path = DEFAULT_HIGHRADIUS_RELATIVE_PATH) -> Path:
    """Resolve a repository-relative or absolute dataset path without modifying it."""
    path = Path(csv_path)
    if not path.is_absolute():
        return (REPO_ROOT / path).resolve()
    return path.resolve()


def to_repo_relative_display(path: Path) -> str:
    """Format path relative to repository root when inside REPO_ROOT."""
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def parse_raw_date(raw_value: str, *, column_name: str, allow_empty: bool = False) -> tuple[Optional[date], str]:
    """Parse verified raw CSV date strings strictly without silent correction.

    Returns:
        Tuple of ``(parsed_date, detected_format_label)``.
    """
    cleaned = raw_value.strip()
    if not cleaned:
        if allow_empty:
            return None, "EMPTY"
        raise ValueError(f"Unexpected empty date in column '{column_name}'.")

    m_yyyymmdd = _YYYYMMDD_RE.fullmatch(cleaned)
    if m_yyyymmdd:
        yr, mo, dy = int(m_yyyymmdd.group(1)), int(m_yyyymmdd.group(2)), int(m_yyyymmdd.group(3))
        return date(yr, mo, dy), "YYYYMMDD"

    m_mdy_time = _MDY_TIME_RE.fullmatch(cleaned)
    if m_mdy_time:
        mo, dy, yr = int(m_mdy_time.group(1)), int(m_mdy_time.group(2)), int(m_mdy_time.group(3))
        hh, mm = int(m_mdy_time.group(4)), int(m_mdy_time.group(5))
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            raise ValueError(f"Invalid time in '{column_name}': {raw_value!r}")
        return date(yr, mo, dy), "M/D/YYYY H:MM"

    m_mdy = _MDY_RE.fullmatch(cleaned)
    if m_mdy:
        mo, dy, yr = int(m_mdy.group(1)), int(m_mdy.group(2)), int(m_mdy.group(3))
        return date(yr, mo, dy), "M/D/YYYY"

    m_iso = _ISO_DATE_RE.fullmatch(cleaned)
    if m_iso:
        return date.fromisoformat(cleaned), "YYYY-MM-DD"

    raise ValueError(f"Unrecognized date format in '{column_name}': {raw_value!r}")


def parse_strict_decimal(raw_value: str, *, column_name: str = "total_open_amount") -> Decimal:
    """Parse numeric string strictly as Decimal without float intermediary."""
    cleaned = raw_value.strip()
    if not cleaned:
        raise ValueError(f"Missing decimal value in '{column_name}'.")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal value in '{column_name}': {raw_value!r}") from exc
    if not value.is_finite():
        raise ValueError(f"Non-finite decimal value in '{column_name}': {raw_value!r}")
    return value


def prepare_highradius_dataset(
    csv_path: str | Path = DEFAULT_HIGHRADIUS_RELATIVE_PATH,
    *,
    source_dataset_name: str = "highradius_h2h_ar",
) -> PreparedForecastingDataset:
    """Load, validate, deduplicate, and normalize the HighRadius AR CSV.

    Deduplication is performed strictly on exact full-row clones (all 19 raw
    column strings identical). Legitimate repeated invoices sharing
    ``(customer, posting_date, due_date, amount)`` with distinct ``doc_id``s are
    preserved untouched.
    """
    resolved_path = resolve_dataset_path(csv_path)
    if not resolved_path.is_file():
        raise FileNotFoundError(f"Forecasting source CSV not found: {resolved_path}")

    raw_bytes = resolved_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest().upper()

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

        col_idx = {name: i for i, name in enumerate(header)}
        seen_raw_rows: dict[tuple[str, ...], int] = {}
        duplicate_group_counts: Counter[tuple[str, ...]] = Counter()
        raw_row_count = 0
        duplicate_extra_rows = 0

        date_formats: dict[str, Counter[str]] = {
            "posting_date": Counter(),
            "document_create_date": Counter(),
            "due_in_date": Counter(),
            "clear_date": Counter(),
        }

        rv_records: list[ForecastingInvoiceRecord] = []
        x2_records: list[ForecastingInvoiceRecord] = []

        for line_num, raw_row in enumerate(reader, start=2):
            if len(raw_row) != len(EXPECTED_COLUMNS):
                raise ValueError(
                    f"Ragged CSV row at line {line_num}: expected {len(EXPECTED_COLUMNS)} "
                    f"fields, got {len(raw_row)}"
                )
            raw_row_count += 1
            row_key = tuple(raw_row)
            if row_key in seen_raw_rows:
                duplicate_extra_rows += 1
                duplicate_group_counts[row_key] += 1
                continue
            seen_raw_rows[row_key] = 1
            duplicate_group_counts[row_key] = 1

            def cell(name: str) -> str:
                return raw_row[col_idx[name]]

            posting_dt, post_fmt = parse_raw_date(cell("posting_date"), column_name="posting_date")
            created_dt, create_fmt = parse_raw_date(
                cell("document_create_date"), column_name="document_create_date"
            )
            due_dt, due_fmt = parse_raw_date(cell("due_in_date"), column_name="due_in_date")
            clear_dt, clear_fmt = parse_raw_date(
                cell("clear_date"), column_name="clear_date", allow_empty=True
            )
            # Validate other date columns without dropping or altering raw inputs
            parse_raw_date(cell("document_create_date.1"), column_name="document_create_date.1")
            parse_raw_date(cell("baseline_create_date"), column_name="baseline_create_date")

            assert posting_dt is not None
            assert created_dt is not None
            assert due_dt is not None

            date_formats["posting_date"][post_fmt] += 1
            date_formats["document_create_date"][create_fmt] += 1
            date_formats["due_in_date"][due_fmt] += 1
            date_formats["clear_date"][clear_fmt] += 1

            raw_invoice_id = cell("invoice_id").strip()
            doc_type = cell("document type").strip()
            record = ForecastingInvoiceRecord(
                businessId=cell("business_code").strip(),
                customerId=cell("cust_number").strip(),
                customerName=cell("name_customer").strip(),
                invoiceId=raw_invoice_id if raw_invoice_id else None,
                sourceDocumentId=cell("doc_id").strip(),
                documentType=doc_type,
                currency=cell("invoice_currency").strip().upper(),
                sourceAmount=parse_strict_decimal(cell("total_open_amount")),
                postingDate=posting_dt,
                documentCreatedDate=created_dt,
                dueDate=due_dt,
                actualClearDate=clear_dt,
                paymentTermsCode=cell("cust_payment_terms").strip(),
                sourceDataset=source_dataset_name,
                sourceRowId=line_num,
            )

            if doc_type == "RV":
                rv_records.append(record)
            elif doc_type == "X2":
                x2_records.append(record)
            else:
                raise ValueError(
                    f"Unexpected document type {doc_type!r} at line {line_num}; "
                    "expected 'RV' or 'X2'."
                )

    all_records = rv_records + x2_records
    if not all_records:
        raise ValueError(f"No data rows found in {resolved_path}")

    exact_duplicate_groups = sum(1 for count in duplicate_group_counts.values() if count > 1)
    cleared_rv = [r for r in rv_records if r.actualClearDate is not None]
    open_rv = [r for r in rv_records if r.actualClearDate is None]
    cleared_x2 = [r for r in x2_records if r.actualClearDate is not None]
    open_x2 = [r for r in x2_records if r.actualClearDate is None]
    all_cleared = [r for r in all_records if r.actualClearDate is not None]
    all_open = [r for r in all_records if r.actualClearDate is None]

    summary = DataPreparationSummary(
        sourceDataset=source_dataset_name,
        sourcePath=to_repo_relative_display(resolved_path),
        sha256=sha256,
        rawRowCount=raw_row_count,
        columnCount=len(EXPECTED_COLUMNS),
        exactDuplicateGroups=exact_duplicate_groups,
        exactDuplicateExtraRowsRemoved=duplicate_extra_rows,
        deduplicatedRowCount=len(all_records),
        rvRecordCount=len(rv_records),
        x2RecordCount=len(x2_records),
        clearedRvCount=len(cleared_rv),
        openRvCount=len(open_rv),
        clearedX2Count=len(cleared_x2),
        openX2Count=len(open_x2),
        uniqueCustomerCount=len({r.customerId for r in all_records}),
        uniqueScopedCustomerCount=len({r.scopedCustomerKey for r in all_records}),
        currencies=dict(sorted(Counter(r.currency for r in all_records).items())),
        businessCodes=dict(sorted(Counter(r.businessId for r in all_records).items())),
        postingDateMin=min(r.postingDate for r in all_records),
        postingDateMax=max(r.postingDate for r in all_records),
        clearDateMin=min((r.actualClearDate for r in all_cleared if r.actualClearDate), default=None),
        clearDateMax=max((r.actualClearDate for r in all_cleared if r.actualClearDate), default=None),
        closedMaxPostingDate=max((r.postingDate for r in all_cleared), default=None),
        openMinPostingDate=min((r.postingDate for r in all_open), default=None),
        dateFormatsObserved={k: dict(v) for k, v in date_formats.items()},
        amountSemanticsWarning=(
            "sourceAmount preserves HighRadius total_open_amount with UNRESOLVED "
            "financial semantics; excluded from amount-target training."
        ),
    )

    return PreparedForecastingDataset(
        rv_records=tuple(rv_records),
        x2_records=tuple(x2_records),
        summary=summary,
    )
