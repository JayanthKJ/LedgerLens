"""Document upload, storage, processing, and extraction persistence orchestration."""

from __future__ import annotations

from datetime import datetime, time, timezone
from decimal import Decimal
import logging
from pathlib import Path
import re
from typing import Any, Optional, Union
from uuid import UUID, uuid4

from fastapi import UploadFile
from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.core.config import Settings
from app.core.exceptions import (
    DocumentNotFoundError,
    DuplicateDocumentError,
    FileTooLargeError,
    ProcessingFailedError,
    UnsupportedFileTypeError,
    ValidationAppError,
)
from app.models import (
    BankTransaction,
    Discrepancy,
    Document,
    DocumentExtraction,
    FinancialRecord,
    InvoiceAdjustmentRecord,
    InvoiceStatusHistoryRecord,
    PaymentEvidenceLink,
    utc_now,
)
from app.models.enums import DOCUMENT_TYPES, PROCESSING_STATUSES
from app.services.document_processing import (
    SUPPORTED_MIME_TYPES,
    compute_sha256,
    detect_mime_type,
    process_document,
)
from app.services.extraction import (
    ClassificationConfig,
    GeminiConfig,
    StructuredLLMClient,
    extract_document_data,
)
from app.services.extraction.schemas import (
    AdjustmentNoteExtractedData,
    ClassificationCandidate,
    DocumentExtractionResult,
    ExtractedDataPayload,
    FieldEvidence,
    NormalizedBankTransaction,
    NormalizedFinancialRecord,
    UnknownDocumentExtractedData,
)

from .linking_service import sync_record_links
from .mappers import (
    build_record_extraction_data,
    orm_payment_to_normalized,
    orm_record_to_normalized,
)
from .party_service import get_or_create_party
from app.services.record_linking.party_matching import parties_match

logger = logging.getLogger(__name__)

_MIME_TO_EXTENSION = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
}


def _sanitize_filename(raw_name: Optional[str]) -> str:
    candidate = Path(raw_name or "uploaded_document").name.strip()
    candidate = re.sub(r"[\x00-\x1f\x7f<>:\"/\\|?*]+", "_", candidate)
    if not candidate or candidate in {".", ".."}:
        candidate = "uploaded_document"
    return candidate[:255]


def _normalize_external_ref(value: Optional[str]) -> Optional[str]:
    if not value or not value.strip():
        return None
    return re.sub(r"\s+", "", value.strip().upper())


def _infer_payment_method(reference_text: Optional[str]) -> str:
    if not reference_text:
        return "unknown"
    upper = reference_text.upper()
    for kw, method in (
        ("NEFT", "neft"),
        ("RTGS", "rtgs"),
        ("IMPS", "imps"),
        ("WIRE", "wire"),
        ("ACH", "ach"),
        ("CHECK", "check"),
        ("CHEQUE", "check"),
        ("CARD", "card"),
    ):
        if kw in upper:
            return method
    return "unknown"


async def upload_document_file(
    db: Session,
    *,
    upload_file: UploadFile,
    document_type: Optional[str],
    settings: Settings,
) -> Document:
    """Validate, deduplicate by SHA-256, store safely, and persist Document metadata."""
    resolved_type = "other"
    if document_type is not None and document_type.strip():
        raw_hint = document_type.strip().lower()
        hint_aliases = {
            "auto": "other",
            "auto_detect": "other",
            "goods_receipt_note": "grn",
            "payment_advice": "payment_receipt",
            "bank_transaction": "payment_receipt",
            "unknown": "other",
            "unsupported": "other",
        }
        resolved_type = hint_aliases.get(raw_hint, document_type.strip())
        if resolved_type not in DOCUMENT_TYPES:
            raise ValidationAppError(
                f"Unsupported document_type '{resolved_type}'. Allowed: {', '.join(DOCUMENT_TYPES)}."
            )

    max_bytes = settings.max_upload_size_bytes
    chunks: list[bytes] = []
    total_size = 0
    while True:
        chunk = await upload_file.read(1024 * 1024)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > max_bytes:
            raise FileTooLargeError(settings.max_upload_size_mb)
        chunks.append(chunk)

    content = b"".join(chunks)
    if not content:
        raise ValidationAppError("Uploaded file is empty.")

    safe_filename = _sanitize_filename(upload_file.filename)
    detected_mime = detect_mime_type(
        content,
        filename=safe_filename,
        declared_mime=upload_file.content_type,
    )
    if detected_mime not in SUPPORTED_MIME_TYPES:
        raise UnsupportedFileTypeError(
            f"Unsupported file type '{detected_mime}'. Supported types are PDF, PNG, and JPEG."
        )

    checksum = compute_sha256(content)
    existing = db.scalars(
        select(Document).where(Document.sha256_checksum == checksum)
    ).first()
    if existing is not None:
        raise DuplicateDocumentError(
            existing_document_id=str(existing.id),
            existing_file_name=existing.original_filename,
            sha256_checksum=checksum,
        )

    doc_id = uuid4()
    ext = _MIME_TO_EXTENSION[detected_mime]
    upload_dir = settings.upload_dir.resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)
    storage_file = (upload_dir / f"{doc_id}{ext}").resolve()
    if storage_file.parent != upload_dir:
        raise ValidationAppError("Invalid target storage location.")

    storage_file.write_bytes(content)

    doc = Document(
        id=doc_id,
        original_filename=safe_filename,
        storage_path=str(storage_file),
        mime_type=detected_mime,
        file_size_bytes=len(content),
        sha256_checksum=checksum,
        document_type=resolved_type,
        processing_status="uploaded",
        uploaded_at=utc_now(),
    )

    try:
        db.add(doc)
        db.commit()
        db.refresh(doc)
        return doc
    except IntegrityError:
        db.rollback()
        if storage_file.exists():
            storage_file.unlink(missing_ok=True)
        dup = db.scalars(select(Document).where(Document.sha256_checksum == checksum)).first()
        if dup is not None:
            raise DuplicateDocumentError(
                existing_document_id=str(dup.id),
                existing_file_name=dup.original_filename,
                sha256_checksum=checksum,
            )
        raise
    except Exception:
        db.rollback()
        if storage_file.exists():
            storage_file.unlink(missing_ok=True)
        raise


