"""PDF text extraction and RapidOCR image/scanned-PDF processing."""

from __future__ import annotations

import hashlib
import io
import logging
from pathlib import Path
from typing import Any, Optional, Protocol, Union
from uuid import UUID

from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
import pypdfium2 as pdfium

from .models import (
    DocumentType,
    OcrLine,
    PageContent,
    ProcessedDocument,
    SUPPORTED_MIME_TYPES,
)

logger = logging.getLogger(__name__)


class OcrEngine(Protocol):
    """Protocol for pluggable OCR engines (RapidOCR in production, mock in tests)."""

    def recognize(self, image: Image.Image) -> list[OcrLine]:
        """Extract ordered text lines from a PIL Image."""
        ...


class RapidOcrEngine:
    """Lazy-initialized wrapper around RapidOCR using local ONNX models."""

    def __init__(self) -> None:
        self._engine: Any = None

    def _get_engine(self) -> Any:
        if self._engine is None:
            from rapidocr import RapidOCR

            self._engine = RapidOCR()
        return self._engine

    def recognize(self, image: Image.Image) -> list[OcrLine]:
        engine = self._get_engine()
        result = engine(image)
        if result is None:
            return []

        txts = getattr(result, "txts", None) or ()
        scores = getattr(result, "scores", None) or ()
        boxes = getattr(result, "boxes", None)

        lines: list[OcrLine] = []
        for idx, text in enumerate(txts, start=1):
            cleaned = str(text).strip()
            if not cleaned:
                continue
            conf: Optional[float] = None
            if idx - 1 < len(scores) and scores[idx - 1] is not None:
                conf = max(0.0, min(1.0, float(scores[idx - 1])))
            bbox: Optional[list[list[float]]] = None
            if boxes is not None and idx - 1 < len(boxes) and boxes[idx - 1] is not None:
                raw_box = boxes[idx - 1]
                bbox = [[float(coord) for coord in point] for point in raw_box]
            lines.append(
                OcrLine(
                    line_number=idx,
                    text=cleaned,
                    confidence=conf,
                    bbox=bbox,
                )
            )
        return lines


_DEFAULT_OCR_ENGINE: Optional[RapidOcrEngine] = None


def get_default_ocr_engine() -> RapidOcrEngine:
    """Return a shared RapidOcrEngine instance to avoid reloading ONNX models."""
    global _DEFAULT_OCR_ENGINE
    if _DEFAULT_OCR_ENGINE is None:
        _DEFAULT_OCR_ENGINE = RapidOcrEngine()
    return _DEFAULT_OCR_ENGINE


def compute_sha256(content: bytes) -> str:
    """Compute lowercase SHA-256 hex digest for duplicate-file detection."""
    return hashlib.sha256(content).hexdigest()


def detect_mime_type(
    content: bytes,
    filename: Optional[str] = None,
    declared_mime: Optional[str] = None,
) -> str:
    """Detect supported MIME type from file magic bytes with safe extension fallback."""
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    if declared_mime and declared_mime.lower().strip() in SUPPORTED_MIME_TYPES:
        return declared_mime.lower().strip()

    if filename:
        suffix = Path(filename).suffix.lower()
        if suffix == ".pdf":
            return "application/pdf"
        if suffix == ".png":
            return "image/png"
        if suffix in {".jpg", ".jpeg"}:
            return "image/jpeg"

    return declared_mime.lower().strip() if declared_mime else "application/octet-stream"


def _lines_from_plain_text(text: str) -> list[OcrLine]:
    lines: list[OcrLine] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        cleaned = line.strip()
        if cleaned:
            lines.append(OcrLine(line_number=idx, text=cleaned, confidence=None))
    return lines


def _mean_confidence(lines: list[OcrLine]) -> Optional[float]:
    scores = [line.confidence for line in lines if line.confidence is not None]
    if not scores:
        return None
    return round(sum(scores) / len(scores), 4)


