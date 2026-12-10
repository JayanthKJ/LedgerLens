"""Shared controlled enum/status constants matching DATA_SCHEMA.md."""

from __future__ import annotations

DOCUMENT_TYPES: tuple[str, ...] = (
    "purchase_order",
    "invoice",
    "grn",
    "bank_statement",
    "delivery_note",
    "payment_receipt",
    "contract",
    "other",
)

PROCESSING_STATUSES: tuple[str, ...] = (
    "uploaded",
    "queued",
    "processing",
    "processed",
    "failed",
)

RECORD_TYPES: tuple[str, ...] = (
    "purchase_order",
    "invoice",
    "grn",
    "delivery_note",
)

EXTRACTION_STATUSES: tuple[str, ...] = (
    "extracted",
    "needs_review",
    "verified",
    "failed",
)

PAYMENT_DIRECTIONS: tuple[str, ...] = (
    "credit",
    "debit",
    "unknown",
)

LINK_RELATIONSHIP_TYPES: tuple[str, ...] = (
    "po_to_invoice",
    "po_to_grn",
    "invoice_to_delivery",
)

LINK_STATUSES: tuple[str, ...] = (
    "suggested",
    "pending_review",
    "confirmed",
    "rejected",
)

MATCH_STATUSES: tuple[str, ...] = (
    "pending_review",
    "confirmed",
    "rejected",
    "unmatched",
)

VERIFICATION_DECISIONS: tuple[str, ...] = (
    "approved",
    "rejected",
)

DISCREPANCY_TYPES: tuple[str, ...] = (
    "unmatched_payment",
    "missing_document",
    "amount_mismatch",
    "duplicate_document",
    "ambiguous_relationship",
    "over_allocation_attempt",
)

DISCREPANCY_SEVERITIES: tuple[str, ...] = (
    "low",
    "medium",
    "high",
)

DISCREPANCY_STATUSES: tuple[str, ...] = (
    "open",
    "resolved",
    "dismissed",
)


def sql_in_clause(column_name: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column_name} IN ({quoted})"
