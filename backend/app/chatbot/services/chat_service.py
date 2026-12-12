"""Chat orchestrator combining intent routing, hybrid RAG+SQL tools, Gemini, SSE, and DB persistence."""

from __future__ import annotations

from collections.abc import Iterator
import logging
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from app.chatbot.config import ChatbotSettings
from app.chatbot.repositories import chat_repository
from app.chatbot.schemas import (
    AssistantMessageSummary,
    SendMessageResponse,
    UserMessageSummary,
)
from app.chatbot.security.auth import ChatPrincipal
from app.chatbot.security.sanitizer import validate_message_size
from app.chatbot.services.embedding_service import EmbeddingClient
from app.chatbot.services.gemini_service import (
    ChatbotUpstreamError,
    ChatLLMClient,
    GeminiChatService,
)
from app.chatbot.services.intent_service import classify_intent
from app.chatbot.services.prompt_service import build_grounded_prompt, build_recent_history
from app.chatbot.services.response_service import format_sse_event, serialize_sources_list
from app.chatbot.services.retrieval_service import (
    VectorRetrievalError,
    _deduplicate_sources,
    retrieve_hybrid_context,
)
from app.chatbot.services.source_attribution import select_used_sources
from app.chatbot.tools.registry import execute_approved_tool, get_gemini_tool_declarations

logger = logging.getLogger(__name__)


