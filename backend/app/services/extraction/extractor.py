"""Structured extraction orchestration, Pydantic validation, and correction preservation."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import re
from typing import Any, Optional, Union
from uuid import UUID

from pydantic import ValidationError

from app.services.document_processing.models import DocumentType, ProcessedDocument

from .gemini_client import (
    GeminiConfig,
    GeminiExtractionError,
    GeminiStructuredClient,
    StructuredLLMClient,
)
from .prompts import SYSTEM_INSTRUCTION, build_extraction_prompt
from .schemas import (
    DocumentExtractionResult,
    ExtractionStatus,
    FieldEvidence,
    GeminiExtractionPayload,
    LineItem,
    NormalizedBankTransaction,
    NormalizedFinancialRecord,
)


def _normalize_search_text(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def _token_present_in_source(value: str, raw_text: str) -> bool:
    """Check whether an extracted identifier or numeric token appears in raw_text."""
    if not raw_text.strip():
        return True
    norm_source = _normalize_search_text(raw_text)
    norm_val = _normalize_search_text(value)
    if not norm_val:
        return True
    return norm_val in norm_source


def _decimal_token_present(value: Decimal, raw_text: str) -> bool:
    if not raw_text.strip():
        return True
    digits_only_source = re.sub(r"[,\s]", "", raw_text)
    candidates = {
        format(value, "f"),
        format(value.normalize(), "f"),
        str(int(value)) if value == value.to_integral_value() else format(value, "f"),
    }
    return any(cand in digits_only_source for cand in candidates)


def _convert_record(
    item: Any,
    *,
    document_id: Optional[UUID],
    source_file: Optional[str],
    raw_text: str,
) -> NormalizedFinancialRecord:
    warnings: list[str] = []
    evidence = [
        FieldEvidence(
            field=ev.field,
            page=ev.page,
            row=ev.row,
            text=ev.text,
        )
        for ev in item.field_evidence
    ]

    extraction_data: dict[str, Any] = {}
    for extra_key in (
        "purchase_order_reference",
        "accepted_quantity",
        "received_quantity",
        "delivery_note_reference",
    ):
        extra_val = getattr(item, extra_key, None)
        if extra_val is not None and str(extra_val).strip():
            extraction_data[extra_key] = str(extra_val).strip()

    line_items = [
        LineItem(
            description=li.description.strip(),
            quantity=li.quantity,
            unit_price=li.unit_price,
            line_total=li.line_total,
        )
        for li in item.line_items
    ]

    record = NormalizedFinancialRecord(
        document_id=document_id,
        source_file=source_file,
        record_type=item.record_type,
        record_number=item.record_number.strip() if item.record_number else None,
        buyer_name=item.buyer_name.strip() if item.buyer_name else None,
        seller_name=item.seller_name.strip() if item.seller_name else None,
        issue_date=item.issue_date,
        due_date=item.due_date,
        currency=item.currency,
        total_amount=item.total_amount,
        line_items=line_items,
        extraction_data=extraction_data,
        field_evidence=evidence,
        extraction_status="extracted",
    )

    if not record.record_number:
        warnings.append("Missing record_number in extracted document.")

    if record.record_type in {"purchase_order", "invoice"}:
        if record.currency is None:
            warnings.append("Currency is absent or unreadable; record requires review before reconciliation.")
        if record.total_amount is None:
            warnings.append("Total amount is absent or unreadable; record requires review.")
        elif record.total_amount <= Decimal("0.00"):
            warnings.append("Total amount is non-positive; verify against source document.")

    if record.record_number and not _token_present_in_source(record.record_number, raw_text):
        warnings.append(
            f"Extracted record_number '{record.record_number}' could not be verified in source text."
        )

    if record.total_amount is not None and not _decimal_token_present(record.total_amount, raw_text):
        warnings.append(
            f"Extracted total_amount '{record.total_amount}' could not be verified in source text."
        )

    if record.line_items and record.total_amount is not None:
        line_totals = [li.line_total for li in record.line_items if li.line_total is not None]
        if len(line_totals) == len(record.line_items):
            computed_sum = sum(line_totals, Decimal("0.00")).quantize(Decimal("0.01"))
            if computed_sum != record.total_amount:
                warnings.append(
                    f"Line item sum ({computed_sum}) differs from extracted total_amount ({record.total_amount})."
                )

    status: ExtractionStatus = "needs_review" if warnings else "extracted"
    return record.model_copy(
        update={
            "extraction_status": status,
            "validation_warnings": warnings,
        }
    )


def _convert_bank_transaction(
    tx: Any,
    *,
    document_id: Optional[UUID],
    source_file: Optional[str],
    raw_text: str,
    fallback_row_number: int,
) -> NormalizedBankTransaction:
    warnings: list[str] = []
    evidence = [
        FieldEvidence(
            field=ev.field,
            page=ev.page,
            row=ev.row or tx.source_row_number or fallback_row_number,
            text=ev.text,
        )
        for ev in tx.field_evidence
    ]

    normalized = NormalizedBankTransaction(
        document_id=document_id,
        source_file=source_file,
        external_reference=tx.external_reference.strip() if tx.external_reference else None,
        transaction_date=tx.transaction_date,
        amount=tx.amount,
        currency=tx.currency,
        direction=tx.direction,
        sender_name=tx.sender_name.strip() if tx.sender_name else None,
        receiver_name=tx.receiver_name.strip() if tx.receiver_name else None,
        reference_text=tx.reference_text.strip() if tx.reference_text else None,
        source_row_number=tx.source_row_number or fallback_row_number,
        field_evidence=evidence,
        extraction_status="extracted",
    )

    if normalized.currency is None:
        warnings.append("Transaction currency is absent or unreadable.")
    if normalized.amount is None or normalized.amount <= Decimal("0.00"):
        warnings.append("Transaction amount is absent, unreadable, or non-positive.")
    if normalized.external_reference and not _token_present_in_source(normalized.external_reference, raw_text):
        warnings.append(
            f"Extracted external_reference '{normalized.external_reference}' could not be verified in source text."
        )
    if normalized.amount is not None and not _decimal_token_present(normalized.amount, raw_text):
        warnings.append(
            f"Extracted transaction amount '{normalized.amount}' could not be verified in source text."
        )

    status: ExtractionStatus = "needs_review" if warnings else "extracted"
    return normalized.model_copy(
        update={
            "extraction_status": status,
            "validation_warnings": warnings,
        }
    )


def _strip_json_code_fences(raw: str) -> str:
    stripped = raw.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def validate_extraction_payload(
    raw_payload: Union[str, dict[str, Any]],
    *,
    document_id: Optional[UUID] = None,
    source_file: Optional[str] = None,
    raw_text: str = "",
    document_type_hint: Optional[DocumentType] = None,
    model_used: Optional[str] = None,
) -> DocumentExtractionResult:
    """Validate raw JSON/dict extraction output against LedgerLens Pydantic schemas."""
    try:
        if isinstance(raw_payload, str):
            parsed = GeminiExtractionPayload.model_validate_json(_strip_json_code_fences(raw_payload))
        else:
            parsed = GeminiExtractionPayload.model_validate(raw_payload)
    except (ValidationError, ValueError, json.JSONDecodeError) as exc:
        return DocumentExtractionResult(
            document_id=document_id,
            document_type=document_type_hint or "other",
            extraction_status="failed",
            raw_text=raw_text,
            error_code="VALIDATION_ERROR",
            error_message=f"Extracted payload failed schema validation: {exc}",
            retryable=True,
            model_used=model_used,
        )

    records: list[NormalizedFinancialRecord] = []
    transactions: list[NormalizedBankTransaction] = []
    all_warnings: list[str] = list(parsed.warnings)
    all_evidence: list[FieldEvidence] = []

    try:
        for rec in parsed.records:
            converted = _convert_record(
                rec,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
            records.append(converted)
            all_evidence.extend(converted.field_evidence)
            all_warnings.extend(converted.validation_warnings)

        for idx, tx in enumerate(parsed.bank_transactions, start=1):
            converted_tx = _convert_bank_transaction(
                tx,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
                fallback_row_number=idx,
            )
            transactions.append(converted_tx)
            all_evidence.extend(converted_tx.field_evidence)
            all_warnings.extend(converted_tx.validation_warnings)
    except ValueError as exc:
        return DocumentExtractionResult(
            document_id=document_id,
            document_type=parsed.document_type,
            extraction_status="failed",
            raw_text=raw_text,
            error_code="VALIDATION_ERROR",
            error_message=f"Extracted value normalization failed: {exc}",
            retryable=True,
            model_used=model_used,
        )

    if not records and not transactions:
        all_warnings.append("No financial records or bank transactions were extracted from the document.")

    has_review_items = (
        bool(all_warnings)
        or any(r.extraction_status == "needs_review" for r in records)
        or any(t.extraction_status == "needs_review" for t in transactions)
    )
    doc_status: ExtractionStatus = "needs_review" if has_review_items else "extracted"

    return DocumentExtractionResult(
        document_id=document_id,
        document_type=parsed.document_type,
        extraction_status=doc_status,
        records=records,
        bank_transactions=transactions,
        raw_text=raw_text,
        field_evidence=all_evidence,
        warnings=all_warnings,
        model_used=model_used,
    )


def extract_document_data(
    processed_doc: ProcessedDocument,
    *,
    document_type_hint: Optional[DocumentType] = None,
    llm_client: Optional[StructuredLLMClient] = None,
    gemini_config: Optional[GeminiConfig] = None,
) -> DocumentExtractionResult:
    """Run Gemini structured extraction over a ProcessedDocument and validate the result."""
    doc_type = document_type_hint or processed_doc.document_type_hint or "other"

    if processed_doc.processing_status == "failed" or not processed_doc.raw_text.strip():
        return DocumentExtractionResult(
            document_id=processed_doc.document_id,
            document_type=doc_type,
            extraction_status="failed",
            raw_text=processed_doc.raw_text,
            error_code=processed_doc.error_code or "PROCESSING_FAILED",
            error_message=processed_doc.error_message or "Document has no extracted text to parse.",
            retryable=False,
        )

    client: StructuredLLMClient = llm_client or GeminiStructuredClient(config=gemini_config)
    prompt = build_extraction_prompt(
        processed_doc.raw_text,
        filename=processed_doc.original_filename,
        document_type_hint=document_type_hint or processed_doc.document_type_hint,
    )

    try:
        raw_json = client.extract_structured(
            prompt=prompt,
            response_schema=GeminiExtractionPayload,
            system_instruction=SYSTEM_INSTRUCTION,
        )
    except GeminiExtractionError as exc:
        return DocumentExtractionResult(
            document_id=processed_doc.document_id,
            document_type=doc_type,
            extraction_status="failed",
            raw_text=processed_doc.raw_text,
            error_code=exc.code,
            error_message=str(exc),
            retryable=exc.retryable,
            model_used=getattr(client, "model_name", None),
        )
    except Exception:
        return DocumentExtractionResult(
            document_id=processed_doc.document_id,
            document_type=doc_type,
            extraction_status="failed",
            raw_text=processed_doc.raw_text,
            error_code="PROCESSING_FAILED",
            error_message="Unexpected error during structured extraction.",
            retryable=True,
            model_used=getattr(client, "model_name", None),
        )

    return validate_extraction_payload(
        raw_json,
        document_id=processed_doc.document_id,
        source_file=processed_doc.original_filename,
        raw_text=processed_doc.raw_text,
        document_type_hint=doc_type,
        model_used=getattr(client, "model_name", None),
    )


def apply_field_corrections(
    record: NormalizedFinancialRecord,
    corrections: dict[str, Any],
    *,
    reviewer_name: Optional[str] = None,
    notes: Optional[str] = None,
) -> NormalizedFinancialRecord:
    """Apply human corrections while preserving original AI extraction values and field_evidence."""
    updated_data = dict(record.extraction_data)

    # Snapshot original extraction only once so subsequent edits never lose baseline AI output.
    if "original_extraction" not in updated_data:
        updated_data["original_extraction"] = {
            "record_number": record.record_number,
            "buyer_name": record.buyer_name,
            "seller_name": record.seller_name,
            "issue_date": record.issue_date.isoformat() if record.issue_date else None,
            "due_date": record.due_date.isoformat() if record.due_date else None,
            "currency": record.currency,
            "total_amount": str(record.total_amount) if record.total_amount is not None else None,
            "field_evidence": [ev.model_dump(exclude_none=True) for ev in record.field_evidence],
        }

    top_level_allowed = {
        "record_number",
        "buyer_name",
        "seller_name",
        "issue_date",
        "due_date",
        "currency",
        "total_amount",
    }
    patch: dict[str, Any] = {}
    changed_fields: dict[str, dict[str, Any]] = {}

    for key, new_val in corrections.items():
        if key in top_level_allowed:
            old_val = getattr(record, key)
            patch[key] = new_val
            changed_fields[key] = {
                "before": str(old_val) if old_val is not None else None,
                "after": str(new_val) if new_val is not None else None,
            }
        else:
            old_val = updated_data.get(key)
            updated_data[key] = new_val
            changed_fields[key] = {
                "before": old_val,
                "after": new_val,
            }

    history = list(updated_data.get("corrections", []))
    history.append(
        {
            "corrected_at": datetime.now(timezone.utc).isoformat(),
            "reviewer_name": reviewer_name,
            "notes": notes,
            "changes": changed_fields,
        }
    )
    updated_data["corrections"] = history
    patch["extraction_data"] = updated_data
    patch["extraction_status"] = "verified"

    return NormalizedFinancialRecord.model_validate({**record.model_dump(), **patch})
