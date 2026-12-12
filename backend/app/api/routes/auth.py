"""Authentication and session token routes compatible with LedgerLens JWT Bearer auth."""

from __future__ import annotations

from uuid import NAMESPACE_DNS, UUID, uuid5

from fastapi import APIRouter, Depends

from app.chatbot.api.dependencies import get_chatbot_app_settings, get_current_chat_principal
from app.chatbot.config import ChatbotSettings
from app.chatbot.security.auth import ChatPrincipal, create_access_token
from app.schemas.auth import AuthLoginRequest, AuthPrincipalResponse, AuthTokenResponse
from app.schemas.common import error_responses

router = APIRouter(prefix="/auth", tags=["Authentication"])

_DEFAULT_ORG_NAME = "LedgerLens Workspace"


def _derive_user_id(username: str) -> UUID:
    return uuid5(NAMESPACE_DNS, f"ledgerlens:user:{username.strip().lower()}")


def _derive_organization_id(organization_name: str, settings: ChatbotSettings) -> UUID:
    if settings.chat_default_organization_id is not None:
        return settings.chat_default_organization_id
    return uuid5(NAMESPACE_DNS, f"ledgerlens:org:{organization_name.strip().lower()}")


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    responses=error_responses(400, 422),
)
def login_workspace_session(
    payload: AuthLoginRequest,
    settings: ChatbotSettings = Depends(get_chatbot_app_settings),
) -> AuthTokenResponse:
    """Issue a signed HS256 Bearer token for the authenticated workspace operator."""
    org_name = payload.organization_name or _DEFAULT_ORG_NAME
    user_id = _derive_user_id(payload.username)
    organization_id = _derive_organization_id(org_name, settings)
    jwt_role = "member" if payload.role == "member" else "admin"

    token = create_access_token(
        user_id=user_id,
        organization_id=organization_id,
        secret=settings.chat_auth_secret,
        role=jwt_role,
        expires_in_seconds=settings.chat_token_ttl_seconds,
    )
    return AuthTokenResponse(
        access_token=token,
        expires_in=settings.chat_token_ttl_seconds,
        user_id=user_id,
        organization_id=organization_id,
        username=payload.username,
        organization_name=org_name,
        role=jwt_role,
    )


@router.get(
    "/me",
    response_model=AuthPrincipalResponse,
    responses=error_responses(401),
)
def get_authenticated_principal(
    principal: ChatPrincipal = Depends(get_current_chat_principal),
) -> AuthPrincipalResponse:
    """Verify the caller's Bearer JWT and return derived tenant/user claims."""
    return AuthPrincipalResponse(
        user_id=principal.user_id,
        organization_id=principal.organization_id,
        role=principal.role,
    )