def send_chat_message(
    db: Session,
    *,
    conversation_id: UUID,
    principal: ChatPrincipal,
    raw_message: str,
    include_sources: bool,
    settings: ChatbotSettings,
    llm_client: Optional[ChatLLMClient] = None,
    embedder: Optional[EmbeddingClient] = None,
) -> SendMessageResponse:
    """Process one synchronous chat turn with full DB persistence and grounded citations."""
    question = validate_message_size(raw_message, max_chars=settings.chat_max_message_chars)
    conv = chat_repository.get_owned_conversation(
        db, conversation_id=conversation_id, principal=principal
    )

    user_msg = chat_repository.create_message(
        db,
        conversation=conv,
        role="user",
        content=question,
        status="complete",
        metadata={},
    )
    db.commit()
    db.refresh(user_msg)

    recent_history = chat_repository.get_recent_window_messages(
        db,
        conversation_id=conv.id,
        limit=settings.chat_history_window_messages,
        exclude_message_ids={user_msg.id},
    )
    bounded_history = build_recent_history(
        recent_history,
        max_messages=settings.chat_history_window_messages,
        summary_text=conv.summary_text,
    )

    classification = classify_intent(question, recent_messages=bounded_history)
    try:
        bundle = retrieve_hybrid_context(
            db,
            principal=principal,
            question=question,
            classification=classification,
            settings=settings,
            embedder=embedder,
        )
        system_instruction, grounded_prompt = build_grounded_prompt(
            question=question,
            intent=classification.intent,
            structured_context=bundle.structured_context,
            rag_chunks=bundle.rag_chunks,
        )

        client: ChatLLMClient = llm_client or GeminiChatService(settings=settings)

        def _tool_executor(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
            result, cits = execute_approved_tool(
                db,
                tool_name=tool_name,
                raw_args=args,
                organization_id=principal.organization_id,
                allow_unscoped=settings.chat_allow_unscoped_mvp_documents,
            )
            bundle.tools_invoked.append(tool_name)
            bundle.sources.extend(cits)
            return result

        tool_decls = get_gemini_tool_declarations() if not isinstance(client, GeminiChatService) or settings.gemini_api_key else []
        gen = client.generate_response(
            prompt=grounded_prompt,
            system_instruction=system_instruction,
            history=bounded_history,
            tool_declarations=tool_decls or None,
            tool_executor=_tool_executor,
        )
    except (ChatbotUpstreamError, VectorRetrievalError) as exc:
        chat_repository.create_message(
            db,
            conversation=conv,
            role="assistant",
            content="",
            status="failed",
            metadata={
                "intent": classification.intent,
                "response_type": classification.response_type,
                "error_code": exc.code,
            },
        )
        db.commit()
        raise

    used_sources = select_used_sources(
        answer_text=gen.text,
        candidate_sources=_deduplicate_sources(bundle.sources),
        settings=settings,
        embedder=embedder,
    )
    returned_sources = used_sources if include_sources else []
    metadata = {
        "intent": classification.intent,
        "response_type": classification.response_type,
        "model": gen.model,
        "tools_used": list(dict.fromkeys([*bundle.tools_invoked, *gen.tool_calls_executed])),
        "rag_chunks_used": sum(1 for src in used_sources if src.source_type == "document"),
    }

    assistant_msg = chat_repository.create_message(
        db,
        conversation=conv,
        role="assistant",
        content=gen.text,
        status="complete",
        metadata=metadata,
        sources=used_sources,
    )
    db.commit()
    db.refresh(assistant_msg)

    logger.info(
        "Chat turn completed org=%s user=%s conv=%s intent=%s tools=%s rag_chunks=%d",
        principal.organization_id,
        principal.user_id,
        conv.id,
        classification.intent,
        metadata["tools_used"],
        len(bundle.rag_chunks),
    )

    return SendMessageResponse(
        user_message=UserMessageSummary(
            message_id=user_msg.id,
            role="user",
            content=user_msg.content,
            created_at=user_msg.created_at,
        ),
        assistant_message=AssistantMessageSummary(
            message_id=assistant_msg.id,
            role="assistant",
            content=assistant_msg.content,
            created_at=assistant_msg.created_at,
            status="complete",
            sources=returned_sources,
            metadata=metadata,
        ),
    )


def prepare_and_stream_chat_message(
    db: Session,
    *,
    session_factory: sessionmaker[Session],
    conversation_id: UUID,
    principal: ChatPrincipal,
    raw_message: str,
    include_sources: bool,
    settings: ChatbotSettings,
    llm_client: Optional[ChatLLMClient] = None,
    embedder: Optional[EmbeddingClient] = None,
) -> Iterator[str]:
    """Validate synchronously and yield SSE-framed tokens while persisting final assistant state."""
    question = validate_message_size(raw_message, max_chars=settings.chat_max_message_chars)
    conv = chat_repository.get_owned_conversation(
        db, conversation_id=conversation_id, principal=principal
    )

    user_msg = chat_repository.create_message(
        db,
        conversation=conv,
        role="user",
        content=question,
        status="complete",
        metadata={},
    )
    assistant_placeholder = chat_repository.create_message(
        db,
        conversation=conv,
        role="assistant",
        content="",
        status="streaming",
        metadata={},
    )
    db.commit()

    user_msg_id = user_msg.id
    assistant_msg_id = assistant_placeholder.id
    summary_text = conv.summary_text

    def _event_stream() -> Iterator[str]:
        yield format_sse_event(
            "message_start",
            {
                "user_message_id": str(user_msg_id),
                "assistant_message_id": str(assistant_msg_id),
            },
        )

        with session_factory() as stream_db:
            recent_history = chat_repository.get_recent_window_messages(
                stream_db,
                conversation_id=conv.id,
                limit=settings.chat_history_window_messages,
                exclude_message_ids={user_msg_id, assistant_msg_id},
            )
            bounded_history = build_recent_history(
                recent_history,
                max_messages=settings.chat_history_window_messages,
                summary_text=summary_text,
            )
            classification = classify_intent(question, recent_messages=bounded_history)
            accumulated: list[str] = []

            try:
                bundle = retrieve_hybrid_context(
                    stream_db,
                    principal=principal,
                    question=question,
                    classification=classification,
                    settings=settings,
                    embedder=embedder,
                )
                system_instruction, grounded_prompt = build_grounded_prompt(
                    question=question,
                    intent=classification.intent,
                    structured_context=bundle.structured_context,
                    rag_chunks=bundle.rag_chunks,
                )
                client: ChatLLMClient = llm_client or GeminiChatService(settings=settings)

                for delta in client.stream_response(
                    prompt=grounded_prompt,
                    system_instruction=system_instruction,
                    history=bounded_history,
                ):
                    accumulated.append(delta)
                    yield format_sse_event("text_delta", {"text": delta})

                full_content = "".join(accumulated).strip()
                if not full_content:
                    raise ChatbotUpstreamError(
                        "The AI assistant returned an empty streamed response.",
                        code="UPSTREAM_UNAVAILABLE",
                        status_code=502,
                    )

                used_sources = select_used_sources(
                    answer_text=full_content,
                    candidate_sources=_deduplicate_sources(bundle.sources),
                    settings=settings,
                    embedder=embedder,
                )
                sources_to_emit = serialize_sources_list(used_sources) if include_sources else []
                yield format_sse_event("sources", {"sources": sources_to_emit})

                metadata = {
                    "intent": classification.intent,
                    "response_type": classification.response_type,
                    "model": client.model_name,
                    "tools_used": list(dict.fromkeys(bundle.tools_invoked)),
                    "rag_chunks_used": sum(1 for src in used_sources if src.source_type == "document"),
                }
                chat_repository.finalize_assistant_message(
                    stream_db,
                    message_id=assistant_msg_id,
                    content=full_content,
                    status="complete",
                    metadata=metadata,
                    sources=used_sources,
                )
                yield format_sse_event(
                    "message_complete",
                    {
                        "assistant_message_id": str(assistant_msg_id),
                        "status": "complete",
                        "metadata": metadata,
                    },
                )
            except GeneratorExit:
                stream_db.rollback()
                try:
                    chat_repository.finalize_assistant_message(
                        stream_db,
                        message_id=assistant_msg_id,
                        content="".join(accumulated).strip(),
                        status="failed",
                        metadata={"intent": classification.intent, "error_code": "STREAM_INTERRUPTED"},
                    )
                except Exception:
                    pass
                raise
            except (ChatbotUpstreamError, VectorRetrievalError) as exc:
                stream_db.rollback()
                chat_repository.finalize_assistant_message(
                    stream_db,
                    message_id=assistant_msg_id,
                    content="".join(accumulated).strip(),
                    status="failed",
                    metadata={"intent": classification.intent, "error_code": exc.code},
                )
                yield format_sse_event(
                    "error",
                    {"code": exc.code, "message": exc.message},
                )
            except Exception:
                logger.exception("Unexpected error during SSE chat stream %s", assistant_msg_id)
                stream_db.rollback()
                chat_repository.finalize_assistant_message(
                    stream_db,
                    message_id=assistant_msg_id,
                    content="".join(accumulated).strip(),
                    status="failed",
                    metadata={"intent": classification.intent, "error_code": "UPSTREAM_UNAVAILABLE"},
                )
                yield format_sse_event(
                    "error",
                    {
                        "code": "UPSTREAM_UNAVAILABLE",
                        "message": "The assistant is temporarily unavailable.",
                    },
                )

    return _event_stream()
