"""Document upload, retrieval, download, processing, and extraction routes."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import (
    get_app_settings,
    get_db_session_factory,
    get_llm_client,
)
from app.core.config import Settings
from app.database import get_db
from app.schemas.common import error_responses
from app.schemas.documents import (
    DocumentDetailResponse,
    DocumentExtractionResponse,
    DocumentListItem,
    DocumentListResponse,
    DocumentProcessResponse,
    DocumentUploadResponse,
)
from app.services.extraction import ClassificationConfig, GeminiConfig, StructuredLLMClient
from app.services.orchestration import (
    execute_document_processing,
    get_document_extraction_payload,
    get_document_or_404,
    list_documents,
    queue_document_processing,
    resolve_document_file,
    upload_document_file,
)

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 409, 413, 415, 422),
)
async def upload_document(
    file: UploadFile = File(..., description="PDF, PNG, or JPEG financial document file."),
    document_type: Optional[str] = Form(
        default=None,
        description=(
            "Optional type hint (purchase_order, invoice, grn, bank_statement, delivery_note, "
            "payment_receipt, credit_note, debit_note, contract, other)."
        ),
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> DocumentUploadResponse:
    """Upload a PDF, PNG, or JPEG document and persist metadata with SHA-256 deduplication."""
    doc = await upload_document_file(
        db,
        upload_file=file,
        document_type=document_type,
        settings=settings,
    )
    return DocumentUploadResponse(
        document_id=doc.id,
        file_name=doc.original_filename,
        document_type=doc.document_type,
        processing_status=doc.processing_status,
        uploaded_at=doc.uploaded_at,
    )


@router.get(
    "",
    response_model=DocumentListResponse,
    responses=error_responses(400, 422),
)
def list_all_documents(
    document_type: Optional[str] = Query(default=None),
    processing_status: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    """List uploaded documents with optional filters and pagination."""
    rows, total = list_documents(
        db,
        document_type=document_type,
        processing_status=processing_status,
        limit=limit,
        offset=offset,
    )
    items: list[DocumentListItem] = []
    for doc in rows:
        ext_status: Optional[str] = None
        if doc.processing_status == "failed":
            ext_status = "failed"
        elif doc.financial_records:
            if any(r.extraction_status == "needs_review" for r in doc.financial_records):
                ext_status = "needs_review"
            elif all(r.extraction_status == "verified" for r in doc.financial_records):
                ext_status = "verified"
            else:
                ext_status = doc.financial_records[0].extraction_status
        elif doc.extraction is not None:
            ext_status = doc.extraction.extraction_status

        items.append(
            DocumentListItem(
                id=doc.id,
                file_name=doc.original_filename,
                document_type=doc.document_type,
                processing_status=doc.processing_status,
                uploaded_at=doc.uploaded_at,
                sha256_checksum=doc.sha256_checksum,
                file_size_bytes=doc.file_size_bytes,
                extraction_status=ext_status,
                transaction_count=len(doc.bank_transactions),
                error_message=doc.error_message,
            )
        )

    return DocumentListResponse(
        documents=items,
        total=total,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
    responses=error_responses(404, 422),
)
def get_document_details(
    document_id: UUID,
    db: Session = Depends(get_db),
) -> DocumentDetailResponse:
    """Retrieve document metadata, processing state, and linked financial record IDs."""
    doc = get_document_or_404(db, document_id)
    return DocumentDetailResponse(
        id=doc.id,
        file_name=doc.original_filename,
        document_type=doc.document_type,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        processing_status=doc.processing_status,
        record_ids=[rec.id for rec in doc.financial_records],
        error_message=doc.error_message,
        sha256_checksum=doc.sha256_checksum,
        uploaded_at=doc.uploaded_at,
    )


@router.get(
    "/{document_id}/file",
    responses={
        200: {"content": {"application/pdf": {}, "image/png": {}, "image/jpeg": {}}},
        **error_responses(404, 422),
    },
)
def download_document_file(
    document_id: UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> FileResponse:
    """Download the original uploaded document without exposing server storage paths."""
    doc, stored_path = resolve_document_file(db, document_id, settings)
    return FileResponse(
        path=stored_path,
        media_type=doc.mime_type,
        filename=doc.original_filename,
    )


@router.post(
    "/{document_id}/process",
    response_model=DocumentProcessResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(404, 409, 422),
)
def trigger_document_processing(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    session_factory: sessionmaker[Session] = Depends(get_db_session_factory),
    llm_client: Optional[StructuredLLMClient] = Depends(get_llm_client),
    settings: Settings = Depends(get_app_settings),
) -> DocumentProcessResponse:
    """Queue OCR, Gemini structured extraction, and record-linking persistence."""
    doc = queue_document_processing(db, document_id)
    gemini_cfg = GeminiConfig(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
    )
    classification_cfg = ClassificationConfig(
        confidence_threshold=settings.classification_confidence_threshold,
        ambiguity_margin=settings.classification_ambiguity_margin,
        min_extraction_confidence=settings.classification_min_extraction_confidence,
        ocr_confidence_threshold=settings.classification_ocr_confidence_threshold,
    )
    background_tasks.add_task(
        execute_document_processing,
        doc.id,
        session_factory=session_factory,
        llm_client=llm_client,
        gemini_config=gemini_cfg,
        classification_config=classification_cfg,
    )
    return DocumentProcessResponse(
        document_id=doc.id,
        processing_status=doc.processing_status,
        message="Document processing has been queued.",
    )


@router.get(
    "/{document_id}/extraction",
    response_model=DocumentExtractionResponse,
    responses=error_responses(404, 409, 422),
)
def get_document_extraction(
    document_id: UUID,
    db: Session = Depends(get_db),
) -> DocumentExtractionResponse:
    """Retrieve persisted extracted fields, records, bank transactions, and field evidence."""
    payload = get_document_extraction_payload(db, document_id)
    return DocumentExtractionResponse.model_validate(payload)
