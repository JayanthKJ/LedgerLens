# LedgerLens

Evidence-grounded receivables and working-capital intelligence MVP.

## Overview & Module Status

LedgerLens connects scattered B2B financial documents (purchase orders, goods receipt notes, invoices, delivery notes, and bank statements) into a traceable, evidence-linked transaction and reconciliation history.

### Implemented Backend Services (Team Member 1 — Frozen MVP Baseline `v1.0-mvp`)
- `backend/app/services/document_processing/`: SHA-256 duplicate-file checksums, magic-byte MIME validation (`PDF`, `PNG`, `JPEG`), digital PDF text extraction (`pypdf`), and scanned-page fallback rendering + OCR (`pypdfium2` + `RapidOCR` + `Pillow`).
- `backend/app/services/extraction/`: `google-genai` structured extraction (`GEMINI_MODEL`, default `gemini-3.5-flash-lite`) with `429`/`503` exponential backoff, offline `MockGeminiClient`, Pydantic normalization (`Decimal` money, nullable `currency`), `field_evidence` tracking, anti-hallucination checks, and human correction history preservation.
- `backend/app/services/record_linking/`: RapidFuzz party normalization and candidate link generation strictly for `po_to_invoice`, `po_to_grn`, and `invoice_to_delivery`, plus `missing_document` / `amount_mismatch` discrepancy detection.
- `backend/app/services/reconciliation/`: Exact-reference auto-confirmation (all 9 deterministic guards on `reference_text`, using `external_reference` for transaction ID/deduplication), fuzzy/context candidate matching, evidence-only split-payment support, deterministic `Decimal` balance summaries, and transactional verification state transitions.

### Shared Planning & Contracts
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) — product scope, stack, four work packages, milestones, and handoff prompts
- [docs/DATA_SCHEMA.md](docs/DATA_SCHEMA.md) — frozen `v1.0-mvp` shared tables, statuses, balance formulas, and matching rules
- [docs/API_CONTRACT.md](docs/API_CONTRACT.md) — frozen `v1.0-mvp` REST API endpoints and JSON contracts
- [docs/DATA_PREPARATION.md](docs/DATA_PREPARATION.md) — canonical synthetic dataset plan (`LL-DEMO-001`)
- [backend/app/services/DOCUMENT_AI_INTERFACE.md](backend/app/services/DOCUMENT_AI_INTERFACE.md) — Python service interfaces for Team Member 2 (FastAPI/PostgreSQL) and Team Member 4 (Graph/Reporting)

## Local Setup

