"""Document text normalization, token chunking, pgvector ingestion, and lifecycle service."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
import re
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.chatbot.config import ChatbotSettings
from app.chatbot.repositories.vector_repository import (
    delete_document_chunks_and_state,
    enqueue_document_index,
    get_document_index_state,
    mark_index_failed,
    mark_index_processing,
    replace_document_chunks_and_mark_indexed,
)
from app.chatbot.schemas import (
    DeleteDocumentIndexResponse,
    DocumentIndexStatusResponse,
    IndexDocumentResponse,
    ReindexDocumentsResponse,
)
from app.chatbot.security.permissions import assert_document_accessible
from app.chatbot.services.embedding_service import EmbeddingClient, GeminiEmbeddingService
from app.core.exceptions import DocumentNotFoundError, ValidationAppError
from app.models import Document, FinancialRecord

logger = logging.getLogger(__name__)

_PAGE_HEADER_RE = re.compile(r"^---\s*Page\s+(\d+)\s+\([^)]+\)\s*---$", re.IGNORECASE)


@dataclass(frozen=True)
class DocumentChunkDraft:
    chunk_index: int
    page_number: int
    content: str
    metadata: dict[str, Any]


def normalize_extracted_text(text: str) -> str:
    """Clean extracted PDF/OCR text while preserving line and page markers."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return cleaned.strip()


def split_text_by_pages(raw_text: str) -> list[tuple[int, str]]:
    """Parse `--- Page N (...) ---` boundaries emitted by LedgerLens document_processing."""
    if not raw_text.strip():
        return []

    pages: list[tuple[int, list[str]]] = []
    current_page = 1
    current_lines: list[str] = []

    for line in raw_text.splitlines():
        match = _PAGE_HEADER_RE.match(line.strip())
        if match:
            if current_lines:
                pages.append((current_page, current_lines))
                current_lines = []
            current_page = int(match.group(1))
            continue
        cleaned = re.sub(r"[ \t]+", " ", line).strip()
        if cleaned:
            current_lines.append(cleaned)

    if current_lines:
        pages.append((current_page, current_lines))

    return [(page_no, "\n".join(lines)) for page_no, lines in pages if lines]


