"""Frozen REST routes for RAG knowledge indexing lifecycle, health, stats, and admin metrics."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Query, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_db_session_factory
from app.chatbot.api.dependencies import (
    enforce_chat_rate_limit,
    get_chat_embedding_client,
    get_chatbot_app_settings,
    get_current_chat_principal,
)
from app.chatbot.config import ChatbotSettings
from app.chatbot.repositories import chat_repository, vector_repository
from app.chatbot.schemas import (
    AdminMetricsResponse,
    ChatHealthResponse,
    DeleteDocumentIndexResponse,
    DocumentIndexStatusResponse,
    IndexDocumentRequest,
    IndexDocumentResponse,
    KnowledgeStatsResponse,
    ReindexDocumentsRequest,
    ReindexDocumentsResponse,
)
from app.chatbot.security.auth import ChatPrincipal
from app.chatbot.security.permissions import assert_admin_principal
from app.chatbot.services import (
    delete_document_index_response,
    execute_index_job,
    get_status_response,
    queue_bulk_reindex,
    queue_document_index,
)
from app.chatbot.services.embedding_service import EmbeddingClient
from app.database import check_database_connection, get_db

router = APIRouter(prefix="/chat", tags=["AI Knowledge & Monitoring"])


@router.post(
    "/knowledge/documents/{document_id}/index",
    response_model=IndexDocumentResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def index_document(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    payload: Optional[IndexDocumentRequest] = Body(default=None),
    principal: ChatPrincipal = Depends(enforce_chat_rate_limit),
    db: Session = Depends(get_db),
    session_factory: sessionmaker[Session] = Depends(get_db_session_factory),
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
    embedder: Optional[EmbeddingClient] = Depends(get_chat_embedding_client),
) -> IndexDocumentResponse:
    """Queue an extracted LedgerLens document for chunking and pgvector ingestion."""
    req = payload or IndexDocumentRequest()
    resp, should_run = queue_document_index(
        db,
        document_id=document_id,
        organization_id=principal.organization_id,
        settings=settings,
        force_reindex=req.force_reindex,
    )
    if should_run:
        background_tasks.add_task(
            execute_index_job,
            document_id,
            organization_id=principal.organization_id,
            session_factory=session_factory,
            settings=settings,
            embedder=embedder,
            force_reindex=req.force_reindex,
            job_id=resp.index_job_id,
        )
    return resp


@router.post(
    "/knowledge/reindex",
    response_model=ReindexDocumentsResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def bulk_reindex_documents(
    payload: ReindexDocumentsRequest,
    background_tasks: BackgroundTasks,
    principal: ChatPrincipal = Depends(enforce_chat_rate_limit),
    db: Session = Depends(get_db),
    session_factory: sessionmaker[Session] = Depends(get_db_session_factory),
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
    embedder: Optional[EmbeddingClient] = Depends(get_chat_embedding_client),
) -> ReindexDocumentsResponse:
    """Queue multiple authorized documents for RAG reindexing."""
    resp, queued_jobs = queue_bulk_reindex(
        db,
        document_ids=payload.document_ids,
        organization_id=principal.organization_id,
        settings=settings,
        force_reindex=payload.force_reindex,
    )
    for doc_id, job_id in queued_jobs:
        background_tasks.add_task(
            execute_index_job,
            doc_id,
            organization_id=principal.organization_id,
            session_factory=session_factory,
            settings=settings,
            embedder=embedder,
            force_reindex=payload.force_reindex,
            job_id=job_id,
        )
    return resp


@router.get(
    "/knowledge/documents/{document_id}/status",
    response_model=DocumentIndexStatusResponse,
)
def get_document_index_status(
    document_id: UUID,
    principal: ChatPrincipal = Depends(get_current_chat_principal),
    db: Session = Depends(get_db),
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
) -> DocumentIndexStatusResponse:
    """Retrieve current RAG ingestion status for an authorized document."""
    return get_status_response(
        db,
        document_id=document_id,
        organization_id=principal.organization_id,
        settings=settings,
    )


@router.delete(
    "/knowledge/documents/{document_id}/index",
    response_model=DeleteDocumentIndexResponse,
)
def delete_document_index(
    document_id: UUID,
    principal: ChatPrincipal = Depends(enforce_chat_rate_limit),
    db: Session = Depends(get_db),
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
) -> DeleteDocumentIndexResponse:
    """Remove RAG vector chunks for an authorized document without deleting the core document."""
    return delete_document_index_response(
        db,
        document_id=document_id,
        organization_id=principal.organization_id,
        settings=settings,
    )


@router.get("/health", response_model=ChatHealthResponse)
def chat_health(
    db: Session = Depends(get_db),
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
) -> ChatHealthResponse:
    """Check chatbot database, pgvector extension, and Gemini configuration readiness."""
    db_status = "disconnected"
    pgvec_status = "unavailable"
    try:
        check_database_connection(db)
        db_status = "connected"
        ext_installed = db.scalar(
            text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
        )
        pgvec_status = "enabled" if ext_installed else "missing"
    except SQLAlchemyError:
        db_status = "unavailable"

    overall = "healthy" if db_status == "connected" and pgvec_status == "enabled" else "degraded"
    return ChatHealthResponse(
        status=overall,
        database=db_status,
        pgvector=pgvec_status,
        chat_model=settings.gemini_chat_model,
        embedding_model=settings.gemini_embedding_model,
        gemini_configured=bool(settings.gemini_api_key),
    )


@router.get("/knowledge/stats", response_model=KnowledgeStatsResponse)
def knowledge_stats(
    principal: ChatPrincipal = Depends(get_current_chat_principal),
    db: Session = Depends(get_db),
) -> KnowledgeStatsResponse:
    """Return RAG chunk and index status counts scoped to the caller's organization."""
    stats = vector_repository.get_knowledge_stats(db, organization_id=principal.organization_id)
    return KnowledgeStatsResponse(organization_id=principal.organization_id, **stats)


@router.get("/admin/metrics", response_model=AdminMetricsResponse)
def admin_metrics(
    from_date: str = Query(..., alias="from"),
    to_date: str = Query(..., alias="to"),
    principal: ChatPrincipal = Depends(get_current_chat_principal),
    db: Session = Depends(get_db),
) -> AdminMetricsResponse:
    """Return organization-scoped chat usage and feedback metrics (requires admin role)."""
    assert_admin_principal(principal)
    metrics = chat_repository.get_admin_metrics(
        db,
        organization_id=principal.organization_id,
        from_date_str=from_date,
        to_date_str=to_date,
    )
    return AdminMetricsResponse(**metrics)
