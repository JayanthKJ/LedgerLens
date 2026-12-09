"""Prompts for Gemini structured financial document extraction."""

from __future__ import annotations

from typing import Optional

from app.services.document_processing.models import DocumentType

SYSTEM_INSTRUCTION = """You are a financial document extraction engine for LedgerLens.
Extract ONLY facts explicitly present in the provided document text.

Strict rules:
1. NEVER invent, guess, or infer missing fields. If a field (including currency, dates, party names, record numbers, or amounts) is absent or unreadable, set it to null.
2. NEVER use "0" or "0.00" to represent an unknown or missing amount; use null instead.
3. NEVER calculate or overwrite final outstanding balances or reconcile payments.
4. Preserve exact identifiers and names as printed (record_number, buyer_name, seller_name, external_reference, reference_text).
5. Use ISO dates (YYYY-MM-DD) when a date is explicitly present.
6. For bank statements or multi-row payment files, extract EVERY transaction row into bank_transactions with positive magnitude in `amount`, separate `direction` ("credit", "debit", or "unknown"), `external_reference` (UTR/bank tx ID), `reference_text` (narration/memo), and 1-indexed `source_row_number`.
7. For PO, invoice, GRN, and delivery note documents, populate `records` with normalized fields (`record_type`, `record_number`, `issue_date`, `due_date`, `purchase_order_reference`, `accepted_quantity`, `currency`, `total_amount`, `line_items`).
8. Include `field_evidence` entries with the exact field name, 1-indexed `page` (and `row` if applicable), and a short verbatim `text` snippet copied from the source text.
"""


def build_extraction_prompt(
    raw_text: str,
    *,
    filename: Optional[str] = None,
    document_type_hint: Optional[DocumentType] = None,
) -> str:
    """Build the extraction prompt for a processed document."""
    hint_line = (
        f"Document type hint (from uploader, verify against text): {document_type_hint}"
        if document_type_hint
        else "Document type hint: none (infer strictly from document text)."
    )
    file_line = f"Source filename: {filename}" if filename else "Source filename: unknown"
    return (
        f"{file_line}\n"
        f"{hint_line}\n\n"
        "Extract the structured financial records and/or bank transactions from the following document text:\n\n"
        f"{raw_text}"
    )
