"""Classification-driven structured extraction dispatcher, validation, and normalization."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import re
from typing import Any, Optional, Union
from uuid import UUID

from pydantic import BaseModel, ValidationError

from app.services.document_processing.models import DocumentType, ProcessedDocument

from .classifier import ClassificationConfig, classify_document
from .gemini_client import (
    GeminiConfig,
    GeminiExtractionError,
    GeminiStructuredClient,
    StructuredLLMClient,
)
from .prompts import build_typed_extraction_prompt
from .schemas import (
    AdjustmentNoteExtractedData,
    BankStatementExtractedData,
    BankStatementTransactionRow,
    DeliveryNoteExtractedData,
    DeliveryNoteLineItem,
    DocumentClassificationResult,
    DocumentExtractionResult,
    ExtractedDataPayload,
    ExtractionStatus,
    FieldEvidence,
    GRNExtractedData,
    GRNLineItem,
    GeminiBankStatementPayload,
    GeminiCreditNotePayload,
    GeminiDebitNotePayload,
    GeminiDeliveryNotePayload,
    GeminiExtractionPayload,
    GeminiGRNPayload,
    GeminiInvoicePayload,
    GeminiPaymentAdvicePayload,
    GeminiPurchaseOrderPayload,
    InvoiceExtractedData,
    InvoiceLineItem,
    LineItem,
    NormalizedBankTransaction,
    NormalizedFinancialRecord,
    POLineItem,
    PaymentAdviceExtractedData,
    PurchaseOrderExtractedData,
    UnknownDocumentExtractedData,
    normalize_document_type,
    parse_decimal_value,
)

TYPE_EXTRACTION_SCHEMAS: dict[DocumentType, type[BaseModel]] = {
    "purchase_order": GeminiPurchaseOrderPayload,
    "grn": GeminiGRNPayload,
    "invoice": GeminiInvoicePayload,
    "bank_statement": GeminiBankStatementPayload,
    "payment_receipt": GeminiPaymentAdvicePayload,
    "delivery_note": GeminiDeliveryNotePayload,
    "credit_note": GeminiCreditNotePayload,
    "debit_note": GeminiDebitNotePayload,
}


def _normalize_search_text(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def _token_present_in_source(value: str, raw_text: str) -> bool:
    """Check whether an extracted identifier appears in raw_text."""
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


def _strip_json_code_fences(raw: str) -> str:
    stripped = raw.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def _clean_str(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _convert_evidence(raw_items: list[Any], *, default_row: Optional[int] = None) -> list[FieldEvidence]:
    return [
        FieldEvidence(
            field=ev.field,
            page=ev.page,
            row=ev.row if ev.row is not None else default_row,
            text=ev.text,
        )
        for ev in raw_items
    ]


# --- Type-specific normalizers & validators ---


def _normalize_purchase_order(
    payload: GeminiPurchaseOrderPayload,
    *,
    document_id: Optional[UUID],
    source_file: Optional[str],
    raw_text: str,
) -> tuple[PurchaseOrderExtractedData, list[NormalizedFinancialRecord], list[FieldEvidence], list[str]]:
    errors: list[str] = []
    evidence = _convert_evidence(payload.field_evidence)

    line_items = [
        POLineItem(
            description=li.description.strip(),
            ordered_quantity=li.ordered_quantity,
            unit_price=li.unit_price,
            line_total=li.line_total,
        )
        for li in payload.line_items
    ]

    extracted_data = PurchaseOrderExtractedData(
        po_number=_clean_str(payload.po_number),
        po_date=payload.po_date,
        buyer=_clean_str(payload.buyer),
        seller=_clean_str(payload.seller),
        currency=payload.currency,
        line_items=line_items,
        subtotal=payload.subtotal,
        tax_amount=payload.tax_amount,
        tax_information=_clean_str(payload.tax_information),
        total_amount=payload.total_amount,
        delivery_terms=_clean_str(payload.delivery_terms),
    )

    if not extracted_data.po_number:
        errors.append("Missing required po_number on Purchase Order.")
    if not extracted_data.buyer and not extracted_data.seller:
        errors.append("Missing buyer and seller on Purchase Order.")
    if extracted_data.currency is None:
        errors.append("Currency is absent or unreadable on Purchase Order; review required.")
    if extracted_data.total_amount is None:
        errors.append("Total amount is absent or unreadable on Purchase Order; review required.")
    elif extracted_data.total_amount <= Decimal("0.00"):
        errors.append("Total amount on Purchase Order is non-positive; verify against source.")
    if not extracted_data.line_items:
        errors.append("No line items extracted from Purchase Order.")

    if extracted_data.po_number and not _token_present_in_source(extracted_data.po_number, raw_text):
        errors.append(
            f"Extracted po_number '{extracted_data.po_number}' could not be verified in source text."
        )
    if extracted_data.total_amount is not None and not _decimal_token_present(extracted_data.total_amount, raw_text):
        errors.append(
            f"Extracted total_amount '{extracted_data.total_amount}' could not be verified in source text."
        )

    if extracted_data.line_items and extracted_data.total_amount is not None:
        line_totals = [li.line_total for li in extracted_data.line_items if li.line_total is not None]
        if len(line_totals) == len(extracted_data.line_items):
            line_sum = sum(line_totals, Decimal("0.00")).quantize(Decimal("0.01"))
            expected_total = (
                (line_sum + extracted_data.tax_amount).quantize(Decimal("0.01"))
                if extracted_data.tax_amount is not None
                else line_sum
            )
            if expected_total != extracted_data.total_amount and line_sum != extracted_data.total_amount:
                errors.append(
                    f"PO line item sum ({line_sum}) differs from extracted total_amount ({extracted_data.total_amount})."
                )

    extra_data: dict[str, Any] = {}
    if extracted_data.subtotal is not None:
        extra_data["subtotal"] = str(extracted_data.subtotal)
    if extracted_data.tax_amount is not None:
        extra_data["tax_amount"] = str(extracted_data.tax_amount)
    if extracted_data.tax_information:
        extra_data["tax_information"] = extracted_data.tax_information
    if extracted_data.delivery_terms:
        extra_data["delivery_terms"] = extracted_data.delivery_terms

    status: ExtractionStatus = "needs_review" if errors else "extracted"
    record = NormalizedFinancialRecord(
        document_id=document_id,
        source_file=source_file,
        record_type="purchase_order",
        record_number=extracted_data.po_number,
        buyer_name=extracted_data.buyer,
        seller_name=extracted_data.seller,
        issue_date=extracted_data.po_date,
        due_date=None,
        currency=extracted_data.currency,
        total_amount=extracted_data.total_amount,
        line_items=[
            LineItem(
                description=li.description,
                quantity=li.ordered_quantity,
                unit_price=li.unit_price,
                line_total=li.line_total,
            )
            for li in extracted_data.line_items
        ],
        extraction_data=extra_data,
        field_evidence=evidence,
        extraction_status=status,
        validation_warnings=list(errors),
    )
    return extracted_data, [record], evidence, errors


def _normalize_adjustment_note(
    payload: Union[GeminiCreditNotePayload, GeminiDebitNotePayload],
    *,
    raw_text: str,
) -> tuple[AdjustmentNoteExtractedData, list[FieldEvidence], list[str]]:
    """Normalize Credit Note or Debit Note payload uniformly without creating invoice records."""
    errors: list[str] = []
    evidence = _convert_evidence(payload.field_evidence, default_row=1)
    is_credit = isinstance(payload, GeminiCreditNotePayload)
    note_type = "credit_note" if is_credit else "debit_note"
    raw_num = payload.credit_note_number if is_credit else payload.debit_note_number

    extracted_data = AdjustmentNoteExtractedData(
        schema_type=note_type,
        adjustment_number=_clean_str(raw_num),
        invoice_reference=_clean_str(payload.invoice_reference),
        adjustment_date=payload.adjustment_date,
        buyer=_clean_str(payload.buyer),
        seller=_clean_str(payload.seller),
        currency=payload.currency,
        amount=payload.amount,
        reason=_clean_str(payload.reason),
    )

    label = "Credit Note" if is_credit else "Debit Note"
    if not extracted_data.adjustment_number:
        errors.append(f"Missing required adjustment number on {label}.")
    if not extracted_data.invoice_reference:
        errors.append(f"Missing invoice_reference on {label}.")
    if extracted_data.currency is None:
        errors.append(f"Currency is absent or unreadable on {label}; review required.")
    if extracted_data.amount is None or extracted_data.amount <= Decimal("0.00"):
        errors.append(f"Adjustment amount is absent, unreadable, or non-positive on {label}.")

    if extracted_data.adjustment_number and not _token_present_in_source(
        extracted_data.adjustment_number, raw_text
    ):
        errors.append(
            f"Extracted adjustment_number '{extracted_data.adjustment_number}' could not be verified in source text."
        )
    if extracted_data.amount is not None and not _decimal_token_present(extracted_data.amount, raw_text):
        errors.append(
            f"Extracted adjustment amount '{extracted_data.amount}' could not be verified in source text."
        )

    return extracted_data, evidence, errors


def _normalize_grn(
    payload: GeminiGRNPayload,
    *,
    document_id: Optional[UUID],
    source_file: Optional[str],
    raw_text: str,
) -> tuple[GRNExtractedData, list[NormalizedFinancialRecord], list[FieldEvidence], list[str]]:
    errors: list[str] = []
    evidence = _convert_evidence(payload.field_evidence)

    line_items = [
        GRNLineItem(
            description=li.description.strip(),
            received_quantity=li.received_quantity,
            accepted_quantity=li.accepted_quantity,
            rejected_quantity=li.rejected_quantity,
            unit=_clean_str(li.unit),
        )
        for li in payload.line_items
    ]

    extracted_data = GRNExtractedData(
        grn_number=_clean_str(payload.grn_number),
        associated_po_reference=_clean_str(payload.associated_po_reference),
        supplier=_clean_str(payload.supplier),
        buyer=_clean_str(payload.buyer),
        receipt_date=payload.receipt_date,
        currency=payload.currency,
        line_items=line_items,
    )

    if not extracted_data.grn_number:
        errors.append("Missing required grn_number on Goods Receipt Note.")
    if not extracted_data.associated_po_reference:
        errors.append("Missing associated_po_reference on Goods Receipt Note.")
    if extracted_data.receipt_date is None:
        errors.append("Missing receipt_date on Goods Receipt Note.")
    if not extracted_data.line_items:
        errors.append("No line items extracted from Goods Receipt Note.")
    else:
        for idx, li in enumerate(extracted_data.line_items, start=1):
            if li.received_quantity is None and li.accepted_quantity is None:
                errors.append(f"GRN line item {idx} is missing received and accepted quantities.")
            if (
                li.received_quantity is not None
                and li.accepted_quantity is not None
                and li.rejected_quantity is not None
                and (li.accepted_quantity + li.rejected_quantity) > li.received_quantity
            ):
                errors.append(
                    f"GRN line item {idx} accepted ({li.accepted_quantity}) + rejected ({li.rejected_quantity}) "
                    f"exceeds received ({li.received_quantity})."
                )

    if extracted_data.grn_number and not _token_present_in_source(extracted_data.grn_number, raw_text):
        errors.append(
            f"Extracted grn_number '{extracted_data.grn_number}' could not be verified in source text."
        )
    if extracted_data.associated_po_reference and not _token_present_in_source(
        extracted_data.associated_po_reference, raw_text
    ):
        errors.append(
            f"Extracted associated_po_reference '{extracted_data.associated_po_reference}' "
            "could not be verified in source text."
        )

    accepted_vals = [li.accepted_quantity for li in extracted_data.line_items if li.accepted_quantity is not None]
    received_vals = [li.received_quantity for li in extracted_data.line_items if li.received_quantity is not None]
    rejected_vals = [li.rejected_quantity for li in extracted_data.line_items if li.rejected_quantity is not None]

    extra_data: dict[str, Any] = {}
    if extracted_data.associated_po_reference:
        extra_data["purchase_order_reference"] = extracted_data.associated_po_reference
    if accepted_vals:
        extra_data["accepted_quantity"] = str(sum(accepted_vals, Decimal("0")))
    if received_vals:
        extra_data["received_quantity"] = str(sum(received_vals, Decimal("0")))
    if rejected_vals:
        extra_data["rejected_quantity"] = str(sum(rejected_vals, Decimal("0")))
    if extracted_data.line_items:
        extra_data["grn_line_items"] = [li.model_dump(mode="json") for li in extracted_data.line_items]

    status: ExtractionStatus = "needs_review" if errors else "extracted"
    record = NormalizedFinancialRecord(
        document_id=document_id,
        source_file=source_file,
        record_type="grn",
        record_number=extracted_data.grn_number,
        buyer_name=extracted_data.buyer,
        seller_name=extracted_data.supplier,
        issue_date=extracted_data.receipt_date,
        due_date=None,
        currency=extracted_data.currency,
        total_amount=None,
        line_items=[
            LineItem(
                description=li.description,
                quantity=li.accepted_quantity if li.accepted_quantity is not None else li.received_quantity,
            )
            for li in extracted_data.line_items
        ],
        extraction_data=extra_data,
        field_evidence=evidence,
        extraction_status=status,
        validation_warnings=list(errors),
    )
    return extracted_data, [record], evidence, errors


def _normalize_adjustment_note(
    payload: Union[GeminiCreditNotePayload, GeminiDebitNotePayload],
    *,
    raw_text: str,
) -> tuple[AdjustmentNoteExtractedData, list[FieldEvidence], list[str]]:
    """Normalize Credit Note or Debit Note payload uniformly without creating invoice records."""
    errors: list[str] = []
    evidence = _convert_evidence(payload.field_evidence, default_row=1)
    is_credit = isinstance(payload, GeminiCreditNotePayload)
    note_type = "credit_note" if is_credit else "debit_note"
    raw_num = payload.credit_note_number if is_credit else payload.debit_note_number

    extracted_data = AdjustmentNoteExtractedData(
        schema_type=note_type,
        adjustment_number=_clean_str(raw_num),
        invoice_reference=_clean_str(payload.invoice_reference),
        adjustment_date=payload.adjustment_date,
        buyer=_clean_str(payload.buyer),
        seller=_clean_str(payload.seller),
        currency=payload.currency,
        amount=payload.amount,
        reason=_clean_str(payload.reason),
    )

    label = "Credit Note" if is_credit else "Debit Note"
    if not extracted_data.adjustment_number:
        errors.append(f"Missing required adjustment number on {label}.")
    if not extracted_data.invoice_reference:
        errors.append(f"Missing invoice_reference on {label}.")
    if extracted_data.currency is None:
        errors.append(f"Currency is absent or unreadable on {label}; review required.")
    if extracted_data.amount is None or extracted_data.amount <= Decimal("0.00"):
        errors.append(f"Adjustment amount is absent, unreadable, or non-positive on {label}.")

    if extracted_data.adjustment_number and not _token_present_in_source(
        extracted_data.adjustment_number, raw_text
    ):
        errors.append(
            f"Extracted adjustment_number '{extracted_data.adjustment_number}' could not be verified in source text."
        )
    if extracted_data.amount is not None and not _decimal_token_present(extracted_data.amount, raw_text):
        errors.append(
            f"Extracted adjustment amount '{extracted_data.amount}' could not be verified in source text."
        )

    return extracted_data, evidence, errors


def _normalize_invoice(
    payload: GeminiInvoicePayload,
    *,
    document_id: Optional[UUID],
    source_file: Optional[str],
    raw_text: str,
    strict_required: bool = True,
) -> tuple[InvoiceExtractedData, list[NormalizedFinancialRecord], list[FieldEvidence], list[str]]:
    errors: list[str] = []
    evidence = _convert_evidence(payload.field_evidence)

    line_items = [
        InvoiceLineItem(
            description=li.description.strip(),
            quantity=li.quantity,
            unit_price=li.unit_price,
            line_total=li.line_total,
        )
        for li in payload.line_items
    ]

    extracted_data = InvoiceExtractedData(
        invoice_number=_clean_str(payload.invoice_number),
        invoice_date=payload.invoice_date,
        due_date=payload.due_date,
        po_reference=_clean_str(payload.po_reference),
        buyer=_clean_str(payload.buyer),
        seller=_clean_str(payload.seller),
        currency=payload.currency,
        line_items=line_items,
        subtotal=payload.subtotal,
        tax_amount=payload.tax_amount,
        tax_details=_clean_str(payload.tax_details),
        total_amount=payload.total_amount,
    )

    if not extracted_data.invoice_number:
        errors.append("Missing required invoice_number on Invoice.")
    if strict_required and extracted_data.invoice_date is None:
        errors.append("Missing invoice_date on Invoice.")
    if strict_required and not extracted_data.buyer and not extracted_data.seller:
        errors.append("Missing buyer and seller on Invoice.")
    if extracted_data.currency is None:
        errors.append("Currency is absent or unreadable; record requires review before reconciliation.")
    if extracted_data.total_amount is None:
        errors.append("Total amount is absent or unreadable; record requires review.")
    elif extracted_data.total_amount <= Decimal("0.00"):
        errors.append("Total amount is non-positive; verify against source document.")

    if extracted_data.invoice_number and not _token_present_in_source(extracted_data.invoice_number, raw_text):
        errors.append(
            f"Extracted invoice_number '{extracted_data.invoice_number}' could not be verified in source text."
        )
    if extracted_data.total_amount is not None and not _decimal_token_present(extracted_data.total_amount, raw_text):
        errors.append(
            f"Extracted total_amount '{extracted_data.total_amount}' could not be verified in source text."
        )

    if extracted_data.line_items and extracted_data.total_amount is not None:
        line_totals = [li.line_total for li in extracted_data.line_items if li.line_total is not None]
        if len(line_totals) == len(extracted_data.line_items):
            line_sum = sum(line_totals, Decimal("0.00")).quantize(Decimal("0.01"))
            expected_total = (
                (line_sum + extracted_data.tax_amount).quantize(Decimal("0.01"))
                if extracted_data.tax_amount is not None
                else line_sum
            )
            if expected_total != extracted_data.total_amount and line_sum != extracted_data.total_amount:
                errors.append(
                    f"Line item sum ({line_sum}) differs from extracted total_amount ({extracted_data.total_amount})."
                )

    extra_data: dict[str, Any] = {}
    if extracted_data.po_reference:
        extra_data["purchase_order_reference"] = extracted_data.po_reference
    if extracted_data.subtotal is not None:
        extra_data["subtotal"] = str(extracted_data.subtotal)
    if extracted_data.tax_amount is not None:
        extra_data["tax_amount"] = str(extracted_data.tax_amount)
    if extracted_data.tax_details:
        extra_data["tax_details"] = extracted_data.tax_details

    status: ExtractionStatus = "needs_review" if errors else "extracted"
    record = NormalizedFinancialRecord(
        document_id=document_id,
        source_file=source_file,
        record_type="invoice",
        record_number=extracted_data.invoice_number,
        buyer_name=extracted_data.buyer,
        seller_name=extracted_data.seller,
        issue_date=extracted_data.invoice_date,
        due_date=extracted_data.due_date,
        currency=extracted_data.currency,
        total_amount=extracted_data.total_amount,
        line_items=[
            LineItem(
                description=li.description,
                quantity=li.quantity,
                unit_price=li.unit_price,
                line_total=li.line_total,
            )
            for li in extracted_data.line_items
        ],
        extraction_data=extra_data,
        field_evidence=evidence,
        extraction_status=status,
        validation_warnings=list(errors),
    )
    return extracted_data, [record], evidence, errors


def _normalize_adjustment_note(
    payload: Union[GeminiCreditNotePayload, GeminiDebitNotePayload],
    *,
    raw_text: str,
) -> tuple[AdjustmentNoteExtractedData, list[FieldEvidence], list[str]]:
    """Normalize Credit Note or Debit Note payload uniformly without creating invoice records."""
    errors: list[str] = []
    evidence = _convert_evidence(payload.field_evidence, default_row=1)
    is_credit = isinstance(payload, GeminiCreditNotePayload)
    note_type = "credit_note" if is_credit else "debit_note"
    raw_num = payload.credit_note_number if is_credit else payload.debit_note_number

    extracted_data = AdjustmentNoteExtractedData(
        schema_type=note_type,
        adjustment_number=_clean_str(raw_num),
        invoice_reference=_clean_str(payload.invoice_reference),
        adjustment_date=payload.adjustment_date,
        buyer=_clean_str(payload.buyer),
        seller=_clean_str(payload.seller),
        currency=payload.currency,
        amount=payload.amount,
        reason=_clean_str(payload.reason),
    )

    label = "Credit Note" if is_credit else "Debit Note"
    if not extracted_data.adjustment_number:
        errors.append(f"Missing required adjustment number on {label}.")
    if not extracted_data.invoice_reference:
        errors.append(f"Missing invoice_reference on {label}.")
    if extracted_data.currency is None:
        errors.append(f"Currency is absent or unreadable on {label}; review required.")
    if extracted_data.amount is None or extracted_data.amount <= Decimal("0.00"):
        errors.append(f"Adjustment amount is absent, unreadable, or non-positive on {label}.")

    if extracted_data.adjustment_number and not _token_present_in_source(
        extracted_data.adjustment_number, raw_text
    ):
        errors.append(
            f"Extracted adjustment_number '{extracted_data.adjustment_number}' could not be verified in source text."
        )
    if extracted_data.amount is not None and not _decimal_token_present(extracted_data.amount, raw_text):
        errors.append(
            f"Extracted adjustment amount '{extracted_data.amount}' could not be verified in source text."
        )

    return extracted_data, evidence, errors


def _normalize_bank_statement(
    payload: GeminiBankStatementPayload,
    *,
    document_id: Optional[UUID],
    source_file: Optional[str],
    raw_text: str,
) -> tuple[BankStatementExtractedData, list[NormalizedBankTransaction], list[FieldEvidence], list[str]]:
    doc_errors: list[str] = []
    all_evidence = _convert_evidence(payload.field_evidence)

    rows = [
        BankStatementTransactionRow(
            row_number=row.row_number or idx,
            transaction_date=row.transaction_date,
            description=_clean_str(row.description),
            debit_amount=row.debit_amount,
            credit_amount=row.credit_amount,
            balance=row.balance,
            transaction_reference=_clean_str(row.transaction_reference),
            sender_name=_clean_str(row.sender_name),
            receiver_name=_clean_str(row.receiver_name),
            currency=row.currency or payload.currency,
        )
        for idx, row in enumerate(payload.transactions, start=1)
    ]

    extracted_data = BankStatementExtractedData(
        bank_name=_clean_str(payload.bank_name),
        account_identification=payload.account_identification,
        account_holder=_clean_str(payload.account_holder),
        statement_period=_clean_str(payload.statement_period),
        currency=payload.currency,
        opening_balance=payload.opening_balance,
        closing_balance=payload.closing_balance,
        transactions=rows,
    )

    if not rows:
        doc_errors.append("Bank statement contains zero extracted transaction rows.")

    transactions: list[NormalizedBankTransaction] = []
    for idx, (raw_row, row) in enumerate(zip(payload.transactions, rows), start=1):
        row_errors: list[str] = []
        row_num = row.row_number or idx
        row_ev = _convert_evidence(raw_row.field_evidence, default_row=row_num)
        all_evidence.extend(row_ev)

        has_credit = row.credit_amount is not None and row.credit_amount > Decimal("0.00")
        has_debit = row.debit_amount is not None and row.debit_amount > Decimal("0.00")

        if has_credit and has_debit:
            direction = "unknown"
            amount = None
            row_errors.append(f"Row {row_num}: both debit and credit amounts are populated.")
        elif has_credit:
            direction = "credit"
            amount = row.credit_amount
        elif has_debit:
            direction = "debit"
            amount = row.debit_amount
        else:
            direction = "unknown"
            amount = None
            row_errors.append(f"Row {row_num}: transaction amount is absent, unreadable, or non-positive.")

        if row.currency is None:
            row_errors.append(f"Row {row_num}: transaction currency is absent or unreadable.")

        if row.transaction_reference and not _token_present_in_source(row.transaction_reference, raw_text):
            row_errors.append(
                f"Extracted transaction_reference '{row.transaction_reference}' could not be verified in source text."
            )
        if amount is not None and not _decimal_token_present(amount, raw_text):
            row_errors.append(
                f"Extracted transaction amount '{amount}' could not be verified in source text."
            )

        tx_status: ExtractionStatus = "needs_review" if row_errors else "extracted"
        doc_errors.extend(row_errors)
        transactions.append(
            NormalizedBankTransaction(
                document_id=document_id,
                source_file=source_file,
                external_reference=row.transaction_reference,
                transaction_date=row.transaction_date,
                amount=amount,
                currency=row.currency,
                direction=direction,  # type: ignore[arg-type]
                sender_name=row.sender_name,
                receiver_name=row.receiver_name,
                reference_text=row.description,
                source_row_number=row_num,
                field_evidence=row_ev,
                extraction_status=tx_status,
                validation_warnings=row_errors,
            )
        )

    return extracted_data, transactions, all_evidence, doc_errors


def _normalize_payment_advice(
    payload: GeminiPaymentAdvicePayload,
    *,
    document_id: Optional[UUID],
    source_file: Optional[str],
    raw_text: str,
) -> tuple[PaymentAdviceExtractedData, list[NormalizedBankTransaction], list[FieldEvidence], list[str]]:
    errors: list[str] = []
    evidence = _convert_evidence(payload.field_evidence, default_row=1)

    extracted_data = PaymentAdviceExtractedData(
        transaction_reference=_clean_str(payload.transaction_reference),
        transaction_date=payload.transaction_date,
        sender=_clean_str(payload.sender),
        receiver=_clean_str(payload.receiver),
        amount=payload.amount,
        currency=payload.currency,
        direction=payload.direction,
        utr_reference=_clean_str(payload.utr_reference),
        payment_description=_clean_str(payload.payment_description),
        remittance_details=_clean_str(payload.remittance_details),
    )

    ext_ref = extracted_data.utr_reference or extracted_data.transaction_reference
    if not ext_ref:
        errors.append("Missing transaction_reference or utr_reference on Payment Advice.")
    if extracted_data.transaction_date is None:
        errors.append("Missing transaction_date on Payment Advice.")
    if extracted_data.currency is None:
        errors.append("Transaction currency is absent or unreadable on Payment Advice.")
    if extracted_data.amount is None or extracted_data.amount <= Decimal("0.00"):
        errors.append("Transaction amount is absent, unreadable, or non-positive on Payment Advice.")

    if ext_ref and not _token_present_in_source(ext_ref, raw_text):
        errors.append(
            f"Extracted payment reference '{ext_ref}' could not be verified in source text."
        )
    if extracted_data.amount is not None and not _decimal_token_present(extracted_data.amount, raw_text):
        errors.append(
            f"Extracted payment amount '{extracted_data.amount}' could not be verified in source text."
        )

    ref_parts = [
        part
        for part in (extracted_data.payment_description, extracted_data.remittance_details)
        if part
    ]
    combined_ref_text = " | ".join(dict.fromkeys(ref_parts)) if ref_parts else None

    status: ExtractionStatus = "needs_review" if errors else "extracted"
    tx = NormalizedBankTransaction(
        document_id=document_id,
        source_file=source_file,
        external_reference=ext_ref,
        transaction_date=extracted_data.transaction_date,
        amount=extracted_data.amount,
        currency=extracted_data.currency,
        direction=extracted_data.direction,
        sender_name=extracted_data.sender,
        receiver_name=extracted_data.receiver,
        reference_text=combined_ref_text,
        source_row_number=1,
        field_evidence=evidence,
        extraction_status=status,
        validation_warnings=list(errors),
    )
    return extracted_data, [tx], evidence, errors


def _normalize_delivery_note(
    payload: GeminiDeliveryNotePayload,
    *,
    document_id: Optional[UUID],
    source_file: Optional[str],
    raw_text: str,
) -> tuple[DeliveryNoteExtractedData, list[NormalizedFinancialRecord], list[FieldEvidence], list[str]]:
    errors: list[str] = []
    evidence = _convert_evidence(payload.field_evidence)

    line_items = [
        DeliveryNoteLineItem(
            description=li.description.strip(),
            delivered_quantity=li.delivered_quantity,
            unit=_clean_str(li.unit),
        )
        for li in payload.line_items
    ]

    extracted_data = DeliveryNoteExtractedData(
        delivery_note_number=_clean_str(payload.delivery_note_number),
        po_reference=_clean_str(payload.po_reference),
        invoice_reference=_clean_str(payload.invoice_reference),
        delivery_date=payload.delivery_date,
        supplier=_clean_str(payload.supplier),
        recipient=_clean_str(payload.recipient),
        delivered_quantities=payload.delivered_quantities,
        currency=payload.currency,
        line_items=line_items,
    )

    if not extracted_data.delivery_note_number:
        errors.append("Missing required delivery_note_number on Delivery Note.")
    if extracted_data.delivery_date is None:
        errors.append("Missing delivery_date on Delivery Note.")
    if not extracted_data.line_items and extracted_data.delivered_quantities is None:
        errors.append("No delivered quantities or line items extracted from Delivery Note.")

    if extracted_data.delivery_note_number and not _token_present_in_source(
        extracted_data.delivery_note_number, raw_text
    ):
        errors.append(
            f"Extracted delivery_note_number '{extracted_data.delivery_note_number}' "
            "could not be verified in source text."
        )
    if extracted_data.po_reference and not _token_present_in_source(extracted_data.po_reference, raw_text):
        errors.append(
            f"Extracted po_reference '{extracted_data.po_reference}' could not be verified in source text."
        )

    item_qtys = [li.delivered_quantity for li in extracted_data.line_items if li.delivered_quantity is not None]
    total_qty = extracted_data.delivered_quantities
    if total_qty is None and item_qtys:
        total_qty = sum(item_qtys, Decimal("0"))

    extra_data: dict[str, Any] = {}
    if extracted_data.po_reference:
        extra_data["purchase_order_reference"] = extracted_data.po_reference
    if extracted_data.invoice_reference:
        extra_data["invoice_reference"] = extracted_data.invoice_reference
    if total_qty is not None:
        extra_data["delivered_quantity"] = str(total_qty)
        extra_data["accepted_quantity"] = str(total_qty)

    status: ExtractionStatus = "needs_review" if errors else "extracted"
    record = NormalizedFinancialRecord(
        document_id=document_id,
        source_file=source_file,
        record_type="delivery_note",
        record_number=extracted_data.delivery_note_number,
        buyer_name=extracted_data.recipient,
        seller_name=extracted_data.supplier,
        issue_date=extracted_data.delivery_date,
        due_date=None,
        currency=extracted_data.currency,
        total_amount=None,
        line_items=[
            LineItem(description=li.description, quantity=li.delivered_quantity)
            for li in extracted_data.line_items
        ],
        extraction_data=extra_data,
        field_evidence=evidence,
        extraction_status=status,
        validation_warnings=list(errors),
    )
    return extracted_data, [record], evidence, errors


def _normalize_adjustment_note(
    payload: Union[GeminiCreditNotePayload, GeminiDebitNotePayload],
    *,
    raw_text: str,
) -> tuple[AdjustmentNoteExtractedData, list[FieldEvidence], list[str]]:
    """Normalize Credit Note or Debit Note payload uniformly without creating invoice records."""
    errors: list[str] = []
    evidence = _convert_evidence(payload.field_evidence, default_row=1)
    is_credit = isinstance(payload, GeminiCreditNotePayload)
    note_type = "credit_note" if is_credit else "debit_note"
    raw_num = payload.credit_note_number if is_credit else payload.debit_note_number

    extracted_data = AdjustmentNoteExtractedData(
        schema_type=note_type,
        adjustment_number=_clean_str(raw_num),
        invoice_reference=_clean_str(payload.invoice_reference),
        adjustment_date=payload.adjustment_date,
        buyer=_clean_str(payload.buyer),
        seller=_clean_str(payload.seller),
        currency=payload.currency,
        amount=payload.amount,
        reason=_clean_str(payload.reason),
    )

    label = "Credit Note" if is_credit else "Debit Note"
    if not extracted_data.adjustment_number:
        errors.append(f"Missing required adjustment number on {label}.")
    if not extracted_data.invoice_reference:
        errors.append(f"Missing invoice_reference on {label}.")
    if extracted_data.currency is None:
        errors.append(f"Currency is absent or unreadable on {label}; review required.")
    if extracted_data.amount is None or extracted_data.amount <= Decimal("0.00"):
        errors.append(f"Adjustment amount is absent, unreadable, or non-positive on {label}.")

    if extracted_data.adjustment_number and not _token_present_in_source(
        extracted_data.adjustment_number, raw_text
    ):
        errors.append(
            f"Extracted adjustment_number '{extracted_data.adjustment_number}' could not be verified in source text."
        )
    if extracted_data.amount is not None and not _decimal_token_present(extracted_data.amount, raw_text):
        errors.append(
            f"Extracted adjustment amount '{extracted_data.amount}' could not be verified in source text."
        )

    return extracted_data, evidence, errors


def _convert_legacy_payload(
    parsed: GeminiExtractionPayload,
    *,
    document_id: Optional[UUID],
    source_file: Optional[str],
    raw_text: str,
) -> DocumentExtractionResult:
    """Convert legacy generic payload into typed schemas without losing validation."""
    doc_type = parsed.document_type
    if doc_type == "bank_statement":
        bs_payload = GeminiBankStatementPayload(
            transactions=[
                {
                    "row_number": tx.source_row_number or idx,
                    "transaction_date": tx.transaction_date,
                    "description": tx.reference_text,
                    "credit_amount": tx.amount if tx.direction != "debit" else None,
                    "debit_amount": tx.amount if tx.direction == "debit" else None,
                    "transaction_reference": tx.external_reference,
                    "sender_name": tx.sender_name,
                    "receiver_name": tx.receiver_name,
                    "currency": tx.currency,
                    "field_evidence": [ev.model_dump() for ev in tx.field_evidence],
                }
                for idx, tx in enumerate(parsed.bank_transactions, start=1)
            ],
            warnings=list(parsed.warnings),
        )
        extracted_data, transactions, all_evidence, val_errors = _normalize_bank_statement(
            bs_payload,
            document_id=document_id,
            source_file=source_file,
            raw_text=raw_text,
        )
        all_warnings = list(dict.fromkeys([*parsed.warnings, *val_errors]))
        requires_review = bool(all_warnings) or any(t.extraction_status == "needs_review" for t in transactions)
        return DocumentExtractionResult(
            document_id=document_id,
            document_type=doc_type,
            extraction_status="needs_review" if requires_review else "extracted",
            extracted_data=extracted_data,
            records=[],
            bank_transactions=transactions,
            raw_text=raw_text,
            field_evidence=all_evidence,
            validation_errors=val_errors,
            requires_review=requires_review,
            warnings=all_warnings,
        )

    if doc_type == "payment_receipt" and parsed.bank_transactions:
        tx = parsed.bank_transactions[0]
        pa_payload = GeminiPaymentAdvicePayload(
            transaction_reference=tx.external_reference,
            utr_reference=tx.external_reference,
            transaction_date=tx.transaction_date,
            sender=tx.sender_name,
            receiver=tx.receiver_name,
            amount=tx.amount,
            currency=tx.currency,
            direction=tx.direction,
            payment_description=tx.reference_text,
            field_evidence=tx.field_evidence,
            warnings=list(parsed.warnings),
        )
        extracted_data, transactions, all_evidence, val_errors = _normalize_payment_advice(
            pa_payload,
            document_id=document_id,
            source_file=source_file,
            raw_text=raw_text,
        )
        all_warnings = list(dict.fromkeys([*parsed.warnings, *val_errors]))
        requires_review = bool(all_warnings)
        return DocumentExtractionResult(
            document_id=document_id,
            document_type=doc_type,
            extraction_status="needs_review" if requires_review else "extracted",
            extracted_data=extracted_data,
            records=[],
            bank_transactions=transactions,
            raw_text=raw_text,
            field_evidence=all_evidence,
            validation_errors=val_errors,
            requires_review=requires_review,
            warnings=all_warnings,
        )

    if parsed.records:
        rec = parsed.records[0]
        rec_type = rec.record_type
        if rec_type == "purchase_order":
            po_payload = GeminiPurchaseOrderPayload(
                po_number=rec.record_number,
                po_date=rec.issue_date,
                buyer=rec.buyer_name,
                seller=rec.seller_name,
                currency=rec.currency,
                total_amount=rec.total_amount,
                line_items=[
                    {
                        "description": li.description,
                        "ordered_quantity": li.quantity,
                        "unit_price": li.unit_price,
                        "line_total": li.line_total,
                    }
                    for li in rec.line_items
                ],
                field_evidence=rec.field_evidence,
                warnings=list(parsed.warnings),
            )
            extracted_data, records, all_evidence, val_errors = _normalize_purchase_order(
                po_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
        elif rec_type == "grn":
            grn_items = [
                {
                    "description": li.description,
                    "received_quantity": rec.received_quantity or li.quantity,
                    "accepted_quantity": rec.accepted_quantity or li.quantity,
                }
                for li in rec.line_items
            ]
            if not grn_items and (rec.accepted_quantity or rec.received_quantity):
                grn_items = [
                    {
                        "description": "Received Goods",
                        "received_quantity": rec.received_quantity or rec.accepted_quantity,
                        "accepted_quantity": rec.accepted_quantity,
                    }
                ]
            grn_payload = GeminiGRNPayload(
                grn_number=rec.record_number,
                associated_po_reference=rec.purchase_order_reference,
                supplier=rec.seller_name,
                buyer=rec.buyer_name,
                receipt_date=rec.issue_date,
                currency=rec.currency,
                line_items=grn_items,
                field_evidence=rec.field_evidence,
                warnings=list(parsed.warnings),
            )
            extracted_data, records, all_evidence, val_errors = _normalize_grn(
                grn_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
        elif rec_type == "delivery_note":
            dn_payload = GeminiDeliveryNotePayload(
                delivery_note_number=rec.record_number,
                po_reference=rec.purchase_order_reference,
                invoice_reference=rec.invoice_reference,
                delivery_date=rec.issue_date,
                supplier=rec.seller_name,
                recipient=rec.buyer_name,
                delivered_quantities=rec.accepted_quantity or rec.received_quantity,
                currency=rec.currency,
                line_items=[
                    {"description": li.description, "delivered_quantity": li.quantity}
                    for li in rec.line_items
                ],
                field_evidence=rec.field_evidence,
                warnings=list(parsed.warnings),
            )
            extracted_data, records, all_evidence, val_errors = _normalize_delivery_note(
                dn_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
            if records:
                extra_patch = dict(records[0].extraction_data)
                if rec.grn_reference and str(rec.grn_reference).strip():
                    extra_patch.setdefault("grn_reference", str(rec.grn_reference).strip())
                if rec.delivery_note_reference and str(rec.delivery_note_reference).strip():
                    extra_patch.setdefault("delivery_note_reference", str(rec.delivery_note_reference).strip())
                if rec.tax_amount and str(rec.tax_amount).strip():
                    try:
                        parsed_tax = parse_decimal_value(rec.tax_amount)
                        if parsed_tax is not None:
                            extra_patch.setdefault("tax_amount", str(parsed_tax))
                    except ValueError:
                        pass
                records[0] = records[0].model_copy(update={"extraction_data": extra_patch})
        else:
            inv_payload = GeminiInvoicePayload(
                invoice_number=rec.record_number,
                invoice_date=rec.issue_date,
                due_date=rec.due_date,
                po_reference=rec.purchase_order_reference,
                buyer=rec.buyer_name,
                seller=rec.seller_name,
                currency=rec.currency,
                tax_amount=rec.tax_amount,
                total_amount=rec.total_amount,
                line_items=[
                    {
                        "description": li.description,
                        "quantity": li.quantity,
                        "unit_price": li.unit_price,
                        "line_total": li.line_total,
                    }
                    for li in rec.line_items
                ],
                field_evidence=rec.field_evidence,
                warnings=list(parsed.warnings),
            )
            extracted_data, records, all_evidence, val_errors = _normalize_invoice(
                inv_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
                strict_required=False,
            )

        all_warnings = list(dict.fromkeys([*parsed.warnings, *val_errors]))
        requires_review = bool(all_warnings) or any(r.extraction_status == "needs_review" for r in records)
        return DocumentExtractionResult(
            document_id=document_id,
            document_type=doc_type,
            extraction_status="needs_review" if requires_review else "extracted",
            extracted_data=extracted_data,
            records=records,
            bank_transactions=[],
            raw_text=raw_text,
            field_evidence=all_evidence,
            validation_errors=val_errors,
            requires_review=requires_review,
            warnings=all_warnings,
        )

    unknown_data = UnknownDocumentExtractedData(
        reason="No financial records or bank transactions were extracted from the document."
    )
    msg = unknown_data.reason
    all_warnings = list(dict.fromkeys([*parsed.warnings, msg]))
    return DocumentExtractionResult(
        document_id=document_id,
        document_type=doc_type,
        extraction_status="needs_review",
        extracted_data=unknown_data,
        records=[],
        bank_transactions=[],
        raw_text=raw_text,
        field_evidence=[],
        validation_errors=[msg],
        requires_review=True,
        warnings=all_warnings,
    )


def _infer_payload_type(raw_obj: dict[str, Any], hint: Optional[DocumentType]) -> Optional[DocumentType]:
    if hint and hint in TYPE_EXTRACTION_SCHEMAS:
        return hint
    if "po_number" in raw_obj:
        return "purchase_order"
    if "grn_number" in raw_obj:
        return "grn"
    if "invoice_number" in raw_obj:
        return "invoice"
    if "transactions" in raw_obj and ("bank_name" in raw_obj or "opening_balance" in raw_obj or "account_identification" in raw_obj):
        return "bank_statement"
    if "utr_reference" in raw_obj or "payment_description" in raw_obj or "remittance_details" in raw_obj:
        return "payment_receipt"
    if "credit_note_number" in raw_obj:
        return "credit_note"
    if "debit_note_number" in raw_obj:
        return "debit_note"
    if "delivery_note_number" in raw_obj:
        return "delivery_note"
    return None


def validate_extraction_payload(
    raw_payload: Union[str, dict[str, Any]],
    *,
    document_id: Optional[UUID] = None,
    source_file: Optional[str] = None,
    raw_text: str = "",
    document_type: Optional[DocumentType] = None,
    document_type_hint: Optional[DocumentType] = None,
    classification: Optional[DocumentClassificationResult] = None,
    model_used: Optional[str] = None,
) -> DocumentExtractionResult:
    """Validate raw JSON/dict extraction output against the type-specific Pydantic schema."""
    effective_type: Optional[DocumentType] = (
        classification.document_type
        if classification is not None
        else (document_type or document_type_hint)
    )
    if effective_type is not None:
        effective_type = normalize_document_type(effective_type)

    try:
        raw_obj: dict[str, Any] = (
            json.loads(_strip_json_code_fences(raw_payload))
            if isinstance(raw_payload, str)
            else dict(raw_payload)
        )
    except (ValueError, json.JSONDecodeError, TypeError) as exc:
        return DocumentExtractionResult(
            document_id=document_id,
            document_type=effective_type or "other",
            classification_confidence=classification.confidence if classification else None,
            classification_evidence=list(classification.classification_evidence) if classification else [],
            candidate_types=list(classification.candidate_types) if classification else [],
            extraction_status="failed",
            raw_text=raw_text,
            validation_errors=[f"Extracted payload is not valid JSON: {exc}"],
            requires_review=True,
            error_code="VALIDATION_ERROR",
            error_message=f"Extracted payload failed schema validation: {exc}",
            retryable=True,
            model_used=model_used,
        )

    is_legacy_shape = "records" in raw_obj or "bank_transactions" in raw_obj
    if is_legacy_shape and document_type is None and classification is None:
        try:
            legacy_parsed = GeminiExtractionPayload.model_validate(raw_obj)
            res = _convert_legacy_payload(
                legacy_parsed,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
            return res.model_copy(update={"model_used": model_used})
        except (ValidationError, ValueError) as exc:
            return DocumentExtractionResult(
                document_id=document_id,
                document_type=effective_type or "other",
                extraction_status="failed",
                raw_text=raw_text,
                validation_errors=[f"Extracted payload failed schema validation: {exc}"],
                requires_review=True,
                error_code="VALIDATION_ERROR",
                error_message=f"Extracted payload failed schema validation: {exc}",
                retryable=True,
                model_used=model_used,
            )

    resolved_type = _infer_payload_type(raw_obj, effective_type)
    if resolved_type is None or resolved_type not in TYPE_EXTRACTION_SCHEMAS:
        reason = "Unsupported or unknown document type; automated extraction skipped."
        return DocumentExtractionResult(
            document_id=document_id,
            document_type="other",
            classification_confidence=classification.confidence if classification else None,
            classification_evidence=list(classification.classification_evidence) if classification else [],
            candidate_types=list(classification.candidate_types) if classification else [],
            extraction_status="needs_review",
            extracted_data=UnknownDocumentExtractedData(
                reason=reason,
                candidate_types=list(classification.candidate_types) if classification else [],
            ),
            raw_text=raw_text,
            validation_errors=[reason],
            requires_review=True,
            warnings=[reason],
            model_used=model_used,
        )

    schema_cls = TYPE_EXTRACTION_SCHEMAS[resolved_type]
    try:
        typed_payload = schema_cls.model_validate(raw_obj)
    except (ValidationError, ValueError) as exc:
        return DocumentExtractionResult(
            document_id=document_id,
            document_type=resolved_type,
            classification_confidence=classification.confidence if classification else None,
            classification_evidence=list(classification.classification_evidence) if classification else [],
            candidate_types=list(classification.candidate_types) if classification else [],
            extraction_status="failed",
            raw_text=raw_text,
            validation_errors=[f"Extracted {resolved_type} payload failed schema validation: {exc}"],
            requires_review=True,
            error_code="VALIDATION_ERROR",
            error_message=f"Extracted payload failed schema validation: {exc}",
            retryable=True,
            model_used=model_used,
        )

    records: list[NormalizedFinancialRecord] = []
    transactions: list[NormalizedBankTransaction] = []
    extracted_data: ExtractedDataPayload
    all_evidence: list[FieldEvidence] = []
    val_errors: list[str] = []

    try:
        if isinstance(typed_payload, GeminiPurchaseOrderPayload):
            extracted_data, records, all_evidence, val_errors = _normalize_purchase_order(
                typed_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
        elif isinstance(typed_payload, GeminiGRNPayload):
            extracted_data, records, all_evidence, val_errors = _normalize_grn(
                typed_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
        elif isinstance(typed_payload, GeminiInvoicePayload):
            extracted_data, records, all_evidence, val_errors = _normalize_invoice(
                typed_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
        elif isinstance(typed_payload, GeminiBankStatementPayload):
            extracted_data, transactions, all_evidence, val_errors = _normalize_bank_statement(
                typed_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
        elif isinstance(typed_payload, GeminiPaymentAdvicePayload):
            extracted_data, transactions, all_evidence, val_errors = _normalize_payment_advice(
                typed_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
        elif isinstance(typed_payload, GeminiDeliveryNotePayload):
            extracted_data, records, all_evidence, val_errors = _normalize_delivery_note(
                typed_payload,
                document_id=document_id,
                source_file=source_file,
                raw_text=raw_text,
            )
        elif isinstance(typed_payload, (GeminiCreditNotePayload, GeminiDebitNotePayload)):
            extracted_data, all_evidence, val_errors = _normalize_adjustment_note(
                typed_payload,
                raw_text=raw_text,
            )
        else:  # pragma: no cover
            raise ValueError(f"Unsupported payload schema: {type(typed_payload).__name__}")
    except ValueError as exc:
        return DocumentExtractionResult(
            document_id=document_id,
            document_type=resolved_type,
            classification_confidence=classification.confidence if classification else None,
            classification_evidence=list(classification.classification_evidence) if classification else [],
            candidate_types=list(classification.candidate_types) if classification else [],
            extraction_status="failed",
            raw_text=raw_text,
            validation_errors=[f"Extracted value normalization failed: {exc}"],
            requires_review=True,
            error_code="VALIDATION_ERROR",
            error_message=f"Extracted value normalization failed: {exc}",
            retryable=True,
            model_used=model_used,
        )

    payload_warnings = [str(w).strip() for w in getattr(typed_payload, "warnings", []) if str(w).strip()]
    cls_reasons = list(classification.review_reasons) if classification else []
    combined_errors = list(dict.fromkeys([*cls_reasons, *val_errors]))
    all_warnings = list(dict.fromkeys([*payload_warnings, *combined_errors]))

    requires_review = bool(
        (classification.requires_review if classification else False)
        or combined_errors
        or payload_warnings
        or any(r.extraction_status == "needs_review" for r in records)
        or any(t.extraction_status == "needs_review" for t in transactions)
    )
    if requires_review:
        records = [r.model_copy(update={"extraction_status": "needs_review"}) for r in records]
        transactions = [t.model_copy(update={"extraction_status": "needs_review"}) for t in transactions]

    doc_status: ExtractionStatus = "needs_review" if requires_review else "extracted"

    return DocumentExtractionResult(
        document_id=document_id,
        document_type=resolved_type,
        classification_confidence=classification.confidence if classification else None,
        classification_evidence=list(classification.classification_evidence) if classification else [],
        candidate_types=list(classification.candidate_types) if classification else [],
        extraction_status=doc_status,
        extracted_data=extracted_data,
        records=records,
        bank_transactions=transactions,
        raw_text=raw_text,
        field_evidence=all_evidence,
        validation_errors=combined_errors,
        requires_review=requires_review,
        warnings=all_warnings,
        model_used=model_used,
    )


def extract_document_data(
    processed_doc: ProcessedDocument,
    *,
    document_type_hint: Optional[DocumentType] = None,
    llm_client: Optional[StructuredLLMClient] = None,
    gemini_config: Optional[GeminiConfig] = None,
    classification_config: Optional[ClassificationConfig] = None,
    precomputed_classification: Optional[DocumentClassificationResult] = None,
) -> DocumentExtractionResult:
    """Classify a processed document, dispatch to its type-specific Gemini schema, and normalize."""
    initial_type = normalize_document_type(document_type_hint or processed_doc.document_type_hint)

    if processed_doc.processing_status == "failed" or not processed_doc.raw_text.strip():
        return DocumentExtractionResult(
            document_id=processed_doc.document_id,
            document_type=initial_type,
            extraction_status="failed",
            raw_text=processed_doc.raw_text,
            validation_errors=[processed_doc.error_message or "Document has no extracted text to parse."],
            requires_review=True,
            error_code=processed_doc.error_code or "PROCESSING_FAILED",
            error_message=processed_doc.error_message or "Document has no extracted text to parse.",
            retryable=False,
        )

    client: StructuredLLMClient = llm_client or GeminiStructuredClient(config=gemini_config)
    cls_cfg = classification_config or ClassificationConfig.from_env()

    try:
        classification = precomputed_classification or classify_document(
            processed_doc,
            llm_client=client,
            gemini_config=gemini_config,
            classification_config=cls_cfg,
        )
    except GeminiExtractionError as exc:
        return DocumentExtractionResult(
            document_id=processed_doc.document_id,
            document_type="other",
            extraction_status="failed",
            raw_text=processed_doc.raw_text,
            validation_errors=[str(exc)],
            requires_review=True,
            error_code=exc.code,
            error_message=str(exc),
            retryable=exc.retryable,
            model_used=getattr(client, "model_name", None),
        )
    except Exception:
        return DocumentExtractionResult(
            document_id=processed_doc.document_id,
            document_type="other",
            extraction_status="failed",
            raw_text=processed_doc.raw_text,
            validation_errors=["Unexpected error during document classification."],
            requires_review=True,
            error_code="PROCESSING_FAILED",
            error_message="Unexpected error during document classification.",
            retryable=True,
            model_used=getattr(client, "model_name", None),
        )

    # Gate: unknown, unsupported, ambiguous, or extremely low-confidence documents NEVER enter extraction
    # and NEVER silently default to invoice.
    if (
        classification.document_type not in TYPE_EXTRACTION_SCHEMAS
        or classification.is_ambiguous
        or classification.confidence < cls_cfg.min_extraction_confidence
    ):
        resolved_doc_type: DocumentType = (
            "other"
            if (classification.is_ambiguous or classification.document_type not in TYPE_EXTRACTION_SCHEMAS)
            else classification.document_type
        )
        reasons = list(classification.review_reasons)
        if classification.confidence < cls_cfg.min_extraction_confidence:
            msg = (
                f"Classification confidence ({classification.confidence:.2f}) is below minimum "
                f"extraction threshold ({cls_cfg.min_extraction_confidence:.2f})."
            )
            if msg not in reasons:
                reasons.append(msg)
        if not reasons:
            reasons.append("Document could not be confidently classified and requires human review.")

        return DocumentExtractionResult(
            document_id=processed_doc.document_id,
            document_type=resolved_doc_type,
            classification_confidence=classification.confidence,
            classification_evidence=list(classification.classification_evidence),
            candidate_types=list(classification.candidate_types),
            extraction_status="needs_review",
            extracted_data=UnknownDocumentExtractedData(
                reason=" ".join(reasons),
                detected_summary=(
                    classification.classification_evidence[0]
                    if classification.classification_evidence
                    else None
                ),
                candidate_types=list(classification.candidate_types),
            ),
            records=[],
            bank_transactions=[],
            raw_text=processed_doc.raw_text,
            field_evidence=[],
            validation_errors=reasons,
            requires_review=True,
            warnings=reasons,
            model_used=classification.model_used or getattr(client, "model_name", None),
        )

    target_type = classification.document_type
    response_schema = TYPE_EXTRACTION_SCHEMAS[target_type]
    sys_instruction, typed_prompt = build_typed_extraction_prompt(target_type, processed_doc)

    try:
        raw_json = client.extract_structured(
            prompt=typed_prompt,
            response_schema=response_schema,
            system_instruction=sys_instruction,
        )
    except GeminiExtractionError as exc:
        return DocumentExtractionResult(
            document_id=processed_doc.document_id,
            document_type=target_type,
            classification_confidence=classification.confidence,
            classification_evidence=list(classification.classification_evidence),
            candidate_types=list(classification.candidate_types),
            extraction_status="failed",
            raw_text=processed_doc.raw_text,
            validation_errors=[str(exc)],
            requires_review=True,
            error_code=exc.code,
            error_message=str(exc),
            retryable=exc.retryable,
            model_used=getattr(client, "model_name", None),
        )
    except Exception:
        return DocumentExtractionResult(
            document_id=processed_doc.document_id,
            document_type=target_type,
            classification_confidence=classification.confidence,
            classification_evidence=list(classification.classification_evidence),
            candidate_types=list(classification.candidate_types),
            extraction_status="failed",
            raw_text=processed_doc.raw_text,
            validation_errors=["Unexpected error during structured extraction."],
            requires_review=True,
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
        document_type=target_type,
        classification=classification,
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
        if key == "extraction_status":
            continue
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
    existing_corrected = set(updated_data.get("corrected_fields") or [])
    existing_corrected.update(changed_fields.keys())
    updated_data["corrected_fields"] = sorted(existing_corrected)
    patch["extraction_data"] = updated_data
    requested_status = corrections.get("extraction_status")
    patch["extraction_status"] = (
        requested_status
        if requested_status in {"extracted", "needs_review", "verified"}
        else "verified"
    )

    return NormalizedFinancialRecord.model_validate({**record.model_dump(), **patch})
