"""Chatbot persistence and pgvector repositories."""

from .vector_repository import (
    RetrievedChunk,
    delete_document_chunks_and_state,
    enqueue_document_index,
    get_document_index_state,
    get_knowledge_stats,
    mark_index_failed,
    mark_index_processing,
    replace_document_chunks_and_mark_indexed,
    search_similar_chunks,
)

__all__ = [
    "RetrievedChunk",
    "delete_document_chunks_and_state",
    "enqueue_document_index",
    "get_document_index_state",
    "get_knowledge_stats",
    "mark_index_failed",
    "mark_index_processing",
    "replace_document_chunks_and_mark_indexed",
    "search_similar_chunks",
]