### 1. Create environment configuration
Copy `.env.example` to `.env` and fill in your real local credentials (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

Environment variables used by the currently implemented services and smoke tests:
- `GEMINI_API_KEY` — Google Gemini API key (required only for live extraction and `test_gemini_extraction.py`; offline tests use `MockGeminiClient`).
- `GEMINI_MODEL` — Gemini model identifier read by `GeminiConfig.from_env()` (defaults to `gemini-3.5-flash-lite` in code and `.env.example`; configurable in `.env`).
- `DATABASE_URL` — PostgreSQL connection string (`postgresql+psycopg://...` or `postgresql://...`) read by `backend/scripts/test_postgres_connection.py` (and shared with Team Member 2's database layer).

Environment variables reserved for Team Member 2's future FastAPI application (defined in `.env.example` per `docs/IMPLEMENTATION_PLAN.md`, not read by Team Member 1's services):
- `APP_ENV` — Application runtime environment (e.g., `development`).
- `UPLOAD_DIR` — Local directory path for uploaded source files.
- `MAX_UPLOAD_SIZE_MB` — Maximum accepted upload file size in megabytes.
- `FRONTEND_URL` — Allowed CORS origin for the frontend application.

### 2. Install Python dependencies
Using a virtual environment is recommended:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

### 3. Initialize PostgreSQL schema
Run Alembic migrations against the configured `DATABASE_URL` before starting the backend server:

```powershell
Set-Location backend
python -m alembic upgrade head
Set-Location ..
```

## Testing & Verification

### Offline test suite (no credentials or network required)
Runs document processing, RapidOCR, mocked Gemini extraction, record linking, reconciliation, balance math, and end-to-end pipeline verification using synthetic fixtures in `backend/tests/fixtures/` and ground-truth oracles in `sample_data/expected_outputs/`:

```powershell
python -m pytest backend\tests -v
```

### Live PostgreSQL connectivity smoke test (read-only)
Verifies `DATABASE_URL` connectivity and executes `SELECT version(), current_database(), current_user;` without creating tables or mutating data:

```powershell
python backend\scripts\test_postgres_connection.py
```

### Live Gemini structured-extraction smoke test
Runs `process_document` + `extract_document_data` against `backend/tests/fixtures/INV-1042.pdf` using `GEMINI_API_KEY` and `GEMINI_MODEL`, validating the structured JSON response against Pydantic schemas:

```powershell
python backend\scripts\test_gemini_extraction.py
```

## Integration Handoff Notes

### For Team Member 2 (FastAPI Backend & PostgreSQL)
- Import functions and Pydantic models directly from `app.services.document_processing`, `app.services.extraction`, `app.services.record_linking`, and `app.services.reconciliation`.
- See [backend/app/services/DOCUMENT_AI_INTERFACE.md](backend/app/services/DOCUMENT_AI_INTERFACE.md) (Sections 1–5) for endpoint-to-service mappings, exceptions (`AllocationLimitExceededError`, `InvalidMatchStateError`, `ReconciliationError`), and transactional verification requirements.
- Records with `currency is None` must stay `needs_review` and must not enter reconciliation until resolved.

### For Team Member 4 (Data Preparation, NetworkX Graph, PDF Reporting & QA)
- Consume persisted `NormalizedFinancialRecord` / `NormalizedBankTransaction` IDs, `RecordLinkCandidate` edges (`po_to_invoice`, `po_to_grn`, `invoice_to_delivery`), `PaymentMatchCandidate` edges, `calculate_invoice_balance` summaries, and `FieldEvidence` locators documented in [backend/app/services/DOCUMENT_AI_INTERFACE.md](backend/app/services/DOCUMENT_AI_INTERFACE.md) (Section 6).
- Do not add a direct `grn_to_invoice` edge type; traverse GRN-to-invoice via the shared PO.
- **Canonical dataset note:** `sample_data/source_documents/` currently contains `.gitkeep` placeholders awaiting Team Member 4's generated PDFs/images, and `sample_data/expected_outputs/expected_extraction.json` omits `"currency": "INR"` on `GRN-2026-088.pdf` (present in `source_truth.json`). Use `sample_data/expected_outputs/` strictly as test ground truth—never feed expected-output JSON into OCR.

## Verification Status
- **Offline test suite:** Passed (`21 passed, 0 failed, 0 skipped` via `python -m pytest backend\tests -v` using `MockGeminiClient` and local `RapidOCR`).
- **Live PostgreSQL smoke test:** Passed against the configured Neon PostgreSQL database via `python backend\scripts\test_postgres_connection.py` (strictly read-only `SELECT version(), current_database(), current_user;`; no credentials or connection strings stored).
- **Live Gemini extraction smoke test:** Passed against the Gemini API using `GEMINI_MODEL=gemini-3.5-flash-lite` via `python backend\scripts\test_gemini_extraction.py` with Pydantic schema validation (no API keys stored).

## Current Limitations
- Team Member 2's FastAPI routes, SQLAlchemy models, Alembic migrations, and database persistence are not yet implemented in this repository.
- Team Member 3's frontend and Team Member 4's NetworkX graph, PDF reporting, and canonical `sample_data/source_documents/` files are not yet integrated.
- Multi-currency aggregation and FX conversion are outside the MVP scope.

## Decisions Captured
- Frontend: React + Vite + TypeScript + Tailwind CSS + shadcn/ui (`VITE_DATA_MODE=mock|api`).
- Backend: Python + FastAPI + SQLAlchemy + Alembic.
- Database: PostgreSQL (`NUMERIC(14,2)` / Python `Decimal` for all money).
