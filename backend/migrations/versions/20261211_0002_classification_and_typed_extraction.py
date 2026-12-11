"""Add classification metadata and type-specific extracted_data columns to document_extractions.

Revision ID: 20261211_0002
Revises: 20261210_0001
Create Date: 2026-12-11
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261211_0002"
down_revision: Union[str, Sequence[str], None] = "20261210_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb_type():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.add_column(
        "document_extractions",
        sa.Column("classification_confidence", sa.Numeric(precision=5, scale=4), nullable=True),
    )
    op.add_column(
        "document_extractions",
        sa.Column(
            "classification_evidence",
            _jsonb_type(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.add_column(
        "document_extractions",
        sa.Column(
            "candidate_types",
            _jsonb_type(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.add_column(
        "document_extractions",
        sa.Column("extracted_data", _jsonb_type(), nullable=True),
    )
    op.add_column(
        "document_extractions",
        sa.Column(
            "validation_errors",
            _jsonb_type(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.add_column(
        "document_extractions",
        sa.Column(
            "requires_review",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("document_extractions", "requires_review")
    op.drop_column("document_extractions", "validation_errors")
    op.drop_column("document_extractions", "extracted_data")
    op.drop_column("document_extractions", "candidate_types")
    op.drop_column("document_extractions", "classification_evidence")
    op.drop_column("document_extractions", "classification_confidence")

