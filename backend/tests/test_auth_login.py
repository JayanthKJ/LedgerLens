"""Tests for POST /api/v1/auth/login and GET /api/v1/auth/me integration with chatbot auth."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from tests.test_chatbot_conversations_and_security import _build_chat_client


def test_auth_login_issues_token_usable_for_me_and_chat_conversations(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Logging in issues a signed HS256 JWT accepted by /auth/me and /chat/conversations."""
    client, _ = _build_chat_client(db_session_factory, test_settings)
    with client:
        login_res = client.post(
            "/api/v1/auth/login",
            json={
                "username": "Ananya Rao",
                "password": "demo-password",
                "organization_name": "ABC Manufacturing Pvt Ltd",
                "role": "seller",
            },
        )
        assert login_res.status_code == 200
        body = login_res.json()
        assert body["token_type"] == "bearer"
        assert body["access_token"]
        assert body["username"] == "Ananya Rao"
        assert body["organization_name"] == "ABC Manufacturing Pvt Ltd"
        assert body["role"] == "admin"
        assert body["expires_in"] == 86400
        UUID(body["user_id"])
        UUID(body["organization_id"])

        headers = {"Authorization": f"Bearer {body['access_token']}"}

        me_res = client.get("/api/v1/auth/me", headers=headers)
        assert me_res.status_code == 200
        assert me_res.json()["user_id"] == body["user_id"]
        assert me_res.json()["organization_id"] == body["organization_id"]
        assert me_res.json()["role"] == "admin"

        conv_list = client.get("/api/v1/chat/conversations?limit=20", headers=headers)
        assert conv_list.status_code == 200
        assert conv_list.json()["items"] == []

        # Logging in again with the same operator & org yields deterministic IDs
        login_res_2 = client.post(
            "/api/v1/auth/login",
            json={
                "username": "ananya rao",
                "password": "demo-password",
                "organization_name": "abc manufacturing pvt ltd",
            },
        )
        assert login_res_2.status_code == 200
        assert login_res_2.json()["user_id"] == body["user_id"]
        assert login_res_2.json()["organization_id"] == body["organization_id"]


def test_auth_login_rejects_invalid_payload_and_me_requires_bearer(
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    """Empty username or short password is rejected cleanly; /auth/me requires Bearer auth."""
    client, _ = _build_chat_client(db_session_factory, test_settings)
    with client:
        unauth = client.get("/api/v1/auth/me")
        assert unauth.status_code == 401
        assert unauth.json()["error"]["code"] == "UNAUTHORIZED"

        bad_user = client.post(
            "/api/v1/auth/login",
            json={"username": "   ", "password": "valid-password"},
        )
        assert bad_user.status_code == 422

        short_pw = client.post(
            "/api/v1/auth/login",
            json={"username": "ananya", "password": "123"},
        )
        assert short_pw.status_code == 422
