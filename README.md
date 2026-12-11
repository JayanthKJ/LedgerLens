# LedgerLens

Evidence-grounded receivables and working-capital intelligence MVP.

## Overview & Module Status

LedgerLens connects scattered B2B financial documents (purchase orders, goods receipt notes, invoices, delivery notes, and bank statements) into a traceable, evidence-linked transaction and reconciliation history.

### Implemented Modules (MVP)
- `backend/app/services/document_processing/`: SHA-256 duplicate-file checksums, magic-byte MIME validation (`PDF`, `PNG`, `JPEG`), digital PDF text extraction (`pypdf`), and scanned-page fallback rendering + OCR (`pypdfium2` + `RapidOCR` + `Pillow`).
- `backend/app/services/extraction/`: Two-stage Document Intelligence pipeline — dedicated pre-extraction document classification (`classify_document`) followed by type-specific `google-genai` structured extraction (`PurchaseOrder`, `GRN`, `Invoice`, `BankStatement`, `PaymentAdvice`, `DeliveryNote`, `Unknown`) with `429`/`503` exponential backoff, configurable confidence/ambiguity thresholds (`CLASSIFICATION_CONFIDENCE_THRESHOLD`, `CLASSIFICATION_AMBIGUITY_MARGIN`, `CLASSIFICATION_MIN_EXTRACTION_CONFIDENCE`, `CLASSIFICATION_OCR_CONFIDENCE_THRESHOLD`), offline `MockGeminiClient`, Pydantic discriminated-union validation, `field_evidence` tracking, anti-hallucination checks, and human correction history preservation.
- `backend/app/services/record_linking/`: RapidFuzz party normalization and candidate link generation strictly for `po_to_invoice`, `po_to_grn`, and `invoice_to_delivery`, plus `missing_document` / `amount_mismatch` discrepancy detection.
- `backend/app/services/reconciliation/`: Exact-reference auto-confirmation (all 9 deterministic guards on `reference_text`, using `external_reference` for transaction ID/deduplication), fuzzy/context candidate matching, evidence-only split-payment support, deterministic `Decimal` balance summaries, and transactional verification state transitions.
- `backend/app/`: FastAPI application (`app.main:app`), REST routes (`/api/v1/*`), SQLAlchemy models, orchestration/reporting services, and Alembic initial migration (`backend/migrations/versions/20261210_0001_initial_schema.py`).
- `frontend/`: React + TypeScript + Vite + Tailwind CSS application (`VITE_DATA_MODE=mock|api`).

### Shared Planning & Contracts
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) — product scope, stack, four work packages, milestones, and handoff prompts
- [docs/DATA_SCHEMA.md](docs/DATA_SCHEMA.md) — frozen `v1.0-mvp` shared tables, statuses, balance formulas, and matching rules
- [docs/API_CONTRACT.md](docs/API_CONTRACT.md) — frozen `v1.0-mvp` REST API endpoints and JSON contracts
- [docs/DATA_PREPARATION.md](docs/DATA_PREPARATION.md) — canonical synthetic dataset plan (`LL-DEMO-001`)
- [backend/app/services/DOCUMENT_AI_INTERFACE.md](backend/app/services/DOCUMENT_AI_INTERFACE.md) — Python service interfaces for Team Member 2 (FastAPI/PostgreSQL) and Team Member 4 (Graph/Reporting)

## Local Setup

### Prerequisites
- **Python 3.11+** (with `venv`)
- **Node.js & npm**
- **PostgreSQL** (local instance or hosted Neon URL)
- *(Recommended on Windows)* **Windows Terminal (`wt.exe`)** for side-by-side split-pane server logs

### 1. Create environment configuration
Copy both `.env.example` to `.env` and fill in your real local credentials (never commit `.env`):

```powershell
Copy-Item .env.example .env
Copy-Item frontend\.env.example frontend\.env
```

