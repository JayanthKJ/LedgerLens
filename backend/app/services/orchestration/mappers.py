"""ORM <-> Pydantic domain schema mappers."""

from __future__ import annotations

from typing import Any, Optional

from app.models import (
    BankTransaction,
    FinancialRecord,
    InvoiceAdjustmentRecord,
    PaymentMatch,
    TransactionLink,
)
from app.services.extraction.schemas import (
    FieldEvidence,
    LineItem,
    NormalizedBankTransaction,
    NormalizedFinancialRecord,
)
from app.services.reconciliation.schemas import ExistingPaymentMatch, InvoiceAdjustmentInput
from app.services.record_linking.schemas import ExistingTransactionLink


def orm_record_to_normalized(record: FinancialRecord) -> NormalizedFinancialRecord:
    """Convert a persisted FinancialRecord ORM row into NormalizedFinancialRecord."""
    raw_extra = dict(record.extraction_data or {})
    raw_line_items = raw_extra.pop("line_items", []) or []
    raw_warnings = raw_extra.pop("validation_warnings", []) or []

    buyer_name: Optional[str] = (
        record.buyer_party.legal_name if record.buyer_party is not None else raw_extra.pop("buyer_name", None)
    )
    seller_name: Optional[str] = (
        record.seller_party.legal_name if record.seller_party is not None else raw_extra.pop("seller_name", None)
    )

    line_items = [LineItem.model_validate(item) for item in raw_line_items]
    field_evidence = [FieldEvidence.model_validate(ev) for ev in (record.field_evidence or [])]

    return NormalizedFinancialRecord(
        record_id=record.id,
        document_id=record.document_id,
        source_file=record.document.original_filename if record.document is not None else None,
        record_type=record.record_type,  # type: ignore[arg-type]
        record_number=record.record_number,
        buyer_name=buyer_name,
        seller_name=seller_name,
        issue_date=record.issue_date,
        due_date=record.due_date,
        currency=record.currency.strip() if record.currency else None,
        total_amount=record.total_amount,
        line_items=line_items,
        extraction_data=raw_extra,
        field_evidence=field_evidence,
        extraction_status=record.extraction_status,  # type: ignore[arg-type]
        validation_warnings=list(raw_warnings),
    )


def orm_payment_to_normalized(
    tx: BankTransaction,
    *,
    payment_evidence: Optional[dict[str, Any]] = None,
) -> NormalizedBankTransaction:
    """Convert a persisted BankTransaction ORM row into NormalizedBankTransaction."""
    ev_entry = (payment_evidence or {}).get(str(tx.id), {})
    raw_evidence = ev_entry.get("field_evidence", [])
    raw_warnings = ev_entry.get("validation_warnings", [])
    ext_status = ev_entry.get("extraction_status", "extracted")

    return NormalizedBankTransaction(
        payment_id=tx.id,
        document_id=tx.document_id,
        source_file=tx.document.original_filename if tx.document is not None else None,
        external_reference=tx.external_reference,
        transaction_date=tx.transaction_date,
        amount=tx.amount,
        currency=tx.currency.strip() if tx.currency else None,
        direction=tx.direction,  # type: ignore[arg-type]
        sender_name=tx.sender_name,
        receiver_name=tx.receiver_name,
        reference_text=tx.reference_text,
        source_row_number=tx.source_row_number,
        event_role=tx.event_role,  # type: ignore[arg-type]
        payment_method=tx.payment_method,  # type: ignore[arg-type]
        verification_status=tx.verification_status,
        is_duplicate=bool(tx.is_duplicate),
        field_evidence=[FieldEvidence.model_validate(ev) for ev in raw_evidence],
        extraction_status=ext_status,
        validation_warnings=list(raw_warnings),
    )


def orm_link_to_existing(link: TransactionLink) -> ExistingTransactionLink:
    """Convert a persisted TransactionLink ORM row into ExistingTransactionLink."""
    return ExistingTransactionLink(
        id=link.id,
        source_record_id=link.source_record_id,
        target_record_id=link.target_record_id,
        relationship_type=link.relationship_type,  # type: ignore[arg-type]
        status=link.status,  # type: ignore[arg-type]
    )


def orm_match_to_existing(
    match: PaymentMatch,
    *,
    currency: Optional[str] = None,
) -> ExistingPaymentMatch:
    """Convert a persisted PaymentMatch ORM row into ExistingPaymentMatch."""
    resolved_currency = currency or match.currency
    if resolved_currency is None and match.payment is not None and match.payment.currency:
        resolved_currency = match.payment.currency.strip()
    elif resolved_currency is None and match.invoice_record is not None and match.invoice_record.currency:
        resolved_currency = match.invoice_record.currency.strip()

    return ExistingPaymentMatch(
        id=match.id,
        payment_id=match.payment_id,
        invoice_record_id=match.invoice_record_id,
        allocated_amount=match.allocated_amount,
        currency=resolved_currency.strip() if resolved_currency else None,
        confidence_score=match.confidence_score,
        match_status=match.match_status,  # type: ignore[arg-type]
        allocation_method=match.allocation_method,  # type: ignore[arg-type]
        evidence_reference=match.evidence_reference,
        is_overpayment=bool(match.is_overpayment),
        verified_at=match.verified_at,
        reversed_at=match.reversed_at,
        reversal_reason=match.reversal_reason,
        match_reasons=list(match.match_reasons or []),
    )


def orm_adjustment_to_input(adj: InvoiceAdjustmentRecord) -> InvoiceAdjustmentInput:
    """Convert a persisted InvoiceAdjustmentRecord ORM row into domain input."""
    return InvoiceAdjustmentInput(
        id=adj.id,
        invoice_record_id=adj.invoice_record_id,
        adjustment_type=adj.adjustment_type,  # type: ignore[arg-type]
        adjustment_amount=adj.adjustment_amount,
        currency=adj.currency.strip().upper(),
        effective_date=adj.effective_date,
        verification_status=adj.verification_status,
        reference_number=adj.reference_number,
        notes=adj.notes,
    )


def build_record_extraction_data(record: NormalizedFinancialRecord) -> dict[str, Any]:
    """Build JSONB payload for financial_records.extraction_data preserving line items and history."""
    payload = dict(record.extraction_data or {})
    if record.line_items:
        payload["line_items"] = [item.model_dump(mode="json") for item in record.line_items]
    else:
        payload.setdefault("line_items", [])
    if record.validation_warnings:
        payload["validation_warnings"] = list(record.validation_warnings)
    else:
        payload.pop("validation_warnings", None)
    return payload
