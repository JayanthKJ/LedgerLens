"""Dedicated pre-extraction document classification stage."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
from typing import Optional

from pydantic import ValidationError

from app.services.document_processing.models import DocumentType, ProcessedDocument

from .gemini_client import (
    GeminiConfig,
    GeminiExtractionError,
    GeminiStructuredClient,
    StructuredLLMClient,
)
from .prompts import CLASSIFICATION_SYSTEM_INSTRUCTION, build_classification_prompt
from .schemas import (
    ClassificationCandidate,
    DocumentClassificationResult,
    GeminiClassificationPayload,
    normalize_document_type,
)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(0.0, min(1.0, float(raw.strip())))
    except ValueError:
        return default


@dataclass(frozen=True)
class ClassificationConfig:
    """Configurable confidence and ambiguity thresholds for document classification."""

    confidence_threshold: float = 0.75
    ambiguity_margin: float = 0.15
    min_extraction_confidence: float = 0.50
    ocr_confidence_threshold: float = 0.60

    @classmethod
    def from_env(cls) -> "ClassificationConfig":
        return cls(
            confidence_threshold=_env_float("CLASSIFICATION_CONFIDENCE_THRESHOLD", 0.75),
            ambiguity_margin=_env_float("CLASSIFICATION_AMBIGUITY_MARGIN", 0.15),
            min_extraction_confidence=_env_float("CLASSIFICATION_MIN_EXTRACTION_CONFIDENCE", 0.50),
            ocr_confidence_threshold=_env_float("CLASSIFICATION_OCR_CONFIDENCE_THRESHOLD", 0.60),
        )


def _strip_json_fences(raw: str) -> str:
    stripped = raw.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped.strip()


def classify_document(
    processed_doc: ProcessedDocument,
    *,
    llm_client: Optional[StructuredLLMClient] = None,
    gemini_config: Optional[GeminiConfig] = None,
    classification_config: Optional[ClassificationConfig] = None,
) -> DocumentClassificationResult:
    """Classify an OCR/PDF-processed document before selecting a type-specific extraction schema.

    Raises GeminiExtractionError on LLM failures or ValidationError/ValueError on malformed outputs.
    Unknown, unsupported, or ambiguous documents NEVER default to 'invoice'.
    """
    cfg = classification_config or ClassificationConfig.from_env()

    if processed_doc.processing_status == "failed" or not processed_doc.raw_text.strip():
        return DocumentClassificationResult(
            document_type="other",
            confidence=0.0,
            classification_evidence=[],
            candidate_types=[],
            is_ambiguous=False,
            requires_review=True,
            review_reasons=[
                processed_doc.error_message or "Document has no extracted text to classify."
            ],
        )

    client: StructuredLLMClient = llm_client or GeminiStructuredClient(config=gemini_config)
    prompt = build_classification_prompt(processed_doc)

    raw_json = client.extract_structured(
        prompt=prompt,
        response_schema=GeminiClassificationPayload,
        system_instruction=CLASSIFICATION_SYSTEM_INSTRUCTION,
    )

    try:
        parsed = GeminiClassificationPayload.model_validate_json(_strip_json_fences(raw_json))
    except (ValidationError, ValueError, json.JSONDecodeError) as exc:
        raise GeminiExtractionError(
            f"Classification payload failed schema validation: {exc}",
            code="VALIDATION_ERROR",
            retryable=True,
        ) from exc

    doc_type: DocumentType = normalize_document_type(parsed.document_type)
    confidence = max(0.0, min(1.0, float(parsed.confidence)))
    evidence = [ev.strip() for ev in parsed.classification_evidence if ev and ev.strip()]

    candidates_map: dict[DocumentType, ClassificationCandidate] = {}
    for cand in parsed.candidate_types:
        norm_cand_type = normalize_document_type(cand.document_type)
        cand_conf = max(0.0, min(1.0, float(cand.confidence)))
        prev = candidates_map.get(norm_cand_type)
        if prev is None or cand_conf > prev.confidence:
            candidates_map[norm_cand_type] = ClassificationCandidate(
                document_type=norm_cand_type,
                confidence=cand_conf,
                rationale=cand.rationale.strip() if cand.rationale else None,
            )

    if doc_type not in candidates_map:
        candidates_map[doc_type] = ClassificationCandidate(
            document_type=doc_type,
            confidence=confidence,
            rationale=evidence[0] if evidence else None,
        )

    sorted_candidates = sorted(
        candidates_map.values(),
        key=lambda c: (-c.confidence, c.document_type),
    )

    is_ambiguous = bool(parsed.is_ambiguous)
    review_reasons: list[str] = []

    if len(sorted_candidates) >= 2:
        top = sorted_candidates[0]
        second = sorted_candidates[1]
        if second.confidence >= 0.25 and (top.confidence - second.confidence) < cfg.ambiguity_margin:
            is_ambiguous = True
            review_reasons.append(
                f"Ambiguous classification between '{top.document_type}' ({top.confidence:.2f}) "
                f"and '{second.document_type}' ({second.confidence:.2f})."
            )

    if is_ambiguous and not review_reasons:
        review_reasons.append("Document contains conflicting or ambiguous classification signals.")

    if doc_type in {"other", "contract"}:
        review_reasons.append(
            f"Document classified as '{doc_type}' (unknown/unsupported for automated financial extraction)."
        )

    if confidence < cfg.confidence_threshold:
        review_reasons.append(
            f"Classification confidence ({confidence:.2f}) is below configured threshold "
            f"({cfg.confidence_threshold:.2f})."
        )

    avg_ocr = processed_doc.average_ocr_confidence
    if avg_ocr is not None and avg_ocr < cfg.ocr_confidence_threshold:
        review_reasons.append(
            f"Low OCR quality detected (mean confidence {avg_ocr:.2f} < {cfg.ocr_confidence_threshold:.2f}); "
            "human verification required."
        )

    if not evidence and doc_type != "other":
        review_reasons.append("Classifier returned no verbatim classification evidence.")

    requires_review = bool(
        is_ambiguous
        or doc_type in {"other", "contract"}
        or confidence < cfg.confidence_threshold
        or (avg_ocr is not None and avg_ocr < cfg.ocr_confidence_threshold)
        or not evidence
    )

    return DocumentClassificationResult(
        document_type=doc_type,
        confidence=round(confidence, 4),
        classification_evidence=evidence,
        candidate_types=sorted_candidates,
        is_ambiguous=is_ambiguous,
        requires_review=requires_review,
        review_reasons=review_reasons,
        model_used=getattr(client, "model_name", None),
    )

