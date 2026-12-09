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
        default="invoice",
        help="Optional document_type hint (default: invoice).",
    )
    args = parser.parse_args()

    if load_dotenv is not None:
        load_dotenv(REPO_ROOT / ".env", override=False)

    config = GeminiConfig.from_env()
    if not config.api_key or config.api_key.strip() in {"", "replace_me", "your_api_key_here"}:
        print("Gemini live smoke test: PENDING / NOT CONFIGURED")
        print("Reason: GEMINI_API_KEY is missing or still set to placeholder value.")
        return 2

    fixture_path: Path = args.fixture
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

    print(f"Calling Gemini structured extraction with GEMINI_MODEL={config.model} (max_retries={config.max_retries}) ...")
    client = GeminiStructuredClient(config=config)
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

    print("Gemini live smoke test: PASSED")
    print(f"Model: {result.model_used or config.model}")
    print(f"Latency: {elapsed_ms:.1f} ms")
    print(f"Extraction status: {result.extraction_status}")
    print(f"Records extracted: {len(result.records)} | Bank transactions: {len(result.bank_transactions)}")
    print(f"Field evidence items: {len(result.field_evidence)}")

    if result.records:
        rec = result.records[0]
        print(
            "Primary record: "
            f"type={rec.record_type}, number={rec.record_number}, "
            f"currency={rec.currency}, total_amount={rec.total_amount}, "
            f"issue_date={rec.issue_date}, due_date={rec.due_date}, "
            f"reconciliation_ready={rec.is_reconciliation_ready}"
        )
    if result.warnings:
        print(f"Validation warnings: {result.warnings}")

    # Verify API contract serialization works cleanly.
    api_response = result.to_api_response()
    assert api_response["document_id"] is not None
    print("API response serialization & Pydantic schema validation: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
