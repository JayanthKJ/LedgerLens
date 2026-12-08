# LedgerLens Team Implementation Pack

This package contains the shared planning and handoff documents for the LedgerLens hackathon MVP.

## Start here

1. Read `docs/IMPLEMENTATION_PLAN.md` for the product scope, selected stack, feature-flag approach, four work packages, milestones and AI handoff prompts.
2. Read `docs/DATA_SCHEMA.md` before creating database models or frontend types.
3. Read `docs/API_CONTRACT.md` before implementing endpoints or frontend API calls.
4. Read `docs/DATA_PREPARATION.md` before creating or modifying demo documents.
5. Use `sample_data/expected_outputs/` as test ground truth only. Do not feed expected-output JSON to OCR as if it were a source document.

## Files

- `docs/IMPLEMENTATION_PLAN.md`
- `docs/DATA_SCHEMA.md`
- `docs/API_CONTRACT.md`
- `docs/DATA_PREPARATION.md`
- `sample_data/README.md`
- `sample_data/expected_outputs/source_truth.json`
- `sample_data/expected_outputs/expected_extraction.json`
- `sample_data/expected_outputs/expected_reconciliation.json`
- `sample_data/templates/document_manifest.csv`
- `sample_data/templates/bank_transactions.csv`
- `sample_data/templates/reconciliation_test_cases.csv`

## Decisions captured

- Frontend: React + Vite + TypeScript + Tailwind CSS + shadcn/ui.
- Backend: Python + FastAPI.
- Database: PostgreSQL.
- Frontend data provider can switch between `mock` and `api` using `VITE_DATA_MODE`.
- All four work packages are labelled Team Member 1-4; the team can decide who takes each one.

## Dataset status

The starter kit contains synthetic source-of-truth values, expected outputs and templates. The actual PDF/image source documents are to be generated from `docs/DATA_PREPARATION.md` and placed under `sample_data/source_documents/`.
