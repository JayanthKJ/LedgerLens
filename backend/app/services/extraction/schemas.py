"""Pydantic schemas for Gemini structured extraction and normalized financial records."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import re
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.services.document_processing.models import DocumentType

RecordType = Literal["purchase_order", "invoice", "grn", "delivery_note"]
ExtractionStatus = Literal["extracted", "needs_review", "verified", "failed"]
PaymentDirection = Literal["credit", "debit", "unknown"]

_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


def parse_decimal_value(value: Any) -> Optional[Decimal]:
    """Parse a numeric string or number into a quantized-safe Decimal without float rounding."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid decimal value.")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned or cleaned.lower() in {"null", "none", "n/a", "na", "-", "unknown"}:
            return None
        # Strip common currency symbols/prefixes and grouping commas.
        cleaned = re.sub(r"^(?:INR|USD|EUR|GBP|Rs\.?|₹|\$|€|£)\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = cleaned.replace(",", "").strip()
        if not cleaned:
            return None
        try:
            return Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid decimal value: {value!r}") from exc
    raise ValueError(f"Unsupported decimal input type: {type(value).__name__}")


def parse_money_value(value: Any) -> Optional[Decimal]:
    """Parse monetary amount and normalize to 2 decimal places."""
    dec = parse_decimal_value(value)
    if dec is None:
        return None
    return dec.quantize(Decimal("0.01"))


def parse_date_value(value: Any) -> Optional[date]:
    """Parse YYYY-MM-DD (or common ISO datetime prefix) into a date object."""
    if value is None:
        return None
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned or cleaned.lower() in {"null", "none", "n/a", "na", "-", "unknown"}:
            return None
        if len(cleaned) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}", cleaned):
            return date.fromisoformat(cleaned[:10])
    raise ValueError(f"Invalid ISO date value: {value!r}")