def extract_text_from_image_bytes(
    content: bytes,
    *,
    ocr_engine: Optional[OcrEngine] = None,
) -> list[PageContent]:
    """Run OCR on a PNG or JPEG image byte payload."""
    engine = ocr_engine or get_default_ocr_engine()
    try:
        with Image.open(io.BytesIO(content)) as raw_img:
            img = ImageOps.exif_transpose(raw_img).convert("RGB")
            lines = engine.recognize(img)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Unable to decode image file.") from exc

    text = "\n".join(line.text for line in lines)
    return [
        PageContent(
            page_number=1,
            text=text,
            extraction_method="ocr",
            char_count=len(text),
            ocr_confidence=_mean_confidence(lines),
            lines=lines,
        )
    ]


def extract_text_from_pdf_bytes(
    content: bytes,
    *,
    ocr_engine: Optional[OcrEngine] = None,
    min_chars_per_page: int = 40,
    render_scale: float = 2.0,
) -> list[PageContent]:
    """Extract text from a PDF per page, falling back to pypdfium2 + OCR on scanned pages."""
    try:
        reader = PdfReader(io.BytesIO(content))
    except Exception as exc:
        raise ValueError("Unable to read PDF document.") from exc

    if len(reader.pages) == 0:
        raise ValueError("PDF document contains zero pages.")

    pdf_doc: Optional[pdfium.PdfDocument] = None
    engine: Optional[OcrEngine] = ocr_engine
    pages: list[PageContent] = []

    try:
        for page_idx, pdf_page in enumerate(reader.pages, start=1):
            digital_text = (pdf_page.extract_text() or "").strip()
            if len(digital_text) >= min_chars_per_page:
                lines = _lines_from_plain_text(digital_text)
                pages.append(
                    PageContent(
                        page_number=page_idx,
                        text=digital_text,
                        extraction_method="pypdf",
                        char_count=len(digital_text),
                        ocr_confidence=None,
                        lines=lines,
                    )
                )
                continue

            # Page has little or no selectable text; render and run OCR.
            if pdf_doc is None:
                pdf_doc = pdfium.PdfDocument(content)
            if engine is None:
                engine = get_default_ocr_engine()

            rendered = pdf_doc[page_idx - 1].render(scale=render_scale)
            pil_img = rendered.to_pil().convert("RGB")
            ocr_lines = engine.recognize(pil_img)
            ocr_text = "\n".join(line.text for line in ocr_lines).strip()

            if digital_text and ocr_text:
                combined_text = f"{digital_text}\n{ocr_text}".strip()
                method = "hybrid"
            elif ocr_text:
                combined_text = ocr_text
                method = "ocr"
            else:
                combined_text = digital_text
                method = "pypdf" if digital_text else "ocr"

            pages.append(
                PageContent(
                    page_number=page_idx,
                    text=combined_text,
                    extraction_method=method,
                    char_count=len(combined_text),
                    ocr_confidence=_mean_confidence(ocr_lines),
                    lines=ocr_lines if ocr_lines else _lines_from_plain_text(combined_text),
                )
            )
    finally:
        if pdf_doc is not None:
            pdf_doc.close()

    return pages


def _format_raw_text(pages: list[PageContent]) -> str:
    sections: list[str] = []
    for page in pages:
        header = f"--- Page {page.page_number} ({page.extraction_method}) ---"
        sections.append(f"{header}\n{page.text}".strip())
    return "\n\n".join(sections).strip()


