"""Centralized API exceptions and FastAPI error handlers per API_CONTRACT.md."""

from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.services.reconciliation import (
    AllocationLimitExceededError,
    InvalidMatchStateError,
    ReconciliationError,
)

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base application exception serialized to the standard error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class ValidationAppError(AppError):
    def __init__(self, message: str, *, details: Any = None, status_code: int = status.HTTP_400_BAD_REQUEST) -> None:
        super().__init__("VALIDATION_ERROR", message, status_code=status_code, details=details)


class UnsupportedFileTypeError(AppError):
    def __init__(self, message: str = "Unsupported file type. Supported types are PDF, PNG, and JPEG.") -> None:
        super().__init__("UNSUPPORTED_FILE_TYPE", message, status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)


class FileTooLargeError(AppError):
    def __init__(self, max_mb: int) -> None:
        super().__init__(
            "FILE_TOO_LARGE",
            f"Uploaded file exceeds the maximum allowed size of {max_mb} MB.",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            details={"max_upload_size_mb": max_mb},
        )


class DocumentNotFoundError(AppError):
    def __init__(self, message: str = "The requested document was not found.") -> None:
        super().__init__("DOCUMENT_NOT_FOUND", message, status_code=status.HTTP_404_NOT_FOUND)


class RecordNotFoundError(AppError):
    def __init__(self, message: str = "The requested record was not found.") -> None:
        super().__init__("RECORD_NOT_FOUND", message, status_code=status.HTTP_404_NOT_FOUND)


class MatchNotFoundError(AppError):
    def __init__(self, message: str = "The requested payment match was not found.") -> None:
        super().__init__("MATCH_NOT_FOUND", message, status_code=status.HTTP_404_NOT_FOUND)


class DuplicateDocumentError(AppError):
    def __init__(
        self,
        *,
        existing_document_id: str,
        existing_file_name: str,
        sha256_checksum: str,
    ) -> None:
        super().__init__(
            "VALIDATION_ERROR",
            "Duplicate document detected: an identical file has already been uploaded.",
            status_code=status.HTTP_409_CONFLICT,
            details={
                "duplicate": True,
                "existing_document_id": existing_document_id,
                "existing_file_name": existing_file_name,
                "sha256_checksum": sha256_checksum,
            },
        )


class ProcessingFailedError(AppError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = status.HTTP_409_CONFLICT,
        details: Any = None,
    ) -> None:
        super().__init__("PROCESSING_FAILED", message, status_code=status_code, details=details)


class DependencyNotAvailableError(AppError):
    def __init__(self, code: str, message: str, *, details: Any = None) -> None:
        super().__init__(
            code,
            message,
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            details=details,
        )


def error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
) -> JSONResponse:
    """Build a JSONResponse matching API_CONTRACT.md §2."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
            }
        },
    )


def _sanitize_validation_errors(errors: list[Any]) -> list[dict[str, Any]]:
    sanitized: list[dict[str, Any]] = []
    for err in errors:
        sanitized.append(
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": str(err.get("msg", "Invalid input.")),
                "type": str(err.get("type", "value_error")),
            }
        )
    return sanitized


def register_exception_handlers(app: FastAPI) -> None:
    """Attach centralized exception handlers ensuring safe, contract-compliant errors."""

    @app.exception_handler(AppError)
    async def _handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )

    @app.exception_handler(AllocationLimitExceededError)
    async def _handle_allocation_limit(
        _request: Request, exc: AllocationLimitExceededError
    ) -> JSONResponse:
        return error_response(
            status_code=status.HTTP_409_CONFLICT,
            code=exc.code,
            message=exc.message,
        )

    @app.exception_handler(InvalidMatchStateError)
    async def _handle_invalid_match_state(
        _request: Request, exc: InvalidMatchStateError
    ) -> JSONResponse:
        return error_response(
            status_code=status.HTTP_409_CONFLICT,
            code=exc.code,
            message=exc.message,
        )

    @app.exception_handler(ReconciliationError)
    async def _handle_reconciliation_error(
        _request: Request, exc: ReconciliationError
    ) -> JSONResponse:
        return error_response(
            status_code=status.HTTP_400_BAD_REQUEST,
            code=exc.code,
            message=exc.message,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            details=_sanitize_validation_errors(exc.errors()),
        )

    @app.exception_handler(HTTPException)
    async def _handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        code = "VALIDATION_ERROR" if exc.status_code < 500 else "INTERNAL_ERROR"
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            code = "RECORD_NOT_FOUND"
        message = str(exc.detail) if isinstance(exc.detail, str) else "Request failed."
        return error_response(
            status_code=exc.status_code,
            code=code,
            message=message,
        )

    @app.exception_handler(SQLAlchemyError)
    async def _handle_sqlalchemy_error(
        _request: Request, exc: SQLAlchemyError
    ) -> JSONResponse:
        logger.exception("Database error during request processing: %s", exc.__class__.__name__)
        return error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="DATABASE_ERROR",
            message="A database error occurred while processing the request.",
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", exc.__class__.__name__)
        return error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_ERROR",
            message="An unexpected internal error occurred.",
        )
