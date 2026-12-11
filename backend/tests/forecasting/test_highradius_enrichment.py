"""Tests for Phase 2.2 safe enrichment pipeline on HighRadius CSV."""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.services.forecasting import (
    DEFAULT_HIGHRADIUS_RELATIVE_PATH,
    EXPECTED_COLUMNS,
    HIGHRADIUS_OBSERVATION_CUTOFF,
    enrich_highradius_dataset,
    resolve_dataset_path,
)


def _write_csv(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(EXPECTED_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def _sample_row(**overrides: str) -> dict[str, str]:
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


def test_enrichment_preserves_columns_derives_formulas_and_blocks_fabrication(tmp_path: Path) -> None:
    """Enrichment keeps all 19 raw columns, marks missing values cleanly, and fabricates zero events."""
    cleared_late = _sample_row(
        doc_id="1930000001",
        invoice_id="1930000001",
        posting_date="1/26/2020",
        due_in_date="20200210",
        clear_date="2/11/2020 0:00",
        isOpen="0",
    )
    cleared_early = _sample_row(
        doc_id="1930000002",
        invoice_id="1930000002",
        posting_date="1/10/2020",
        document_create_date="20200109",
        document_create_date_unused="ignored",
        due_in_date="20200125",
        clear_date="1/20/2020 0:00",
        baseline_create_date="20200110",
        isOpen="0",
    )
    cleared_early.pop("document_create_date_unused", None)
    cleared_early["document_create_date.1"] = "20200110"

    open_post_split = _sample_row(
        doc_id="1930000003",
        invoice_id="1930000003",
        posting_date="3/10/2020",
        document_create_date="20200309",
        due_in_date="20200325",
        clear_date="",
        baseline_create_date="20200310",
        isOpen="1",
    )
    open_post_split["document_create_date.1"] = "20200310"

    csv_file = _write_csv(tmp_path / "hr.csv", [cleared_late, cleared_early, open_post_split])

    # Enrich at full dataset observation cutoff (2020-05-22)
    ds_full = enrich_highradius_dataset(csv_file, snapshot_date=HIGHRADIUS_OBSERVATION_CUTOFF)
    assert ds_full.summary.raw_column_count == 19
    assert ds_full.summary.enriched_row_count == 3
    assert ds_full.summary.fabricated_payment_events_count == 0
    assert ds_full.summary.fabricated_allocations_count == 0
    assert ds_full.summary.fabricated_partial_counts_count == 0
    assert ds_full.summary.fabricated_default_labels_count == 0

    r1, r2, r3 = ds_full.records
    assert tuple(r1.raw.to_raw_column_dict().keys()) == EXPECTED_COLUMNS
    assert r1.raw.total_open_amount == "54273.28"
    assert r1.parsed_total_open_amount == Decimal("54273.28")
    assert r1.total_open_amount_semantics == "UNRESOLVED"
    assert r1.original_amount is None
    assert r1.confirmed_paid_amount is None
    assert r1.confirmed_outstanding_amount is None
    assert r1.partial_payment_count is None
    assert r1.default_or_writeoff_outcome is None
    assert r1.is_cleared is True
    assert r1.payment_delay_days == 1
    assert r1.days_to_payment == 16
    assert r1.invoice_age_at_snapshot == (date(2020, 5, 22) - date(2020, 1, 26)).days
    assert r1.days_past_due_at_snapshot == (date(2020, 5, 22) - date(2020, 2, 10)).days

    # Early payment stays negative without clipping
    assert r2.payment_delay_days == -5
    assert r2.days_to_payment == 10

    # Open invoice has no fabricated delay or default label
    assert r3.is_cleared is False
    assert r3.payment_delay_days is None
    assert r3.days_to_payment is None
    assert r3.data_quality_reasons["payment_delay_days"] == "missing_clear_date_post_split_holdout_unlabeled"

    # Earlier snapshot 2020-02-01 right-censors r1 (clears Feb 11) and hides r3 (posted Mar 10)
    ds_early_snap = enrich_highradius_dataset(csv_file, snapshot_date=date(2020, 2, 1))
    e1, e2, e3 = ds_early_snap.records
    assert e1.is_cleared is False
    assert e1.payment_delay_days is None
    assert e1.data_quality_reasons["payment_delay_days"] == "right_censored_cleared_after_snapshot"
    assert e2.is_cleared is True
    assert e2.payment_delay_days == -5
    assert e3.invoice_age_at_snapshot is None
    assert e3.days_past_due_at_snapshot is None
    assert e3.data_quality_reasons["invoice_age_at_snapshot"] == "not_yet_posted_at_snapshot"


def test_real_highradius_enrichment_reproducibility_if_present() -> None:
    """Run enrichment on the untouched local HighRadius CSV when present."""
    real_path = resolve_dataset_path(DEFAULT_HIGHRADIUS_RELATIVE_PATH)
    if not real_path.is_file():
        return

    enriched = enrich_highradius_dataset(real_path, deduplicate_exact_clones=True)
    assert enriched.summary.raw_row_count == 50000
    assert enriched.summary.raw_column_count == 19
    assert enriched.summary.enriched_row_count == 48839
    assert enriched.summary.rv_row_count == 48833
    assert enriched.summary.x2_row_count == 6
    assert enriched.summary.cleared_count == 39158
    assert enriched.summary.unclear_or_censored_count == 9681
    assert enriched.summary.unresolved_amount_count == 48839
    assert enriched.summary.fabricated_payment_events_count == 0
