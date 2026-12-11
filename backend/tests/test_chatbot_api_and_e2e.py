"""End-to-end API contract, SSE streaming, feedback, knowledge lifecycle, and hybrid Q&A integration tests."""

from __future__ import annotations

from collections.abc import Iterator
import json
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.chatbot.models import ChatMessage, ChatMessageSource, DocumentChunk
from app.chatbot.security.auth import ChatPrincipal
from app.chatbot.services.chat_service import prepare_and_stream_chat_message
from app.chatbot.services.embedding_service import DeterministicMockEmbedder
from app.chatbot.services.gemini_service import ChatbotUpstreamError, MockChatLLMService
from app.core.config import Settings
from app.models import Document, DocumentExtraction
from tests.conftest import BACKEND_DIR
from tests.test_chatbot_conversations_and_security import TEST_SECRET, _auth_header, _build_chat_client
from tests.test_chatbot_tools_and_forecasting import _seed_org_financial_data


def _parse_sse_events(raw_body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw_body.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = ""
        ev_data = {}
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                ev_data = json.loads(line[len("data:") :].strip())
        if ev_name:
            events.append((ev_name, ev_data))
    return events


def test_full_end_to_end_hybrid_rag_sync_sse_feedback_and_health_contract(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Verify frozen REST + SSE contracts, pgvector ingestion, hybrid RAG+SQL, citations, feedback, and metrics."""
    org_id = uuid4()
    admin_id = uuid4()

    with db_session_factory() as db:
        ids = _seed_org_financial_data(db, org_id=org_id)
        inv1_doc_id = db.scalars(
            select(Document.id).where(Document.original_filename == "INV-1042.pdf")
        ).first()
        assert inv1_doc_id is not None
        db.add(
            DocumentExtraction(
                document_id=inv1_doc_id,
                document_type="invoice",
                extraction_status="extracted",
                raw_text=(
                    "--- Page 1 (pypdf) ---\n"
                    "Invoice INV-1042\n"
                    "Payment Terms: Net 14 days via NEFT/RTGS. Late fee 1.5% per month."
                ),
                field_evidence=[{"field": "record_number", "page": 1, "text": "Invoice INV-1042"}],
                warnings=[],
                payment_evidence={},
                unpersisted_items=[],
            )
        )
        db.commit()

    def _echo_grounded_answer(prompt: str, _sys: str, _hist) -> str:
        if "INV-1042" in prompt and "70000.00" in prompt and "Net 14 days" in prompt:
            return "INV-1042 has INR 70,000.00 confirmed outstanding, INR 20,000.00 pending review (UTR-002), and Net 14 days terms."
        if "70000.00" in prompt:
            return "INV-1042 has INR 70,000.00 confirmed outstanding out of INR 100,000.00."
        return "Grounded response based on LedgerLens records."

    llm = MockChatLLMService(_echo_grounded_answer)
    embedder = DeterministicMockEmbedder(dimension=768)
    client, _ = _build_chat_client(
        db_session_factory,
        test_settings,
        llm_client=llm,
        embedder=embedder,
    )
    headers = _auth_header(admin_id, org_id, role="admin")

    with client:
        # 1. Health check validates database + pgvector
        health_res = client.get("/api/v1/chat/health")
        assert health_res.status_code == 200
        assert health_res.json()["database"] == "connected"
        assert health_res.json()["pgvector"] == "enabled"

        # 2. Index INV-1042.pdf into pgvector
        idx_res = client.post(
            f"/api/v1/chat/knowledge/documents/{inv1_doc_id}/index",
            json={"force_reindex": False},
            headers=headers,
        )
        assert idx_res.status_code == 202
        assert idx_res.json()["status"] == "queued"

        st_res = client.get(
            f"/api/v1/chat/knowledge/documents/{inv1_doc_id}/status",
            headers=headers,
        )
        assert st_res.status_code == 200
        assert st_res.json()["status"] == "indexed"
        assert st_res.json()["chunks_count"] >= 1

        stats_res = client.get("/api/v1/chat/knowledge/stats", headers=headers)
        assert stats_res.status_code == 200
        assert stats_res.json()["total_indexed_documents"] == 1
        assert stats_res.json()["total_chunks"] >= 1

        # 3. Create conversation & ask exact financial question (structured SQL, no vector call!)
        conv_res = client.post(
            "/api/v1/chat/conversations",
            json={"title": "INV-1042 Analysis"},
            headers=headers,
        )
        conv_id = conv_res.json()["conversation_id"]
        embed_calls_before_sql = len(embedder.calls)

        msg1 = client.post(
            f"/api/v1/chat/conversations/{conv_id}/messages",
            json={"message": "What is the outstanding amount for INV-1042?", "include_sources": True},
            headers=headers,
        )
        assert msg1.status_code == 200
        m1 = msg1.json()
        assert len(embedder.calls) == embed_calls_before_sql  # Pure SQL route skipped RAG
        assert m1["assistant_message"]["status"] == "complete"
        assert "70,000.00" in m1["assistant_message"]["content"]
        assert m1["assistant_message"]["metadata"]["intent"] == "invoice_lookup"
        assert any(s["source_type"] == "invoice" for s in m1["assistant_message"]["sources"])
        assistant_msg_id = m1["assistant_message"]["message_id"]

        # 4. Ask hybrid reconciliation + document question via SSE stream!
        with client.stream(
            "POST",
            f"/api/v1/chat/conversations/{conv_id}/messages/stream",
            json={"message": "Explain why INV-1042 is unreconciled and check payment terms.", "include_sources": True},
            headers=headers,
        ) as stream_res:
            assert stream_res.status_code == 200
            assert stream_res.headers["content-type"].startswith("text/event-stream")
            raw_sse = stream_res.read().decode("utf-8")

        events = _parse_sse_events(raw_sse)
        event_names = [e[0] for e in events]
        assert event_names[0] == "message_start"
        assert "text_delta" in event_names
        assert "sources" in event_names
        assert event_names[-1] == "message_complete"
        assert events[-1][1]["status"] == "complete"

        sources_ev = next(data for name, data in events if name == "sources")
        emitted_sources = sources_ev["sources"]
        assert len(emitted_sources) >= 2
        assert any(
            s["source_type"] == "document" and s["document_id"] == str(inv1_doc_id)
            for s in emitted_sources
        )
        assert any(s["source_type"] in {"reconciliation", "invoice", "payment"} for s in emitted_sources)

        # 5. Message history + persisted sources + feedback endpoints
        hist_res = client.get(f"/api/v1/chat/conversations/{conv_id}/messages", headers=headers)
        assert hist_res.status_code == 200
        assert len(hist_res.json()["items"]) == 4  # 2 user + 2 assistant

        src_res = client.get(f"/api/v1/chat/messages/{assistant_msg_id}/sources", headers=headers)
        assert src_res.status_code == 200
        assert src_res.json()["message_id"] == assistant_msg_id
        assert len(src_res.json()["sources"]) >= 1

        fb_res = client.post(
            f"/api/v1/chat/messages/{assistant_msg_id}/feedback",
            json={"rating": "positive", "comment": "Accurate balance breakdown."},
            headers=headers,
        )
        assert fb_res.status_code == 200
        assert fb_res.json()["rating"] == "positive"

        # 6. Admin metrics reflect persisted turns and positive feedback
        metrics_res = client.get(
            "/api/v1/chat/admin/metrics?from=2020-01-01&to=2030-12-31",
            headers=headers,
        )
        assert metrics_res.status_code == 200
        met = metrics_res.json()
        assert met["conversations_count"] == 1
        assert met["user_messages_count"] == 2
        assert met["assistant_messages_count"] == 2
        assert met["positive_feedback_count"] == 1

    with db_session_factory() as db:
        assert len(db.scalars(select(DocumentChunk)).all()) >= 1
        assert len(db.scalars(select(ChatMessage)).all()) == 4
        assert len(db.scalars(select(ChatMessageSource)).all()) >= 2


def test_sse_stream_failure_and_empty_context_recovery(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Verify SSE stream emits `event: error` and persists `status='failed'` when LLM returns empty/fails."""
    org_id = uuid4()
    user_id = uuid4()
    failing_llm = MockChatLLMService("")
    client, _ = _build_chat_client(
        db_session_factory,
        test_settings,
        llm_client=failing_llm,
        embedder=DeterministicMockEmbedder(dimension=768),
    )
    headers = _auth_header(user_id, org_id, role="member")

    with client:
        conv_id = client.post(
            "/api/v1/chat/conversations",
            json={"title": "Failure Test"},
            headers=headers,
        ).json()["conversation_id"]

        with client.stream(
            "POST",
            f"/api/v1/chat/conversations/{conv_id}/messages/stream",
            json={"message": "Which invoices are overdue?", "include_sources": True},
            headers=headers,
        ) as stream_res:
            assert stream_res.status_code == 200
            raw_sse = stream_res.read().decode("utf-8")

        events = _parse_sse_events(raw_sse)
        assert events[0][0] == "message_start"
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "UPSTREAM_UNAVAILABLE"

        # Persisted assistant row must reflect failed status rather than fake success.
        hist = client.get(f"/api/v1/chat/conversations/{conv_id}/messages", headers=headers).json()
        assert len(hist["items"]) == 2
        assert hist["items"][1]["role"] == "assistant"
        assert hist["items"][1]["status"] == "failed"

        # Invalid conversation / missing document returns standardized error with request_id
        missing_conv = client.get(f"/api/v1/chat/conversations/{uuid4()}", headers=headers)
        assert missing_conv.status_code == 404
        err_body = missing_conv.json()["error"]
        assert err_body["code"] == "RECORD_NOT_FOUND"
        assert "request_id" in err_body

        missing_doc = client.get(f"/api/v1/chat/knowledge/documents/{uuid4()}/status", headers=headers)
        assert missing_doc.status_code == 404
        assert "request_id" in missing_doc.json()["error"]


def test_sync_timeout_and_sse_client_cancellation_persist_failed_status(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Verify sync provider timeout (504) and SSE client cancellation persist failed assistant rows."""
    org_id = uuid4()
    user_id = uuid4()

    class _TimeoutAndPartialStreamLLM:
        model_name = "mock-timeout-gemini"

        def generate_response(self, **_kw):
            raise ChatbotUpstreamError(
                "The AI assistant timed out waiting for a response.",
                code="UPSTREAM_TIMEOUT",
                status_code=504,
                retryable=True,
            )

        def stream_response(self, **_kw) -> Iterator[str]:
            yield "Partial stream prefix "
            yield "remainder never consumed after disconnect."

    client, chat_cfg = _build_chat_client(
        db_session_factory,
        test_settings,
        llm_client=_TimeoutAndPartialStreamLLM(),
        embedder=DeterministicMockEmbedder(dimension=768),
    )
    headers = _auth_header(user_id, org_id, role="member")

    with client:
        conv_id = client.post(
            "/api/v1/chat/conversations",
            json={"title": "Timeout & Cancel Test"},
            headers=headers,
        ).json()["conversation_id"]

        timeout_res = client.post(
            f"/api/v1/chat/conversations/{conv_id}/messages",
            json={"message": "Which invoices are overdue?", "include_sources": True},
            headers=headers,
        )
        assert timeout_res.status_code == 504
        assert timeout_res.json()["error"]["code"] == "UPSTREAM_TIMEOUT"
        assert "request_id" in timeout_res.json()["error"]

        hist_after_timeout = client.get(
            f"/api/v1/chat/conversations/{conv_id}/messages",
            headers=headers,
        ).json()
        assert len(hist_after_timeout["items"]) == 2
        assert hist_after_timeout["items"][1]["role"] == "assistant"
        assert hist_after_timeout["items"][1]["status"] == "failed"
        assert hist_after_timeout["items"][1]["metadata"]["error_code"] == "UPSTREAM_TIMEOUT"

        principal = ChatPrincipal(user_id=user_id, organization_id=org_id, role="member")
        with db_session_factory() as db:
            stream_iter = prepare_and_stream_chat_message(
                db,
                session_factory=db_session_factory,
                conversation_id=UUID(conv_id),
                principal=principal,
                raw_message="Summarize receivables.",
                include_sources=True,
                settings=chat_cfg,
                llm_client=_TimeoutAndPartialStreamLLM(),
                embedder=DeterministicMockEmbedder(dimension=768),
            )
            first_ev = next(stream_iter)
            assert "event: message_start" in first_ev
            second_ev = next(stream_iter)
            assert "event: text_delta" in second_ev
            stream_iter.close()

        hist_after_cancel = client.get(
            f"/api/v1/chat/conversations/{conv_id}/messages",
            headers=headers,
        ).json()
        assert len(hist_after_cancel["items"]) == 4
        canceled_assistant = hist_after_cancel["items"][3]
        assert canceled_assistant["role"] == "assistant"
        assert canceled_assistant["status"] == "failed"
        assert canceled_assistant["metadata"]["error_code"] == "STREAM_INTERRUPTED"


def test_alembic_downgrade_and_upgrade_roundtrip(
    pg_engine: Engine,
    pg_database_url: str,
) -> None:
    """Verify migration 20261212_0005 downgrades to 20261211_0004 without touching core/ledger/forecast tables."""
    chatbot_tables = {
        "chat_conversations",
        "document_chunks",
        "chat_document_index_states",
        "chat_messages",
        "chat_message_sources",
        "chat_feedback",
    }
    core_and_phase2_tables = {
        "documents",
        "document_extractions",
        "financial_records",
        "bank_transactions",
        "transaction_links",
        "payment_evidence_links",
        "invoice_adjustments",
        "invoice_status_history",
        "forecast_runs",
        "forecast_invoice_snapshots",
        "forecast_time_buckets",
        "forecast_evaluations",
    }
    alembic_cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", pg_database_url)

    pg_engine.dispose()
    try:
        command.downgrade(alembic_cfg, "20261211_0004")
        inspector = inspect(pg_engine)
        tables_after_downgrade = set(inspector.get_table_names())
        assert chatbot_tables.isdisjoint(tables_after_downgrade)
        assert core_and_phase2_tables.issubset(tables_after_downgrade)
        doc_cols = {col["name"] for col in inspector.get_columns("documents")}
        assert "organization_id" not in doc_cols
    finally:
        pg_engine.dispose()
        command.upgrade(alembic_cfg, "head")
        pg_engine.dispose()

    inspector_after_upgrade = inspect(pg_engine)
    tables_after_upgrade = set(inspector_after_upgrade.get_table_names())
    assert chatbot_tables.issubset(tables_after_upgrade)
    assert core_and_phase2_tables.issubset(tables_after_upgrade)
    doc_cols_up = {col["name"] for col in inspector_after_upgrade.get_columns("documents")}
    assert "organization_id" in doc_cols_up
