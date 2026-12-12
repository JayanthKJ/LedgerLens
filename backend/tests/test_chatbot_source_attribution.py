"""Tests ensuring general/internet answers omit unused files while grounded answers cite used sources."""

from __future__ import annotations

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.chatbot.config import ChatbotSettings
from app.chatbot.schemas import SourceItem
from app.chatbot.services.embedding_service import DeterministicMockEmbedder
from app.chatbot.services.gemini_service import MockChatLLMService
from app.chatbot.services.source_attribution import select_used_sources
from app.core.config import Settings
from app.models import Document, DocumentExtraction
from tests.test_chatbot_api_and_e2e import _parse_sse_events
from tests.test_chatbot_conversations_and_security import _auth_header, _build_chat_client
from tests.test_chatbot_tools_and_forecasting import _seed_org_financial_data


def test_select_used_sources_omits_unused_files_for_general_answers() -> None:
    """General/conceptual answers that do not rely on supplied files return zero sources."""
    embedder = DeterministicMockEmbedder(dimension=768)
    settings = ChatbotSettings(gemini_api_key=None)
    doc_id = uuid4()
    candidates = [
        SourceItem(
            source_id="INV-1042",
            source_type="invoice",
            label="Invoice INV-1042",
            document_id=doc_id,
            excerpt="total=INR 100000.00, confirmed_outstanding=INR 70000.00",
            relevance_score=1.0,
        ),
        SourceItem(
            source_id=str(doc_id),
            source_type="document",
            label="INV-1042.pdf (Page 1)",
            document_id=doc_id,
            chunk_id=uuid4(),
            excerpt="Invoice INV-1042. Payment Terms: Net 14 days via NEFT/RTGS. Late fee 1.5% per month.",
            relevance_score=0.45,
        ),
    ]

    # General financial concept ("Net 30" / "EBITDA") that does NOT use INV-1042.pdf
    general_answer = (
        "Net 30 is a standard B2B trade credit convention indicating that full payment "
        "is due within 30 calendar days of the invoice issue date."
    )
    assert (
        select_used_sources(
            answer_text=general_answer,
            candidate_sources=candidates,
            settings=settings,
            embedder=embedder,
        )
        == []
    )

    ebitda_answer = (
        "EBITDA stands for Earnings Before Interest, Taxes, Depreciation, and Amortization, "
        "a widely used measure of core operating profitability."
    )
    assert (
        select_used_sources(
            answer_text=ebitda_answer,
            candidate_sources=candidates,
            settings=settings,
            embedder=embedder,
        )
        == []
    )


def test_select_used_sources_cites_document_via_semantic_match_without_filename() -> None:
    """When the LLM uses facts from a retrieved file without naming the file, semantic matching still cites it."""
    embedder = DeterministicMockEmbedder(dimension=768)
    settings = ChatbotSettings(gemini_api_key=None)
    doc_used_id = uuid4()
    doc_unused_id = uuid4()

    used_chunk = SourceItem(
        source_id=str(doc_used_id),
        source_type="document",
        label="vendor_terms_policy.pdf (Page 2)",
        document_id=doc_used_id,
        chunk_id=uuid4(),
        excerpt=(
            "Late payment penalty policy: overdue balances accrue a 2.5% monthly surcharge "
            "and must be settled via RTGS wire transfer."
        ),
        relevance_score=0.82,
    )
    unused_chunk = SourceItem(
        source_id=str(doc_unused_id),
        source_type="document",
        label="warehouse_packing_slip.pdf (Page 1)",
        document_id=doc_unused_id,
        chunk_id=uuid4(),
        excerpt="Shipped 40 pallets of copper fasteners to Bengaluru Depot Gate 4.",
        relevance_score=0.39,
    )

    grounded_answer = (
        "Overdue balances accrue a 2.5% monthly surcharge and should be settled by RTGS wire transfer."
    )
    selected = select_used_sources(
        answer_text=grounded_answer,
        candidate_sources=[used_chunk, unused_chunk],
        settings=settings,
        embedder=embedder,
    )
    assert [s.document_id for s in selected] == [doc_used_id]


def test_e2e_general_question_returns_empty_sources_while_grounded_question_cites_files(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """End-to-end sync + SSE verification: general questions show 0 sources; document answers cite used files."""
    org_id = uuid4()
    user_id = uuid4()

    with db_session_factory() as db:
        _seed_org_financial_data(db, org_id=org_id)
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
                field_evidence=[],
                warnings=[],
                payment_evidence={},
                unpersisted_items=[],
            )
        )
        db.commit()

    def _mock_llm(prompt: str, _sys: str, _hist) -> str:
        if "What is EBITDA" in prompt:
            return (
                "EBITDA stands for Earnings Before Interest, Taxes, Depreciation, and Amortization. "
                "It measures a company's operating performance before financing and accounting effects."
            )
        if "Net 30" in prompt:
            return (
                "Net 30 is a general billing term meaning the customer has 30 days after the invoice "
                "date to pay the full amount."
            )
        return "INV-1042 requires payment within Net 14 days via NEFT/RTGS with a 1.5% monthly late fee."

    embedder = DeterministicMockEmbedder(dimension=768)
    client, _ = _build_chat_client(
        db_session_factory,
        test_settings,
        llm_client=MockChatLLMService(_mock_llm),
        embedder=embedder,
    )
    headers = _auth_header(user_id, org_id, role="admin")

    with client:
        # Index INV-1042.pdf so pgvector HAS chunks available for retrieval
        idx_res = client.post(
            f"/api/v1/chat/knowledge/documents/{inv1_doc_id}/index",
            json={"force_reindex": False},
            headers=headers,
        )
        assert idx_res.status_code == 202

        conv_id = client.post(
            "/api/v1/chat/conversations",
            json={"title": "Source Attribution Check"},
            headers=headers,
        ).json()["conversation_id"]

        # 1. General accounting question (sync) -> must return 0 sources
        gen_res = client.post(
            f"/api/v1/chat/conversations/{conv_id}/messages",
            json={"message": "What is EBITDA?", "include_sources": True},
            headers=headers,
        )
        assert gen_res.status_code == 200
        gen_msg = gen_res.json()["assistant_message"]
        assert gen_msg["sources"] == []
        assert gen_msg["metadata"]["rag_chunks_used"] == 0

        gen_sources_res = client.get(
            f"/api/v1/chat/messages/{gen_msg['message_id']}/sources",
            headers=headers,
        )
        assert gen_sources_res.status_code == 200
        assert gen_sources_res.json()["sources"] == []

        # 2. General payment-terms conceptual question (SSE) -> triggers RAG retrieval,
        #    but general answer must emit [] sources!
        with client.stream(
            "POST",
            f"/api/v1/chat/conversations/{conv_id}/messages/stream",
            json={"message": "What does Net 30 mean in general accounting?", "include_sources": True},
            headers=headers,
        ) as stream_res:
            assert stream_res.status_code == 200
            events = _parse_sse_events(stream_res.read().decode("utf-8"))

        sources_ev = next(data for name, data in events if name == "sources")
        assert sources_ev["sources"] == []

        # 3. Document-grounded question -> MUST cite INV-1042.pdf!
        doc_res = client.post(
            f"/api/v1/chat/conversations/{conv_id}/messages",
            json={"message": "What payment terms are mentioned in INV-1042?", "include_sources": True},
            headers=headers,
        )
        assert doc_res.status_code == 200
        doc_sources = doc_res.json()["assistant_message"]["sources"]
        assert any(
            s["source_type"] == "document" and s["document_id"] == str(inv1_doc_id)
            for s in doc_sources
        )
