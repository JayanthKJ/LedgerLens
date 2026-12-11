"""Run Phase 2.1 + 2.1.1 + 2.1.2 forecasting evaluation on HighRadius CSV.

Preserves all Phase 2.1 and Phase 2.1.1 results while adding Phase 2.1.2
invoice-snapshot independence diagnostics, per-snapshot breakdowns, history-volume
breakdowns, and invoice-level clustered bootstrap 95% confidence intervals.
Never modifies the raw dataset.
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.forecasting import (  # noqa: E402
    CensoringAwareCustomerClearanceBaseline,
    CustomerHistoricalMedianDelayBaseline,
    DEFAULT_HIGHRADIUS_FOLDS,
    DEFAULT_SNAPSHOT_DATES,
    DelayedEntryCustomerClearanceBaseline,
    DueDateBaseline,
    EmpiricalBayesDelayBaseline,
    HistoricalCustomerClearanceBaseline,
    HistoricalPortfolioClearanceRateBaseline,
    OutstandingInvoiceAgingBaseline,
    PortfolioMedianDelayBaseline,
    prepare_highradius_dataset,
    run_portfolio_snapshot_backtest,
    run_rolling_origin_backtest,
)

OUTPUT_DIR = Path(__file__).resolve().parent
OBSERVATION_CUTOFF = date(2020, 5, 22)


def _fmt_ci(ci_obj) -> str:
    if ci_obj.pointEstimate is None:
        return "N/A"
    return f"{ci_obj.pointEstimate:.4f} [{ci_obj.ciLower95:.4f}, {ci_obj.ciUpper95:.4f}]"


def main() -> None:
    prepared = prepare_highradius_dataset("sample_data/dataset.csv")

    # 1. Phase 2.1 preserved invoice-level rolling-origin backtest
    delay_factories = [
        DueDateBaseline,
        PortfolioMedianDelayBaseline,
        CustomerHistoricalMedianDelayBaseline,
        EmpiricalBayesDelayBaseline,
    ]
    rv_report = run_rolling_origin_backtest(
        prepared.rv_records,
        delay_factories,
        folds=DEFAULT_HIGHRADIUS_FOLDS,
        horizons=(7, 30, 60),
        observation_cutoff=OBSERVATION_CUTOFF,
    )
    all_report = run_rolling_origin_backtest(
        prepared.all_records,
        delay_factories,
        folds=DEFAULT_HIGHRADIUS_FOLDS,
        horizons=(7, 30, 60),
        observation_cutoff=OBSERVATION_CUTOFF,
    )

    # 2. Phase 2.1.1 + 2.1.2 + 2.1.3 + 2.1.4 portfolio-level snapshot backtest
    snapshot_factories = [
        HistoricalPortfolioClearanceRateBaseline,
        OutstandingInvoiceAgingBaseline,
        HistoricalCustomerClearanceBaseline,
        CensoringAwareCustomerClearanceBaseline,
        DelayedEntryCustomerClearanceBaseline,
    ]
    snapshot_report = run_portfolio_snapshot_backtest(
        prepared.rv_records,
        snapshot_factories,
        snapshot_dates=DEFAULT_SNAPSHOT_DATES,
        horizons=(7, 30, 60),
        observation_cutoff=OBSERVATION_CUTOFF,
        min_label_coverage=0.95,
        num_calibration_bins=10,
        bootstrap_iterations=1000,
        bootstrap_seed=42,
    )

    payload = {
        "preparation_summary": prepared.summary.model_dump(mode="json"),
        "observation_cutoff": OBSERVATION_CUTOFF.isoformat(),
        "rv_primary_backtest": rv_report.model_dump(mode="json"),
        "rv_plus_x2_sensitivity_overall": {
            name: summary.overall.model_dump(mode="json")
            for name, summary in all_report.models.items()
        },
        "portfolio_snapshot_backtest": snapshot_report.model_dump(mode="json"),
    }

    json_path = OUTPUT_DIR / "baseline_eval_report.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# Phase 2.1 - 2.1.4 Baseline Backtest Summary",
        "",
        f"- **Dataset:** `{prepared.summary.sourcePath}` (SHA-256: `{prepared.summary.sha256}`)",
        f"- **Raw rows -> Deduplicated:** `{prepared.summary.rawRowCount}` -> `{prepared.summary.deduplicatedRowCount}` (`{prepared.summary.rvRecordCount}` RV, `{prepared.summary.x2RecordCount}` X2)",
        f"- **RV Cleared / Open:** `{prepared.summary.clearedRvCount}` cleared / `{prepared.summary.openRvCount}` open (excluded from unlabelled denominators)",
        "- **Portfolio model roles:**",
        "  - `historical_portfolio_clearance_rate`: scoped portfolio base rate",
        "  - `outstanding_invoice_aging_baseline`: invoice-aging fallback (used for cold-start / below-minimum customer history)",
        "  - `historical_customer_clearance_baseline`: legacy Phase 2.1.1 cleared-only customer estimator (preserved for comparison)",
        "  - `censoring_aware_customer_clearance_baseline`: Phase 2.1.3 censoring-aware KM estimator (assumes common entry, preserved for comparison)",
        "  - `delayed_entry_customer_clearance_baseline`: Phase 2.1.4 left-truncated delayed-entry KM estimator (`entryTime = postingDate - dueDate <= t <= exitTime`, `min_customer_cleared=3`, `min_risk_at_cutoff=2`, `shrinkage_k=5.0`)",
        "",
        "## 1. Phase 2.1 Invoice-Level Rolling-Origin Backtest (Preserved)",
        "",
        "> **Probability Semantics Note:** The 7d/30d/60d probability metrics below exclude all `9,681` open records with unknown clearing dates and therefore measure `P(cleared <= dueDate + H | eventually cleared)` (**conditional on eventual clearing**), not unconditional collection probability.",
        "",
        "| Model | N | MAE (d) | RMSE (d) | MedAE (d) | Pinball q10 | Pinball q50 | Pinball q90 | Cond. 7d Brier | Cond. 7d AUC | Cond. 30d Brier | Cond. 30d AUC |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, summary in rv_report.models.items():
        o = summary.overall
        h7 = o.horizonMetrics[7]
        h30 = o.horizonMetrics[30]
        lines.append(
            f"| `{name}` | {o.count} | {o.mae:.3f} | {o.rmse:.3f} | {o.medae:.3f} | "
            f"{o.pinballQ10:.3f} | {o.pinballQ50:.3f} | {o.pinballQ90:.3f} | "
            f"{h7.brierScore:.4f} | {h7.rocAuc:.4f} | {h30.brierScore:.4f} | {h30.rocAuc:.4f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Phase 2.1.1 Portfolio-Level Snapshot Backtest (Valid Snapshots Pooled)",
            "",
            "> **Probability Semantics:** Measures `P(actualClearDate <= T0 + H | outstanding at T0)` across historical snapshots with `T0 + H <= 2020-05-22` and `>= 95%` label coverage (`2019-06-30`, `2019-08-31`, `2019-10-31`, `2019-12-31`, `2020-01-31`, `2020-02-26`). Snapshots `2020-02-27`, `2020-03-31`, and `2020-04-30` are marked `insufficiently_observed`. Because pre-Feb-27 rows belong to the cleared partition, this reflects timing within the pre-split cleared cohort rather than unconditional credit-default risk.",
            "",
            "| Model | Horizon | Valid N | Observed Rate | Actual Cleared | Predicted Cleared | Count Error | Brier | LogLoss | ROC-AUC | ECE |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for name, s_summary in snapshot_report.models.items():
        for h in (7, 30, 60):
            p = s_summary.pooledValidByHorizon[h]
            auc_str = f"{p.rocAuc:.4f}" if p.rocAuc is not None else "N/A"
            lines.append(
                f"| `{name}` | {h}d | {p.validLabelCount} | {p.observedClearanceRate:.4f} | "
                f"{p.actualClearedCount} | {p.predictedExpectedClearedCount:.1f} | "
                f"{p.collectionCountError:+.1f} | {p.brierScore:.4f} | {p.logLoss:.4f} | "
                f"{auc_str} | {p.expectedCalibrationError:.4f} |"
            )

    # 3. Phase 2.1.2 Invoice Independence & Clustered Bootstrap 95% CIs
    indep = snapshot_report.independenceSummaryByHorizon[7]
    lines.extend(
        [
            "",
            "## 3. Phase 2.1.2 Invoice-Snapshot Independence & Clustered Bootstrap 95% CIs",
            "",
            f"- **Total valid observations:** `{indep.totalObservations}` across `6` snapshots",
            f"- **Unique invoices:** `{indep.uniqueInvoiceCount}` (`{indep.multiSnapshotInvoiceCount}` appear in >=2 snapshots; `{indep.repeatedObservationCount}` repeated observations; distribution `{indep.observationsPerInvoiceDistribution}`)",
            f"- **Unique scoped customers:** `{indep.uniqueScopedCustomerCount}`",
            "- **Bootstrap methodology:** `1,000` cluster bootstrap replicates (`seed = 42`) resampling unique `sourceDocumentId` clusters with replacement and retaining all snapshot observations per sampled invoice.",
            "",
            "| Model | Horizon | Brier (95% CI) | ROC-AUC (95% CI) | ECE (95% CI) |",
            "|---|---:|---|---|---|",
        ]
    )
    for name, s_summary in snapshot_report.models.items():
        for h in (7, 30, 60):
            ci = s_summary.clusteredBootstrapCIs[h]
            lines.append(
                f"| `{name}` | {h}d | {_fmt_ci(ci.brierScore)} | {_fmt_ci(ci.rocAuc)} | {_fmt_ci(ci.expectedCalibrationError)} |"
            )

    # 4. Per-Snapshot Metrics (H=7d, 30d, 60d)
    lines.extend(
        [
            "",
            "## 4. Per-Snapshot Performance (Valid Snapshots)",
            "",
            "| Snapshot T0 | Horizon | N | Obs Rate | Model | Pred Rate | Brier | LogLoss | AUC | ECE |",
            "|---|---:|---:|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    valid_dates = [
        c.snapshotDate
        for c in next(iter(snapshot_report.models.values())).bySnapshotHorizon
        if c.horizonDays == 7 and c.status == "valid"
    ]
    for t0 in valid_dates:
        for h in (7, 30, 60):
            for name, s_summary in snapshot_report.models.items():
                cell = next(
                    c
                    for c in s_summary.bySnapshotHorizon
                    if c.snapshotDate == t0 and c.horizonDays == h
                )
                auc_s = f"{cell.rocAuc:.4f}" if cell.rocAuc is not None else "N/A"
                lines.append(
                    f"| `{t0.isoformat()}` | {h}d | {cell.validLabelCount} | {cell.observedClearanceRate:.4f} | "
                    f"`{name}` | {cell.predictedClearanceRate:.4f} | {cell.brierScore:.4f} | "
                    f"{cell.logLoss:.4f} | {auc_s} | {cell.expectedCalibrationError:.4f} |"
                )

    # 5. History Volume Comparison (all horizons)
    lines.extend(
        [
            "",
            "## 5. Customer History Volume Comparison (Pooled Valid Snapshots)",
            "",
            "| Horizon | History Bucket | N | Obs Rate | Model | Pred Rate | Brier | LogLoss | AUC | ECE |",
            "|---:|---|---:|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    for h in (7, 30, 60):
        for bucket in ("0", "1-4", "5-19", "20+"):
            for name, s_summary in snapshot_report.models.items():
                b_cell = s_summary.pooledByHistoryVolume[bucket][h]
                auc_s = f"{b_cell.rocAuc:.4f}" if b_cell.rocAuc is not None else "N/A"
                lines.append(
                    f"| {h}d | `{bucket}` | {b_cell.validLabelCount} | {b_cell.observedClearanceRate:.4f} | "
                    f"`{name}` | {b_cell.predictedClearanceRate:.4f} | {b_cell.brierScore:.4f} | "
                    f"{b_cell.logLoss:.4f} | {auc_s} | {b_cell.expectedCalibrationError:.4f} |"
                )

    md_path = OUTPUT_DIR / "baseline_eval_summary.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Wrote {json_path}")
    print(f"Wrote {md_path}")
    for name, s_summary in snapshot_report.models.items():
        for h in (7, 30, 60):
            ci = s_summary.clusteredBootstrapCIs[h]
            print(
                f"[CI {name} H={h}d] Brier={_fmt_ci(ci.brierScore)} | "
                f"AUC={_fmt_ci(ci.rocAuc)} | ECE={_fmt_ci(ci.expectedCalibrationError)}"
            )


if __name__ == "__main__":
    main()
