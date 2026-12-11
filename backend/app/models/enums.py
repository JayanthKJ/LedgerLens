"""Shared controlled enum/status constants matching DATA_SCHEMA.md & Phase 2.3 ledger."""

from __future__ import annotations

DOCUMENT_TYPES: tuple[str, ...] = (
    "purchase_order",
    "invoice",
    "grn",
    "bank_statement",
    "delivery_note",
    "payment_receipt",
    "credit_note",
    "debit_note",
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

PAYMENT_EVENT_ROLES: tuple[str, ...] = (
    "bank_settlement",
    "receipt_evidence",
    "reversal_or_refund",
    "duplicate_ignored",
)

PAYMENT_METHODS: tuple[str, ...] = (
    "ach",
    "wire",
    "neft",
    "rtgs",
    "imps",
    "check",
    "card",
    "cash",
    "other",
    "unknown",
)

PAYMENT_VERIFICATION_STATUSES: tuple[str, ...] = (
    "extracted",
    "needs_review",
    "pending_review",
    "verified",
    "confirmed",
    "rejected",
)

PAYMENT_EVIDENCE_TYPES: tuple[str, ...] = (
    "payment_receipt",
    "bank_statement_row",
    "remittance_advice",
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
    "reversed",
)

ALLOCATION_METHODS: tuple[str, ...] = (
    "exact_reference",
    "manual_review",
    "fuzzy_matched",
    "remittance_advice",
)

VERIFICATION_DECISIONS: tuple[str, ...] = (
    "approved",
    "rejected",
    "reversed",
)

ADJUSTMENT_TYPES: tuple[str, ...] = (
    "credit_note",
    "debit_note",
    "write_off",
    "fee_waiver",
    "fx_rounding",
    "recovery_adjustment",
)

INVOICE_STATUSES: tuple[str, ...] = (
    "issued",
    "partially_paid",
    "paid",
    "overpaid",
    "disputed",
    "written_off",
    "partially_recovered",
    "cancelled",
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

FORECAST_SCENARIOS: tuple[str, ...] = (
    "conservative",
    "expected",
    "optimistic",
)

FORECAST_GRANULARITIES: tuple[str, ...] = (
    "daily",
    "weekly",
    "monthly",
)

FORECAST_DATA_SUFFICIENCY_LEVELS: tuple[str, ...] = (
    "sufficient_customer_history",
    "sufficient_portfolio_history",
    "insufficient_history",
)

FORECAST_EVALUATION_STATUSES: tuple[str, ...] = (
    "evaluated",
    "insufficiently_observed",
    "insufficient_history",
)


def sql_in_clause(column_name: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column_name} IN ({quoted})"
