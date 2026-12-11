"""FastAPI application factory and Uvicorn ASGI entrypoint for LedgerLens."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Optional
from uuid import uuid4

from fastapi import FastAPI, Request

from app.api import api_v1_router
from app.core import Settings, configure_cors, get_settings, register_exception_handlers


def create_app(settings_override: Optional[Settings] = None) -> FastAPI:
    """Create and configure the LedgerLens FastAPI application."""
    settings = settings_override or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        yield

    app = FastAPI(
        title=settings.app_name,
        description=(
            "Evidence-grounded B2B receivables, payment reconciliation, and working-capital "
            "intelligence API. Follows LedgerLens API_CONTRACT.md."
        ),
        version=settings.app_version,
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
        openapi_url="/openapi.json" if settings.is_development else None,
        lifespan=lifespan,
    )

    configure_cors(app, settings)

    @app.middleware("http")
    async def _attach_request_id(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid4().hex[:12]}"
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers.setdefault("X-Request-ID", req_id)
        return response

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {
            "application": settings.app_name,
            "version": settings.app_version,
            "health": f"{settings.api_v1_prefix}/health",
            "docs": "/docs" if settings.is_development else "",
        }

    return app


app = create_app()