def process_document(
    source: Union[str, Path, bytes],
    *,
    document_id: Optional[UUID] = None,
    original_filename: Optional[str] = None,
    mime_type: Optional[str] = None,
    document_type_hint: Optional[DocumentType] = None,
    ocr_engine: Optional[OcrEngine] = None,
    min_chars_per_page: int = 40,
    render_scale: float = 2.0,
) -> ProcessedDocument:
    """Process a PDF or image file/bytes into page-indexed text with SHA-256 metadata.

    Never raises raw file paths or stack traces in the returned error fields.
    """
    filename = original_filename
    try:
        if isinstance(source, (str, Path)):
            path = Path(source)
            if filename is None:
                filename = path.name
            content = path.read_bytes()
        elif isinstance(source, (bytes, bytearray)):
            content = bytes(source)
        else:
            return ProcessedDocument(
                document_id=document_id,
                original_filename=filename,
                mime_type=mime_type or "application/octet-stream",
                file_size_bytes=0,
                sha256_checksum=compute_sha256(b""),
                document_type_hint=document_type_hint,
                processing_status="failed",
                error_code="VALIDATION_ERROR",
                error_message="Unsupported document input type.",
            )
    except OSError:
        return ProcessedDocument(
            document_id=document_id,
            original_filename=filename,
            mime_type=mime_type or "application/octet-stream",
            file_size_bytes=0,
            sha256_checksum=compute_sha256(b""),
            document_type_hint=document_type_hint,
            processing_status="failed",
            error_code="PROCESSING_FAILED",
            error_message="Failed to read source document.",
        )

    checksum = compute_sha256(content)
    size_bytes = len(content)
    detected_mime = detect_mime_type(content, filename=filename, declared_mime=mime_type)

    if size_bytes == 0:
        return ProcessedDocument(
            document_id=document_id,
            original_filename=filename,
            mime_type=detected_mime,
            file_size_bytes=0,
            sha256_checksum=checksum,
            document_type_hint=document_type_hint,
            processing_status="failed",
            error_code="VALIDATION_ERROR",
            error_message="Uploaded document is empty.",
        )

    if detected_mime not in SUPPORTED_MIME_TYPES:
        return ProcessedDocument(
            document_id=document_id,
            original_filename=filename,
            mime_type=detected_mime,
            file_size_bytes=size_bytes,
            sha256_checksum=checksum,
            document_type_hint=document_type_hint,
            processing_status="failed",
            error_code="UNSUPPORTED_FILE_TYPE",
            error_message=f"Unsupported file type: {detected_mime}. Supported types are PDF, PNG, and JPEG.",
        )

    try:
        if detected_mime == "application/pdf":
            pages = extract_text_from_pdf_bytes(
                content,
                ocr_engine=ocr_engine,
                min_chars_per_page=min_chars_per_page,
                render_scale=render_scale,
            )
        else:
            pages = extract_text_from_image_bytes(content, ocr_engine=ocr_engine)
    except ValueError as exc:
        logger.warning("Document processing failed for %s: %s", filename or document_id, exc)
        return ProcessedDocument(
            document_id=document_id,
            original_filename=filename,
            mime_type=detected_mime,
            file_size_bytes=size_bytes,
            sha256_checksum=checksum,
            document_type_hint=document_type_hint,
            processing_status="failed",
            error_code="PROCESSING_FAILED",
            error_message=str(exc),
        )
    except Exception:
        logger.exception("Unexpected document processing failure for %s", filename or document_id)
        return ProcessedDocument(
            document_id=document_id,
            original_filename=filename,
            mime_type=detected_mime,
            file_size_bytes=size_bytes,
            sha256_checksum=checksum,
            document_type_hint=document_type_hint,
            processing_status="failed",
            error_code="PROCESSING_FAILED",
            error_message="Unexpected error during document text extraction.",
        )

    raw_text = _format_raw_text(pages)
    ocr_used = any(p.extraction_method in {"ocr", "hybrid"} for p in pages)
    if not raw_text:
        return ProcessedDocument(
            document_id=document_id,
            original_filename=filename,
            mime_type=detected_mime,
            file_size_bytes=size_bytes,
            sha256_checksum=checksum,
            document_type_hint=document_type_hint,
            processing_status="failed",
            pages=pages,
            raw_text="",
            ocr_used=ocr_used,
            error_code="PROCESSING_FAILED",
            error_message="No readable text could be extracted from the document.",
        )

    return ProcessedDocument(
        document_id=document_id,
        original_filename=filename,
        mime_type=detected_mime,
        file_size_bytes=size_bytes,
        sha256_checksum=checksum,
        document_type_hint=document_type_hint,
        processing_status="processed",
        pages=pages,
        raw_text=raw_text,
        ocr_used=ocr_used,
    )
