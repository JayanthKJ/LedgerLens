"""Tests for HighRadius CSV preparation, deduplication, date parsing, and Decimal safety."""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.forecasting import (
    AmountForecastingRestrictedError,
    EXPECTED_COLUMNS,
    assert_amount_training_allowed,
    parse_raw_date,
    parse_strict_decimal,
    prepare_highradius_dataset,
)


def _write_csv(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(EXPECTED_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def _make_row(**overrides: str) -> dict[str, str]:
    base = {
        "business_code": "U001",
        "cust_number": "200769623",
        "name_customer": "WAL-MAR corp ",
        "clear_date": "2/11/2020 0:00",
        "buisness_year": "2020",
        "doc_id": "1930438491",
        "posting_date": "1/26/2020",
        "document_create_date": "20200125",
        "document_create_date.1": "20200126",
        "due_in_date": "20200210",
        "invoice_currency": "USD",
        "document type": "RV",
        "posting_id": "1",
        "area_business": "",
        "total_open_amount": "54273.28",
        "baseline_create_date": "20200126",
        "cust_payment_terms": "NAH4",
        "invoice_id": "1930438491",
        "isOpen": "0",
    }
    base.update(overrides)
    return base


def test_exact_duplicate_removal_and_legitimate_repeat_preservation(tmp_path: Path) -> None:
    """Exact 19-col clones are removed; distinct doc_ids with identical customer/dates/amount remain."""
    row1 = _make_row(doc_id="1930000001", invoice_id="1930000001", total_open_amount="1897.50")
    row1_clone = dict(row1)
    # Same customer, posting_date, due_in_date, amount, currency — DIFFERENT doc_id!
    row2_legit_repeat = _make_row(
        doc_id="1930000002",
        invoice_id="1930000002",
        total_open_amount="1897.50",
    )
    row3_x2 = _make_row(
        business_code="CA02",
        cust_number="140106054",
        name_customer="TREE  us",
        doc_id="9500000107",
        invoice_id="",
        invoice_currency="CAD",
        document_type_unused="",
    )
    row3_x2.pop("document_type_unused", None)
    row3_x2["document type"] = "X2"

    csv_file = _write_csv(tmp_path / "mini.csv", [row1, row1_clone, row2_legit_repeat, row3_x2])
    prepared = prepare_highradius_dataset(csv_file, source_dataset_name="unit_test")

    assert prepared.summary.rawRowCount == 4
    assert prepared.summary.exactDuplicateGroups == 1
    assert prepared.summary.exactDuplicateExtraRowsRemoved == 1
    assert prepared.summary.deduplicatedRowCount == 3
    assert prepared.summary.rvRecordCount == 2
    assert prepared.summary.x2RecordCount == 1
    assert [r.sourceDocumentId for r in prepared.rv_records] == ["1930000001", "1930000002"]
    assert [r.sourceRowId for r in prepared.rv_records] == [2, 4]
    assert prepared.x2_records[0].invoiceId is None
    assert prepared.x2_records[0].sourceDocumentId == "9500000107"


def test_date_parsing_formats_and_strict_validation() -> None:
    """Verified raw date formats parse cleanly; invalid dates fail loudly."""
    assert parse_raw_date("1/26/2020", column_name="posting_date") == (
        date(2020, 1, 26),
        "M/D/YYYY",
    )
    assert parse_raw_date("2/11/2020 0:00", column_name="clear_date") == (
        date(2020, 2, 11),
        "M/D/YYYY H:MM",
    )
    assert parse_raw_date("20200210", column_name="due_in_date") == (
        date(2020, 2, 10),
        "YYYYMMDD",
    )
    assert parse_raw_date("", column_name="clear_date", allow_empty=True) == (None, "EMPTY")

    with pytest.raises(ValueError):
        parse_raw_date("26/1/2020", column_name="posting_date")
    with pytest.raises(ValueError):
        parse_raw_date("20200230", column_name="due_in_date")
    with pytest.raises(ValueError):
        parse_raw_date("", column_name="posting_date", allow_empty=False)


def test_decimal_handling_and_amount_training_restriction(tmp_path: Path) -> None:
    """Amounts remain exact Decimals and unresolved-amount training is blocked."""
    val = parse_strict_decimal("54273.28")
    assert isinstance(val, Decimal)
    assert val == Decimal("54273.28")
    assert parse_strict_decimal("0.10") + parse_strict_decimal("0.20") == Decimal("0.30")

    with pytest.raises(ValueError):
        parse_strict_decimal("NaN")
    with pytest.raises(ValueError):
        parse_strict_decimal("not_a_number")

    csv_file = _write_csv(tmp_path / "amt.csv", [_make_row(total_open_amount="12345.67")])
    prepared = prepare_highradius_dataset(csv_file)
    rec = prepared.rv_records[0]
    assert rec.sourceAmount == Decimal("12345.67")
    assert rec.sourceAmountSemantics == "unresolved_total_open_amount"

    with pytest.raises(AmountForecastingRestrictedError):
        assert_amount_training_allowed("highradius_h2h_ar", has_verified_amounts=False)


def test_real_dataset_reproducibility_if_present() -> None:
    """Smoke-check deterministic counts against local HighRadius CSV without altering it."""
    dataset_path = Path(__file__).resolve().parents[3] / "sample_data" / "dataset.csv"
    if not dataset_path.is_file():
        pytest.skip("Local HighRadius sample_data/dataset.csv not present.")

    run_a = prepare_highradius_dataset("sample_data/dataset.csv")
    run_b = prepare_highradius_dataset("sample_data/dataset.csv")

    assert run_a.summary == run_b.summary
    assert run_a.summary.rawRowCount == 50000
    assert run_a.summary.deduplicatedRowCount == 48839
    assert run_a.summary.rvRecordCount == 48833
    assert run_a.summary.x2RecordCount == 6
    assert run_a.summary.clearedRvCount == 39152
    assert run_a.summary.openRvCount == 9681
