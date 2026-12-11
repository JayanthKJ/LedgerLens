"""Hybrid RAG + approved structured financial tool retrieval orchestrator."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.chatbot.config import ChatbotSettings
from app.chatbot.models import DocumentChunk
from app.chatbot.repositories.vector_repository import search_similar_chunks
from app.chatbot.schemas import SourceItem
from app.chatbot.security.auth import ChatPrincipal
from app.chatbot.services.embedding_service import EmbeddingClient, GeminiEmbeddingService
from app.chatbot.services.intent_service import IntentClassification
from app.chatbot.tools.registry import execute_approved_tool

logger = logging.getLogger(__name__)


class VectorRetrievalError(Exception):
    """Raised when semantic retrieval cannot access pgvector."""

    def __init__(self, message: str = "Vector retrieval service is unavailable.") -> None:
        super().__init__(message)
        self.code = "VECTOR_SEARCH_ERROR"
        self.message = message
        self.status_code = 503


@dataclass
class HybridRetrievalBundle:
    """Combined structured tool facts, retrieved RAG document chunks, and deduplicated citations."""

    structured_context: dict[str, Any] = field(default_factory=dict)
    rag_chunks: list[SourceItem] = field(default_factory=list)
    sources: list[SourceItem] = field(default_factory=list)
    tools_invoked: list[str] = field(default_factory=list)


def _deduplicate_sources(items: list[SourceItem]) -> list[SourceItem]:
    seen: set[tuple[str, str, Optional[UUID], Optional[UUID]]] = set()
    unique: list[SourceItem] = []
    for item in items:
        key = (item.source_type, item.source_id, item.document_id, item.chunk_id)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def retrieve_hybrid_context(
    db: Session,
    *,
    principal: ChatPrincipal,
    question: str,
    classification: IntentClassification,
    settings: ChatbotSettings,
    embedder: Optional[EmbeddingClient] = None,
) -> HybridRetrievalBundle:
    """Execute authorized read-only structured tools and conditional pgvector RAG search."""
    org_id = principal.organization_id
    allow_unscoped = settings.chat_allow_unscoped_mvp_documents

    structured_context: dict[str, Any] = {}
    tool_sources: list[SourceItem] = []
    tools_invoked: list[str] = []

    def _run_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        payload, cits = execute_approved_tool(
            db,
            tool_name=name,
            raw_args=args,
            organization_id=org_id,
            allow_unscoped=allow_unscoped,
        )
        tools_invoked.append(name)
        tool_sources.extend(cits)
        return payload

    if classification.needs_structured_tools:
        intent = classification.intent
        if intent == "invoice_lookup":
            if classification.invoice_number:
                structured_context["invoice"] = _run_tool(
                    "get_invoice", {"invoice_number": classification.invoice_number}
                )
            else:
                structured_context["portfolio_summary"] = _run_tool(
                    "get_portfolio_receivables_summary", {}
                )
        elif intent == "overdue_invoice_query":
            if classification.invoice_number:
                structured_context["invoice"] = _run_tool(
                    "get_invoice", {"invoice_number": classification.invoice_number}
                )
                structured_context["reconciliation"] = _run_tool(
                    "get_reconciliation_result", {"invoice_number": classification.invoice_number}
                )
            structured_context["overdue_invoices"] = _run_tool("list_overdue_invoices", {"limit": 20})
        elif intent == "payment_history":
            if classification.invoice_number or classification.customer_name:
                args: dict[str, Any] = {}
                if classification.invoice_number:
                    args["invoice_number"] = classification.invoice_number
                if classification.customer_name:
                    args["customer_name"] = classification.customer_name
                structured_context["payment_history"] = _run_tool("get_payment_history", args)
            else:
                structured_context["unmatched_payments"] = _run_tool("list_unmatched_payments", {"limit": 20})
                structured_context["portfolio_summary"] = _run_tool("get_portfolio_receivables_summary", {})
        elif intent == "reconciliation_explanation":
            if classification.invoice_number:
                structured_context["reconciliation"] = _run_tool(
                    "get_reconciliation_result", {"invoice_number": classification.invoice_number}
                )
            else:
                structured_context["unmatched_payments"] = _run_tool("list_unmatched_payments", {"limit": 20})
                structured_context["open_discrepancies"] = _run_tool("list_open_discrepancies", {"limit": 20})
        elif intent == "customer_analysis":
            if classification.customer_name:
                structured_context["customer_summary"] = _run_tool(
                    "get_customer_payment_summary",
                    {"customer_name": classification.customer_name},
                )
            else:
                structured_context["customer_delays"] = _run_tool("list_customer_payment_delays", {"limit": 10})
        elif intent == "forecast_query":
            structured_context["portfolio_summary"] = _run_tool("get_portfolio_receivables_summary", {})
            structured_context["forecast"] = _run_tool(
                "get_collection_forecast",
                {"horizon_days": classification.horizon_days},
            )
        elif intent == "document_question":
            if classification.invoice_number:
                structured_context["invoice"] = _run_tool(
                    "get_invoice", {"invoice_number": classification.invoice_number}
                )
        else:
            # General financial overview
            structured_context["portfolio_summary"] = _run_tool("get_portfolio_receivables_summary", {})

    if classification.needs_forecast and "forecast" not in structured_context:
        structured_context["forecast"] = _run_tool(
            "get_collection_forecast",
            {"horizon_days": classification.horizon_days},
        )

    rag_chunks: list[SourceItem] = []
    if classification.needs_rag:
        indexed_chunk_count = int(
            db.scalar(
                select(func.count(DocumentChunk.id)).where(DocumentChunk.organization_id == org_id)
            )
            or 0
        )
        if indexed_chunk_count == 0:
            structured_context["rag_status"] = (
                "No indexed document text chunks exist in pgvector for your organization yet."
            )
        else:
            # Target document IDs if a specific invoice lookup returned a document_id
            doc_filter: Optional[list[UUID]] = None
            inv_obj = structured_context.get("invoice", {}).get("invoice")
            if inv_obj and inv_obj.get("document_id"):
                doc_filter = [UUID(inv_obj["document_id"])]
            else:
                rec_inv = structured_context.get("reconciliation", {}).get("invoice_summary")
                if rec_inv and rec_inv.get("document_id"):
                    doc_filter = [UUID(rec_inv["document_id"])]

            emb_client: EmbeddingClient = embedder or GeminiEmbeddingService(settings=settings)
            try:
                query_vector = emb_client.embed_query(question)
                chunks = search_similar_chunks(
                    db,
                    organization_id=org_id,
                    query_embedding=query_vector,
                    top_k=settings.rag_top_k,
                    min_score=settings.rag_min_relevance_score,
                    document_ids=doc_filter,
                    allow_unscoped_mvp_documents=allow_unscoped,
                )
                # Broaden across org docs if doc-filtered query had zero chunks above threshold.
                if not chunks and doc_filter is not None:
                    chunks = search_similar_chunks(
                        db,
                        organization_id=org_id,
                        query_embedding=query_vector,
                        top_k=settings.rag_top_k,
                        min_score=settings.rag_min_relevance_score,
                        document_ids=None,
                        allow_unscoped_mvp_documents=allow_unscoped,
                    )
                for ch in chunks:
                    page_suffix = f" (Page {ch.page_number})" if ch.page_number else ""
                    rag_chunks.append(
                        SourceItem(
                            source_id=str(ch.document_id),
                            source_type="document",
                            label=f"{ch.file_name}{page_suffix}",
                            document_id=ch.document_id,
                            chunk_id=ch.chunk_id,
                            excerpt=ch.content,
                            relevance_score=ch.relevance_score,
                        )
                    )
            except SQLAlchemyError as exc:
                logger.exception("pgvector retrieval failed for organization %s", org_id)
                raise VectorRetrievalError("Failed to query document embeddings in PostgreSQL.") from exc

    all_sources = _deduplicate_sources([*tool_sources, *rag_chunks])
    return HybridRetrievalBundle(
        structured_context=structured_context,
        rag_chunks=rag_chunks,
        sources=all_sources,
        tools_invoked=tools_invoked,
    )
