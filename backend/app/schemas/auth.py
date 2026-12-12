"""Authentication request and response schemas."""

from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class AuthLoginRequest(BaseModel):
    """Payload for POST /api/v1/auth/login."""

    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=4, max_length=256)
    organization_name: Optional[str] = Field(default=None, max_length=160)
    role: Literal["seller", "admin", "member"] = "seller"

    @field_validator("username", mode="before")
    @classmethod
    def _clean_username(cls, value: object) -> str:
        cleaned = str(value or "").strip()
        if not cleaned:
            raise ValueError("Username is required.")
        return cleaned

    @field_validator("organization_name", mode="before")
    @classmethod
    def _clean_org_name(cls, value: object) -> Optional[str]:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None


class AuthTokenResponse(BaseModel):
    """Issued HS256 Bearer token and derived principal claims."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user_id: UUID
    organization_id: UUID
    username: str
    organization_name: str
    role: Literal["member", "admin"]


class AuthPrincipalResponse(BaseModel):
    """Authenticated caller identity returned by GET /api/v1/auth/me."""

    user_id: UUID
    organization_id: UUID
    role: Literal["member", "admin"]
