"""Authorization guards enforcing tenant organization and user ownership boundaries."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from app.chatbot.security.auth import ChatPrincipal

if TYPE_CHECKING:
    from app.chatbot.models import ChatConversation
    from app.models import Document


class ChatForbiddenError(Exception):
    """Raised when an authenticated principal accesses a resource outside its tenant/ownership scope."""

    def __init__(self, message: str = "You do not have permission to access this resource.") -> None:
        super().__init__(message)
        self.code = "FORBIDDEN"
        self.message = message
        self.status_code = 403


def assert_conversation_accessible(
    conversation: ChatConversation,
    *,
    principal: ChatPrincipal,
) -> None:
    """Enforce strict organization AND user ownership on chat conversations."""
    if (
        conversation.organization_id != principal.organization_id
        or conversation.user_id != principal.user_id
    ):
        raise ChatForbiddenError("Conversation does not belong to the authenticated principal.")


def assert_document_accessible(
    doc: Document,
    *,
    organization_id: UUID,
    allow_unscoped: bool = False,
) -> None:
    """Enforce organization-level isolation on source documents."""
    if doc.organization_id is None:
        if allow_unscoped:
            return
        raise ChatForbiddenError("Document is outside the authenticated organization's scope.")
    if doc.organization_id != organization_id:
        raise ChatForbiddenError("Document belongs to a different organization.")


def assert_admin_principal(principal: ChatPrincipal) -> None:
    """Require admin role for privileged chat monitoring metrics."""
    if principal.role != "admin":
        raise ChatForbiddenError("Administrator privileges are required for this endpoint.")
