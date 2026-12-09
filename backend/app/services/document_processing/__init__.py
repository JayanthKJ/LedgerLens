"""Document processing and OCR service package."""

from .models import (
    DocumentType,
    ExtractionMethod,
    OcrLine,
    PageContent,
    ProcessedDocument,
    ProcessingStatus,
    SUPPORTED_MIME_TYPES,
)
from .processor import (
    OcrEngine,
    RapidOcrEngine,
    compute_sha256,
    detect_mime_type,
    extract_text_from_image_bytes,
    extract_text_from_pdf_bytes,
    get_default_ocr_engine,
    process_document,
)

__all__ = [
    "DocumentType",
    "ExtractionMethod",
    "OcrEngine",
    "OcrLine",
    "PageContent",
    "ProcessedDocument",
    "ProcessingStatus",
    "RapidOcrEngine",
    "SUPPORTED_MIME_TYPES",
    "compute_sha256",
    "detect_mime_type",
    "extract_text_from_image_bytes",
    "extract_text_from_pdf_bytes",
    "get_default_ocr_engine",
    "process_document",
]
