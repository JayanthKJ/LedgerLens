"""Semantic and explicit-citation attribution filtering unused sources on general/external answers."""

from __future__ import annotations

import logging
import math
from pathlib import Path
import re
from typing import Optional

from app.chatbot.config import ChatbotSettings
from app.chatbot.schemas import SourceItem
from app.chatbot.services.embedding_service import EmbeddingClient, GeminiEmbeddingService

logger = logging.getLogger(__name__)

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_PAGE_SUFFIX_RE = re.compile(r"\s*\(Page\s+\d+\)\s*$", re.IGNORECASE)
_REF_CODE_RE = re.compile(r"\b[A-Z]{2,}[-_][A-Z0-9-]{2,}\b")
_DECIMAL_OR_PCT_RE = re.compile(r"\b\d[\d,]*\.\d+\b|\b\d+(?:\.\d+)?%")
_LARGE_INT_RE = re.compile(r"\b\d{1,3}(?:,\d{3})+\b|\b\d{4,}\b")

_GENERIC_LABEL_WORDS = frozenset(
    {
        "invoice",
        "customer",
        "payment",
        "match",
        "reconciliation",
        "summary",
        "discrepancy",
        "forecast",
        "collection",
        "confirmed",
        "pending_review",
        "pending",
        "rejected",
        "unmatched",
        "reversed",
        "open",
        "resolved",
        "dismissed",
        "high",
        "medium",
        "low",
        "for",
        "days",
    }
)

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "are",
        "was",
        "were",
        "will",
        "have",
        "has",
        "had",
        "not",
        "but",
        "can",
        "could",
        "would",
        "should",
        "into",
        "about",
        "what",
        "which",
        "when",
        "where",
        "why",
        "how",
        "your",
        "our",
        "their",
        "its",
        "all",
        "any",
        "only",
        "also",
        "such",
        "than",
        "then",
        "there",
        "these",
        "those",
        "may",
        "might",
        "must",
        "been",
        "being",
        "between",
        "under",
        "over",
        "within",
        "without",
        "through",
        "during",
        "before",
        "after",
        "based",
        "using",
        "used",
        "per",
        "via",
        # Domain boilerplate terms that appear in both general finance Q&A and records
        "invoice",
        "invoices",
        "payment",
        "payments",
        "paid",
        "amount",
        "amounts",
        "total",
        "balance",
        "outstanding",
        "confirmed",
        "pending",
        "review",
        "date",
        "due",
        "day",
        "days",
        "document",
        "documents",
        "file",
        "files",
        "page",
        "number",
        "status",
        "customer",
        "customers",
        "buyer",
        "seller",
        "company",
        "currency",
        "reconciliation",
        "reconciled",
        "unreconciled",
        "terms",
        "credit",
        "summary",
        "record",
        "records",
        "data",
        "note",
        "notes",
        "please",
        "general",
    }
)


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _extract_distinctive_tokens(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", text.lower())
    return [tok for tok in tokens if len(tok) >= 3 and tok not in _STOPWORDS]


def _lexical_overlap_score(answer_text: str, source_text: str) -> tuple[float, int]:
    ans_tokens = set(_extract_distinctive_tokens(answer_text))
    src_tokens = set(_extract_distinctive_tokens(source_text))
    if not ans_tokens or not src_tokens:
        return 0.0, 0
    shared = ans_tokens & src_tokens
    denom = max(1, min(len(ans_tokens), len(src_tokens)))
    return len(shared) / denom, len(shared)


def _contains_token_boundary(haystack_lower: str, needle_lower: str) -> bool:
    pattern = rf"(?<![a-z0-9]){re.escape(needle_lower)}(?![a-z0-9])"
    return re.search(pattern, haystack_lower) is not None


def _is_explicitly_cited(answer_text: str, src: SourceItem) -> bool:
    """Return True when the assistant's answer directly cites identifiers, filenames, entities, or exact values from `src`."""
    answer_lower = answer_text.lower()
    answer_compact = re.sub(r"[\s,]+", "", answer_lower)

    sid = (src.source_id or "").strip()
    if len(sid) >= 3:
        if _UUID_RE.match(sid):
            if sid.lower() in answer_lower:
                return True
        elif _contains_token_boundary(answer_lower, sid.lower()):
            return True

    label = (src.label or "").strip()
    if src.source_type == "document" and label:
        filename = _PAGE_SUFFIX_RE.sub("", label).strip()
        if filename and filename.lower() in answer_lower:
            return True
        stem = Path(filename).stem.strip()
        if len(stem) >= 4 and stem.lower() not in _GENERIC_LABEL_WORDS:
            if _contains_token_boundary(answer_lower, stem.lower()):
                return True
            spaced_stem = re.sub(r"[_-]+", " ", stem).strip().lower()
            if len(spaced_stem) >= 4 and spaced_stem != stem.lower() and spaced_stem in answer_lower:
                return True

    if label:
        # Extract parenthesized entities e.g. "Invoice INV-1042 (ABC Manufacturing Pvt Ltd)"
        for group in re.findall(r"\(([^)]+)\)", label):
            cleaned_group = group.strip().lower()
            if (
                len(cleaned_group) >= 4
                and cleaned_group not in _GENERIC_LABEL_WORDS
                and not cleaned_group.startswith("page ")
                and cleaned_group in answer_lower
            ):
                return True

        # Strip generic prefix words and check remaining entity name (e.g. "Customer Alpha Buyer")
        label_words = [
            w for w in re.split(r"\s+", _PAGE_SUFFIX_RE.sub("", label)) if w
        ]
        meaningful_words = [
            w for w in label_words if w.strip("().,").lower() not in _GENERIC_LABEL_WORDS
        ]
        if meaningful_words:
            phrase = " ".join(w.strip("()") for w in meaningful_words).strip().lower()
            if len(phrase) >= 4 and phrase in answer_lower:
                return True

    excerpt = (src.excerpt or "").strip()
    if excerpt:
        for ref_code in _REF_CODE_RE.findall(excerpt):
            if _contains_token_boundary(answer_lower, ref_code.lower()):
                return True

        for raw_num in [*_DECIMAL_OR_PCT_RE.findall(excerpt), *_LARGE_INT_RE.findall(excerpt)]:
            norm_num = raw_num.replace(",", "").lower()
            if norm_num in {"0", "0.0", "0.00", "0%", "0.0%"}:
                continue
            if norm_num in answer_compact:
                return True
            if norm_num.endswith(".00"):
                whole = norm_num[:-3]
                if len(whole) >= 3 and _contains_token_boundary(answer_compact, whole):
                    return True

    return False


def _source_semantic_text(src: SourceItem) -> str:
    clean_label = _PAGE_SUFFIX_RE.sub("", (src.label or "").strip()).strip()
    excerpt = (src.excerpt or "").strip()
    if clean_label and excerpt:
        return f"{clean_label}\n{excerpt}"
    return excerpt or clean_label


def select_used_sources(
    *,
    answer_text: str,
    candidate_sources: list[SourceItem],
    settings: ChatbotSettings,
    embedder: Optional[EmbeddingClient] = None,
) -> list[SourceItem]:
    """Keep only sources actually cited or semantically used by the assistant's answer.

    General or internet-knowledge answers that do not rely on supplied LedgerLens
    files or records produce an empty list `[]`.
    """
    if not candidate_sources or not answer_text or not answer_text.strip():
        return []

    kept_flags: list[bool] = [False] * len(candidate_sources)
    unattributed_indices: list[int] = []

    for idx, src in enumerate(candidate_sources):
        if _is_explicitly_cited(answer_text, src):
            kept_flags[idx] = True
        else:
            unattributed_indices.append(idx)

    if not unattributed_indices:
        return list(candidate_sources)

    has_unattributed_docs = any(
        candidate_sources[idx].source_type == "document" for idx in unattributed_indices
    )

    # Only compute embedding similarity when RAG document chunks remain unattributed,
    # preserving zero embedding calls on pure-SQL routes.
    if has_unattributed_docs and (embedder is not None or settings.gemini_api_key):
        client: EmbeddingClient = embedder or GeminiEmbeddingService(settings=settings)
        is_live_gemini = isinstance(client, GeminiEmbeddingService)
        doc_indices = [
            idx
            for idx in unattributed_indices
            if candidate_sources[idx].source_type == "document"
            and _source_semantic_text(candidate_sources[idx])
        ]
        if doc_indices:
            try:
                ans_vec = client.embed_query(answer_text[:4000])
                doc_texts = [_source_semantic_text(candidate_sources[idx])[:2000] for idx in doc_indices]
                doc_vecs = client.embed_texts(doc_texts, task_type="RETRIEVAL_DOCUMENT")

                for idx, doc_vec, doc_text in zip(doc_indices, doc_vecs, doc_texts):
                    cos_sim = _cosine_similarity(ans_vec, doc_vec)
                    lex_ratio, shared_cnt = _lexical_overlap_score(answer_text, doc_text)
                    if is_live_gemini:
                        matched = cos_sim >= 0.65 or (
                            cos_sim >= 0.55 and shared_cnt >= 2 and lex_ratio >= 0.20
                        )
                    else:
                        matched = cos_sim >= 0.38 or (
                            cos_sim >= 0.25 and shared_cnt >= 2 and lex_ratio >= 0.20
                        )
                    if matched:
                        kept_flags[idx] = True
            except Exception as exc:
                logger.warning(
                    "Semantic source attribution embedding check fell back to lexical overlap (%s)",
                    exc.__class__.__name__,
                )

    # Lexical/semantic fallback for any remaining unattributed document chunks
    # (e.g., when Gemini API key is absent or embedding call failed).
    for idx in unattributed_indices:
        if kept_flags[idx]:
            continue
        src = candidate_sources[idx]
        if src.source_type == "document":
            doc_text = _source_semantic_text(src)
            lex_ratio, shared_cnt = _lexical_overlap_score(answer_text, doc_text)
            if shared_cnt >= 3 and lex_ratio >= 0.30:
                kept_flags[idx] = True

    return [src for idx, src in enumerate(candidate_sources) if kept_flags[idx]]