def chunk_document_pages(
    pages: list[tuple[int, str]],
    *,
    chunk_size_tokens: int = 600,
    chunk_overlap_tokens: int = 80,
    base_metadata: Optional[dict[str, Any]] = None,
) -> list[DocumentChunkDraft]:
    """Split normalized page text into overlapping chunks preserving page and entity metadata.

    Approximates token counts via whitespace word boundaries (~1 word ~= 1.25 tokens conservatively,
    using word count scaled by 4/3 so `chunk_size_tokens=600` yields ~450 words per chunk).
    """
    max_words = max(40, int(chunk_size_tokens * 0.75))
    overlap_words = max(0, min(max_words // 2, int(chunk_overlap_tokens * 0.75)))

    drafts: list[DocumentChunkDraft] = []
    chunk_idx = 0
    shared = dict(base_metadata or {})

    for page_num, page_text in pages:
        words = page_text.split()
        if not words:
            continue

        start = 0
        while start < len(words):
            end = min(len(words), start + max_words)
            slice_text = " ".join(words[start:end]).strip()
            if slice_text:
                meta = {
                    **shared,
                    "page_number": page_num,
                    "chunk_index": chunk_idx,
                    "word_count": end - start,
                }
                drafts.append(
                    DocumentChunkDraft(
                        chunk_index=chunk_idx,
                        page_number=page_num,
                        content=slice_text,
                        metadata=meta,
                    )
                )
                chunk_idx += 1

            if end >= len(words):
                break
            next_start = end - overlap_words
            start = next_start if next_start > start else end

    return drafts


def _build_document_source_payload(db: Session, doc: Document) -> tuple[list[tuple[int, str]], dict[str, Any]]:
    """Collect normalized OCR/PyPDF text and structured metadata without creating a second extractor."""
    pages = split_text_by_pages(doc.extraction.raw_text if doc.extraction is not None else "")

    records = list(
        db.scalars(
            select(FinancialRecord)
            .options(
                selectinload(FinancialRecord.buyer_party),
                selectinload(FinancialRecord.seller_party),
            )
            .where(FinancialRecord.document_id == doc.id)
        ).all()
    )

    invoice_ids = [str(r.id) for r in records if r.record_type == "invoice"]
    invoice_numbers = [r.record_number for r in records if r.record_type == "invoice" and r.record_number]
    record_numbers = [r.record_number for r in records if r.record_number]
    customer_ids = [str(r.buyer_party_id) for r in records if r.buyer_party_id is not None]
    customer_names = list(
        dict.fromkeys(
            r.buyer_party.legal_name
            for r in records
            if r.buyer_party is not None and r.buyer_party.legal_name
        )
    )

    metadata: dict[str, Any] = {
        "document_id": str(doc.id),
        "file_name": doc.original_filename,
        "document_type": doc.document_type,
        "invoice_ids": invoice_ids,
        "invoice_numbers": invoice_numbers,
        "record_numbers": record_numbers,
        "customer_ids": customer_ids,
        "customer_names": customer_names,
        "source": "ledgerlens_extraction_pipeline",
    }
    return pages, metadata


def _compute_index_checksum(
    pages: list[tuple[int, str]],
    metadata: dict[str, Any],
    *,
    embedding_model: str,
    embedding_dimension: int,
) -> str:
    payload = "|".join(
        [
            embedding_model,
            str(embedding_dimension),
            ",".join(metadata.get("record_numbers", [])),
            "\n".join(f"p{p}:{txt}" for p, txt in pages),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def index_document_sync(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
    settings: ChatbotSettings,
    embedder: Optional[EmbeddingClient] = None,
    force_reindex: bool = False,
    job_id: Optional[UUID] = None,
) -> DocumentIndexStatusResponse:
    """Ingest extracted document text into pgvector chunks idempotently."""
    doc = db.scalars(
        select(Document)
        .options(selectinload(Document.extraction))
        .where(Document.id == document_id)
    ).first()
    if doc is None:
        raise DocumentNotFoundError()

    assert_document_accessible(
        doc,
        organization_id=organization_id,
        allow_unscoped=settings.chat_allow_unscoped_mvp_documents,
    )

    if doc.processing_status != "processed" or doc.extraction is None:
        msg = (
            f"Document '{doc.original_filename}' has not completed extraction "
            f"(current status: {doc.processing_status})."
        )
        mark_index_failed(db, document_id=doc.id, organization_id=organization_id, error_message=msg, job_id=job_id)
        db.commit()
        raise ValidationAppError(msg)

    pages, base_meta = _build_document_source_payload(db, doc)
    if not pages:
        msg = "Document extraction contains no readable text to index into RAG."
        mark_index_failed(db, document_id=doc.id, organization_id=organization_id, error_message=msg, job_id=job_id)
        db.commit()
        return get_status_response(db, document_id=doc.id, organization_id=organization_id, settings=settings)

    client: EmbeddingClient = embedder or GeminiEmbeddingService(settings=settings)
    checksum = _compute_index_checksum(
        pages,
        base_meta,
        embedding_model=client.model_name,
        embedding_dimension=client.dimension,
    )

    existing_state = get_document_index_state(db, document_id=doc.id, organization_id=organization_id)
    if (
        not force_reindex
        and existing_state is not None
        and existing_state.status == "indexed"
        and existing_state.content_checksum == checksum
        and existing_state.chunks_count > 0
    ):
        return DocumentIndexStatusResponse(
            document_id=doc.id,
            status="indexed",
            chunks_count=existing_state.chunks_count,
            last_indexed_at=existing_state.last_indexed_at,
            error=None,
        )

    mark_index_processing(db, document_id=doc.id, organization_id=organization_id, job_id=job_id)
    db.commit()

    try:
        base_meta["organization_id"] = str(organization_id)
        drafts = chunk_document_pages(
            pages,
            chunk_size_tokens=settings.rag_chunk_size_tokens,
            chunk_overlap_tokens=settings.rag_chunk_overlap_tokens,
            base_metadata=base_meta,
        )
        vectors = client.embed_texts([d.content for d in drafts], task_type="RETRIEVAL_DOCUMENT")
        chunk_rows = [
            {
                "chunk_index": draft.chunk_index,
                "content": draft.content,
                "embedding": vec,
                "metadata": draft.metadata,
            }
            for draft, vec in zip(drafts, vectors)
        ]
        state = replace_document_chunks_and_mark_indexed(
            db,
            document_id=doc.id,
            organization_id=organization_id,
            chunks=chunk_rows,
            content_checksum=checksum,
            embedding_model=client.model_name,
            embedding_dimension=client.dimension,
            job_id=job_id,
        )
        db.commit()
        return DocumentIndexStatusResponse(
            document_id=doc.id,
            status="indexed",
            chunks_count=state.chunks_count,
            last_indexed_at=state.last_indexed_at,
            error=None,
        )
    except Exception as exc:
        db.rollback()
        safe_msg = "Failed to generate embeddings or persist RAG chunks."
        logger.warning("RAG ingestion failed for document %s (%s)", doc.id, exc.__class__.__name__)
        mark_index_failed(
            db,
            document_id=doc.id,
            organization_id=organization_id,
            error_message=safe_msg,
            job_id=job_id,
        )
        db.commit()
        return get_status_response(db, document_id=doc.id, organization_id=organization_id, settings=settings)


def execute_index_job(
    document_id: UUID,
    *,
    organization_id: UUID,
    session_factory: sessionmaker[Session],
    settings: ChatbotSettings,
    embedder: Optional[EmbeddingClient] = None,
    force_reindex: bool = False,
    job_id: Optional[UUID] = None,
) -> None:
    """Background task runner indexing a single document safely in an isolated DB session."""
    with session_factory() as db:
        try:
            index_document_sync(
                db,
                document_id=document_id,
                organization_id=organization_id,
                settings=settings,
                embedder=embedder,
                force_reindex=force_reindex,
                job_id=job_id,
            )
        except Exception:
            logger.exception("Unhandled error in RAG background indexing job for document %s", document_id)


def queue_document_index(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
    settings: ChatbotSettings,
    force_reindex: bool = False,
) -> tuple[IndexDocumentResponse, bool]:
    """Validate permissions and queue a document for RAG ingestion cleanly."""
    doc = db.scalars(select(Document).where(Document.id == document_id)).first()
    if doc is None:
        raise DocumentNotFoundError()

    assert_document_accessible(
        doc,
        organization_id=organization_id,
        allow_unscoped=settings.chat_allow_unscoped_mvp_documents,
    )

    if doc.processing_status != "processed":
        raise ValidationAppError(
            f"Document must finish extraction before RAG indexing (status: '{doc.processing_status}')."
        )

    existing = get_document_index_state(db, document_id=document_id, organization_id=organization_id)
    if existing is not None and existing.status in {"queued", "processing"} and not force_reindex:
        return (
            IndexDocumentResponse(
                document_id=document_id,
                index_job_id=existing.index_job_id,
                status=existing.status,  # type: ignore[arg-type]
            ),
            False,
        )

    if existing is not None and existing.status == "indexed" and not force_reindex:
        return (
            IndexDocumentResponse(
                document_id=document_id,
                index_job_id=existing.index_job_id,
                status="indexed",
            ),
            False,
        )

    state = enqueue_document_index(db, document_id=document_id, organization_id=organization_id)
    db.commit()
    return (
        IndexDocumentResponse(
            document_id=document_id,
            index_job_id=state.index_job_id,
            status="queued",
        ),
        True,
    )


def queue_bulk_reindex(
    db: Session,
    *,
    document_ids: list[UUID],
    organization_id: UUID,
    settings: ChatbotSettings,
    force_reindex: bool = False,
) -> tuple[ReindexDocumentsResponse, list[tuple[UUID, UUID]]]:
    """Validate ownership for every document ID and queue all eligible documents."""
    unique_ids = list(dict.fromkeys(document_ids))
    docs = db.scalars(select(Document).where(Document.id.in_(unique_ids))).all()
    by_id = {d.id: d for d in docs}

    for doc_id in unique_ids:
        doc = by_id.get(doc_id)
        if doc is None:
            raise DocumentNotFoundError(f"Document {doc_id} was not found.")
        assert_document_accessible(
            doc,
            organization_id=organization_id,
            allow_unscoped=settings.chat_allow_unscoped_mvp_documents,
        )
        if doc.processing_status != "processed":
            raise ValidationAppError(
                f"Document {doc_id} has not completed extraction yet (status: '{doc.processing_status}')."
            )

    queued_jobs: list[tuple[UUID, UUID]] = []
    batch_job_id: Optional[UUID] = None
    for doc_id in unique_ids:
        resp, should_run = queue_document_index(
            db,
            document_id=doc_id,
            organization_id=organization_id,
            settings=settings,
            force_reindex=force_reindex,
        )
        if should_run:
            queued_jobs.append((doc_id, resp.index_job_id))
            if batch_job_id is None:
                batch_job_id = resp.index_job_id

    from uuid import uuid4

    return (
        ReindexDocumentsResponse(
            job_id=batch_job_id or uuid4(),
            status="queued",
            documents_queued=len(queued_jobs),
        ),
        queued_jobs,
    )


def get_status_response(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
    settings: ChatbotSettings,
) -> DocumentIndexStatusResponse:
    """Return RAG indexing status for a document verified to be within organization scope."""
    doc = db.scalars(select(Document).where(Document.id == document_id)).first()
    if doc is None:
        raise DocumentNotFoundError()

    assert_document_accessible(
        doc,
        organization_id=organization_id,
        allow_unscoped=settings.chat_allow_unscoped_mvp_documents,
    )

    state = get_document_index_state(db, document_id=document_id, organization_id=organization_id)
    if state is None:
        return DocumentIndexStatusResponse(
            document_id=document_id,
            status="not_indexed",
            chunks_count=0,
            last_indexed_at=None,
            error=None,
        )

    return DocumentIndexStatusResponse(
        document_id=document_id,
        status=state.status,  # type: ignore[arg-type]
        chunks_count=state.chunks_count,
        last_indexed_at=state.last_indexed_at,
        error=state.error,
    )


def delete_document_index_response(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
    settings: ChatbotSettings,
) -> DeleteDocumentIndexResponse:
    """Delete RAG vector chunks only while preserving the LedgerLens Document row."""
    doc = db.scalars(select(Document).where(Document.id == document_id)).first()
    if doc is None:
        raise DocumentNotFoundError()

    assert_document_accessible(
        doc,
        organization_id=organization_id,
        allow_unscoped=settings.chat_allow_unscoped_mvp_documents,
    )

    deleted = delete_document_chunks_and_state(
        db,
        document_id=document_id,
        organization_id=organization_id,
    )
    db.commit()
    return DeleteDocumentIndexResponse(document_id=document_id, index_deleted=deleted)


def try_auto_index_on_extraction(
    db: Session,
    *,
    document_id: UUID,
    settings: Optional[ChatbotSettings] = None,
    embedder: Optional[EmbeddingClient] = None,
) -> None:
    """Non-fatal post-extraction hook indexing extracted docs into RAG when org + embedder are configured."""
    cfg = settings or ChatbotSettings()
    if not cfg.rag_auto_index_on_extraction:
        return

    doc = db.scalars(select(Document).where(Document.id == document_id)).first()
    if doc is None or doc.processing_status != "processed":
        return

    target_org = doc.organization_id or cfg.chat_default_organization_id
    if target_org is None:
        return
    if embedder is None and not cfg.gemini_api_key:
        return

    try:
        index_document_sync(
            db,
            document_id=doc.id,
            organization_id=target_org,
            settings=cfg,
            embedder=embedder,
            force_reindex=False,
        )
    except Exception:
        logger.warning("Non-fatal post-extraction RAG auto-indexing failed for document %s", document_id)