def normalize_currency_code(value: Any) -> Optional[str]:
    """Normalize a 3-letter currency code or return None when absent/unknown."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"Invalid currency type: {type(value).__name__}")
    cleaned = value.strip().upper()
    if not cleaned or cleaned in {"NULL", "NONE", "N/A", "NA", "UNKNOWN", "-"}:
        return None
    if cleaned in {"RS", "RS.", "₹"}:
        return "INR"
    if not _ISO_CURRENCY_RE.match(cleaned):
        raise ValueError(f"Currency must be a 3-letter ISO code, got {value!r}")
    return cleaned


class FieldEvidence(BaseModel):
    """Source locator and verbatim text snippet backing an extracted field."""

    field: str
    page: Optional[int] = Field(default=None, ge=1)
    row: Optional[int] = Field(default=None, ge=1)
    text: str
    region: Optional[dict[str, Any]] = None


class LineItem(BaseModel):
    """Normalized line item extracted from a PO, invoice, GRN, or delivery note."""

    description: str
    quantity: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    line_total: Optional[Decimal] = None

    @field_validator("quantity", mode="before")
    @classmethod
    def _parse_qty(cls, v: Any) -> Optional[Decimal]:
        return parse_decimal_value(v)

    @field_validator("unit_price", "line_total", mode="before")
    @classmethod
    def _parse_money(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)


class NormalizedFinancialRecord(BaseModel):
    """Canonical normalized business record matching DATA_SCHEMA.md financial_records."""

    record_id: Optional[UUID] = None
    document_id: Optional[UUID] = None
    source_file: Optional[str] = None
    record_type: RecordType
    record_number: Optional[str] = None
    buyer_name: Optional[str] = None
    seller_name: Optional[str] = None
    issue_date: Optional[date] = None
    due_date: Optional[date] = None
    currency: Optional[str] = None
    total_amount: Optional[Decimal] = None
    line_items: list[LineItem] = Field(default_factory=list)
    extraction_data: dict[str, Any] = Field(default_factory=dict)
    field_evidence: list[FieldEvidence] = Field(default_factory=list)
    extraction_status: ExtractionStatus = "extracted"
    validation_warnings: list[str] = Field(default_factory=list)

    @field_validator("currency", mode="before")
    @classmethod
    def _validate_currency(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)

    @field_validator("total_amount", mode="before")
    @classmethod
    def _validate_total(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)

    @field_validator("issue_date", "due_date", mode="before")
    @classmethod
    def _validate_dates(cls, v: Any) -> Optional[date]:
        return parse_date_value(v)

    @property
    def is_reconciliation_ready(self) -> bool:
        """Return True only when required financial fields (including currency) are known."""
        if self.extraction_status == "failed" or self.currency is None:
            return False
        if self.record_type == "invoice":
            return (
                bool(self.record_number)
                and self.total_amount is not None
                and self.total_amount > Decimal("0.00")
            )
        return True


class NormalizedBankTransaction(BaseModel):
    """Canonical normalized bank transaction matching DATA_SCHEMA.md bank_transactions."""

    payment_id: Optional[UUID] = None
    document_id: Optional[UUID] = None
    source_file: Optional[str] = None
    external_reference: Optional[str] = None
    transaction_date: Optional[date] = None
    amount: Optional[Decimal] = None
    currency: Optional[str] = None
    direction: PaymentDirection = "unknown"
    sender_name: Optional[str] = None
    receiver_name: Optional[str] = None
    reference_text: Optional[str] = None
    source_row_number: Optional[int] = Field(default=None, ge=1)
    field_evidence: list[FieldEvidence] = Field(default_factory=list)
    extraction_status: ExtractionStatus = "extracted"
    validation_warnings: list[str] = Field(default_factory=list)

    @field_validator("currency", mode="before")
    @classmethod
    def _validate_currency(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)

    @field_validator("amount", mode="before")
    @classmethod
    def _validate_amount(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)

    @field_validator("transaction_date", mode="before")
    @classmethod
    def _validate_tx_date(cls, v: Any) -> Optional[date]:
        return parse_date_value(v)

    @property
    def is_reconciliation_ready(self) -> bool:
        """Return True when amount (> 0) and currency are known and extraction did not fail."""
        return (
            self.extraction_status != "failed"
            and self.currency is not None
            and self.amount is not None
            and self.amount > Decimal("0.00")
        )


class DocumentExtractionResult(BaseModel):
    """Full extraction output for a single uploaded document."""

    document_id: Optional[UUID] = None
    document_type: DocumentType
    extraction_status: ExtractionStatus
    records: list[NormalizedFinancialRecord] = Field(default_factory=list)
    bank_transactions: list[NormalizedBankTransaction] = Field(default_factory=list)
    raw_text: str = ""
    field_evidence: list[FieldEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    retryable: bool = False
    model_used: Optional[str] = None

    def to_api_response(self) -> dict[str, Any]:
        """Serialize into the GET /api/v1/documents/{document_id}/extraction contract."""
        primary = self.records[0] if self.records else None
        extracted_fields: Optional[dict[str, Any]] = None
        if primary is not None:
            extracted_fields = {
                "record_type": primary.record_type,
                "record_number": primary.record_number,
                "buyer_name": primary.buyer_name,
                "seller_name": primary.seller_name,
                "issue_date": primary.issue_date.isoformat() if primary.issue_date else None,
                "due_date": primary.due_date.isoformat() if primary.due_date else None,
                "currency": primary.currency,
                "total_amount": float(primary.total_amount) if primary.total_amount is not None else None,
                "line_items": [
                    {
                        "description": item.description,
                        "quantity": str(item.quantity) if item.quantity is not None else None,
                        "unit_price": float(item.unit_price) if item.unit_price is not None else None,
                        "line_total": float(item.line_total) if item.line_total is not None else None,
                    }
                    for item in primary.line_items
                ],
                "extraction_data": primary.extraction_data,
            }

        return {
            "document_id": str(self.document_id) if self.document_id else None,
            "document_type": self.document_type,
            "extraction_status": self.extraction_status,
            "extracted_fields": extracted_fields,
            "field_evidence": [ev.model_dump(exclude_none=True) for ev in self.field_evidence],
            "records": [r.model_dump(mode="json") for r in self.records],
            "bank_transactions": [t.model_dump(mode="json") for t in self.bank_transactions],
        }


# --- LLM structured-output wire schema (JSON-schema-friendly strings) ---


class GeminiFieldEvidence(BaseModel):
    field: str = Field(description="Exact field name this evidence supports.")
    page: Optional[int] = Field(default=None, description="1-indexed page number if visible.")
    row: Optional[int] = Field(default=None, description="1-indexed statement/table row if visible.")
    text: str = Field(description="Verbatim snippet copied from the document text.")


class GeminiLineItem(BaseModel):
    description: str
    quantity: Optional[str] = Field(default=None, description="Numeric quantity as string, or null.")
    unit_price: Optional[str] = Field(default=None, description="Decimal unit price string, or null.")
    line_total: Optional[str] = Field(default=None, description="Decimal line total string, or null.")


class GeminiFinancialRecordPayload(BaseModel):
    record_type: RecordType
    record_number: Optional[str] = None
    buyer_name: Optional[str] = None
    seller_name: Optional[str] = None
    issue_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    due_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    currency: Optional[str] = Field(default=None, description="3-letter ISO code if explicitly printed, else null.")
    total_amount: Optional[str] = Field(default=None, description="Decimal string if explicitly printed, else null.")
    purchase_order_reference: Optional[str] = None
    accepted_quantity: Optional[str] = None
    received_quantity: Optional[str] = None
    delivery_note_reference: Optional[str] = None
    line_items: list[GeminiLineItem] = Field(default_factory=list)
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)


class GeminiBankTransactionPayload(BaseModel):
    external_reference: Optional[str] = Field(
        default=None,
        description="Bank UTR or transaction ID used to identify the statement row, or null.",
    )
    transaction_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    amount: Optional[str] = Field(default=None, description="Positive decimal string without sign, or null.")
    currency: Optional[str] = Field(default=None, description="3-letter ISO code if printed, else null.")
    direction: PaymentDirection = "unknown"
    sender_name: Optional[str] = None
    receiver_name: Optional[str] = None
    reference_text: Optional[str] = Field(
        default=None,
        description="Printed payment narration/memo/reference text, or null.",
    )
    source_row_number: Optional[int] = Field(default=None, description="1-indexed row number in statement.")
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)


class GeminiExtractionPayload(BaseModel):
    """Top-level structured output schema requested from Gemini."""

    document_type: DocumentType
    records: list[GeminiFinancialRecordPayload] = Field(default_factory=list)
    bank_transactions: list[GeminiBankTransactionPayload] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
