"""Pydantic models for document processing and OCR output."""

from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

DocumentType = Literal[
    "purchase_order",
    "invoice",
    "grn",
    "bank_statement",
    "delivery_note",
    "payment_receipt",
    "credit_note",
    "debit_note",
    "contract",
    "other",
]

ProcessingStatus = Literal[
    "uploaded",
    "queued",
    "processing",
    "processed",
    "failed",
]

ExtractionMethod = Literal["pypdf", "ocr", "hybrid"]

SUPPORTED_MIME_TYPES = frozenset(
    {
        "application/pdf",
        "image/png",
        "image/jpeg",
    }
)


class OcrLine(BaseModel):
    """Single recognized text line from OCR with optional bounding polygon."""

    line_number: int = Field(ge=1)
    text: str
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    bbox: Optional[list[list[float]]] = None


class PageContent(BaseModel):
    """Extracted text and metadata for a single document page (1-indexed)."""

    page_number: int = Field(ge=1)
    text: str
    extraction_method: ExtractionMethod
    char_count: int = Field(ge=0)
    ocr_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    lines: list[OcrLine] = Field(default_factory=list)


class ProcessedDocument(BaseModel):
    """Normalized output of the document-processing / OCR stage."""

    document_id: Optional[UUID] = None
    original_filename: Optional[str] = None
    mime_type: str
    file_size_bytes: int = Field(ge=0)
    sha256_checksum: str = Field(min_length=64, max_length=64)
    document_type_hint: Optional[DocumentType] = None
    processing_status: ProcessingStatus
    pages: list[PageContent] = Field(default_factory=list)
    raw_text: str = ""
    ocr_used: bool = False
    error_code: Optional[str] = None
    error_message: Optional[str] = None

    @property
    def average_ocr_confidence(self) -> Optional[float]:
        """Mean OCR confidence across pages that ran OCR, or None if digital PDF."""
        scores = [p.ocr_confidence for p in self.pages if p.ocr_confidence is not None]
        if not scores:
            return None
        return round(sum(scores) / len(scores), 4)
