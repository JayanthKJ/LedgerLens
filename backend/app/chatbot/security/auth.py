"""Bearer JWT (HS256) authentication and principal derivation without duplicating core auth tables."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import time
from typing import Any, Literal, Optional
from uuid import UUID


class ChatUnauthorizedError(Exception):
    """Raised when Bearer credentials are missing, expired, malformed, or invalid."""

    def __init__(self, message: str = "Authentication required.") -> None:
        super().__init__(message)
        self.code = "UNAUTHORIZED"
        self.message = message
        self.status_code = 401


@dataclass(frozen=True)
class ChatPrincipal:
    """Authenticated principal derived exclusively from verified Bearer token claims."""

    user_id: UUID
    organization_id: UUID
    role: Literal["member", "admin"] = "member"
    token_id: Optional[str] = None


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_access_token(
    *,
    user_id: UUID,
    organization_id: UUID,
    secret: str,
    role: Literal["member", "admin"] = "member",
    expires_in_seconds: int = 3600,
    jti: Optional[str] = None,
) -> str:
    """Issue a standard HS256 Bearer JWT carrying sub/user_id, organization_id, and role."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "organization_id": str(organization_id),
        "role": role,
        "iat": now,
        "exp": now + int(expires_in_seconds),
    }
    if jti:
        payload["jti"] = jti

    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str, *, secret: str) -> ChatPrincipal:
    """Verify HS256 JWT signature and claims and return a strictly validated ChatPrincipal."""
    if not token or not isinstance(token, str):
        raise ChatUnauthorizedError("Missing Bearer access token.")

    parts = token.strip().split(".")
    if len(parts) != 3:
        raise ChatUnauthorizedError("Malformed Bearer access token.")

    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if header.get("alg") != "HS256":
            raise ChatUnauthorizedError("Unsupported token signing algorithm.")
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            raise ChatUnauthorizedError("Invalid access token signature.")
        claims = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except ChatUnauthorizedError:
        raise
    except Exception as exc:
        raise ChatUnauthorizedError("Invalid Bearer access token.") from exc

    exp = claims.get("exp")
    if exp is not None:
        try:
            if float(exp) < time.time():
                raise ChatUnauthorizedError("Access token has expired.")
        except (TypeError, ValueError) as exc:
            raise ChatUnauthorizedError("Invalid token expiration claim.") from exc

    raw_user = claims.get("sub") or claims.get("user_id")
    raw_org = claims.get("organization_id") or claims.get("org_id")
    if not raw_user or not raw_org:
        raise ChatUnauthorizedError("Access token is missing user or organization scope claims.")

    try:
        user_id = UUID(str(raw_user))
        org_id = UUID(str(raw_org))
    except ValueError as exc:
        raise ChatUnauthorizedError("Invalid user or organization identifier in token.") from exc

    raw_role = str(claims.get("role") or "member").strip().lower()
    if raw_role not in {"member", "admin"}:
        raise ChatUnauthorizedError("Unsupported principal role claim.")

    return ChatPrincipal(
        user_id=user_id,
        organization_id=org_id,
        role=raw_role,  # type: ignore[arg-type]
        token_id=str(claims["jti"]) if claims.get("jti") else None,
    )
