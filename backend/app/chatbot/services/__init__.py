"""Chatbot business orchestration services."""

from .chat_service import prepare_and_stream_chat_message, send_chat_message
from .conversation_service import (
    create_conversation_service,
    delete_conversation_service,
    get_conversation_service,
    get_message_sources_service,
    list_conversations_service,
    list_messages_service,
    rename_conversation_service,
    submit_feedback_service,
)
from .embedding_service import DeterministicMockEmbedder, EmbeddingClient, GeminiEmbeddingService
from .gemini_service import (
    ChatGenerationResult,
    ChatLLMClient,
    ChatbotUpstreamError,
    GeminiChatService,
    MockChatLLMService,
)
from .ingestion_service import (
    delete_document_index_response,
    execute_index_job,
    get_status_response,
    index_document_sync,
    queue_bulk_reindex,
    queue_document_index,
    try_auto_index_on_extraction,
)
from .intent_service import IntentClassification, classify_intent
from .prompt_service import build_grounded_prompt, build_recent_history
from .retrieval_service import VectorRetrievalError, retrieve_hybrid_context
from .source_attribution import select_used_sources

__all__ = [
    "ChatGenerationResult",
    "ChatLLMClient",
    "ChatbotUpstreamError",
    "DeterministicMockEmbedder",
    "EmbeddingClient",
    "GeminiChatService",
    "GeminiEmbeddingService",
    "IntentClassification",
    "MockChatLLMService",
    "VectorRetrievalError",
    "build_grounded_prompt",
    "build_recent_history",
    "classify_intent",
    "create_conversation_service",
    "delete_conversation_service",
    "delete_document_index_response",
    "execute_index_job",
    "get_conversation_service",
    "get_message_sources_service",
    "get_status_response",
    "index_document_sync",
    "list_conversations_service",
    "list_messages_service",
    "prepare_and_stream_chat_message",
    "queue_bulk_reindex",
    "queue_document_index",
    "rename_conversation_service",
    "retrieve_hybrid_context",
    "select_used_sources",
    "send_chat_message",
    "submit_feedback_service",
    "try_auto_index_on_extraction",
]
