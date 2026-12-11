"""Read-only forensic profiler for the HighRadius invoice CSV dataset.

Reads the source CSV strictly as raw strings using Python's standard csv module
to avoid silent type coercion, leading-zero loss, or implicit date parsing.
Writes structured profiling results to profile_summary.json in the same directory.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import numpy as np

DATASET_PATH = Path(r"d:\ledgerlens\sample_data\dataset.csv")
OUTPUT_JSON_PATH = Path(r"d:\ledgerlens\data\evaluation\forecasting\profile_summary.json")

DATE_COLUMNS = [
    "posting_date",
    "document_create_date",
    "document_create_date.1",
    "due_in_date",
    "clear_date",
    "baseline_create_date",
]


def classify_date_format(val: str) -> str:
    """Classify raw date string pattern without modifying it."""
    if val == "":
        return "<EMPTY>"
    if val.strip() == "":
        return "<WHITESPACE>"
    if re.fullmatch(r"\d{8}", val):
        return "YYYYMMDD"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", val):
        return "YYYY-MM-DD"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", val):
        return "YYYY-MM-DD HH:MM:SS"
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", val):
        return "M/D/YYYY_or_D/M/YYYY"
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4} \d{1,2}:\d{2}", val):
        return "M/D/YYYY H:MM"
    if re.fullmatch(r"\d{8}\.0", val):
        return "YYYYMMDD.0"
    return f"OTHER:{val[:25]}"


def parse_raw_date(val: str) -> tuple[dt.date | None, str | None]:
    """Parse raw date string strictly; return (date, time_part_or_error)."""
    if val == "" or val.strip() == "":
        return None, None
    s = val.strip()
    if re.fullmatch(r"\d{8}", s):
        try:
            return dt.date(int(s[0:4]), int(s[4:6]), int(s[6:8])), None
        except ValueError as exc:
            return None, f"INVALID_YYYYMMDD:{exc}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        try:
            return dt.date.fromisoformat(s), None
        except ValueError as exc:
            return None, f"INVALID_ISO:{exc}"
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})(?: (\d{1,2}):(\d{2}))?", s)
    if m:
        p1, p2, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh = m.group(4)
        mm = m.group(5)
        time_str = f"{hh}:{mm}" if hh is not None else None
        try:
            return dt.date(yr, p1, p2), time_str
        except ValueError as exc:
            return None, f"INVALID_MDY:{exc}"
    return None, f"UNRECOGNIZED:{s}"


def numeric_stats(values: list[float]) -> dict[str, Any]:
    """Compute comprehensive numeric statistics using numpy."""
    if not values:
        return {"count": 0}
    arr = np.asarray(values, dtype=np.float64)
    pcts = [0, 1, 5, 10, 25, 50, 75, 90, 95, 99, 99.9, 100]
    q_vals = np.percentile(arr, pcts)
    quantiles = {f"p{p}": round(float(v), 4) for p, v in zip(pcts, q_vals)}
    return {
        "count": int(arr.size),
        "sum": round(float(np.sum(arr)), 4),
        "mean": round(float(np.mean(arr)), 4),
        "std_sample": round(float(np.std(arr, ddof=1)), 4) if arr.size > 1 else 0.0,
        "std_pop": round(float(np.std(arr, ddof=0)), 4),
        "min": round(float(np.min(arr)), 4),
        "max": round(float(np.max(arr)), 4),
        "quantiles": quantiles,
        "zero_count": int(np.sum(arr == 0)),
        "negative_count": int(np.sum(arr < 0)),
    }


def main() -> None:
    raw_bytes = DATASET_PATH.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest().upper()
    md5 = hashlib.md5(raw_bytes).hexdigest().upper()

    with DATASET_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = list(reader)

    n_rows = len(rows)
    n_cols = len(header)
    col_idx = {name: i for i, name in enumerate(header)}
    row_lengths = Counter(len(r) for r in rows)

    # 1. Column-level raw profiling
    col_profiles: dict[str, Any] = {}
    for idx, col in enumerate(header):
        vals = [r[idx] for r in rows]
        empty_cnt = sum(1 for v in vals if v == "")
        ws_only_cnt = sum(1 for v in vals if v != "" and v.strip() == "")
        non_empty = [v for v in vals if v.strip() != ""]
        leading_trailing_ws = sum(1 for v in non_empty if v != v.strip())
        cnt = Counter(non_empty)
        col_profiles[col] = {
            "index": idx,
            "total_rows": n_rows,
            "non_empty_count": len(non_empty),
            "empty_count": empty_cnt,
            "whitespace_only_count": ws_only_cnt,
            "missing_pct": round((empty_cnt + ws_only_cnt) * 100.0 / n_rows, 4),
            "unique_non_empty": len(cnt),
            "leading_or_trailing_ws_count": leading_trailing_ws,
            "top_10_values": cnt.most_common(10),
        }

    # 2. Exact row duplicates & identifier duplicates
    row_tuples = [tuple(r) for r in rows]
    row_counts = Counter(row_tuples)
    exact_dup_groups = {k: v for k, v in row_counts.items() if v > 1}
    exact_dup_extra_rows = sum(v - 1 for v in exact_dup_groups.values())
    exact_dup_total_rows_involved = sum(v for v in exact_dup_groups.values())

    # Check duplicates excluding clear_date/isOpen or on key identifiers
    def get_col(r: list[str], name: str) -> str:
        return r[col_idx[name]]

    doc_ids = [get_col(r, "doc_id") for r in rows]
    inv_ids = [get_col(r, "invoice_id") for r in rows]
    doc_id_counts = Counter(v for v in doc_ids if v != "")
    inv_id_counts = Counter(v for v in inv_ids if v != "")
    dup_doc_ids = {k: v for k, v in doc_id_counts.items() if v > 1}
    dup_inv_ids = {k: v for k, v in inv_id_counts.items() if v > 1}

    # Inspect rows with duplicate doc_id or invoice_id
    rows_by_doc_id: dict[str, list[tuple[int, list[str]]]] = defaultdict(list)
    rows_by_inv_id: dict[str, list[tuple[int, list[str]]]] = defaultdict(list)
    for i, r in enumerate(rows, start=2):  # 1-based CSV line number
        if get_col(r, "doc_id") in dup_doc_ids:
            rows_by_doc_id[get_col(r, "doc_id")].append((i, r))
        if get_col(r, "invoice_id") in dup_inv_ids:
            rows_by_inv_id[get_col(r, "invoice_id")].append((i, r))

    dup_doc_id_exact_match = 0
    dup_doc_id_diff_cols: list[dict[str, Any]] = []
    for did, group in rows_by_doc_id.items():
        unique_rows = set(tuple(r) for _, r in group)
        if len(unique_rows) == 1:
            dup_doc_id_exact_match += 1
        else:
            diff_fields = [
                header[c]
                for c in range(n_cols)
                if len(set(r[c] for _, r in group)) > 1
            ]
            dup_doc_id_diff_cols.append(
                {
                    "doc_id": did,
                    "count": len(group),
                    "lines": [ln for ln, _ in group],
                    "differing_columns": diff_fields,
                    "rows": [dict(zip(header, r)) for _, r in group],
                }
            )

    # doc_id vs invoice_id comparison
    doc_vs_inv = {
        "both_present_equal": 0,
        "both_present_unequal": 0,
        "doc_present_inv_missing": 0,
        "doc_missing_inv_present": 0,
        "both_missing": 0,
        "unequal_examples": [],
        "inv_missing_examples": [],
    }
    for i, r in enumerate(rows, start=2):
        d = get_col(r, "doc_id")
        inv = get_col(r, "invoice_id")
        if d != "" and inv != "":
            if d == inv:
                doc_vs_inv["both_present_equal"] += 1
            else:
                doc_vs_inv["both_present_unequal"] += 1
                if len(doc_vs_inv["unequal_examples"]) < 20:
                    doc_vs_inv["unequal_examples"].append(
                        {"line": i, **dict(zip(header, r))}
                    )
        elif d != "" and inv == "":
            doc_vs_inv["doc_present_inv_missing"] += 1
            if len(doc_vs_inv["inv_missing_examples"]) < 20:
                doc_vs_inv["inv_missing_examples"].append(
                    {"line": i, **dict(zip(header, r))}
                )
        elif d == "" and inv != "":
            doc_vs_inv["doc_missing_inv_present"] += 1
        else:
            doc_vs_inv["both_missing"] += 1

    # Check duplicate rows on business key excluding invoice_id or exact duplicates
    exact_dup_examples = []
    for k, cnt in list(exact_dup_groups.items())[:10]:
        exact_dup_examples.append({"count": cnt, "row": dict(zip(header, k))})

    # Check if any non-exact rows share (cust_number, posting_date, due_in_date, total_open_amount)
    composite_key_groups: dict[tuple[str, ...], list[tuple[int, list[str]]]] = defaultdict(list)
    for i, r in enumerate(rows, start=2):
        key = (
            get_col(r, "business_code"),
            get_col(r, "cust_number"),
            get_col(r, "posting_date"),
            get_col(r, "due_in_date"),
            get_col(r, "total_open_amount"),
        )
        composite_key_groups[key].append((i, r))
    composite_dups_diff_doc = [
        {"key": k, "count": len(v), "doc_ids": [get_col(r, "doc_id") for _, r in v]}
        for k, v in composite_key_groups.items()
        if len(v) > 1 and len(set(get_col(r, "doc_id") for _, r in v)) > 1
    ]

    # Check rows sharing (business_code, cust_number, posting_date, due_in_date) with different amounts
    date_cust_groups: dict[tuple[str, ...], list[list[str]]] = defaultdict(list)
    for r in rows:
        key = (
            get_col(r, "business_code"),
            get_col(r, "cust_number"),
            get_col(r, "posting_date"),
            get_col(r, "due_in_date"),
        )
        date_cust_groups[key].append(r)
    same_cust_dates_diff_amt_count = sum(
        1
        for v in date_cust_groups.values()
        if len(v) > 1 and len(set(get_col(r, "total_open_amount") for r in v)) > 1
    )

    # 3. Date parsing and format profiling
    date_profiles: dict[str, Any] = {}
    parsed_dates: dict[str, list[dt.date | None]] = {}
    for col in DATE_COLUMNS:
        fmt_counter = Counter()
        err_counter = Counter()
        time_counter = Counter()
        p1_gt_12 = 0
        p2_gt_12 = 0
        dates_list: list[dt.date | None] = []
        for r in rows:
            raw_v = get_col(r, col)
            fmt = classify_date_format(raw_v)
            fmt_counter[fmt] += 1
            if fmt in ("M/D/YYYY_or_D/M/YYYY", "M/D/YYYY H:MM"):
                parts = raw_v.split(" ")[0].split("/")
                if int(parts[0]) > 12:
                    p1_gt_12 += 1
                if int(parts[1]) > 12:
                    p2_gt_12 += 1
            d_obj, info = parse_raw_date(raw_v)
            dates_list.append(d_obj)
            if d_obj is None and info is not None:
                err_counter[info] += 1
            elif d_obj is not None and info is not None:
                time_counter[info] += 1
        parsed_dates[col] = dates_list
        valid_dates = [d for d in dates_list if d is not None]
        open_dates = [
            d for d, r in zip(dates_list, rows) if d is not None and get_col(r, "isOpen") == "1"
        ]
        closed_dates = [
            d for d, r in zip(dates_list, rows) if d is not None and get_col(r, "isOpen") == "0"
        ]
        ym_counts = Counter(f"{d.year:04d}-{d.month:02d}" for d in valid_dates)
        date_profiles[col] = {
            "raw_formats": dict(fmt_counter),
            "slash_part1_gt_12": p1_gt_12,
            "slash_part2_gt_12": p2_gt_12,
            "time_parts": dict(time_counter.most_common(10)),
            "parse_errors": dict(err_counter),
            "valid_count": len(valid_dates),
            "min_date": min(valid_dates).isoformat() if valid_dates else None,
            "max_date": max(valid_dates).isoformat() if valid_dates else None,
            "open_min_date": min(open_dates).isoformat() if open_dates else None,
            "open_max_date": max(open_dates).isoformat() if open_dates else None,
            "closed_min_date": min(closed_dates).isoformat() if closed_dates else None,
            "closed_max_date": max(closed_dates).isoformat() if closed_dates else None,
            "year_month_distribution": dict(sorted(ym_counts.items())),
        }

    # 4. Compare document_create_date vs document_create_date.1
    dcd_raw_equal = 0
    dcd_raw_diff = 0
    dcd_null_mismatch = 0
    dcd_date_diff_days = Counter()
    dcd_diff_by_biz = Counter()
    dcd_diff_by_doctype = Counter()
    dcd_diff_by_isopen = Counter()
    dcd_vs_posting_equal = {"dcd0_eq_post": 0, "dcd1_eq_post": 0, "both_eq_post": 0, "neither_eq_post": 0}
    dcd_diff_examples = []

    for i, r in enumerate(rows, start=2):
        raw0 = get_col(r, "document_create_date")
        raw1 = get_col(r, "document_create_date.1")
        d0 = parsed_dates["document_create_date"][i - 2]
        d1 = parsed_dates["document_create_date.1"][i - 2]
        dp = parsed_dates["posting_date"][i - 2]
        if (d0 is None) != (d1 is None):
            dcd_null_mismatch += 1
        if raw0 == raw1:
            dcd_raw_equal += 1
        else:
            dcd_raw_diff += 1
            if len(dcd_diff_examples) < 15:
                dcd_diff_examples.append(
                    {
                        "line": i,
                        "business_code": get_col(r, "business_code"),
                        "document_type": get_col(r, "document type"),
                        "posting_date": get_col(r, "posting_date"),
                        "document_create_date": raw0,
                        "document_create_date.1": raw1,
                        "baseline_create_date": get_col(r, "baseline_create_date"),
                        "isOpen": get_col(r, "isOpen"),
                    }
                )
        if d0 is not None and d1 is not None:
            delta = (d1 - d0).days
            dcd_date_diff_days[delta] += 1
            if delta != 0:
                dcd_diff_by_biz[get_col(r, "business_code")] += 1
                dcd_diff_by_doctype[get_col(r, "document type")] += 1
                dcd_diff_by_isopen[get_col(r, "isOpen")] += 1
        if dp is not None and d0 is not None and d1 is not None:
            eq0 = d0 == dp
            eq1 = d1 == dp
            if eq0 and eq1:
                dcd_vs_posting_equal["both_eq_post"] += 1
            elif eq0:
                dcd_vs_posting_equal["dcd0_eq_post"] += 1
            elif eq1:
                dcd_vs_posting_equal["dcd1_eq_post"] += 1
            else:
                dcd_vs_posting_equal["neither_eq_post"] += 1

    # Also compare all rows by business_code for diff rate
    biz_counts = Counter(get_col(r, "business_code") for r in rows)
    doctype_counts = Counter(get_col(r, "document type") for r in rows)
    isopen_counts = Counter(get_col(r, "isOpen") for r in rows)

    dcd_comparison = {
        "raw_string_equal_count": dcd_raw_equal,
        "raw_string_diff_count": dcd_raw_diff,
        "raw_string_diff_pct": round(dcd_raw_diff * 100.0 / n_rows, 4),
        "null_mismatch_count": dcd_null_mismatch,
        "parsed_date_diff_days_distribution": dict(sorted(dcd_date_diff_days.items())),
        "diff_rate_by_business_code": {
            biz: {
                "total": biz_counts[biz],
                "diff_count": dcd_diff_by_biz[biz],
                "diff_pct": round(dcd_diff_by_biz[biz] * 100.0 / biz_counts[biz], 4),
            }
            for biz in sorted(biz_counts)
        },
        "diff_rate_by_document_type": {
            dt_val: {
                "total": doctype_counts[dt_val],
                "diff_count": dcd_diff_by_doctype[dt_val],
                "diff_pct": round(dcd_diff_by_doctype[dt_val] * 100.0 / doctype_counts[dt_val], 4),
            }
            for dt_val in sorted(doctype_counts)
        },
        "diff_rate_by_isOpen": {
            io_val: {
                "total": isopen_counts[io_val],
                "diff_count": dcd_diff_by_isopen[io_val],
                "diff_pct": round(dcd_diff_by_isopen[io_val] * 100.0 / isopen_counts[io_val], 4),
            }
            for io_val in sorted(isopen_counts)
        },
        "equality_with_posting_date": dcd_vs_posting_equal,
        "sample_diffs": dcd_diff_examples,
    }

    # 5. Status matrix: isOpen x clear_date x document type
    status_matrix = Counter()
    status_examples: dict[str, list[dict[str, str]]] = defaultdict(list)
    for i, r in enumerate(rows, start=2):
        io = get_col(r, "isOpen")
        cd_present = "clear_present" if get_col(r, "clear_date").strip() != "" else "clear_missing"
        dtype = get_col(r, "document type")
        key = (io, cd_present, dtype)
        status_matrix[key] += 1
        s_key = f"isOpen={io}|{cd_present}|{dtype}"
        if len(status_examples[s_key]) < 5:
            status_examples[s_key].append({"line": str(i), **dict(zip(header, r))})

    # 6. total_open_amount deep investigation
    amounts_all: list[float] = []
    amounts_dec: list[Decimal] = []
    decimal_places_counter = Counter()
    invalid_amounts: list[tuple[int, str]] = []
    amounts_by_isopen: dict[str, list[float]] = defaultdict(list)
    amounts_by_clear: dict[str, list[float]] = defaultdict(list)
    amounts_by_currency: dict[str, list[float]] = defaultdict(list)
    amounts_by_doctype: dict[str, list[float]] = defaultdict(list)
    amounts_by_biz: dict[str, list[float]] = defaultdict(list)
    amounts_by_year: dict[str, list[float]] = defaultdict(list)
    range_crosstab: dict[str, Counter] = defaultdict(Counter)
    customer_amounts: dict[str, list[float]] = defaultdict(list)

    def amt_bucket(v: float) -> str:
        if v < 0:
            return "<0"
        if v == 0:
            return "0"
        if v < 100:
            return "(0, 100)"
        if v < 1000:
            return "[100, 1k)"
        if v < 10000:
            return "[1k, 10k)"
        if v < 50000:
            return "[10k, 50k)"
        if v < 100000:
            return "[50k, 100k)"
        return ">=100k"

    for i, r in enumerate(rows, start=2):
        raw_amt = get_col(r, "total_open_amount")
        try:
            dec = Decimal(raw_amt)
            fval = float(dec)
        except InvalidOperation:
            invalid_amounts.append((i, raw_amt))
            continue
        amounts_all.append(fval)
        amounts_dec.append(dec)
        exp = dec.as_tuple().exponent
        dp_cnt = -exp if isinstance(exp, int) and exp < 0 else 0
        decimal_places_counter[dp_cnt] += 1

        io = get_col(r, "isOpen")
        cd_flag = "present" if get_col(r, "clear_date").strip() != "" else "missing"
        curr = get_col(r, "invoice_currency")
        dtype = get_col(r, "document type")
        biz = get_col(r, "business_code")
        yr = get_col(r, "buisness_year")
        cust = get_col(r, "cust_number")

        amounts_by_isopen[io].append(fval)
        amounts_by_clear[cd_flag].append(fval)
        amounts_by_currency[curr].append(fval)
        amounts_by_doctype[dtype].append(fval)
        amounts_by_biz[biz].append(fval)
        amounts_by_year[yr].append(fval)
        range_crosstab[io][amt_bucket(fval)] += 1
        customer_amounts[cust].append(fval)

    # Top/bottom amount rows
    indexed_amts = sorted(
        [(float(get_col(r, "total_open_amount")), i, r) for i, r in enumerate(rows, start=2)],
        key=lambda x: x[0],
    )
    smallest_10 = [
        {
            "line": i,
            "total_open_amount": get_col(r, "total_open_amount"),
            "isOpen": get_col(r, "isOpen"),
            "clear_date": get_col(r, "clear_date"),
            "currency": get_col(r, "invoice_currency"),
            "document_type": get_col(r, "document type"),
            "cust_number": get_col(r, "cust_number"),
            "name_customer": get_col(r, "name_customer"),
        }
        for _, i, r in indexed_amts[:10]
    ]
    largest_10 = [
        {
            "line": i,
            "total_open_amount": get_col(r, "total_open_amount"),
            "isOpen": get_col(r, "isOpen"),
            "clear_date": get_col(r, "clear_date"),
            "currency": get_col(r, "invoice_currency"),
            "document_type": get_col(r, "document type"),
            "cust_number": get_col(r, "cust_number"),
            "name_customer": get_col(r, "name_customer"),
        }
        for _, i, r in indexed_amts[-10:][::-1]
    ]

    # Payment timing & correlations
    delays_due: list[int] = []
    delays_post: list[int] = []
    credit_terms_days: list[int] = []
    corr_amts_closed: list[float] = []
    corr_delays_due: list[float] = []
    corr_delays_post: list[float] = []
    corr_terms: list[float] = []

    post_vs_baseline_diff = Counter()
    clear_vs_post_neg = 0
    due_vs_base_neg = 0
    for i, r in enumerate(rows):
        d_post = parsed_dates["posting_date"][i]
        d_due = parsed_dates["due_in_date"][i]
        d_clear = parsed_dates["clear_date"][i]
        d_base = parsed_dates["baseline_create_date"][i]
        amt = float(get_col(r, "total_open_amount"))

        if d_post and d_base:
            post_vs_baseline_diff[(d_base - d_post).days] += 1
        if d_due and d_base:
            term = (d_due - d_base).days
            credit_terms_days.append(term)
            if term < 0:
                due_vs_base_neg += 1
        if d_clear and d_due:
            dd = (d_clear - d_due).days
            delays_due.append(dd)
            corr_amts_closed.append(amt)
            corr_delays_due.append(float(dd))
            if d_post:
                dp = (d_clear - d_post).days
                delays_post.append(dp)
                corr_delays_post.append(float(dp))
                if dp < 0:
                    clear_vs_post_neg += 1
            if d_due and d_base:
                corr_terms.append(float((d_due - d_base).days))

    def safe_corr(x: list[float], y: list[float]) -> float | None:
        if len(x) < 2 or len(x) != len(y):
            return None
        ax = np.asarray(x, dtype=np.float64)
        ay = np.asarray(y, dtype=np.float64)
        if np.std(ax) == 0 or np.std(ay) == 0:
            return None
        return round(float(np.corrcoef(ax, ay)[0, 1]), 6)

    # Correlations with total_open_amount
    all_isopen_num = [float(get_col(r, "isOpen")) for r in rows]
    all_year_num = [float(get_col(r, "buisness_year")) for r in rows]
    all_docid_num = [float(get_col(r, "doc_id")) for r in rows]
    all_terms_num = [
        float((parsed_dates["due_in_date"][i] - parsed_dates["baseline_create_date"][i]).days)
        for i in range(n_rows)
        if parsed_dates["due_in_date"][i] and parsed_dates["baseline_create_date"][i]
    ]
    all_amts_for_terms = [
        float(get_col(rows[i], "total_open_amount"))
        for i in range(n_rows)
        if parsed_dates["due_in_date"][i] and parsed_dates["baseline_create_date"][i]
    ]

    # 7. Customer identifier, normalization, and business_code analysis
    raw_custs = [get_col(r, "cust_number") for r in rows]
    cust_patterns = Counter()
    for c in raw_custs:
        if re.fullmatch(r"\d+", c):
            if c.startswith("0"):
                cust_patterns[f"digits_leading_zero_len{len(c)}"] += 1
            else:
                cust_patterns[f"digits_no_leading_zero_len{len(c)}"] += 1
        else:
            prefix = re.match(r"^[A-Za-z]+", c)
            cust_patterns[f"alphanum_prefix_{prefix.group(0) if prefix else 'other'}"] += 1

    # Normalize by stripping whitespace and leading zeros if purely numeric (or stripping leading zeros after alpha? let's check both)
    def norm_cust(c: str) -> str:
        s = c.strip()
        if s.isdigit():
            return s.lstrip("0") or "0"
        return s

    cust_raw_set = set(raw_custs)
    cust_norm_set = set(norm_cust(c) for c in raw_custs)
    norm_to_raw: dict[str, set[str]] = defaultdict(set)
    cust_to_names: dict[str, set[str]] = defaultdict(set)
    cust_norm_to_names: dict[str, set[str]] = defaultdict(set)
    name_to_custs: dict[str, set[str]] = defaultdict(set)
    cust_to_biz: dict[str, set[str]] = defaultdict(set)
    biz_to_curr: dict[str, Counter] = defaultdict(Counter)

    for r in rows:
        c = get_col(r, "cust_number")
        nc = norm_cust(c)
        nm = get_col(r, "name_customer")
        biz = get_col(r, "business_code")
        curr = get_col(r, "invoice_currency")
        norm_to_raw[nc].add(c)
        cust_to_names[c].add(nm)
        cust_norm_to_names[nc].add(nm)
        name_to_custs[nm.strip().lower()].add(nc)
        cust_to_biz[nc].add(biz)
        biz_to_curr[biz][curr] += 1

    leading_zero_collisions = {
        nc: sorted(raws) for nc, raws in norm_to_raw.items() if len(raws) > 1
    }
    multi_name_custs = {
        c: sorted(nms) for c, nms in cust_to_names.items() if len(nms) > 1
    }
    multi_biz_custs = {
        c: sorted(bizs) for c, bizs in cust_to_biz.items() if len(bizs) > 1
    }

    # Customer record count distribution
    cust_rec_counts = list(Counter(norm_cust(c) for c in raw_custs).values())
    top_customers = Counter(norm_cust(c) for c in raw_custs).most_common(15)
    top_cust_details = []
    for nc, cnt in top_customers:
        sample_names = sorted(cust_norm_to_names[nc])[:5]
        amts = [
            float(get_col(r, "total_open_amount"))
            for r in rows
            if norm_cust(get_col(r, "cust_number")) == nc
        ]
        top_cust_details.append(
            {
                "cust_number_norm": nc,
                "raw_variants": sorted(norm_to_raw[nc]),
                "record_count": cnt,
                "name_count": len(cust_norm_to_names[nc]),
                "sample_names": sample_names,
                "mean_amount": round(float(np.mean(amts)), 2),
                "median_amount": round(float(np.median(amts)), 2),
            }
        )

    # 8. Payment terms vs due_in_date - baseline_create_date
    term_vs_days: dict[str, Counter] = defaultdict(Counter)
    for i, r in enumerate(rows):
        pt = get_col(r, "cust_payment_terms")
        d_due = parsed_dates["due_in_date"][i]
        d_base = parsed_dates["baseline_create_date"][i]
        if d_due and d_base:
            term_vs_days[pt][(d_due - d_base).days] += 1
    top_terms_summary = {
        pt: {"total": sum(c.values()), "top_days_diff": c.most_common(5)}
        for pt, c in sorted(term_vs_days.items(), key=lambda x: -sum(x[1].values()))[:20]
    }

    # 9. Payment timing thresholds (for cleared invoices)
    delays_due_arr = np.asarray(delays_due, dtype=np.int64)
    delays_post_arr = np.asarray(delays_post, dtype=np.int64)
    timing_summary = {
        "cleared_count": len(delays_due),
        "delay_from_due_days": numeric_stats([float(x) for x in delays_due]),
        "early_lt_0_count": int(np.sum(delays_due_arr < 0)),
        "ontime_eq_0_count": int(np.sum(delays_due_arr == 0)),
        "late_gt_0_count": int(np.sum(delays_due_arr > 0)),
        "paid_within_7d_after_due": int(np.sum(delays_due_arr <= 7)),
        "paid_within_30d_after_due": int(np.sum(delays_due_arr <= 30)),
        "paid_within_60d_after_due": int(np.sum(delays_due_arr <= 60)),
        "time_to_clear_from_posting_days": numeric_stats([float(x) for x in delays_post]),
        "clear_before_posting_count": clear_vs_post_neg,
        "clear_within_7d_of_posting": int(np.sum(delays_post_arr <= 7)),
        "clear_within_30d_of_posting": int(np.sum(delays_post_arr <= 30)),
        "clear_within_60d_of_posting": int(np.sum(delays_post_arr <= 60)),
        "credit_term_days_due_minus_baseline": numeric_stats([float(x) for x in credit_terms_days]),
        "due_before_baseline_count": due_vs_base_neg,
    }

    # 10. Open vs closed posting_date overlap and chronological split check
    open_post_ym = Counter(
        f"{d.year:04d}-{d.month:02d}"
        for d, r in zip(parsed_dates["posting_date"], rows)
        if d is not None and get_col(r, "isOpen") == "1"
    )
    closed_post_ym = Counter(
        f"{d.year:04d}-{d.month:02d}"
        for d, r in zip(parsed_dates["posting_date"], rows)
        if d is not None and get_col(r, "isOpen") == "0"
    )

    # Check if customer history exists for open rows (using prior cleared invoices)
    open_custs = set(
        norm_cust(get_col(r, "cust_number"))
        for r in rows
        if get_col(r, "isOpen") == "1"
    )
    closed_custs = set(
        norm_cust(get_col(r, "cust_number"))
        for r in rows
        if get_col(r, "isOpen") == "0"
    )
    open_rows_with_prior_cust = sum(
        1 for r in rows if get_col(r, "isOpen") == "1" and norm_cust(get_col(r, "cust_number")) in closed_custs
    )

    # Exact duplicate rows across open vs closed
    exact_dup_by_isopen = Counter(get_col(list(k), "isOpen") for k in exact_dup_groups)

    summary = {
        "file_metadata": {
            "path": str(DATASET_PATH),
            "size_bytes": len(raw_bytes),
            "sha256": sha256,
            "md5": md5,
            "row_count": n_rows,
            "column_count": n_cols,
            "columns": header,
            "row_lengths": dict(row_lengths),
        },
        "column_profiles": col_profiles,
        "duplicates_and_identifiers": {
            "exact_duplicate_row_groups": len(exact_dup_groups),
            "exact_duplicate_extra_rows": exact_dup_extra_rows,
            "exact_duplicate_total_rows_involved": exact_dup_total_rows_involved,
            "exact_duplicate_groups_by_isOpen": dict(exact_dup_by_isopen),
            "exact_duplicate_examples": exact_dup_examples[:5],
            "doc_id_unique": len(doc_id_counts),
            "doc_id_duplicate_groups": len(dup_doc_ids),
            "doc_id_duplicate_extra_rows": sum(v - 1 for v in dup_doc_ids.values()),
            "doc_id_dup_groups_all_exact_row_clones": dup_doc_id_exact_match,
            "doc_id_dup_groups_with_column_differences": dup_doc_id_diff_cols,
            "invoice_id_non_empty": sum(inv_id_counts.values()),
            "invoice_id_unique": len(inv_id_counts),
            "invoice_id_duplicate_groups": len(dup_inv_ids),
            "invoice_id_duplicate_extra_rows": sum(v - 1 for v in dup_inv_ids.values()),
            "doc_id_vs_invoice_id": doc_vs_inv,
            "composite_key_same_amt_diff_doc_count": len(composite_dups_diff_doc),
            "composite_key_same_amt_diff_doc_examples": composite_dups_diff_doc[:10],
            "same_biz_cust_post_due_diff_amt_groups": same_cust_dates_diff_amt_count,
        },
        "customer_and_business_analysis": {
            "business_codes": dict(biz_counts),
            "business_code_to_currencies": {k: dict(v) for k, v in biz_to_curr.items()},
            "document_types": dict(doctype_counts),
            "isOpen_counts": dict(isopen_counts),
            "buisness_year_counts": dict(Counter(get_col(r, "buisness_year") for r in rows)),
            "cust_number_raw_unique": len(cust_raw_set),
            "cust_number_norm_unique": len(cust_norm_set),
            "cust_number_format_patterns": dict(cust_patterns),
            "leading_zero_collisions_count": len(leading_zero_collisions),
            "leading_zero_collisions_examples": dict(list(leading_zero_collisions.items())[:15]),
            "customers_with_multiple_names_count": len(multi_name_custs),
            "customers_with_multiple_names_examples": dict(list(multi_name_custs.items())[:10]),
            "customers_with_multiple_business_codes_count": len(multi_biz_custs),
            "customers_with_multiple_business_codes_examples": dict(list(multi_biz_custs.items())[:10]),
            "records_per_norm_customer": numeric_stats([float(x) for x in cust_rec_counts]),
            "top_15_customers": top_cust_details,
            "top_20_payment_terms_vs_due_minus_baseline": top_terms_summary,
        },
        "date_profiles": date_profiles,
        "document_create_date_comparison": dcd_comparison,
        "status_matrix": {
            f"isOpen={k[0]}|{k[1]}|{k[2]}": {
                "count": v,
                "examples": status_examples[f"isOpen={k[0]}|{k[1]}|{k[2]}"],
            }
            for k, v in sorted(status_matrix.items())
        },
        "total_open_amount_analysis": {
            "invalid_count": len(invalid_amounts),
            "decimal_places_distribution": dict(sorted(decimal_places_counter.items())),
            "overall": numeric_stats(amounts_all),
            "by_isOpen": {k: numeric_stats(v) for k, v in sorted(amounts_by_isopen.items())},
            "by_clear_date_availability": {k: numeric_stats(v) for k, v in sorted(amounts_by_clear.items())},
            "by_currency": {k: numeric_stats(v) for k, v in sorted(amounts_by_currency.items())},
            "by_document_type": {k: numeric_stats(v) for k, v in sorted(amounts_by_doctype.items())},
            "by_business_code": {k: numeric_stats(v) for k, v in sorted(amounts_by_biz.items())},
            "by_buisness_year": {k: numeric_stats(v) for k, v in sorted(amounts_by_year.items())},
            "range_crosstab_by_isOpen": {k: dict(v) for k, v in sorted(range_crosstab.items())},
            "smallest_10": smallest_10,
            "largest_10": largest_10,
            "correlations_with_total_open_amount": {
                "isOpen": safe_corr(amounts_all, all_isopen_num),
                "buisness_year": safe_corr(amounts_all, all_year_num),
                "doc_id": safe_corr(amounts_all, all_docid_num),
                "credit_term_days": safe_corr(all_amts_for_terms, all_terms_num),
                "payment_delay_due_days_closed": safe_corr(corr_amts_closed, corr_delays_due),
                "time_to_clear_posting_days_closed": safe_corr(corr_amts_closed, corr_delays_post),
            },
        },
        "forecasting_and_temporal_readiness": {
            "timing_summary": timing_summary,
            "posting_vs_baseline_diff_top10": post_vs_baseline_diff.most_common(10),
            "posting_ym_isOpen_0": dict(sorted(closed_post_ym.items())),
            "posting_ym_isOpen_1": dict(sorted(open_post_ym.items())),
            "open_unique_norm_customers": len(open_custs),
            "closed_unique_norm_customers": len(closed_custs),
            "open_customers_with_closed_history": len(open_custs & closed_custs),
            "open_rows_with_closed_customer_history": open_rows_with_prior_cust,
            "open_rows_total": isopen_counts.get("1", 0),
        },
    }

    OUTPUT_JSON_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Wrote profiling summary to {OUTPUT_JSON_PATH}")
    print(f"Rows: {n_rows}, Cols: {n_cols}")
    print(f"Exact dup extra rows: {exact_dup_extra_rows}, DocID dup extra rows: {sum(v - 1 for v in dup_doc_ids.values())}")
    print(f"DocID dup groups with diff cols: {len(dup_doc_id_diff_cols)}")
    print(f"Status matrix keys: {[(k, v) for k, v in sorted(status_matrix.items())]}")
    print(f"document_create_date raw diffs: {dcd_raw_diff} ({round(dcd_raw_diff*100/n_rows, 2)}%)")


if __name__ == "__main__":
    main()
