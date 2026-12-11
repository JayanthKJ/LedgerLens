"""Live Gemini structured-extraction smoke test for LedgerLens.

Reads GEMINI_API_KEY and GEMINI_MODEL from the environment (or root `.env`),
runs `process_document` + `extract_document_data` on a synthetic fixture using the
real `GeminiStructuredClient` (`google-genai`), and validates Pydantic output.

Never prints GEMINI_API_KEY or modifies offline test suites.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.document_processing import process_document  # noqa: E402
from app.services.extraction import (  # noqa: E402
    GeminiConfig,
    GeminiStructuredClient,
    extract_document_data,
)

DEFAULT_FIXTURE = BACKEND_DIR / "tests" / "fixtures" / "INV-1042.pdf"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run live Gemini structured extraction smoke test.")
    parser.add_argument(
        "--fixture",
        type=Path,
        default=DEFAULT_FIXTURE,
        help="Path to synthetic PDF/image fixture (default: backend/tests/fixtures/INV-1042.pdf).",
    )
    parser.add_argument(
        "--document-type",
        default=None,
        help="Optional document_type hint (omit to verify automatic document classification).",
    )
    parser.add_argument(
        "--all-types",
        action="store_true",
        help="Run live classification + typed extraction across PO, GRN, Invoice, Bank Statement, Delivery Note, Payment Advice, and Unknown fixtures.",
    )
    args = parser.parse_args()

    if load_dotenv is not None:
        load_dotenv(REPO_ROOT / ".env", override=False)

    config = GeminiConfig.from_env()
    if not config.api_key or config.api_key.strip() in {"", "replace_me", "your_api_key_here"}:
        print("Gemini live smoke test: PENDING / NOT CONFIGURED")
        print("Reason: GEMINI_API_KEY is missing or still set to placeholder value.")
        return 2

    fixtures = (
        [
            BACKEND_DIR / "tests" / "fixtures" / "PO-2026-041.pdf",
            BACKEND_DIR / "tests" / "fixtures" / "GRN-2026-088.pdf",
            BACKEND_DIR / "tests" / "fixtures" / "INV-1042.pdf",
            BACKEND_DIR / "tests" / "fixtures" / "BANK-STATEMENT-MULTI-001.pdf",
            BACKEND_DIR / "tests" / "fixtures" / "PAYMENT-ADVICE-001.pdf",
            BACKEND_DIR / "tests" / "fixtures" / "DELIVERY-NOTE-001.pdf",
            BACKEND_DIR / "tests" / "fixtures" / "UNKNOWN-HR-MEMO.pdf",
        ]
        if args.all_types
        else [args.fixture]
    )

    client = GeminiStructuredClient(config=config)
    for fixture_path in fixtures:
        if not fixture_path.exists():
            print("Gemini live smoke test: FAILED")
            print(f"Reason: Fixture file not found: {fixture_path.name}")
            return 1

        print(f"Running document processing on {fixture_path.name} ...")
        processed = process_document(
            fixture_path,
            document_id=uuid4(),
            original_filename=fixture_path.name,
            document_type_hint=args.document_type,
        )
        if processed.processing_status != "processed":
            print("Gemini live smoke test: FAILED")
            print(f"Document processing failed ({processed.error_code}): {processed.error_message}")
            return 1

        print(f"Calling Gemini classification + typed extraction with GEMINI_MODEL={config.model} ...")
        start = time.perf_counter()
        result = extract_document_data(
            processed,
            document_type_hint=args.document_type,
            llm_client=client,
            gemini_config=config,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        if result.extraction_status == "failed":
            print("Gemini live smoke test: FAILED")
            print(f"Error code: {result.error_code} | Retryable: {result.retryable}")
            print(f"Message: {result.error_message}")
            return 1

        print(f"Gemini live smoke test ({fixture_path.name}): PASSED")
        print(
            f"  Model: {result.model_used or config.model} | Latency: {elapsed_ms:.1f} ms | "
            f"Classified: {result.document_type} (conf={result.classification_confidence})"
        )
        print(
            f"  Status: {result.extraction_status} | requires_review={result.requires_review} | "
            f"schema={result.extracted_data.schema_type if result.extracted_data else None}"
        )
        print(
            f"  Records: {len(result.records)} | Bank transactions: {len(result.bank_transactions)} | "
            f"Evidence: {len(result.field_evidence)}"
        )

        if result.records:
            rec = result.records[0]
            print(
                "  Primary record: "
                f"type={rec.record_type}, number={rec.record_number}, "
                f"currency={rec.currency}, total_amount={rec.total_amount}, "
                f"issue_date={rec.issue_date}, due_date={rec.due_date}, "
                f"reconciliation_ready={rec.is_reconciliation_ready}"
            )
        if result.validation_errors:
            print(f"  Validation errors: {result.validation_errors}")

        api_response = result.to_api_response()
        assert api_response["document_id"] is not None
        assert "extracted_data" in api_response
        print("  API response serialization & Pydantic schema validation: OK")

    return 0


if __name__ == "__main__":
    sys.exit(main())
