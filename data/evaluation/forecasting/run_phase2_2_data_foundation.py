"""Reproducible Phase 2.2 validation script (HighRadius safe enrichment + synthetic event lab).

Does NOT modify sample_data/dataset.csv or Phase 2.1 evaluation outputs.
Writes machine-readable telemetry to data/evaluation/forecasting/phase2_2_validation_summary.json.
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
    DEFAULT_HIGHRADIUS_RELATIVE_PATH,
    HIGHRADIUS_OBSERVATION_CUTOFF,
    SyntheticGeneratorConfig,
    build_separated_forecasting_bundle,
    enrich_highradius_dataset,
    generate_synthetic_financial_dataset,
    summarize_synthetic_dataset,
)


def main() -> None:
    # 1. HighRadius safe enrichment (strictly OBSERVED + DERIVED timing/aging)
    enriched = enrich_highradius_dataset(
        DEFAULT_HIGHRADIUS_RELATIVE_PATH,
        snapshot_date=HIGHRADIUS_OBSERVATION_CUTOFF,
        deduplicate_exact_clones=True,
    )
    cleared_delays = [r.payment_delay_days for r in enriched.records if r.payment_delay_days is not None]
    cleared_ttp = [r.days_to_payment for r in enriched.records if r.days_to_payment is not None]
    ages = [r.invoice_age_at_snapshot for r in enriched.records if r.invoice_age_at_snapshot is not None]
    dpds = [r.days_past_due_at_snapshot for r in enriched.records if r.days_past_due_at_snapshot is not None]

    # 2. Deterministic synthetic event lab (strictly SYNTHETIC partition)
    synth_cfg = SyntheticGeneratorConfig(seed=20261211)
    synth_ds = generate_synthetic_financial_dataset(synth_cfg)
    synth_summary = summarize_synthetic_dataset(synth_ds)

    # 3. Separated forecasting bundle example on synthetic lab at intermediate cutoff
    bundle_cutoff = date(2026, 7, 31)
    bundle = build_separated_forecasting_bundle(
        synth_ds,
        as_of_date=bundle_cutoff,
        horizon_days=30,
        include_already_settled_invoices=False,
        allow_synthetic=True,
    )

    report = {
        "phase": "2.2",
        "highradius_enrichment": {
            "summary": enriched.summary.model_dump(mode="json"),
            "derived_ranges": {
                "payment_delay_days": {
                    "count": len(cleared_delays),
                    "min": min(cleared_delays),
                    "max": max(cleared_delays),
                },
                "days_to_payment": {
                    "count": len(cleared_ttp),
                    "min": min(cleared_ttp),
                    "max": max(cleared_ttp),
                },
                "invoice_age_at_snapshot": {
                    "count": len(ages),
                    "min": min(ages),
                    "max": max(ages),
                },
                "days_past_due_at_snapshot": {
                    "count": len(dpds),
                    "min": min(dpds),
                    "max": max(dpds),
                },
            },
        },
        "synthetic_event_lab": {
            "config": synth_cfg.model_dump(mode="json"),
            "summary": synth_summary.model_dump(mode="json"),
            "separated_forecasting_bundle_sample": {
                "as_of_date": bundle_cutoff.isoformat(),
                "horizon_days": 30,
                "open_input_count": len(bundle.inputs),
                "payment_amount_target_count": len(bundle.paymentAmountTargets),
                "payment_timing_target_count": len(bundle.paymentTimingTargets),
                "default_risk_target_count": len(bundle.defaultRiskTargets),
                "right_censored_timing_count": sum(
                    1 for t in bundle.paymentTimingTargets if t.isRightCensored
                ),
            },
        },
    }

    out_path = Path(__file__).resolve().parent / "phase2_2_validation_summary.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {out_path}")
    print(
        f"Enriched HighRadius rows={enriched.summary.enriched_row_count}, "
        f"cleared={enriched.summary.cleared_count}, "
        f"unclear={enriched.summary.unclear_or_censored_count}"
    )
    print(
        f"Synthetic lab: invoices={synth_summary.invoice_count}, "
        f"payments={synth_summary.payment_event_count}, "
        f"allocations={synth_summary.payment_allocation_count}, "
        f"adjustments={synth_summary.invoice_adjustment_count}, "
        f"status_events={synth_summary.status_history_count}"
    )


if __name__ == "__main__":
    main()
