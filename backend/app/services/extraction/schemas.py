"""Pydantic schemas for document classification, type-specific extraction, and normalized records."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import re
from typing import Annotated, Any, Literal, Optional, Union
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.services.document_processing.models import DocumentType

RecordType = Literal["purchase_order", "invoice", "grn", "delivery_note"]
ExtractionStatus = Literal["extracted", "needs_review", "verified", "failed"]
PaymentDirection = Literal["credit", "debit", "unknown"]

_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")

_DOCUMENT_TYPE_ALIASES: dict[str, DocumentType] = {
    "purchase_order": "purchase_order",
    "purchase order": "purchase_order",
    "po": "purchase_order",
    "invoice": "invoice",
    "tax_invoice": "invoice",
    "tax invoice": "invoice",
    "commercial_invoice": "invoice",
    "grn": "grn",
    "goods_receipt_note": "grn",
    "goods receipt note": "grn",
    "goods_receipt": "grn",
    "goods receipt": "grn",
    "bank_statement": "bank_statement",
    "bank statement": "bank_statement",
    "account_statement": "bank_statement",
    "delivery_note": "delivery_note",
    "delivery note": "delivery_note",
    "delivery_challan": "delivery_note",
    "delivery challan": "delivery_note",
    "dispatch_note": "delivery_note",
    "payment_receipt": "payment_receipt",
    "payment receipt": "payment_receipt",
    "payment_advice": "payment_receipt",
    "payment advice": "payment_receipt",
    "bank_transaction": "payment_receipt",
    "bank transaction": "payment_receipt",
    "remittance_advice": "payment_receipt",
    "remittance advice": "payment_receipt",
    "credit_note": "credit_note",
    "credit note": "credit_note",
    "credit_memo": "credit_note",
    "credit memo": "credit_note",
    "cn": "credit_note",
    "debit_note": "debit_note",
    "debit note": "debit_note",
    "debit_memo": "debit_note",
    "debit memo": "debit_note",
    "dn_debit": "debit_note",
    "contract": "contract",
    "other": "other",
    "unknown": "other",
    "unsupported": "other",
}


def normalize_document_type(value: Any) -> DocumentType:
    """Normalize classification/hint labels to controlled DATA_SCHEMA.md DocumentType.

    Unknown or unrecognized labels ALWAYS map to 'other' and NEVER default to 'invoice'.
    """
    if value is None:
        return "other"
    cleaned = re.sub(r"[\s-]+", "_", str(value).strip().lower())
    if cleaned in _DOCUMENT_TYPE_ALIASES:
        return _DOCUMENT_TYPE_ALIASES[cleaned]
    spaced = cleaned.replace("_", " ")
    if spaced in _DOCUMENT_TYPE_ALIASES:
        return _DOCUMENT_TYPE_ALIASES[spaced]
    return "other"


def mask_account_identification(value: Any) -> Optional[str]:
    """Mask sensitive bank account numbers while preserving the last 4 digits."""
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned or cleaned.lower() in {"null", "none", "n/a", "na", "-", "unknown"}:
        return None

    digit_positions = [idx for idx, ch in enumerate(cleaned) if ch.isdigit()]
    if len(digit_positions) <= 5:
        return cleaned

    keep_from = digit_positions[-4]
    chars = list(cleaned)
    for pos in digit_positions:
        if pos < keep_from:
            chars[pos] = "X"
    return "".join(chars)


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


class ClassificationCandidate(BaseModel):
    """Candidate document type returned by the classification stage."""

    document_type: DocumentType
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: Optional[str] = None

    @field_validator("document_type", mode="before")
    @classmethod
    def _norm_type(cls, v: Any) -> DocumentType:
        return normalize_document_type(v)


class DocumentClassificationResult(BaseModel):
    """Structured output of the pre-extraction document classification stage."""

    document_type: DocumentType
    confidence: float = Field(ge=0.0, le=1.0)
    classification_evidence: list[str] = Field(default_factory=list)
    candidate_types: list[ClassificationCandidate] = Field(default_factory=list)
    is_ambiguous: bool = False
    requires_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    model_used: Optional[str] = None

    @field_validator("document_type", mode="before")
    @classmethod
    def _norm_type(cls, v: Any) -> DocumentType:
        return normalize_document_type(v)


class LineItem(BaseModel):
    """Normalized line item used on NormalizedFinancialRecord for linking and reporting."""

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


# --- Type-specific canonical extracted_data models (Discriminated Union) ---


class POLineItem(BaseModel):
    """Purchase order line item with ordered quantity and pricing."""

    description: str
    ordered_quantity: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    line_total: Optional[Decimal] = None

    @field_validator("ordered_quantity", mode="before")
    @classmethod
    def _parse_qty(cls, v: Any) -> Optional[Decimal]:
        return parse_decimal_value(v)

    @field_validator("unit_price", "line_total", mode="before")
    @classmethod
    def _parse_money(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)


class PurchaseOrderExtractedData(BaseModel):
    """Type-specific canonical extraction model for Purchase Orders."""

    schema_type: Literal["purchase_order"] = "purchase_order"
    po_number: Optional[str] = None
    po_date: Optional[date] = None
    buyer: Optional[str] = None
    seller: Optional[str] = None
    currency: Optional[str] = None
    line_items: list[POLineItem] = Field(default_factory=list)
    subtotal: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    tax_information: Optional[str] = None
    total_amount: Optional[Decimal] = None
    delivery_terms: Optional[str] = None

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)

    @field_validator("po_date", mode="before")
    @classmethod
    def _val_date(cls, v: Any) -> Optional[date]:
        return parse_date_value(v)

    @field_validator("subtotal", "tax_amount", "total_amount", mode="before")
    @classmethod
    def _val_money(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)


class GRNLineItem(BaseModel):
    """Goods Receipt Note line item with received, accepted, and rejected quantities."""

    description: str
    received_quantity: Optional[Decimal] = None
    accepted_quantity: Optional[Decimal] = None
    rejected_quantity: Optional[Decimal] = None
    unit: Optional[str] = None

    @field_validator("received_quantity", "accepted_quantity", "rejected_quantity", mode="before")
    @classmethod
    def _parse_qty(cls, v: Any) -> Optional[Decimal]:
        return parse_decimal_value(v)


class GRNExtractedData(BaseModel):
    """Type-specific canonical extraction model for Goods Receipt Notes (GRNs)."""

    schema_type: Literal["grn"] = "grn"
    grn_number: Optional[str] = None
    associated_po_reference: Optional[str] = None
    supplier: Optional[str] = None
    buyer: Optional[str] = None
    receipt_date: Optional[date] = None
    currency: Optional[str] = None
    line_items: list[GRNLineItem] = Field(default_factory=list)

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)

    @field_validator("receipt_date", mode="before")
    @classmethod
    def _val_date(cls, v: Any) -> Optional[date]:
        return parse_date_value(v)


class InvoiceLineItem(BaseModel):
    """Invoice line item with quantity, unit price, and line total."""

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


class InvoiceExtractedData(BaseModel):
    """Type-specific canonical extraction model for Tax/Commercial Invoices."""

    schema_type: Literal["invoice"] = "invoice"
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    po_reference: Optional[str] = None
    buyer: Optional[str] = None
    seller: Optional[str] = None
    currency: Optional[str] = None
    line_items: list[InvoiceLineItem] = Field(default_factory=list)
    subtotal: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    tax_details: Optional[str] = None
    total_amount: Optional[Decimal] = None

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)

    @field_validator("invoice_date", "due_date", mode="before")
    @classmethod
    def _val_dates(cls, v: Any) -> Optional[date]:
        return parse_date_value(v)

    @field_validator("subtotal", "tax_amount", "total_amount", mode="before")
    @classmethod
    def _val_money(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)


class BankStatementTransactionRow(BaseModel):
    """Single row in an extracted bank statement."""

    row_number: Optional[int] = Field(default=None, ge=1)
    transaction_date: Optional[date] = None
    description: Optional[str] = None
    debit_amount: Optional[Decimal] = None
    credit_amount: Optional[Decimal] = None
    balance: Optional[Decimal] = None
    transaction_reference: Optional[str] = None
    sender_name: Optional[str] = None
    receiver_name: Optional[str] = None
    currency: Optional[str] = None

    @field_validator("transaction_date", mode="before")
    @classmethod
    def _val_date(cls, v: Any) -> Optional[date]:
        return parse_date_value(v)

    @field_validator("debit_amount", "credit_amount", "balance", mode="before")
    @classmethod
    def _val_money(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)


class BankStatementExtractedData(BaseModel):
    """Type-specific canonical extraction model for multi-row Bank Statements."""

    schema_type: Literal["bank_statement"] = "bank_statement"
    bank_name: Optional[str] = None
    account_identification: Optional[str] = None
    account_holder: Optional[str] = None
    statement_period: Optional[str] = None
    currency: Optional[str] = None
    opening_balance: Optional[Decimal] = None
    closing_balance: Optional[Decimal] = None
    transactions: list[BankStatementTransactionRow] = Field(default_factory=list)

    @field_validator("account_identification", mode="before")
    @classmethod
    def _mask_acct(cls, v: Any) -> Optional[str]:
        return mask_account_identification(v)

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)

    @field_validator("opening_balance", "closing_balance", mode="before")
    @classmethod
    def _val_balances(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)


class PaymentAdviceExtractedData(BaseModel):
    """Type-specific canonical extraction model for Bank Transactions / Payment Advices."""

    schema_type: Literal["payment_advice"] = "payment_advice"
    transaction_reference: Optional[str] = None
    transaction_date: Optional[date] = None
    sender: Optional[str] = None
    receiver: Optional[str] = None
    amount: Optional[Decimal] = None
    currency: Optional[str] = None
    direction: PaymentDirection = "unknown"
    utr_reference: Optional[str] = None
    payment_description: Optional[str] = None
    remittance_details: Optional[str] = None

    @field_validator("transaction_date", mode="before")
    @classmethod
    def _val_date(cls, v: Any) -> Optional[date]:
        return parse_date_value(v)

    @field_validator("amount", mode="before")
    @classmethod
    def _val_amount(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)


class DeliveryNoteLineItem(BaseModel):
    """Delivery note line item with delivered quantity."""

    description: str
    delivered_quantity: Optional[Decimal] = None
    unit: Optional[str] = None

    @field_validator("delivered_quantity", mode="before")
    @classmethod
    def _parse_qty(cls, v: Any) -> Optional[Decimal]:
        return parse_decimal_value(v)


class DeliveryNoteExtractedData(BaseModel):
    """Type-specific canonical extraction model for Delivery Notes."""

    schema_type: Literal["delivery_note"] = "delivery_note"
    delivery_note_number: Optional[str] = None
    po_reference: Optional[str] = None
    invoice_reference: Optional[str] = None
    delivery_date: Optional[date] = None
    supplier: Optional[str] = None
    recipient: Optional[str] = None
    delivered_quantities: Optional[Decimal] = None
    currency: Optional[str] = None
    line_items: list[DeliveryNoteLineItem] = Field(default_factory=list)

    @field_validator("delivery_date", mode="before")
    @classmethod
    def _val_date(cls, v: Any) -> Optional[date]:
        return parse_date_value(v)

    @field_validator("delivered_quantities", mode="before")
    @classmethod
    def _val_qty(cls, v: Any) -> Optional[Decimal]:
        return parse_decimal_value(v)

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)


class AdjustmentNoteExtractedData(BaseModel):
    """Type-specific canonical extraction model for Credit Notes and Debit Notes."""

    schema_type: Literal["credit_note", "debit_note"]
    adjustment_number: Optional[str] = None
    invoice_reference: Optional[str] = None
    adjustment_date: Optional[date] = None
    buyer: Optional[str] = None
    seller: Optional[str] = None
    currency: Optional[str] = None
    amount: Optional[Decimal] = None
    reason: Optional[str] = None

    @field_validator("currency", mode="before")
    @classmethod
    def _val_curr(cls, v: Any) -> Optional[str]:
        return normalize_currency_code(v)

    @field_validator("adjustment_date", mode="before")
    @classmethod
    def _val_date(cls, v: Any) -> Optional[date]:
        return parse_date_value(v)

    @field_validator("amount", mode="before")
    @classmethod
    def _val_amt(cls, v: Any) -> Optional[Decimal]:
        return parse_money_value(v)


class UnknownDocumentExtractedData(BaseModel):
    """Safe placeholder payload for unknown, unsupported, or ambiguous documents."""

    schema_type: Literal["unknown"] = "unknown"
    reason: str
    detected_summary: Optional[str] = None
    candidate_types: list[ClassificationCandidate] = Field(default_factory=list)


ExtractedDataPayload = Annotated[
    Union[
        PurchaseOrderExtractedData,
        GRNExtractedData,
        InvoiceExtractedData,
        BankStatementExtractedData,
        PaymentAdviceExtractedData,
        DeliveryNoteExtractedData,
        AdjustmentNoteExtractedData,
        UnknownDocumentExtractedData,
    ],
    Field(discriminator="schema_type"),
]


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
    event_role: Literal[
        "bank_settlement",
        "receipt_evidence",
        "reversal_or_refund",
        "duplicate_ignored",
    ] = "bank_settlement"
    payment_method: Literal[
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
    ] = "unknown"
    verification_status: Optional[str] = None
    is_duplicate: bool = False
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
    """Full classification + extraction output for a single uploaded document."""

    document_id: Optional[UUID] = None
    document_type: DocumentType
    classification_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    classification_evidence: list[str] = Field(default_factory=list)
    candidate_types: list[ClassificationCandidate] = Field(default_factory=list)
    extraction_status: ExtractionStatus
    extracted_data: Optional[ExtractedDataPayload] = None
    records: list[NormalizedFinancialRecord] = Field(default_factory=list)
    bank_transactions: list[NormalizedBankTransaction] = Field(default_factory=list)
    raw_text: str = ""
    field_evidence: list[FieldEvidence] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)
    requires_review: bool = False
    warnings: list[str] = Field(default_factory=list)
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    retryable: bool = False
    model_used: Optional[str] = None

    def to_api_response(self) -> dict[str, Any]:
        """Serialize into the shared GET /api/v1/documents/{document_id}/extraction response."""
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
            "classification_confidence": self.classification_confidence,
            "classification_evidence": list(self.classification_evidence),
            "candidate_types": [c.model_dump(mode="json") for c in self.candidate_types],
            "extraction_status": self.extraction_status,
            "extracted_data": self.extracted_data.model_dump(mode="json") if self.extracted_data is not None else None,
            "extracted_fields": extracted_fields,
            "field_evidence": [ev.model_dump(exclude_none=True) for ev in self.field_evidence],
            "validation_errors": list(self.validation_errors),
            "requires_review": self.requires_review,
            "warnings": list(self.warnings),
            "records": [r.model_dump(mode="json") for r in self.records],
            "bank_transactions": [t.model_dump(mode="json") for t in self.bank_transactions],
        }


# --- LLM structured-output wire schemas (distinct per stage & document type) ---


class GeminiFieldEvidence(BaseModel):
    field: str = Field(description="Exact field name this evidence supports.")
    page: Optional[int] = Field(default=None, description="1-indexed page number if visible.")
    row: Optional[int] = Field(default=None, description="1-indexed statement/table row if visible.")
    text: str = Field(description="Verbatim snippet copied from the document text.")


class GeminiClassificationCandidate(BaseModel):
    document_type: str = Field(
        description=(
            "One of: purchase_order, grn, invoice, bank_statement, "
            "payment_receipt (for payment advice/bank transaction), delivery_note, "
            "credit_note, debit_note, other."
        )
    )
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: Optional[str] = None


class GeminiClassificationPayload(BaseModel):
    """Structured output schema for the dedicated document classification stage."""

    document_type: str = Field(
        description=(
            "Classified document type: purchase_order, grn (goods_receipt_note), invoice, "
            "bank_statement, payment_receipt (payment_advice / bank_transaction), "
            "delivery_note, credit_note, debit_note, or other (unknown / unsupported)."
        )
    )
    confidence: float = Field(ge=0.0, le=1.0, description="Classification confidence from 0.0 to 1.0.")
    classification_evidence: list[str] = Field(
        default_factory=list,
        description="Verbatim headings, labels, or structural signals supporting this classification.",
    )
    candidate_types: list[GeminiClassificationCandidate] = Field(
        default_factory=list,
        description="Ordered candidate document types with confidence scores.",
    )
    is_ambiguous: bool = Field(
        default=False,
        description="True when document contains conflicting signals or cannot be confidently distinguished.",
    )


class GeminiPOLineItem(BaseModel):
    description: str
    ordered_quantity: Optional[str] = Field(default=None, description="Ordered quantity as numeric string, or null.")
    unit_price: Optional[str] = Field(default=None, description="Decimal unit price string, or null.")
    line_total: Optional[str] = Field(default=None, description="Decimal line total string, or null.")


class GeminiPurchaseOrderPayload(BaseModel):
    """Dedicated Gemini extraction schema for Purchase Orders."""

    po_number: Optional[str] = None
    po_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    buyer: Optional[str] = None
    seller: Optional[str] = None
    currency: Optional[str] = Field(default=None, description="3-letter ISO currency code if printed, else null.")
    line_items: list[GeminiPOLineItem] = Field(default_factory=list)
    subtotal: Optional[str] = Field(default=None, description="Decimal subtotal string if printed, else null.")
    tax_amount: Optional[str] = Field(default=None, description="Decimal tax amount string if printed, else null.")
    tax_information: Optional[str] = Field(default=None, description="Tax rate/GST/VAT text if printed, else null.")
    total_amount: Optional[str] = Field(default=None, description="Decimal grand total string if printed, else null.")
    delivery_terms: Optional[str] = Field(default=None, description="Delivery terms/address/Incoterms if printed, else null.")
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GeminiGRNLineItem(BaseModel):
    description: str
    received_quantity: Optional[str] = Field(default=None, description="Received quantity as string, or null.")
    accepted_quantity: Optional[str] = Field(default=None, description="Accepted quantity as string, or null.")
    rejected_quantity: Optional[str] = Field(default=None, description="Rejected quantity as string, or null.")
    unit: Optional[str] = None


class GeminiGRNPayload(BaseModel):
    """Dedicated Gemini extraction schema for Goods Receipt Notes (GRNs)."""

    grn_number: Optional[str] = None
    associated_po_reference: Optional[str] = None
    supplier: Optional[str] = None
    buyer: Optional[str] = None
    receipt_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    currency: Optional[str] = Field(default=None, description="3-letter ISO code ONLY if explicitly printed, else null.")
    line_items: list[GeminiGRNLineItem] = Field(default_factory=list)
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GeminiInvoiceLineItem(BaseModel):
    description: str
    quantity: Optional[str] = Field(default=None, description="Numeric quantity string, or null.")
    unit_price: Optional[str] = Field(default=None, description="Decimal unit price string, or null.")
    line_total: Optional[str] = Field(default=None, description="Decimal line total string, or null.")


class GeminiInvoicePayload(BaseModel):
    """Dedicated Gemini extraction schema for Invoices."""

    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    due_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    po_reference: Optional[str] = None
    buyer: Optional[str] = None
    seller: Optional[str] = None
    currency: Optional[str] = Field(default=None, description="3-letter ISO code if explicitly printed, else null.")
    line_items: list[GeminiInvoiceLineItem] = Field(default_factory=list)
    subtotal: Optional[str] = Field(default=None, description="Decimal subtotal string if printed, else null.")
    tax_amount: Optional[str] = Field(default=None, description="Decimal tax amount string if printed, else null.")
    tax_details: Optional[str] = Field(default=None, description="Tax breakdown/rate text if printed, else null.")
    total_amount: Optional[str] = Field(default=None, description="Decimal total amount string if printed, else null.")
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GeminiBankStatementRowPayload(BaseModel):
    row_number: Optional[int] = Field(default=None, description="1-indexed row number in statement.")
    transaction_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    description: Optional[str] = Field(default=None, description="Transaction narration/description/reference as printed.")
    debit_amount: Optional[str] = Field(default=None, description="Positive decimal debit amount if this row is a debit, else null.")
    credit_amount: Optional[str] = Field(default=None, description="Positive decimal credit amount if this row is a credit, else null.")
    balance: Optional[str] = Field(default=None, description="Running balance after row if printed, else null.")
    transaction_reference: Optional[str] = Field(default=None, description="UTR or bank transaction reference ID if printed, else null.")
    sender_name: Optional[str] = None
    receiver_name: Optional[str] = None
    currency: Optional[str] = Field(default=None, description="3-letter ISO code if printed for row, else null.")
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)


class GeminiBankStatementPayload(BaseModel):
    """Dedicated Gemini extraction schema for multi-row Bank Statements."""

    bank_name: Optional[str] = None
    account_identification: Optional[str] = Field(
        default=None,
        description="Account number/identifier (mask sensitive digits except last 4 if present).",
    )
    account_holder: Optional[str] = None
    statement_period: Optional[str] = None
    currency: Optional[str] = Field(default=None, description="3-letter ISO currency code if printed, else null.")
    opening_balance: Optional[str] = Field(default=None, description="Decimal opening balance string, or null.")
    closing_balance: Optional[str] = Field(default=None, description="Decimal closing balance string, or null.")
    transactions: list[GeminiBankStatementRowPayload] = Field(default_factory=list)
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GeminiPaymentAdvicePayload(BaseModel):
    """Dedicated Gemini extraction schema for Bank Transactions / Payment Advices."""

    transaction_reference: Optional[str] = None
    transaction_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    sender: Optional[str] = None
    receiver: Optional[str] = None
    amount: Optional[str] = Field(default=None, description="Positive decimal string without sign, or null.")
    currency: Optional[str] = Field(default=None, description="3-letter ISO code if explicitly printed, else null.")
    direction: PaymentDirection = "unknown"
    utr_reference: Optional[str] = None
    payment_description: Optional[str] = None
    remittance_details: Optional[str] = None
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GeminiDeliveryNoteLineItem(BaseModel):
    description: str
    delivered_quantity: Optional[str] = Field(default=None, description="Delivered quantity as string, or null.")
    unit: Optional[str] = None


class GeminiDeliveryNotePayload(BaseModel):
    """Dedicated Gemini extraction schema for Delivery Notes."""

    delivery_note_number: Optional[str] = None
    po_reference: Optional[str] = None
    invoice_reference: Optional[str] = None
    delivery_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    supplier: Optional[str] = None
    recipient: Optional[str] = None
    delivered_quantities: Optional[str] = Field(default=None, description="Total delivered quantity if printed, else null.")
    currency: Optional[str] = Field(default=None, description="3-letter ISO code ONLY if printed, else null.")
    line_items: list[GeminiDeliveryNoteLineItem] = Field(default_factory=list)
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GeminiCreditNotePayload(BaseModel):
    """Dedicated Gemini extraction schema for Credit Notes / Memos."""

    credit_note_number: Optional[str] = None
    invoice_reference: Optional[str] = None
    adjustment_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    buyer: Optional[str] = None
    seller: Optional[str] = None
    currency: Optional[str] = Field(default=None, description="3-letter ISO code if explicitly printed, else null.")
    amount: Optional[str] = Field(default=None, description="Positive decimal credit amount string, or null.")
    reason: Optional[str] = None
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GeminiDebitNotePayload(BaseModel):
    """Dedicated Gemini extraction schema for Debit Notes / Memos."""

    debit_note_number: Optional[str] = None
    invoice_reference: Optional[str] = None
    adjustment_date: Optional[str] = Field(default=None, description="YYYY-MM-DD or null.")
    buyer: Optional[str] = None
    seller: Optional[str] = None
    currency: Optional[str] = Field(default=None, description="3-letter ISO code if explicitly printed, else null.")
    amount: Optional[str] = Field(default=None, description="Positive decimal debit amount string, or null.")
    reason: Optional[str] = None
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# --- Legacy wire schema retained only for direct validate_extraction_payload backwards compatibility ---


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
    grn_reference: Optional[str] = None
    invoice_reference: Optional[str] = None
    accepted_quantity: Optional[str] = None
    received_quantity: Optional[str] = None
    delivery_note_reference: Optional[str] = None
    tax_amount: Optional[str] = Field(default=None, description="Decimal tax amount string if explicitly printed, else null.")
    line_items: list[GeminiLineItem] = Field(default_factory=list)
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)


class GeminiBankTransactionPayload(BaseModel):
    external_reference: Optional[str] = None
    transaction_date: Optional[str] = None
    amount: Optional[str] = None
    currency: Optional[str] = None
    direction: PaymentDirection = "unknown"
    sender_name: Optional[str] = None
    receiver_name: Optional[str] = None
    reference_text: Optional[str] = None
    source_row_number: Optional[int] = None
    field_evidence: list[GeminiFieldEvidence] = Field(default_factory=list)


class GeminiExtractionPayload(BaseModel):
    """Legacy generic wire payload retained for backwards-compatible payload validation."""

    document_type: DocumentType
    records: list[GeminiFinancialRecordPayload] = Field(default_factory=list)
    bank_transactions: list[GeminiBankTransactionPayload] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
