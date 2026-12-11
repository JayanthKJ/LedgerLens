"""PostgreSQL and pgvector repository for RAG chunk storage, lifecycle tracking, and vector search."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.chatbot.models import ChatDocumentIndexState, DocumentChunk, format_pgvector_literal
from app.models import Document


@dataclass(frozen=True)
class RetrievedChunk:
    """Ranked semantic chunk returned from pgvector cosine similarity search."""

    chunk_id: UUID
    document_id: UUID
    file_name: str
    document_type: str
    chunk_index: int
    page_number: Optional[int]
    content: str
    relevance_score: float
    metadata: dict[str, Any]


def get_document_index_state(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
) -> Optional[ChatDocumentIndexState]:
    """Retrieve index state strictly scoped to `(document_id, organization_id)`."""
    return db.scalars(
        select(ChatDocumentIndexState).where(
            ChatDocumentIndexState.document_id == document_id,
            ChatDocumentIndexState.organization_id == organization_id,
        )
    ).first()


def enqueue_document_index(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
) -> ChatDocumentIndexState:
    """Create or update index state to `queued` with a fresh job ID."""
    now = datetime.now(timezone.utc)
    state = get_document_index_state(db, document_id=document_id, organization_id=organization_id)
    job_id = uuid4()
    if state is None:
        state = ChatDocumentIndexState(
            document_id=document_id,
            organization_id=organization_id,
            index_job_id=job_id,
            status="queued",
            chunks_count=0,
            error=None,
            is_active=True,
            updated_at=now,
        )
        db.add(state)
    else:
        state.index_job_id = job_id
        state.status = "queued"
        state.error = None
        state.updated_at = now
    db.flush()
    return state


def mark_index_processing(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
    job_id: Optional[UUID] = None,
) -> ChatDocumentIndexState:
    now = datetime.now(timezone.utc)
    state = get_document_index_state(db, document_id=document_id, organization_id=organization_id)
    if state is None:
        state = ChatDocumentIndexState(
            document_id=document_id,
            organization_id=organization_id,
            index_job_id=job_id or uuid4(),
            status="processing",
            chunks_count=0,
            error=None,
            is_active=True,
            updated_at=now,
        )
        db.add(state)
    else:
        if job_id is not None:
            state.index_job_id = job_id
        state.status = "processing"
        state.error = None
        state.updated_at = now
    db.flush()
    return state


def replace_document_chunks_and_mark_indexed(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
    chunks: list[dict[str, Any]],
    content_checksum: str,
    embedding_model: str,
    embedding_dimension: int,
    job_id: Optional[UUID] = None,
) -> ChatDocumentIndexState:
    """Atomically replace pgvector chunks for a document and mark state `indexed`."""
    now = datetime.now(timezone.utc)
    db.execute(
        delete(DocumentChunk).where(
            DocumentChunk.document_id == document_id,
            DocumentChunk.organization_id == organization_id,
        )
    )
    db.flush()

    for entry in chunks:
        db.add(
            DocumentChunk(
                organization_id=organization_id,
                document_id=document_id,
                chunk_index=int(entry["chunk_index"]),
                content=str(entry["content"]),
                embedding=list(entry["embedding"]),
                metadata_json=dict(entry.get("metadata") or {}),
            )
        )

    state = get_document_index_state(db, document_id=document_id, organization_id=organization_id)
    if state is None:
        state = ChatDocumentIndexState(
            document_id=document_id,
            organization_id=organization_id,
            index_job_id=job_id or uuid4(),
        )
        db.add(state)

    state.status = "indexed"
    state.chunks_count = len(chunks)
    state.content_checksum = content_checksum
    state.embedding_model = embedding_model
    state.embedding_dimension = embedding_dimension
    state.last_indexed_at = now
    state.error = None
    state.is_active = True
    state.updated_at = now
    db.flush()
    return state


def mark_index_failed(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
    error_message: str,
    job_id: Optional[UUID] = None,
) -> ChatDocumentIndexState:
    now = datetime.now(timezone.utc)
    state = get_document_index_state(db, document_id=document_id, organization_id=organization_id)
    if state is None:
        state = ChatDocumentIndexState(
            document_id=document_id,
            organization_id=organization_id,
            index_job_id=job_id or uuid4(),
        )
        db.add(state)
    state.status = "failed"
    state.error = error_message[:1000]
    state.updated_at = now
    db.flush()
    return state


def delete_document_chunks_and_state(
    db: Session,
    *,
    document_id: UUID,
    organization_id: UUID,
) -> bool:
    """Delete indexed RAG chunks without deleting the source Document record."""
    deleted_chunks = db.execute(
        delete(DocumentChunk).where(
            DocumentChunk.document_id == document_id,
            DocumentChunk.organization_id == organization_id,
        )
    )
    state = get_document_index_state(db, document_id=document_id, organization_id=organization_id)
    now = datetime.now(timezone.utc)
    existed = bool(deleted_chunks.rowcount and deleted_chunks.rowcount > 0) or state is not None
    if state is not None:
        state.status = "not_indexed"
        state.chunks_count = 0
        state.content_checksum = None
        state.last_indexed_at = None
        state.error = None
        state.updated_at = now
    db.flush()
    return existed


def get_knowledge_stats(db: Session, *, organization_id: UUID) -> dict[str, int]:
    """Aggregate pgvector chunk and indexing counts scoped strictly to one organization."""
    rows = db.execute(
        select(ChatDocumentIndexState.status, func.count(ChatDocumentIndexState.id))
        .where(ChatDocumentIndexState.organization_id == organization_id)
        .group_by(ChatDocumentIndexState.status)
    ).all()
    counts = {str(status): int(cnt) for status, cnt in rows}
    total_chunks = int(
        db.scalar(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.organization_id == organization_id
            )
        )
        or 0
    )
    return {
        "total_indexed_documents": counts.get("indexed", 0),
        "queued_documents": counts.get("queued", 0),
        "processing_documents": counts.get("processing", 0),
        "failed_documents": counts.get("failed", 0),
        "total_chunks": total_chunks,
    }


def search_similar_chunks(
    db: Session,
    *,
    organization_id: UUID,
    query_embedding: list[float],
    top_k: int = 5,
    min_score: float = 0.35,
    document_ids: Optional[list[UUID]] = None,
    document_type: Optional[str] = None,
    allow_unscoped_mvp_documents: bool = False,
) -> list[RetrievedChunk]:
    """Perform organization-isolated pgvector cosine similarity retrieval."""
    if not query_embedding:
        return []

    vector_literal = format_pgvector_literal(query_embedding)
    conditions = [
        "dc.organization_id = :org_id",
        "(1.0 - (dc.embedding <=> CAST(:qvec AS vector))) >= :min_score",
    ]
    params: dict[str, Any] = {
        "org_id": str(organization_id),
        "qvec": vector_literal,
        "min_score": float(min_score),
        "top_k": int(max(1, min(top_k, 50))),
    }

    if allow_unscoped_mvp_documents:
        conditions.append("(d.organization_id = :org_id OR d.organization_id IS NULL)")
    else:
        conditions.append("d.organization_id = :org_id")

    if document_ids:
        placeholders: list[str] = []
        for idx, doc_id in enumerate(document_ids):
            key = f"doc_id_{idx}"
            placeholders.append(f":{key}")
            params[key] = str(doc_id)
        conditions.append(f"dc.document_id IN ({', '.join(placeholders)})")

    if document_type:
        conditions.append("d.document_type = :doc_type")
        params["doc_type"] = document_type

    where_sql = " AND ".join(conditions)
    sql = text(
        f"""
        SELECT
            dc.id AS chunk_id,
            dc.document_id AS document_id,
            d.original_filename AS file_name,
            d.document_type AS document_type,
            dc.chunk_index AS chunk_index,
            dc.content AS content,
            dc.metadata AS metadata,
            (1.0 - (dc.embedding <=> CAST(:qvec AS vector))) AS relevance_score
        FROM document_chunks dc
        JOIN documents d ON d.id = dc.document_id
        WHERE {where_sql}
        ORDER BY dc.embedding <=> CAST(:qvec AS vector) ASC
        LIMIT :top_k
        """
    )

    rows = db.execute(sql, params).mappings().all()
    results: list[RetrievedChunk] = []
    for row in rows:
        meta = dict(row["metadata"] or {})
        raw_page = meta.get("page_number")
        page_num = int(raw_page) if isinstance(raw_page, (int, float)) else None
        results.append(
            RetrievedChunk(
                chunk_id=UUID(str(row["chunk_id"])),
                document_id=UUID(str(row["document_id"])),
                file_name=str(row["file_name"]),
                document_type=str(row["document_type"]),
                chunk_index=int(row["chunk_index"]),
                page_number=page_num,
                content=str(row["content"]),
                relevance_score=round(float(row["relevance_score"]), 4),
                metadata=meta,
            )
        )
    return results
