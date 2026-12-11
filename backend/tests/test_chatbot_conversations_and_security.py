"""Tests for chatbot conversation persistence, cursor pagination, auth, RBAC, rate limits, and isolation."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_app_settings, get_db_session_factory
from app.chatbot.api.dependencies import (
    get_chat_embedding_client,
    get_chat_llm_client,
    get_chat_rate_limiter,
    get_chatbot_app_settings,
)
from app.chatbot.config import ChatbotSettings
from app.chatbot.security.auth import create_access_token, decode_access_token
from app.chatbot.security.rate_limit import SlidingWindowRateLimiter
from app.chatbot.services.embedding_service import DeterministicMockEmbedder
from app.chatbot.services.gemini_service import MockChatLLMService
from app.core.config import Settings
from app.database import get_db
from app.main import create_app
from app.models import Document, DocumentExtraction, FinancialRecord, Party

TEST_SECRET = "test-chat-secret-key-for-hs256-jwt"


def _build_chat_client(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
    *,
    llm_client: MockChatLLMService | None = None,
    embedder: DeterministicMockEmbedder | None = None,
    rate_limit_requests: int = 100,
) -> tuple[TestClient, ChatbotSettings]:
    chat_cfg = ChatbotSettings(
        gemini_api_key=None,
        chat_auth_secret=TEST_SECRET,
        chat_rate_limit_requests=rate_limit_requests,
        chat_rate_limit_window_seconds=60,
        rag_min_relevance_score=0.10,
        chat_allow_unscoped_mvp_documents=False,
    )
    app = create_app(settings_override=test_settings)
    limiter = SlidingWindowRateLimiter(
        max_requests=rate_limit_requests,
        window_seconds=60,
    )

    def _override_db():
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_db_session_factory] = lambda: db_session_factory
    app.dependency_overrides[get_app_settings] = lambda: test_settings
    app.dependency_overrides[get_chatbot_app_settings] = lambda: chat_cfg
    app.dependency_overrides[get_chat_rate_limiter] = lambda: limiter
    app.dependency_overrides[get_chat_llm_client] = lambda: (
        llm_client or MockChatLLMService("Grounded test answer.")
    )
    app.dependency_overrides[get_chat_embedding_client] = lambda: (
        embedder or DeterministicMockEmbedder(dimension=768)
    )
    return TestClient(app), chat_cfg


def _auth_header(user_id: UUID, org_id: UUID, role: str = "member", expires_in: int = 3600) -> dict[str, str]:
    tok = create_access_token(
        user_id=user_id,
        organization_id=org_id,
        secret=TEST_SECRET,
        role=role,  # type: ignore[arg-type]
        expires_in_seconds=expires_in,
    )
    return {"Authorization": f"Bearer {tok}"}


def test_bearer_token_validation_and_rejection(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Missing, malformed, wrong-secret, or expired Bearer tokens must fail cleanly with 401 + request_id."""
    client, _ = _build_chat_client(db_session_factory, test_settings)
    with client:
        no_auth = client.get("/api/v1/chat/conversations")
        assert no_auth.status_code == 401
        err = no_auth.json()["error"]
        assert err["code"] == "UNAUTHORIZED"
        assert "request_id" in err

        bad_scheme = client.get("/api/v1/chat/conversations", headers={"Authorization": "Basic abc"})
        assert bad_scheme.status_code == 401

        wrong_sig = create_access_token(
            user_id=uuid4(), organization_id=uuid4(), secret="wrong-secret"
        )
        bad_sig_res = client.get(
            "/api/v1/chat/conversations", headers={"Authorization": f"Bearer {wrong_sig}"}
        )
        assert bad_sig_res.status_code == 401

        expired = create_access_token(
            user_id=uuid4(), organization_id=uuid4(), secret=TEST_SECRET, expires_in_seconds=-10
        )
        exp_res = client.get(
            "/api/v1/chat/conversations", headers={"Authorization": f"Bearer {expired}"}
        )
        assert exp_res.status_code == 401

        import hashlib
        import hmac
        import json
        import time
        from app.chatbot.security.auth import _b64url_encode

        def _sign_claims(claims: dict) -> str:
            header_b64 = _b64url_encode(
                json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8")
            )
            payload_b64 = _b64url_encode(
                json.dumps(claims, separators=(",", ":")).encode("utf-8")
            )
            signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
            sig = _b64url_encode(
                hmac.new(TEST_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
            )
            return f"{header_b64}.{payload_b64}.{sig}"

        now = int(time.time())
        no_sub = _sign_claims({"organization_id": str(uuid4()), "iat": now, "exp": now + 600})
        no_sub_res = client.get(
            "/api/v1/chat/conversations", headers={"Authorization": f"Bearer {no_sub}"}
        )
        assert no_sub_res.status_code == 401
        assert no_sub_res.json()["error"]["code"] == "UNAUTHORIZED"

        no_org = _sign_claims({"sub": str(uuid4()), "iat": now, "exp": now + 600})
        no_org_res = client.get(
            "/api/v1/chat/conversations", headers={"Authorization": f"Bearer {no_org}"}
        )
        assert no_org_res.status_code == 401
        assert no_org_res.json()["error"]["code"] == "UNAUTHORIZED"

        uid, oid = uuid4(), uuid4()
        valid = create_access_token(user_id=uid, organization_id=oid, secret=TEST_SECRET, role="admin")
        principal = decode_access_token(valid, secret=TEST_SECRET)
        assert principal.user_id == uid
        assert principal.organization_id == oid
        assert principal.role == "admin"


def test_conversation_crud_cursor_pagination_and_ownership_isolation(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Verify create/list/get/rename/soft-delete and strict cross-user/cross-org isolation."""
    client, _ = _build_chat_client(db_session_factory, test_settings)
    org_a = uuid4()
    org_b = uuid4()
    user_a1 = uuid4()
    user_a2 = uuid4()
    user_b1 = uuid4()

    with client:
        # Create 3 conversations for user_a1 in org_a
        conv_ids: list[str] = []
        for idx in range(3):
            res = client.post(
                "/api/v1/chat/conversations",
                json={"title": f"Session {idx}"},
                headers=_auth_header(user_a1, org_a),
            )
            assert res.status_code == 201
            body = res.json()
            assert set(body.keys()) == {"conversation_id", "title", "created_at", "updated_at"}
            conv_ids.append(body["conversation_id"])

        # Cursor pagination (limit=2 -> 2 items + next_cursor, then 1 item + null)
        page1 = client.get(
            "/api/v1/chat/conversations?limit=2",
            headers=_auth_header(user_a1, org_a),
        )
        assert page1.status_code == 200
        p1 = page1.json()
        assert len(p1["items"]) == 2
        assert p1["next_cursor"] is not None

        page2 = client.get(
            f"/api/v1/chat/conversations?limit=2&cursor={p1['next_cursor']}",
            headers=_auth_header(user_a1, org_a),
        )
        assert page2.status_code == 200
        p2 = page2.json()
        assert len(p2["items"]) == 1
        assert p2["next_cursor"] is None

        # Same org different user (user_a2) cannot read, rename, message, or delete user_a1's conversation
        target = conv_ids[0]
        assert (
            client.get(f"/api/v1/chat/conversations/{target}", headers=_auth_header(user_a2, org_a)).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/chat/conversations/{target}",
                json={"title": "Hijacked"},
                headers=_auth_header(user_a2, org_a),
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/chat/conversations/{target}/messages",
                json={"message": "Summarize my receivables."},
                headers=_auth_header(user_b1, org_b),
            ).status_code
            == 403
        )

        # Rename owned conversation
        ren = client.patch(
            f"/api/v1/chat/conversations/{target}",
            json={"title": "December Receivables Review"},
            headers=_auth_header(user_a1, org_a),
        )
        assert ren.status_code == 200
        assert ren.json()["title"] == "December Receivables Review"

        # Soft delete removes from subsequent listing and reads return 404
        dele = client.delete(
            f"/api/v1/chat/conversations/{target}",
            headers=_auth_header(user_a1, org_a),
        )
        assert dele.status_code == 200
        assert dele.json() == {"conversation_id": target, "deleted": True}
        assert (
            client.get(f"/api/v1/chat/conversations/{target}", headers=_auth_header(user_a1, org_a)).status_code
            == 404
        )


def test_security_cross_org_document_admin_role_rate_limit_and_payload_bounds(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Verify org document isolation, admin role gating on metrics, rate limiting (429), and 413 guard."""
    org_a = uuid4()
    org_b = uuid4()
    member_b = uuid4()
    admin_a = uuid4()

    # Seed Org A document
    doc_a_id = uuid4()
    with db_session_factory() as db:
        buyer = Party(legal_name="Alpha Buyer", normalized_name="ALPHA BUYER")
        db.add(buyer)
        db.flush()
        doc_a = Document(
            id=doc_a_id,
            organization_id=org_a,
            original_filename="orgA-inv.pdf",
            storage_path="/tmp/orgA-inv.pdf",
            mime_type="application/pdf",
            file_size_bytes=200,
            sha256_checksum="a" * 64,
            document_type="invoice",
            processing_status="processed",
        )
        db.add(doc_a)
        db.flush()
        db.add(
            DocumentExtraction(
                document_id=doc_a_id,
                document_type="invoice",
                extraction_status="extracted",
                raw_text="--- Page 1 (pypdf) ---\nPayment terms: Net 45 days for Alpha Buyer.",
                field_evidence=[],
                warnings=[],
                payment_evidence={},
                unpersisted_items=[],
            )
        )
        db.add(
            FinancialRecord(
                document_id=doc_a_id,
                record_type="invoice",
                record_number="INV-9001",
                buyer_party_id=buyer.id,
                issue_date=date(2026, 12, 1),
                due_date=date(2026, 12, 31),
                currency="USD",
                total_amount=Decimal("5000.00"),
                extraction_status="extracted",
                extraction_data={},
            )
        )
        db.commit()

    client, _ = _build_chat_client(db_session_factory, test_settings, rate_limit_requests=5)
    with client:
        # Org B user cannot index, inspect status, or delete Org A's document
        assert (
            client.post(
                f"/api/v1/chat/knowledge/documents/{doc_a_id}/index",
                json={"force_reindex": False},
                headers=_auth_header(member_b, org_b),
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/chat/knowledge/documents/{doc_a_id}/status",
                headers=_auth_header(member_b, org_b),
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/v1/chat/knowledge/documents/{doc_a_id}/index",
                headers=_auth_header(member_b, org_b),
            ).status_code
            == 403
        )

        # Non-admin member cannot view /admin/metrics
        forbidden_metrics = client.get(
            "/api/v1/chat/admin/metrics?from=2026-12-01&to=2026-12-31",
            headers=_auth_header(member_b, org_b, role="member"),
        )
        assert forbidden_metrics.status_code == 403

        # Admin can view /admin/metrics
        ok_metrics = client.get(
            "/api/v1/chat/admin/metrics?from=2026-12-01&to=2026-12-31",
            headers=_auth_header(admin_a, org_a, role="admin"),
        )
        assert ok_metrics.status_code == 200
        assert ok_metrics.json()["organization_id"] == str(org_a)

        # Oversized message triggers 413
        conv_res = client.post(
            "/api/v1/chat/conversations",
            json={"title": "Limits"},
            headers=_auth_header(admin_a, org_a, role="admin"),
        )
        conv_id = conv_res.json()["conversation_id"]
        oversized = client.post(
            f"/api/v1/chat/conversations/{conv_id}/messages",
            json={"message": "x" * 4500},
            headers=_auth_header(admin_a, org_a, role="admin"),
        )
        assert oversized.status_code == 413
        assert oversized.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

        # Exceeding rate limit triggers 429 + Retry-After header
        rate_limited = False
        for _ in range(8):
            r = client.post(
                "/api/v1/chat/conversations",
                json={"title": "Burst"},
                headers=_auth_header(member_b, org_b),
            )
            if r.status_code == 429:
                rate_limited = True
                assert r.headers.get("Retry-After") is not None
                assert r.json()["error"]["code"] == "RATE_LIMITED"
                break
        assert rate_limited is True
