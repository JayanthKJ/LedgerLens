"""Add Phase 2.4 cash-inflow forecasting runs, invoice snapshots, time buckets, and evaluations.

Revision ID: 20261211_0004
Revises: 20261211_0003
Create Date: 2026-12-11
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261211_0004"
down_revision: Union[str, Sequence[str], None] = "20261211_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONB_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "forecast_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("snapshot_as_of", sa.Date(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("scenario", sa.String(length=30), nullable=False),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column("model_version", sa.String(length=40), nullable=False),
        sa.Column("data_sufficiency", sa.String(length=40), nullable=False),
        sa.Column("uncertainty_calibrated", sa.Boolean(), nullable=False),
        sa.Column("eligible_invoice_count", sa.Integer(), nullable=False),
        sa.Column("excluded_invoice_count", sa.Integer(), nullable=False),
        sa.Column("currency_summaries", JSONB_TYPE, nullable=False),
        sa.Column("model_metadata", JSONB_TYPE, nullable=False),
        sa.Column("assumptions", JSONB_TYPE, nullable=False),
        sa.Column("limitations", JSONB_TYPE, nullable=False),
        sa.CheckConstraint("horizon_days >= 1 AND horizon_days <= 365", name=op.f("ck_forecast_runs_horizon_days_valid")),
        sa.CheckConstraint(
            "scenario IN ('conservative', 'expected', 'optimistic')",
            name=op.f("ck_forecast_runs_scenario_valid"),
        ),
        sa.CheckConstraint(
            "data_sufficiency IN ('sufficient_customer_history', 'sufficient_portfolio_history', 'insufficient_history')",
            name=op.f("ck_forecast_runs_data_sufficiency_valid"),
        ),
        sa.CheckConstraint("eligible_invoice_count >= 0", name=op.f("ck_forecast_runs_eligible_count_non_negative")),
        sa.CheckConstraint("excluded_invoice_count >= 0", name=op.f("ck_forecast_runs_excluded_count_non_negative")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forecast_runs")),
        sa.UniqueConstraint("idempotency_key", name="uq_forecast_runs_idempotency_key"),
    )
    op.create_index(op.f("ix_forecast_runs_idempotency_key"), "forecast_runs", ["idempotency_key"], unique=True)
    op.create_index(op.f("ix_forecast_runs_snapshot_as_of"), "forecast_runs", ["snapshot_as_of"], unique=False)
    op.create_index(op.f("ix_forecast_runs_generated_at"), "forecast_runs", ["generated_at"], unique=False)
    op.create_index(op.f("ix_forecast_runs_scenario"), "forecast_runs", ["scenario"], unique=False)

    op.create_table(
        "forecast_invoice_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("forecast_run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("invoice_record_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("invoice_number", sa.String(length=100), nullable=True),
        sa.Column("customer_party_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("customer_name", sa.String(length=255), nullable=False),
        sa.Column("snapshot_as_of", sa.Date(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=True),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("invoice_age_days", sa.Integer(), nullable=True),
        sa.Column("days_past_due", sa.Integer(), nullable=True),
        sa.Column("is_eligible", sa.Boolean(), nullable=False),
        sa.Column("exclusion_reason", sa.String(length=80), nullable=True),
        sa.Column("original_amount", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("net_collectible_amount", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("confirmed_paid", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("pending_payment", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("confirmed_outstanding", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("expected_collected_in_horizon", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("cumulative_probability_horizon", sa.Numeric(precision=7, scale=6), nullable=False),
        sa.Column("probability_source", sa.String(length=60), nullable=False),
        sa.Column("customer_prior_cleared_count", sa.Integer(), nullable=False),
        sa.Column("partial_payment_count", sa.Integer(), nullable=False),
        sa.Column("write_off_recovery_state", sa.String(length=40), nullable=False),
        sa.Column("adjustment_summary", JSONB_TYPE, nullable=False),
        sa.Column("feature_metadata", JSONB_TYPE, nullable=False),
        sa.CheckConstraint("confirmed_paid >= 0", name=op.f("ck_forecast_invoice_snapshots_confirmed_paid_non_negative")),
        sa.CheckConstraint("pending_payment >= 0", name=op.f("ck_forecast_invoice_snapshots_pending_payment_non_negative")),
        sa.CheckConstraint("confirmed_outstanding >= 0", name=op.f("ck_forecast_invoice_snapshots_confirmed_outstanding_non_negative")),
        sa.CheckConstraint("expected_collected_in_horizon >= 0", name=op.f("ck_forecast_invoice_snapshots_expected_inflow_non_negative")),
        sa.CheckConstraint(
            "cumulative_probability_horizon >= 0 AND cumulative_probability_horizon <= 1",
            name=op.f("ck_forecast_invoice_snapshots_probability_unit_interval"),
        ),
        sa.ForeignKeyConstraint(["forecast_run_id"], ["forecast_runs.id"], name=op.f("fk_forecast_invoice_snapshots_forecast_run_id_forecast_runs"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_record_id"], ["financial_records.id"], name=op.f("fk_forecast_invoice_snapshots_invoice_record_id_financial_records"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_party_id"], ["parties.id"], name=op.f("fk_forecast_invoice_snapshots_customer_party_id_parties"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forecast_invoice_snapshots")),
        sa.UniqueConstraint("forecast_run_id", "invoice_record_id", name="uq_forecast_snap_run_inv"),
    )
    op.create_index(op.f("ix_forecast_invoice_snapshots_forecast_run_id"), "forecast_invoice_snapshots", ["forecast_run_id"], unique=False)
    op.create_index(op.f("ix_forecast_invoice_snapshots_invoice_record_id"), "forecast_invoice_snapshots", ["invoice_record_id"], unique=False)
    op.create_index(op.f("ix_forecast_invoice_snapshots_customer_party_id"), "forecast_invoice_snapshots", ["customer_party_id"], unique=False)
    op.create_index(op.f("ix_forecast_invoice_snapshots_currency"), "forecast_invoice_snapshots", ["currency"], unique=False)
    op.create_index(op.f("ix_forecast_invoice_snapshots_is_eligible"), "forecast_invoice_snapshots", ["is_eligible"], unique=False)

    op.create_table(
        "forecast_time_buckets",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("forecast_run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("granularity", sa.String(length=20), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("bucket_start_date", sa.Date(), nullable=False),
        sa.Column("bucket_end_date", sa.Date(), nullable=False),
        sa.Column("bucket_label", sa.String(length=30), nullable=False),
        sa.Column("expected_inflow", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("cumulative_expected_inflow", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("invoice_count", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "granularity IN ('daily', 'weekly', 'monthly')",
            name=op.f("ck_forecast_time_buckets_granularity_valid"),
        ),
        sa.CheckConstraint("expected_inflow >= 0", name=op.f("ck_forecast_time_buckets_expected_inflow_non_negative")),
        sa.CheckConstraint("cumulative_expected_inflow >= 0", name=op.f("ck_forecast_time_buckets_cumulative_inflow_non_negative")),
        sa.CheckConstraint("invoice_count >= 0", name=op.f("ck_forecast_time_buckets_invoice_count_non_negative")),
        sa.ForeignKeyConstraint(["forecast_run_id"], ["forecast_runs.id"], name=op.f("fk_forecast_time_buckets_forecast_run_id_forecast_runs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forecast_time_buckets")),
        sa.UniqueConstraint("forecast_run_id", "granularity", "currency", "bucket_start_date", name="uq_forecast_bucket_run_gran_curr_start"),
    )
    op.create_index(op.f("ix_forecast_time_buckets_forecast_run_id"), "forecast_time_buckets", ["forecast_run_id"], unique=False)
    op.create_index(op.f("ix_forecast_time_buckets_granularity"), "forecast_time_buckets", ["granularity"], unique=False)
    op.create_index(op.f("ix_forecast_time_buckets_currency"), "forecast_time_buckets", ["currency"], unique=False)

    op.create_table(
        "forecast_evaluations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("forecast_run_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("cutoff_date", sa.Date(), nullable=False),
        sa.Column("observation_cutoff", sa.Date(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column("evaluation_status", sa.String(length=30), nullable=False),
        sa.Column("eligible_invoice_count", sa.Integer(), nullable=False),
        sa.Column("observed_settled_count", sa.Integer(), nullable=False),
        sa.Column("actual_collected_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("forecast_expected_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("cash_collection_error", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("mae", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("wape", sa.Numeric(precision=10, scale=6), nullable=True),
        sa.Column("brier_score", sa.Numeric(precision=10, scale=6), nullable=True),
        sa.Column("interval_coverage", sa.Numeric(precision=10, scale=6), nullable=True),
        sa.Column("metrics_detail", JSONB_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("horizon_days >= 1", name=op.f("ck_forecast_evaluations_horizon_days_positive")),
        sa.CheckConstraint(
            "evaluation_status IN ('evaluated', 'insufficiently_observed', 'insufficient_history')",
            name=op.f("ck_forecast_evaluations_evaluation_status_valid"),
        ),
        sa.CheckConstraint("eligible_invoice_count >= 0", name=op.f("ck_forecast_evaluations_eligible_count_non_negative")),
        sa.CheckConstraint("actual_collected_amount >= 0", name=op.f("ck_forecast_evaluations_actual_collected_non_negative")),
        sa.CheckConstraint("forecast_expected_amount >= 0", name=op.f("ck_forecast_evaluations_forecast_expected_non_negative")),
        sa.ForeignKeyConstraint(["forecast_run_id"], ["forecast_runs.id"], name=op.f("fk_forecast_evaluations_forecast_run_id_forecast_runs"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forecast_evaluations")),
    )
    op.create_index(op.f("ix_forecast_evaluations_forecast_run_id"), "forecast_evaluations", ["forecast_run_id"], unique=False)
    op.create_index(op.f("ix_forecast_evaluations_cutoff_date"), "forecast_evaluations", ["cutoff_date"], unique=False)
    op.create_index(op.f("ix_forecast_evaluations_horizon_days"), "forecast_evaluations", ["horizon_days"], unique=False)
    op.create_index(op.f("ix_forecast_evaluations_currency"), "forecast_evaluations", ["currency"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_forecast_evaluations_currency"), table_name="forecast_evaluations")
    op.drop_index(op.f("ix_forecast_evaluations_horizon_days"), table_name="forecast_evaluations")
    op.drop_index(op.f("ix_forecast_evaluations_cutoff_date"), table_name="forecast_evaluations")
    op.drop_index(op.f("ix_forecast_evaluations_forecast_run_id"), table_name="forecast_evaluations")
    op.drop_table("forecast_evaluations")

    op.drop_index(op.f("ix_forecast_time_buckets_currency"), table_name="forecast_time_buckets")
    op.drop_index(op.f("ix_forecast_time_buckets_granularity"), table_name="forecast_time_buckets")
    op.drop_index(op.f("ix_forecast_time_buckets_forecast_run_id"), table_name="forecast_time_buckets")
    op.drop_table("forecast_time_buckets")

    op.drop_index(op.f("ix_forecast_invoice_snapshots_is_eligible"), table_name="forecast_invoice_snapshots")
    op.drop_index(op.f("ix_forecast_invoice_snapshots_currency"), table_name="forecast_invoice_snapshots")
    op.drop_index(op.f("ix_forecast_invoice_snapshots_customer_party_id"), table_name="forecast_invoice_snapshots")
    op.drop_index(op.f("ix_forecast_invoice_snapshots_invoice_record_id"), table_name="forecast_invoice_snapshots")
    op.drop_index(op.f("ix_forecast_invoice_snapshots_forecast_run_id"), table_name="forecast_invoice_snapshots")
    op.drop_table("forecast_invoice_snapshots")

    op.drop_index(op.f("ix_forecast_runs_scenario"), table_name="forecast_runs")
    op.drop_index(op.f("ix_forecast_runs_generated_at"), table_name="forecast_runs")
    op.drop_index(op.f("ix_forecast_runs_snapshot_as_of"), table_name="forecast_runs")
    op.drop_index(op.f("ix_forecast_runs_idempotency_key"), table_name="forecast_runs")
    op.drop_table("forecast_runs")