def list_documents(
    db: Session,
    *,
    document_type: Optional[str] = None,
    processing_status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Document], int]:
    """List uploaded documents with filtering and pagination."""
    if document_type is not None and document_type not in DOCUMENT_TYPES:
        raise ValidationAppError(
            f"Unsupported document_type '{document_type}'. Allowed: {', '.join(DOCUMENT_TYPES)}."
        )
    if processing_status is not None and processing_status not in PROCESSING_STATUSES:
        raise ValidationAppError(
            f"Unsupported processing_status '{processing_status}'. Allowed: {', '.join(PROCESSING_STATUSES)}."
        )

    filters = []
    if document_type is not None:
        filters.append(Document.document_type == document_type)
    if processing_status is not None:
        filters.append(Document.processing_status == processing_status)

    total = db.scalar(select(func.count(Document.id)).where(*filters)) or 0
    rows = db.scalars(
        select(Document)
        .options(
            selectinload(Document.extraction),
            selectinload(Document.bank_transactions),
            selectinload(Document.financial_records),
        )
        .where(*filters)
        .order_by(Document.uploaded_at.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return list(rows), int(total)


def get_document_or_404(db: Session, document_id: UUID) -> Document:
    """Fetch Document with linked record IDs or raise DocumentNotFoundError."""
    doc = db.scalars(
        select(Document)
        .options(selectinload(Document.financial_records))
        .where(Document.id == document_id)
    ).first()
    if doc is None:
        raise DocumentNotFoundError()
    return doc


def resolve_document_file(db: Session, document_id: UUID, settings: Settings) -> tuple[Document, Path]:
    """Resolve safe stored file path on disk without ever exposing server paths to callers."""
    doc = get_document_or_404(db, document_id)
    stored_path = Path(doc.storage_path).resolve()
    upload_dir = settings.upload_dir.resolve()
    try:
        stored_path.relative_to(upload_dir)
    except ValueError:
        logger.error("Stored path outside configured upload directory for document %s", doc.id)
        raise DocumentNotFoundError("The stored document file could not be accessed.")

    if not stored_path.is_file():
        raise DocumentNotFoundError("The original document file is missing from storage.")
    return doc, stored_path


def queue_document_processing(db: Session, document_id: UUID) -> Document:
    """Validate processing state and transition document to 'queued'."""
    doc = db.scalars(
        select(Document).where(Document.id == document_id).with_for_update()
    ).first()
    if doc is None:
        raise DocumentNotFoundError()

    if doc.processing_status in {"queued", "processing"}:
        raise ProcessingFailedError(
            f"Document processing is already {doc.processing_status}.",
            status_code=409,
        )
    if doc.processing_status == "processed":
        raise ProcessingFailedError(
            "Document has already been processed; duplicate processing is prevented.",
            status_code=409,
        )

    doc.processing_status = "queued"
    doc.error_message = None
    db.commit()
    db.refresh(doc)
    return doc


_EXTRACTED_DATA_ADAPTER = TypeAdapter(ExtractedDataPayload)


def _sync_record_into_extracted_data(
    raw_extracted_data: Optional[dict[str, Any]],
    record: Optional[NormalizedFinancialRecord],
) -> Optional[ExtractedDataPayload]:
    if not raw_extracted_data:
        return None
    merged = dict(raw_extracted_data)
    if record is not None:
        schema_type = merged.get("schema_type")
        if schema_type == "purchase_order":
            merged["po_number"] = record.record_number
            merged["po_date"] = record.issue_date.isoformat() if record.issue_date else None
            merged["buyer"] = record.buyer_name
            merged["seller"] = record.seller_name
            merged["currency"] = record.currency
            merged["total_amount"] = str(record.total_amount) if record.total_amount is not None else None
        elif schema_type == "grn":
            merged["grn_number"] = record.record_number
            merged["receipt_date"] = record.issue_date.isoformat() if record.issue_date else None
            merged["buyer"] = record.buyer_name
            merged["supplier"] = record.seller_name
            merged["currency"] = record.currency
            if "purchase_order_reference" in record.extraction_data:
                merged["associated_po_reference"] = record.extraction_data.get("purchase_order_reference")
        elif schema_type == "invoice":
            merged["invoice_number"] = record.record_number
            merged["invoice_date"] = record.issue_date.isoformat() if record.issue_date else None
            merged["due_date"] = record.due_date.isoformat() if record.due_date else None
            merged["buyer"] = record.buyer_name
            merged["seller"] = record.seller_name
            merged["currency"] = record.currency
            merged["total_amount"] = str(record.total_amount) if record.total_amount is not None else None
            if "purchase_order_reference" in record.extraction_data:
                merged["po_reference"] = record.extraction_data.get("purchase_order_reference")
        elif schema_type == "delivery_note":
            merged["delivery_note_number"] = record.record_number
            merged["delivery_date"] = record.issue_date.isoformat() if record.issue_date else None
            merged["recipient"] = record.buyer_name
            merged["supplier"] = record.seller_name
            merged["currency"] = record.currency
            if "purchase_order_reference" in record.extraction_data:
                merged["po_reference"] = record.extraction_data.get("purchase_order_reference")
    return _EXTRACTED_DATA_ADAPTER.validate_python(merged)


def _upsert_document_extraction(
    db: Session,
    *,
    document_id: UUID,
    document_type: str,
    classification_confidence: Optional[Decimal],
    classification_evidence: list[str],
    candidate_types: list[dict[str, Any]],
    extraction_status: str,
    extracted_data: Optional[dict[str, Any]],
    raw_text: str,
    field_evidence: list[dict[str, Any]],
    validation_errors: list[str],
    requires_review: bool,
    warnings: list[str],
    payment_evidence: dict[str, Any],
    unpersisted_items: list[dict[str, Any]],
    model_used: Optional[str],
    error_code: Optional[str],
    error_message: Optional[str],
    retryable: bool,
) -> DocumentExtraction:
    existing = db.scalars(
        select(DocumentExtraction).where(DocumentExtraction.document_id == document_id)
    ).first()
    if existing is None:
        existing = DocumentExtraction(
            document_id=document_id,
            document_type=document_type,
            classification_confidence=classification_confidence,
            classification_evidence=classification_evidence,
            candidate_types=candidate_types,
            extraction_status=extraction_status,
            extracted_data=extracted_data,
            raw_text=raw_text,
            field_evidence=field_evidence,
            validation_errors=validation_errors,
            requires_review=requires_review,
            warnings=warnings,
            payment_evidence=payment_evidence,
            unpersisted_items=unpersisted_items,
            model_used=model_used,
            error_code=error_code,
            error_message=error_message,
            retryable=retryable,
        )
        db.add(existing)
    else:
        existing.document_type = document_type
        existing.classification_confidence = classification_confidence
        existing.classification_evidence = classification_evidence
        existing.candidate_types = candidate_types
        existing.extraction_status = extraction_status
        existing.extracted_data = extracted_data
        existing.raw_text = raw_text
        existing.field_evidence = field_evidence
        existing.validation_errors = validation_errors
        existing.requires_review = requires_review
        existing.warnings = warnings
        existing.payment_evidence = payment_evidence
        existing.unpersisted_items = unpersisted_items
        existing.model_used = model_used
        existing.error_code = error_code
        existing.error_message = error_message
        existing.retryable = retryable
        existing.updated_at = utc_now()
    return existing


def execute_document_processing(
    document_id: UUID,
    *,
    session_factory: sessionmaker[Session],
    llm_client: Optional[StructuredLLMClient] = None,
    gemini_config: Optional[GeminiConfig] = None,
    classification_config: Optional[ClassificationConfig] = None,
) -> None:
    """Execute OCR/PDF extraction, document classification, type-specific extraction, and persistence."""
    with session_factory() as db:
        doc = db.scalars(select(Document).where(Document.id == document_id)).first()
        if doc is None:
            return
        if doc.processing_status == "processed":
            return

        doc.processing_status = "processing"
        doc.error_message = None
        db.commit()

        effective_hint = None if doc.document_type == "other" else doc.document_type
        try:
            processed = process_document(
                Path(doc.storage_path),
                document_id=doc.id,
                original_filename=doc.original_filename,
                mime_type=doc.mime_type,
                document_type_hint=effective_hint,  # type: ignore[arg-type]
            )
            if processed.processing_status == "failed":
                doc.processing_status = "failed"
                doc.error_message = processed.error_message or "Document processing failed."
                doc.processed_at = utc_now()
                _upsert_document_extraction(
                    db,
                    document_id=doc.id,
                    document_type=doc.document_type,
                    classification_confidence=None,
                    classification_evidence=[],
                    candidate_types=[],
                    extraction_status="failed",
                    extracted_data=None,
                    raw_text=processed.raw_text,
                    field_evidence=[],
                    validation_errors=[doc.error_message],
                    requires_review=True,
                    warnings=[],
                    payment_evidence={},
                    unpersisted_items=[],
                    model_used=None,
                    error_code=processed.error_code,
                    error_message=doc.error_message,
                    retryable=False,
                )
                db.commit()
                return

            env_cfg = GeminiConfig.from_env()
            if gemini_config is None:
                cfg = env_cfg
            else:
                cfg = GeminiConfig(
                    api_key=gemini_config.api_key or env_cfg.api_key,
                    model=gemini_config.model or env_cfg.model,
                    max_retries=gemini_config.max_retries,
                    base_backoff_seconds=gemini_config.base_backoff_seconds,
                    max_backoff_seconds=gemini_config.max_backoff_seconds,
                    temperature=gemini_config.temperature,
                )
            extraction = extract_document_data(
                processed,
                document_type_hint=effective_hint,  # type: ignore[arg-type]
                llm_client=llm_client,
                gemini_config=cfg,
                classification_config=classification_config,
            )

            cls_conf_dec = (
                Decimal(str(round(extraction.classification_confidence, 4)))
                if extraction.classification_confidence is not None
                else None
            )
            serialized_candidates = [c.model_dump(mode="json") for c in extraction.candidate_types]
            serialized_extracted_data = (
                extraction.extracted_data.model_dump(mode="json")
                if extraction.extracted_data is not None
                else None
            )

            if extraction.extraction_status == "failed":
                doc.processing_status = "failed"
                doc.error_message = extraction.error_message or "Structured extraction failed."
                doc.processed_at = utc_now()
                _upsert_document_extraction(
                    db,
                    document_id=doc.id,
                    document_type=extraction.document_type,
                    classification_confidence=cls_conf_dec,
                    classification_evidence=list(extraction.classification_evidence),
                    candidate_types=serialized_candidates,
                    extraction_status="failed",
                    extracted_data=serialized_extracted_data,
                    raw_text=extraction.raw_text,
                    field_evidence=[ev.model_dump(exclude_none=True) for ev in extraction.field_evidence],
                    validation_errors=list(extraction.validation_errors),
                    requires_review=True,
                    warnings=list(extraction.warnings),
                    payment_evidence={},
                    unpersisted_items=[],
                    model_used=extraction.model_used,
                    error_code=extraction.error_code,
                    error_message=doc.error_message,
                    retryable=extraction.retryable,
                )
                db.commit()
                return

            # Always update document_type to the classified document_type so wrong uploader
            # hints never force an invoice label onto POs, GRNs, bank statements, or unknown docs.
            doc.document_type = extraction.document_type

            # Persist extracted financial records (only PO, GRN, Invoice, Delivery Note).
            created_records = 0
            for rec in extraction.records:
                buyer_party = get_or_create_party(db, rec.buyer_name)
                seller_party = get_or_create_party(db, rec.seller_name)
                record_row = FinancialRecord(
                    document_id=doc.id,
                    record_type=rec.record_type,
                    record_number=rec.record_number,
                    buyer_party_id=buyer_party.id if buyer_party else None,
                    seller_party_id=seller_party.id if seller_party else None,
                    issue_date=rec.issue_date,
                    due_date=rec.due_date,
                    currency=rec.currency,
                    total_amount=rec.total_amount,
                    extraction_status=rec.extraction_status,
                    record_status="issued" if rec.record_type == "invoice" else None,
                    extraction_data=build_record_extraction_data(rec),
                    field_evidence=[ev.model_dump(exclude_none=True) for ev in rec.field_evidence],
                )
                db.add(record_row)
                db.flush()
                if rec.record_type == "invoice":
                    eff_at = (
                        datetime.combine(rec.issue_date, time(8, 0), tzinfo=timezone.utc)
                        if rec.issue_date is not None
                        else utc_now()
                    )
                    db.add(
                        InvoiceStatusHistoryRecord(
                            invoice_record_id=record_row.id,
                            source_document_id=doc.id,
                            status="issued",
                            effective_at=eff_at,
                            verification_status=rec.extraction_status,
                            reason=f"Invoice {rec.record_number or record_row.id} extracted from {doc.original_filename}.",
                        )
                    )
                created_records += 1

            # Persist extracted Credit/Debit Note adjustments (never creates invoice records).
            if isinstance(extraction.extracted_data, AdjustmentNoteExtractedData):
                adj_data = extraction.extracted_data
                inv_ref = (adj_data.invoice_reference or "").strip()
                target_inv = (
                    db.scalars(
                        select(FinancialRecord).where(
                            FinancialRecord.record_type == "invoice",
                            func.upper(FinancialRecord.record_number) == inv_ref.upper(),
                        )
                    ).first()
                    if inv_ref
                    else None
                )
                if target_inv is None:
                    db.add(
                        Discrepancy(
                            related_record_id=None,
                            related_payment_id=None,
                            discrepancy_type="missing_document",
                            description=(
                                f"{adj_data.schema_type} '{adj_data.adjustment_number or doc.original_filename}' "
                                f"references unknown or missing invoice '{inv_ref or 'unspecified'}'."
                            ),
                            severity="medium",
                            status="open",
                        )
                    )
                elif adj_data.amount is None or adj_data.amount <= 0 or adj_data.currency is None:
                    db.add(
                        Discrepancy(
                            related_record_id=target_inv.id,
                            related_payment_id=None,
                            discrepancy_type="amount_mismatch",
                            description=(
                                f"{adj_data.schema_type} '{adj_data.adjustment_number or doc.original_filename}' "
                                "is missing verified amount or currency."
                            ),
                            severity="medium",
                            status="open",
                        )
                    )
                elif target_inv.currency and target_inv.currency.strip().upper() != adj_data.currency.strip().upper():
                    db.add(
                        Discrepancy(
                            related_record_id=target_inv.id,
                            related_payment_id=None,
                            discrepancy_type="amount_mismatch",
                            description=(
                                f"{adj_data.schema_type} currency ({adj_data.currency}) does not match "
                                f"invoice {target_inv.record_number} currency ({target_inv.currency.strip()})."
                            ),
                            severity="high",
                            status="open",
                        )
                    )
                else:
                    existing_adj = db.scalars(
                        select(InvoiceAdjustmentRecord).where(
                            InvoiceAdjustmentRecord.invoice_record_id == target_inv.id,
                            InvoiceAdjustmentRecord.source_document_id == doc.id,
                            InvoiceAdjustmentRecord.adjustment_type == adj_data.schema_type,
                        )
                    ).first()
                    if existing_adj is None:
                        db.add(
                            InvoiceAdjustmentRecord(
                                invoice_record_id=target_inv.id,
                                source_document_id=doc.id,
                                adjustment_type=adj_data.schema_type,
                                adjustment_amount=adj_data.amount,
                                currency=adj_data.currency,
                                effective_date=adj_data.adjustment_date or doc.uploaded_at.date(),
                                verification_status=(
                                    "needs_review" if extraction.requires_review else "verified"
                                ),
                                reference_number=adj_data.adjustment_number,
                                notes=adj_data.reason,
                            )
                        )

            # Persist extracted bank transactions / receipt evidence with duplicate & evidence guards.
            existing_tx_list = list(
                db.scalars(
                    select(BankTransaction).order_by(BankTransaction.created_at.asc())
                ).all()
            )
            seen_ext_refs: dict[str, list[BankTransaction]] = {}
            for existing_row in existing_tx_list:
                norm_ref = _normalize_external_ref(existing_row.external_reference)
                if norm_ref:
                    seen_ext_refs.setdefault(norm_ref, []).append(existing_row)

            is_receipt_doc = extraction.document_type == "payment_receipt"
            doc_evidence_type = "payment_receipt" if is_receipt_doc else "bank_statement_row"

            payment_evidence: dict[str, Any] = {}
            unpersisted_items: list[dict[str, Any]] = []

            def _evaluate_tx_conflicts(
                existing_tx: BankTransaction,
                incoming: NormalizedBankTransaction,
            ) -> list[str]:
                assert incoming.amount is not None and incoming.currency is not None
                conflicts: list[str] = []
                if existing_tx.amount.quantize(Decimal("0.01")) != incoming.amount.quantize(Decimal("0.01")):
                    conflicts.append(
                        f"amount ({existing_tx.amount} vs {incoming.amount})"
                    )
                if existing_tx.currency.strip().upper() != incoming.currency.strip().upper():
                    conflicts.append(
                        f"currency ({existing_tx.currency.strip()} vs {incoming.currency})"
                    )
                if (
                    existing_tx.direction != "unknown"
                    and incoming.direction != "unknown"
                    and existing_tx.direction != incoming.direction
                ):
                    conflicts.append(
                        f"direction ({existing_tx.direction} vs {incoming.direction})"
                    )
                if existing_tx.sender_name and incoming.sender_name:
                    payer_ok, _ = parties_match(
                        existing_tx.sender_name, incoming.sender_name, threshold=80.0
                    )
                    if not payer_ok:
                        conflicts.append(
                            f"payer ({existing_tx.sender_name} vs {incoming.sender_name})"
                        )
                if existing_tx.receiver_name and incoming.receiver_name:
                    recv_ok, _ = parties_match(
                        existing_tx.receiver_name, incoming.receiver_name, threshold=80.0
                    )
                    if not recv_ok:
                        conflicts.append(
                            f"payee ({existing_tx.receiver_name} vs {incoming.receiver_name})"
                        )
                return conflicts

            for tx in extraction.bank_transactions:
                if tx.amount is None or tx.amount <= 0 or tx.currency is None:
                    unpersisted_items.append(tx.model_dump(mode="json"))
                    db.add(
                        Discrepancy(
                            related_record_id=None,
                            related_payment_id=None,
                            discrepancy_type="unmatched_payment",
                            description=(
                                f"Bank transaction row {tx.source_row_number or '?'} in "
                                f"'{doc.original_filename}' has unreadable amount or currency."
                            ),
                            severity="medium",
                            status="open",
                        )
                    )
                    continue

                norm_ref = _normalize_external_ref(tx.external_reference)
                matched_force_needs_review = False
                if norm_ref and norm_ref in seen_ext_refs:
                    candidates = [
                        c for c in seen_ext_refs[norm_ref]
                        if not c.is_duplicate and c.event_role != "duplicate_ignored"
                    ] or seen_ext_refs[norm_ref]

                    if len(candidates) > 1:
                        # Multiple candidate matches for same UTR -> require human review, never merge silently.
                        matched_force_needs_review = True
                        db.add(
                            Discrepancy(
                                related_payment_id=candidates[0].id,
                                discrepancy_type="ambiguous_relationship",
                                description=(
                                    f"UTR '{tx.external_reference}' in '{doc.original_filename}' matches "
                                    f"{len(candidates)} existing payment candidates; manual review required."
                                ),
                                severity="high",
                                status="open",
                            )
                        )
                    else:
                        existing_tx = candidates[0]
                        conflicts = _evaluate_tx_conflicts(existing_tx, tx)

                        # Receipt supporting an already-settled bank statement
                        if is_receipt_doc and existing_tx.event_role == "bank_settlement":
                            if conflicts:
                                matched_force_needs_review = True
                                disc_type = (
                                    "amount_mismatch"
                                    if any(c.startswith(("amount ", "currency ")) for c in conflicts)
                                    else "ambiguous_relationship"
                                )
                                db.add(
                                    Discrepancy(
                                        related_payment_id=existing_tx.id,
                                        discrepancy_type=disc_type,
                                        description=(
                                            f"Payment receipt '{doc.original_filename}' sharing UTR "
                                            f"'{tx.external_reference}' conflicts on {', '.join(conflicts)}; "
                                            "kept separate for human review."
                                        ),
                                        severity="high",
                                        status="open",
                                    )
                                )
                            else:
                                has_ev = db.scalars(
                                    select(PaymentEvidenceLink).where(
                                        PaymentEvidenceLink.payment_id == existing_tx.id,
                                        PaymentEvidenceLink.supporting_document_id == doc.id,
                                    )
                                ).first()
                                if has_ev is None:
                                    db.add(
                                        PaymentEvidenceLink(
                                            payment_id=existing_tx.id,
                                            supporting_document_id=doc.id,
                                            evidence_type="payment_receipt",
                                            external_reference=tx.external_reference,
                                            reported_amount=tx.amount,
                                            currency=tx.currency,
                                            transaction_date=tx.transaction_date,
                                            notes=tx.reference_text,
                                        )
                                    )
                                unpersisted_items.append(tx.model_dump(mode="json"))
                                continue

                        # Bank statement arriving AFTER receipt evidence
                        elif (not is_receipt_doc) and existing_tx.event_role == "receipt_evidence":
                            if conflicts:
                                matched_force_needs_review = True
                                disc_type = (
                                    "amount_mismatch"
                                    if any(c.startswith(("amount ", "currency ")) for c in conflicts)
                                    else "ambiguous_relationship"
                                )
                                db.add(
                                    Discrepancy(
                                        related_payment_id=existing_tx.id,
                                        discrepancy_type=disc_type,
                                        description=(
                                            f"Bank statement row in '{doc.original_filename}' sharing UTR "
                                            f"'{tx.external_reference}' conflicts with prior receipt on "
                                            f"{', '.join(conflicts)}; kept separate for human review."
                                        ),
                                        severity="high",
                                        status="open",
                                    )
                                )
                            else:
                                existing_tx.document_id = doc.id
                                existing_tx.event_role = (
                                    "reversal_or_refund" if tx.direction == "debit" else "bank_settlement"
                                )
                                existing_tx.source_row_number = tx.source_row_number
                                existing_tx.transaction_date = tx.transaction_date or existing_tx.transaction_date
                                existing_tx.amount = tx.amount
                                existing_tx.currency = tx.currency
                                if tx.direction != "unknown":
                                    existing_tx.direction = tx.direction
                                existing_tx.reference_text = tx.reference_text or existing_tx.reference_text
                                existing_tx.verification_status = (
                                    "needs_review" if tx.extraction_status == "needs_review" else "verified"
                                )
                                has_ev = db.scalars(
                                    select(PaymentEvidenceLink).where(
                                        PaymentEvidenceLink.payment_id == existing_tx.id,
                                        PaymentEvidenceLink.supporting_document_id == doc.id,
                                    )
                                ).first()
                                if has_ev is None:
                                    db.add(
                                        PaymentEvidenceLink(
                                            payment_id=existing_tx.id,
                                            supporting_document_id=doc.id,
                                            evidence_type="bank_statement_row",
                                            external_reference=tx.external_reference,
                                            reported_amount=tx.amount,
                                            currency=tx.currency,
                                            transaction_date=tx.transaction_date,
                                            notes=tx.reference_text,
                                        )
                                    )
                                payment_evidence[str(existing_tx.id)] = {
                                    "field_evidence": [ev.model_dump(exclude_none=True) for ev in tx.field_evidence],
                                    "validation_warnings": list(tx.validation_warnings),
                                    "extraction_status": tx.extraction_status,
                                }
                                continue

                        else:
                            # Same-tier UTR collision (e.g. duplicate bank statement rows or receipts)
                            if conflicts:
                                matched_force_needs_review = True
                                disc_type = (
                                    "amount_mismatch"
                                    if any(c.startswith(("amount ", "currency ")) for c in conflicts)
                                    else "ambiguous_relationship"
                                )
                                db.add(
                                    Discrepancy(
                                        related_payment_id=existing_tx.id,
                                        discrepancy_type=disc_type,
                                        description=(
                                            f"Transaction row '{tx.external_reference}' in '{doc.original_filename}' "
                                            f"shares a UTR with existing payment {existing_tx.id} but conflicts on "
                                            f"{', '.join(conflicts)}; manual review required."
                                        ),
                                        severity="high",
                                        status="open",
                                    )
                                )
                            else:
                                unpersisted_items.append(tx.model_dump(mode="json"))
                                dup_desc = (
                                    f"Duplicate bank transaction external_reference '{tx.external_reference}' "
                                    f"in '{doc.original_filename}' skipped to prevent double-counting."
                                )
                                already_flagged = db.scalars(
                                    select(Discrepancy).where(
                                        Discrepancy.status == "open",
                                        Discrepancy.discrepancy_type == "duplicate_document",
                                        Discrepancy.related_payment_id == existing_tx.id,
                                        Discrepancy.description == dup_desc,
                                    )
                                ).first()
                                if already_flagged is None:
                                    db.add(
                                        Discrepancy(
                                            related_record_id=None,
                                            related_payment_id=existing_tx.id,
                                            discrepancy_type="duplicate_document",
                                            description=dup_desc,
                                            severity="high",
                                            status="open",
                                        )
                                    )
                                continue
                elif not norm_ref:
                    # Missing UTR: never silently merge; flag if amount+currency(+date proximity) collides.
                    missing_utr_candidates = [
                        ex
                        for ex in existing_tx_list
                        if ex.amount.quantize(Decimal("0.01")) == tx.amount.quantize(Decimal("0.01"))
                        and ex.currency.strip().upper() == tx.currency.strip().upper()
                        and (
                            tx.transaction_date is None
                            or ex.transaction_date is None
                            or abs((ex.transaction_date - tx.transaction_date).days) <= 5
                        )
                    ]
                    if missing_utr_candidates:
                        matched_force_needs_review = True
                        db.add(
                            Discrepancy(
                                related_payment_id=missing_utr_candidates[0].id,
                                discrepancy_type="ambiguous_relationship",
                                description=(
                                    f"Transaction in '{doc.original_filename}' is missing UTR/external_reference "
                                    f"and resembles {len(missing_utr_candidates)} existing payment(s) by "
                                    f"amount ({tx.currency} {tx.amount}); manual review required."
                                ),
                                severity="medium",
                                status="open",
                            )
                        )

                payer_party = get_or_create_party(db, tx.sender_name)
                payee_party = get_or_create_party(db, tx.receiver_name)
                if is_receipt_doc:
                    ev_role = "receipt_evidence"
                    ver_status = (
                        "needs_review"
                        if matched_force_needs_review or tx.extraction_status == "needs_review"
                        else "pending_review"
                    )
                elif tx.direction == "debit":
                    ev_role = "reversal_or_refund"
                    ver_status = (
                        "needs_review"
                        if matched_force_needs_review or tx.extraction_status == "needs_review"
                        else "verified"
                    )
                else:
                    ev_role = "bank_settlement"
                    ver_status = (
                        "needs_review"
                        if matched_force_needs_review or tx.extraction_status == "needs_review"
                        else "verified"
                    )

                pay_method = _infer_payment_method(tx.reference_text)
                tx_row = BankTransaction(
                    document_id=doc.id,
                    external_reference=tx.external_reference,
                    transaction_date=tx.transaction_date,
                    amount=tx.amount,
                    currency=tx.currency,
                    direction=tx.direction,
                    sender_name=tx.sender_name,
                    receiver_name=tx.receiver_name,
                    reference_text=tx.reference_text,
                    source_row_number=tx.source_row_number,
                    payment_method=pay_method,
                    verification_status=ver_status,
                    event_role=ev_role,
                    payer_party_id=payer_party.id if payer_party else None,
                    payee_party_id=payee_party.id if payee_party else None,
                )
                db.add(tx_row)
                db.flush()
                db.add(
                    PaymentEvidenceLink(
                        payment_id=tx_row.id,
                        supporting_document_id=doc.id,
                        evidence_type=doc_evidence_type,
                        external_reference=tx.external_reference,
                        reported_amount=tx.amount,
                        currency=tx.currency,
                        transaction_date=tx.transaction_date,
                        notes=tx.reference_text,
                    )
                )
                existing_tx_list.append(tx_row)
                if norm_ref:
                    seen_ext_refs.setdefault(norm_ref, []).append(tx_row)

                payment_evidence[str(tx_row.id)] = {
                    "field_evidence": [ev.model_dump(exclude_none=True) for ev in tx.field_evidence],
                    "validation_warnings": list(tx.validation_warnings),
                    "extraction_status": tx.extraction_status,
                }

            _upsert_document_extraction(
                db,
                document_id=doc.id,
                document_type=extraction.document_type,
                classification_confidence=cls_conf_dec,
                classification_evidence=list(extraction.classification_evidence),
                candidate_types=serialized_candidates,
                extraction_status=extraction.extraction_status,
                extracted_data=serialized_extracted_data,
                raw_text=extraction.raw_text,
                field_evidence=[ev.model_dump(exclude_none=True) for ev in extraction.field_evidence],
                validation_errors=list(extraction.validation_errors),
                requires_review=extraction.requires_review,
                warnings=list(extraction.warnings),
                payment_evidence=payment_evidence,
                unpersisted_items=unpersisted_items,
                model_used=extraction.model_used,
                error_code=None,
                error_message=None,
                retryable=False,
            )

            db.flush()
            if created_records > 0:
                sync_record_links(db)

            doc.processing_status = "processed"
            doc.error_message = None
            doc.processed_at = utc_now()
            db.commit()

            try:
                from app.chatbot.services.ingestion_service import try_auto_index_on_extraction

                try_auto_index_on_extraction(db, document_id=doc.id)
            except Exception:
                logger.warning("Non-fatal RAG auto-indexing hook skipped for document %s", doc.id)
        except Exception:
            logger.exception("Unexpected failure processing document %s", document_id)
            db.rollback()
            failed_doc = db.scalars(select(Document).where(Document.id == document_id)).first()
            if failed_doc is not None:
                failed_doc.processing_status = "failed"
                failed_doc.error_message = "Unexpected error during document processing."
                failed_doc.processed_at = utc_now()
                db.commit()


def get_document_extraction_payload(db: Session, document_id: UUID) -> dict[str, Any]:
    """Reconstruct DocumentExtractionResult.to_api_response() strictly from PostgreSQL."""
    doc = db.scalars(
        select(Document)
        .options(
            selectinload(Document.extraction),
            selectinload(Document.financial_records).selectinload(FinancialRecord.buyer_party),
            selectinload(Document.financial_records).selectinload(FinancialRecord.seller_party),
            selectinload(Document.bank_transactions),
        )
        .where(Document.id == document_id)
    ).first()
    if doc is None:
        raise DocumentNotFoundError()

    ext = doc.extraction
    if ext is None and doc.processing_status in {"uploaded", "queued", "processing"}:
        raise ProcessingFailedError(
            f"Document extraction is not yet available; current processing_status is '{doc.processing_status}'.",
            status_code=409,
        )

    records = [orm_record_to_normalized(rec) for rec in doc.financial_records]
    payment_evidence = ext.payment_evidence if ext is not None else {}
    ordered_txs = sorted(
        doc.bank_transactions,
        key=lambda t: (t.source_row_number or 0, t.created_at),
    )
    bank_transactions = [
        orm_payment_to_normalized(tx, payment_evidence=payment_evidence)
        for tx in ordered_txs
    ]

    all_evidence: list[FieldEvidence] = []
    for rec in records:
        all_evidence.extend(rec.field_evidence)
    for tx in bank_transactions:
        all_evidence.extend(tx.field_evidence)
    if not all_evidence and ext is not None:
        all_evidence = [FieldEvidence.model_validate(ev) for ev in ext.field_evidence]

    if doc.processing_status == "failed" or (ext is not None and ext.extraction_status == "failed"):
        doc_status = "failed"
    elif (
        any(r.extraction_status == "needs_review" for r in records)
        or any(t.extraction_status == "needs_review" for t in bank_transactions)
        or bool(ext is not None and ext.unpersisted_items)
    ):
        doc_status = "needs_review"
    elif records and all(r.extraction_status == "verified" for r in records) and not bank_transactions:
        doc_status = "verified"
    elif ext is not None and ext.extraction_status == "needs_review" and not records and not bank_transactions:
        doc_status = "needs_review"
    elif ext is not None and ext.requires_review and not (records and all(r.extraction_status == "verified" for r in records)):
        doc_status = "needs_review"
    else:
        doc_status = "extracted"

    requires_review = doc_status in {"needs_review", "failed"} or (
        bool(ext.requires_review)
        if ext is not None and doc_status != "verified"
        else False
    )

    candidate_types = [
        ClassificationCandidate.model_validate(c)
        for c in (ext.candidate_types if ext is not None else [])
    ]
    extracted_data: Optional[ExtractedDataPayload] = None
    if ext is not None and ext.extracted_data:
        extracted_data = _sync_record_into_extracted_data(
            ext.extracted_data,
            records[0] if records else None,
        )
    elif doc.document_type == "other" and not records and not bank_transactions:
        extracted_data = UnknownDocumentExtractedData(
            reason=(ext.error_message if ext and ext.error_message else "Unknown or unsupported document."),
            candidate_types=candidate_types,
        )

    result = DocumentExtractionResult(
        document_id=doc.id,
        document_type=doc.document_type,  # type: ignore[arg-type]
        classification_confidence=(
            float(ext.classification_confidence)
            if ext is not None and ext.classification_confidence is not None
            else None
        ),
        classification_evidence=list(ext.classification_evidence) if ext is not None else [],
        candidate_types=candidate_types,
        extraction_status=doc_status,  # type: ignore[arg-type]
        extracted_data=extracted_data,
        records=records,
        bank_transactions=bank_transactions,
        raw_text=ext.raw_text if ext is not None else "",
        field_evidence=all_evidence,
        validation_errors=list(ext.validation_errors) if ext is not None else [],
        requires_review=requires_review,
        warnings=list(ext.warnings) if ext is not None else [],
        error_code=ext.error_code if ext is not None else None,
        error_message=ext.error_message if ext is not None else doc.error_message,
        retryable=ext.retryable if ext is not None else False,
        model_used=ext.model_used if ext is not None else None,
    )
    payload = result.to_api_response()
    if ext is not None and ext.unpersisted_items:
        payload["bank_transactions"].extend(ext.unpersisted_items)
    return payload
