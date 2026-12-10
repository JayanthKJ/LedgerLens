"""Core application configuration, CORS, and exception handling."""

from .config import Settings, get_settings
from .cors import configure_cors
from .exceptions import (
    AppError,
    DependencyNotAvailableError,
    DocumentNotFoundError,
    DuplicateDocumentError,
    FileTooLargeError,
    MatchNotFoundError,
    ProcessingFailedError,
    RecordNotFoundError,
    UnsupportedFileTypeError,
    ValidationAppError,
    register_exception_handlers,
)

__all__ = [
    "AppError",
    "DependencyNotAvailableError",
    "DocumentNotFoundError",
    "DuplicateDocumentError",
    "FileTooLargeError",
    "MatchNotFoundError",
    "ProcessingFailedError",
    "RecordNotFoundError",
    "Settings",
    "UnsupportedFileTypeError",
    "ValidationAppError",
    "configure_cors",
    "get_settings",
    "register_exception_handlers",
]
