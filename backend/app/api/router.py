"""API v1 router registration."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import (
    auth,
    dashboard,
    discrepancies,
    documents,
    forecasting,
    health,
    links,
    payments,
    reconciliation,
    records,
    reports,
    verification,
)
from app.chatbot.api import chat_routes, knowledge_routes

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(documents.router)
api_v1_router.include_router(records.router)
api_v1_router.include_router(payments.router)
api_v1_router.include_router(links.router)
api_v1_router.include_router(reconciliation.router)
api_v1_router.include_router(verification.router)
api_v1_router.include_router(discrepancies.router)
api_v1_router.include_router(dashboard.router)
api_v1_router.include_router(reports.router)
api_v1_router.include_router(forecasting.router)
api_v1_router.include_router(chat_routes.router)
api_v1_router.include_router(knowledge_routes.router)