Root `.env` variables:
- `GEMINI_API_KEY` — Google Gemini API key (required for live extraction and `test_gemini_extraction.py`; offline tests use `MockGeminiClient`).
- `GEMINI_MODEL` — Gemini model identifier read by `GeminiConfig.from_env()` (defaults to `gemini-3.5-flash-lite` in code and `.env.example`).
- `DATABASE_URL` — PostgreSQL connection string (`postgresql+psycopg://...` or `postgresql://...`).
- `APP_ENV` — Application runtime environment (e.g., `development`).
- `UPLOAD_DIR` — Local directory path for uploaded source files (default `./uploads`).
- `MAX_UPLOAD_SIZE_MB` — Maximum accepted upload file size in megabytes (default `15`).
- `FRONTEND_URL` — Allowed CORS origin for the frontend application (default `http://localhost:5173`).
- `CORS_ORIGINS` — Optional comma-separated list of additional CORS origins.
- `AUTO_CONFIRM_EXACT_REFERENCE` — Whether exact-reference matches auto-confirm (`true`/`false`).
- `CLASSIFICATION_CONFIDENCE_THRESHOLD` — Minimum classification confidence (`0.75`) before requiring human review.
- `CLASSIFICATION_AMBIGUITY_MARGIN` — Minimum score gap (`0.15`) between top two candidate document types before flagging ambiguity.
- `CLASSIFICATION_MIN_EXTRACTION_CONFIDENCE` — Minimum confidence (`0.50`) required to invoke type-specific extraction.
- `CLASSIFICATION_OCR_CONFIDENCE_THRESHOLD` — Minimum mean OCR confidence (`0.60`) before flagging low-quality scans for review.

Frontend `frontend\.env` variables:
- `VITE_DATA_MODE` — Set to `api` to talk to the local FastAPI backend, or `mock` to run with frontend mock data.
- `VITE_API_BASE_URL` — Backend API base URL (default `http://localhost:8000/api/v1`).

### 2. Install backend dependencies
Using the repository virtual environment at `.venv`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

### 3. Install frontend dependencies
```powershell
Set-Location frontend
npm install
Set-Location ..
```

### 4. Initialize PostgreSQL schema
Run Alembic migrations against the configured `DATABASE_URL` before starting the backend server:

```powershell
Set-Location backend
python -m alembic upgrade head
Set-Location ..
```

## Running the App (Frontend + Backend)

### Quick start (recommended on Windows)
Use [start-dev.ps1](start-dev.ps1) from the repository root to start both servers at the same time while keeping their logs separate:

```powershell
# Default: opens Windows Terminal with side-by-side panes (left: backend, right: frontend)
.\start-dev.ps1
```

Options:
```powershell
# Open two separate PowerShell console windows instead of split panes
# (also used automatically if Windows Terminal is not installed)
.\start-dev.ps1 -Mode Separate

# Custom ports or disable backend auto-reload
.\start-dev.ps1 -BackendPort 8001 -FrontendPort 5174 -NoReload

# Validate setup and print commands without starting servers
.\start-dev.ps1 -DryRun
```

> If PowerShell blocks script execution on your machine, run:
> `powershell -ExecutionPolicy Bypass -File .\start-dev.ps1`

Once running:
- **Frontend:** `http://localhost:5173`
- **Backend API:** `http://127.0.0.1:8000`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/api/v1/health`

Press `Ctrl+C` inside either pane/window to stop that server independently.

### Manual startup (two terminals, any OS)
- **Terminal 1 (Backend):**
  ```powershell
  Set-Location backend
  ..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
  ```
- **Terminal 2 (Frontend):**
  ```powershell
  Set-Location frontend
  npm run dev -- --port 5173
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
- **Offline test suite:** Passed (`71 passed, 0 failed, 0 skipped` via `python -m pytest backend\tests -v` using `MockGeminiClient`, local `RapidOCR`, and isolated PostgreSQL).
- **Live PostgreSQL smoke test:** Passed against the configured Neon PostgreSQL database via `python backend\scripts\test_postgres_connection.py` (strictly read-only `SELECT version(), current_database(), current_user;`; no credentials or connection strings stored).
- **Live Gemini classification & extraction smoke test:** Passed against the Gemini API using `GEMINI_MODEL=gemini-3.5-flash-lite` via `python backend\scripts\test_gemini_extraction.py` across PO, GRN, multi-row Bank Statement, and Unknown fixtures with Pydantic schema validation (no API keys stored).

## Current Limitations
- `sample_data/source_documents/` currently contains `.gitkeep` placeholders awaiting generated sample PDFs/images.
- Multi-currency aggregation and FX conversion are outside the MVP scope.

## Decisions Captured
- Frontend: React + Vite + TypeScript + Tailwind CSS + shadcn/ui (`VITE_DATA_MODE=mock|api`).
- Backend: Python + FastAPI + SQLAlchemy + Alembic.
- Database: PostgreSQL (`NUMERIC(14,2)` / Python `Decimal` for all money).
