---
title: "LedgerLens Team Implementation Handbook"
subtitle: "Hackathon MVP | Implementation, shared contracts and data preparation"
author: "LedgerLens Team"
date: "December 2026"
---

# LedgerLens - Hackathon Implementation Plan

**Project:** LedgerLens  
**Purpose:** Evidence-grounded receivables and working-capital intelligence  
**Team size:** 4 members  
**Repository:** New GitHub repository named `ledgerlens`  
**Database:** PostgreSQL  
**Frontend:** React + Vite + TypeScript + Tailwind CSS + shadcn/ui  
**Backend:** Python + FastAPI  
**Target:** A working, integrated hackathon MVP

## 1. Project objective

LedgerLens is an AI-assisted financial document intelligence system that connects scattered B2B financial records into a unified, traceable transaction history.

Businesses often maintain purchase orders (POs), invoices, goods receipt notes (GRNs), delivery records, bank statements and payment information across different sources. This makes it difficult to identify which payments correspond to which invoices, reconcile partial and split payments, identify discrepancies, calculate outstanding receivables and retrieve the records supporting a financial finding.

LedgerLens addresses this by extracting information from documents, connecting related records, reconciling payments and generating evidence-linked transaction histories.

### 1.1 Core user journey

1. Upload financial documents.
2. Extract structured information from the documents.
3. Link related POs, invoices, GRNs and delivery records.
4. Reconcile full, partial and split payments.
5. Identify unmatched transactions, missing records and discrepancies.
6. Send uncertain matches for human verification.
7. Display outstanding receivables and a source-linked transaction timeline.
8. Generate an evidence-linked PDF report.

### 1.2 Product boundaries

LedgerLens is an intelligence layer that works alongside existing accounting systems. It is not an accounting-system replacement, autonomous payment system, legal certification system or general-purpose finance chatbot.

AI may extract and interpret document content and suggest relationships. Deterministic Python logic must validate allocations and calculate balances. Uncertain matches must not affect confirmed receivables until approved.

## 2. MVP scope and priorities

| Priority | Feature | Acceptance expectation |
|---|---|---|
| P0 | Document upload | PDF and supported image files can be uploaded and stored |
| P0 | OCR and AI extraction | Invoice, PO and bank transaction fields can be extracted into structured data |
| P0 | Structured records | Extracted values are stored with source-document references |
| P0 | Record linking | Related POs, invoices and GRNs can be connected |
| P0 | Payment reconciliation | Payments can be matched to invoices |
| P0 | Partial/split payments | Multiple payments can settle one invoice; one payment can be allocated across invoices when supported |
| P0 | Outstanding calculation | Confirmed and pending amounts are kept distinct |
| P0 | Human verification | Uncertain matches can be approved or rejected |
| P0 | Evidence timeline | Invoice history displays linked source records and payment events |
| P0 | PDF report | Report includes balances, statuses and source references |
| P1 | Relationship graph | NetworkX graph or simplified relationship visualisation, if time permits |
| P1 | Customer payment behaviour | Basic delay indicators, if time permits |
| P2 | Cash-flow forecasting | Future extension |
| P2 | Kannada/English support | Future extension |
| P2 | Accounting-system integrations | Future extension |

P0 features take priority. Do not sacrifice reconciliation correctness to build an elaborate graph or dashboard.

## 3. Technology stack

| Layer | Technology | Usage |
|---|---|---|
| Frontend | React, Vite, TypeScript | User interface and client-side application |
| Styling/UI | Tailwind CSS, shadcn/ui | Layout and reusable components |
| Backend | Python, FastAPI, Uvicorn | REST API and application orchestration |
| Validation | Pydantic | API and extracted-data validation |
| Database access | SQLAlchemy | PostgreSQL persistence |
| Migrations | Alembic | Database schema changes |
| Database | PostgreSQL | Source of truth for documents, records, matches and approvals |
| OCR | Selected OCR/PDF text extraction library | Read scanned and digital documents |
| AI extraction | Gemini API via Python SDK | Convert document text into structured fields |
| Matching | Exact rules + RapidFuzz | Candidate relationship and payment matching |
| Graph | NetworkX | In-memory relationship analysis |
| PDF output | Python PDF-generation library | Evidence-linked reports |
| Testing | Pytest + HTTPX | Service and API tests |
| Version control | Git + GitHub | Collaboration and integration |

FastAPI is the selected backend for this build. It allows the API, extraction integration, fuzzy matching, financial validation and NetworkX processing to share the Python environment. Keep it as one modular application; do not create a second Node backend or separate Python microservices for the MVP.

Suggested initial Python dependencies:

```text
fastapi
uvicorn[standard]
sqlalchemy
psycopg[binary]
alembic
pydantic
pydantic-settings
python-multipart
google-genai
rapidfuzz
networkx
pytest
httpx
```

Add the OCR and PDF libraries only after testing the supplied sample documents. Avoid adding infrastructure that is not needed for the demo.

## 4. Repository structure

Create a new GitHub repository named `ledgerlens` and use a monorepo:

```text
ledgerlens/
+-- frontend/
|   +-- src/
|   |   +-- components/
|   |   |   +-- dashboard/
|   |   |   +-- documents/
|   |   |   +-- transactions/
|   |   |   +-- verification/
|   |   |   +-- common/
|   |   +-- pages/
|   |   +-- services/
|   |   +-- hooks/
|   |   +-- types/
|   |   +-- utils/
|   +-- package.json
+-- backend/
|   +-- app/
|   |   +-- api/routes/
|   |   +-- core/
|   |   +-- database/
|   |   +-- models/
|   |   +-- schemas/
|   |   +-- services/
|   |   |   +-- document_processing/
|   |   |   +-- extraction/
|   |   |   +-- record_linking/
|   |   |   +-- reconciliation/
|   |   |   +-- discrepancy/
|   |   |   +-- graph/
|   |   |   +-- reporting/
|   |   +-- main.py
|   +-- tests/
|   +-- requirements.txt
|   +-- .env.example
+-- sample_data/
|   +-- source_documents/
|   +-- expected_outputs/
|   +-- templates/
+-- docs/
|   +-- IMPLEMENTATION_PLAN.md
|   +-- DATA_SCHEMA.md
|   +-- API_CONTRACT.md
|   +-- DATA_PREPARATION.md
+-- .gitignore
+-- README.md
```

### 4.1 Backend folder responsibilities

- `api/routes/`: FastAPI route definitions only; keep business logic out of route handlers.
- `core/`: settings, environment configuration, CORS and shared exceptions.
- `database/`: SQLAlchemy engine, session and database setup.
- `models/`: SQLAlchemy table models.
- `schemas/`: Pydantic request and response schemas.
- `services/`: document processing, extraction, matching, reconciliation, graph and reporting logic.
- `tests/`: unit and API tests.

### 4.2 Repository rules

1. Each member works on a separate feature branch.
2. Do not push unfinished work directly to `main`.
3. Use pull requests for integration.
4. Shared schemas and API contracts must not be independently changed.
5. Store API keys and database credentials in environment variables.
6. Commit working increments frequently.
7. Do not commit real customer financial documents or secrets.

Suggested branches: `feature/document-ai`, `feature/backend-api`, `feature/frontend`, `feature/data-reporting`.

## 5. Frontend mock/API feature flag

The frontend must be able to run in two modes using the same screens and data interface:

- **Mock mode:** uses deterministic local mock data and mock actions while backend endpoints are being developed.
- **API mode:** sends requests to the actual FastAPI backend.

Use a Vite environment variable:

```env
VITE_DATA_MODE=mock
VITE_API_BASE_URL=http://localhost:8000/api/v1
```

Allowed values for `VITE_DATA_MODE` are `mock` and `api`.

### 5.1 Required frontend structure

```text
frontend/src/services/
+-- dataProvider.ts       # shared interface/types
+-- mockProvider.ts       # mock implementation
+-- apiProvider.ts        # FastAPI implementation
+-- index.ts              # selects provider using the feature flag
```

All pages and components must call the shared provider. They must not import mock data or call `fetch()` directly from page components.

Example provider selection:

```ts
const dataMode = import.meta.env.VITE_DATA_MODE ?? "mock";

export const dataProvider =
  dataMode === "api" ? apiProvider : mockProvider;
```

The actual implementation must also validate the flag and fail clearly for an unsupported value.

### 5.2 Shared provider operations

The shared interface should cover the operations the UI needs:

- `getDashboardSummary()`
- `listDocuments()`
- `uploadDocument(file, documentType?)`
- `getDocument(documentId)`
- `getExtraction(documentId)`
- `listRecords(filters?)`
- `getRecord(recordId)`
- `getInvoiceReconciliation(invoiceRecordId)`
- `listPaymentMatches(filters?)`
- `approveMatch(matchId, notes?)`
- `rejectMatch(matchId, notes?)`
- `getTransactionTimeline(invoiceRecordId)`
- `downloadInvoiceReport(invoiceRecordId)`

Use the same TypeScript types and response shapes in both providers.

### 5.3 Mock-mode requirements

- Seed mock mode with the agreed LedgerLens demo scenario.
- Mock approval/rejection must update the mock state and displayed balances just like the API mode.
- An optional versioned `localStorage` key may retain mock actions between refreshes.
- Provide a clear reset-demo-data action for repeatable demonstrations.
- Display a small but visible `DEMO DATA` indicator when mock mode is active.
- Do not make mock data look like live financial data.

### 5.4 API-mode requirements

- Use `VITE_API_BASE_URL` as the API base URL.
- Centralise HTTP requests, error handling and file downloads in `apiProvider.ts` or a shared HTTP client.
- Keep API response handling consistent with the contract in `API_CONTRACT.md`.
- Do not expose Gemini or database credentials in frontend variables.

### 5.5 Build/deployment safety

Use `VITE_DATA_MODE=mock` during early UI development. Switch to `VITE_DATA_MODE=api` for backend integration and final live-data demonstrations. The final demo configuration must be checked before presentation so the team does not accidentally demonstrate mock data as a connected backend.

## 6. Shared workflow and processing rules

```text
Document Upload
      ↓
File Storage and Metadata
      ↓
OCR / Text Extraction
      ↓
Gemini Structured Extraction
      ↓
Pydantic Validation
      ↓
Record Linking (PO, GRN, Invoice, Delivery)
      ↓
Payment Candidate Matching
      ↓
Discrepancy Detection
      ↓
Human Verification for Uncertain Matches
      ↓
Deterministic Balance Calculation
      ↓
Evidence Timeline and PDF Report
```

The database remains the source of truth. NetworkX is an in-memory analysis/visualisation aid and must be rebuildable from persisted records and links.

### 6.1 Financial rules

- Use PostgreSQL `NUMERIC(14,2)` and Python `Decimal` for money.
- Do not use floating-point arithmetic for balances.
- Pending and rejected matches do not contribute to confirmed paid amounts.
- A payment may be allocated across invoices, and an invoice may receive multiple payments.
- The sum of confirmed allocations for one payment cannot exceed the payment amount.
- The sum of confirmed allocations for an invoice cannot exceed its payable amount, unless a separately modelled credit/overpayment workflow is intentionally implemented.
- Approval must be transactional and must record a verification event.
- Re-running reconciliation must not create duplicate allocations.

### 6.2 Matching stages

1. Exact identifiers: invoice numbers, transaction references and explicit document IDs.
2. Fuzzy text: party names and reference variations using RapidFuzz.
3. Context: amount, date proximity, sender/receiver and existing record links.
4. Candidate ranking: produce a confidence score and explainable match reasons.
5. Verification: uncertain matches remain pending until a human approves or rejects them.

Confidence scores rank candidates; they are not proof. Thresholds must be configurable and tested against the sample dataset.

## 7. Four independent work packages

The team can decide which person takes each work package. No member is assigned a role by name in this document.

### TEAM MEMBER 1 - Document Intelligence and Reconciliation

**Objective:** Build the document-reading and matching logic that extracts structured information and suggests relationships between financial records.

**Responsibilities:**

1. Inspect supported input formats and test the sample documents.
2. Implement PDF text extraction and OCR for scanned PDFs/images.
3. Send extracted text to Gemini using a structured output schema.
4. Validate the AI response using Pydantic schemas or shared validation functions.
5. Preserve raw extracted text and source references.
6. Handle missing, unreadable or conflicting fields without inventing values.
7. Implement PO-invoice, PO-GRN and invoice-delivery candidate linking.
8. Implement exact and fuzzy payment reference matching.
9. Support partial and split payment candidates.
10. Return match status, candidate score and reasons in the agreed schema.
11. Add unit tests using the supplied expected outputs.

**Expected modules:** `services/document_processing/`, `services/extraction/`, `services/record_linking/`, `services/reconciliation/`.

**Deliverables:** OCR service, Gemini extraction service, validated structured output, record-linking logic, payment matching logic, partial/split handling, tests and sample outputs.

**Definition of done:** The sample invoice, PO and bank statement can be processed; results conform to the shared schema; an exact-reference payment is matched; an unclear-reference payment is sent for review; and the outputs pass the agreed tests.

### TEAM MEMBER 2 - FastAPI Backend and PostgreSQL

**Objective:** Build the central API, database persistence and application orchestration.

**Responsibilities:**

1. Set up FastAPI, Uvicorn, application settings and CORS.
2. Create SQLAlchemy models for the shared database schema.
3. Configure PostgreSQL and Alembic migrations.
4. Implement document upload, listing, details, file retrieval and processing-status endpoints.
5. Connect the extraction and matching services through agreed Python interfaces.
6. Validate incoming and outgoing data with Pydantic.
7. Persist documents, records, payments, links, matches, discrepancies and verification events.
8. Implement approval/rejection with database transactions.
9. Implement dashboard summary, invoice reconciliation and timeline endpoints.
10. Expose the PDF report endpoint by calling the reporting module.
11. Add API tests and useful error responses.

**Expected modules:** `api/routes/`, `core/`, `database/`, `models/`, `schemas/`, `main.py`.

**Deliverables:** Running FastAPI app, PostgreSQL connection, SQLAlchemy models, Alembic migrations, agreed endpoints, Swagger docs and environment template.

**Definition of done:** FastAPI starts, database migrations run, documents and extracted results persist, matches can be retrieved and reviewed, balances update after approval, and the frontend can use the agreed endpoints.

### TEAM MEMBER 3 - Frontend and User Experience

**Objective:** Build the user-facing interface and support both mock-data and live-API modes.

**Responsibilities:**

1. Set up React, Vite, TypeScript, Tailwind and shadcn/ui.
2. Build the application layout and navigation.
3. Build the receivables dashboard.
4. Build document upload, list and detail screens.
5. Show extracted document fields and source files.
6. Build transaction details and payment history.
7. Build the human verification queue with approve/reject actions.
8. Build the evidence-linked timeline and report download.
9. Implement the shared data-provider interface and the `VITE_DATA_MODE` feature flag.
10. Create mock and API providers with identical types and operations.
11. Show a visible demo-data indicator in mock mode.
12. Implement loading, empty, success and error states.

**Expected modules:** `components/`, `pages/`, `services/`, `hooks/`, `types/`, `utils/`.

**Deliverables:** Responsive frontend, upload flow, dashboard, record/transaction views, review queue, timeline, report download and working mock/API switching.

**Definition of done:** All screens work in mock mode, then use the same provider interface in API mode; approving a pending mock match updates the displayed balance; actual endpoints can be connected without rewriting page components.

### TEAM MEMBER 4 - Data Preparation, Relationship Graph, Reporting and QA

**Objective:** Prepare a consistent test/demo dataset, support source-linked reporting and verify the complete workflow.

**Responsibilities in priority order:**

1. Prepare the fictional companies, PO, GRN, invoice and bank-statement source documents from `DATA_PREPARATION.md`.
2. Maintain a single source-of-truth dataset and document manifest.
3. Prepare expected extraction outputs separately from source documents.
4. Create test cases for exact, ambiguous, duplicate, unmatched and over-allocation scenarios.
5. Implement the NetworkX relationship graph using persisted record IDs, if time permits after P0 data/reporting tasks.
6. Generate a PDF report with confirmed/pending/rejected labels and source references.
7. Run the end-to-end checklist and report reproducible bugs.

**Expected modules:** `sample_data/`, `services/graph/`, `services/reporting/`, `tests/` or relevant QA documentation.

**Deliverables:** Source documents, manifest, expected-output fixtures, reconciliation test cases, PDF report generator and end-to-end test results.

**Definition of done:** All members use the same dataset; expected results are documented; the main scenario passes; reports refer to real stored source documents; and the team can reset and repeat the demo.

## 8. Work-package dependencies

| Work package | Needs | Provides |
|---|---|---|
| Member 1 | Shared data schema and sample documents | Extraction and matching outputs |
| Member 2 | Shared schema and API contract | Database and FastAPI endpoints |
| Member 3 | API contract and mock fixtures | User-facing application |
| Member 4 | Shared schema and dataset plan | Source documents, reports, graph and QA |

Integration rules:

- Member 1 supplies a sample extraction JSON early; do not wait for the full OCR pipeline.
- Member 2 supplies health, upload and list endpoints early.
- Member 3 develops using mock mode while the backend is being built.
- Member 4 shares the source-of-truth values before generating documents.
- Shared schema changes require team agreement and an update to the relevant Markdown contract.
- Integrate continuously; do not wait until a work package is entirely complete.

## 9. 24-hour implementation checkpoints

| Elapsed time | Focus | Expected result |
|---|---|---|
| 0-2 hours | Foundation | Repository, shared schema, API contract, PostgreSQL, FastAPI skeleton and frontend skeleton |
| 2-6 hours | Parallel development | Upload path, extraction prototype, UI mock mode and sample dataset progressing |
| 6-10 hours | First integration | Document upload and extraction connected to persistence |
| 10-14 hours | Reconciliation | Record linking, payment matching and partial-payment calculations |
| 14-17 hours | Verification | Pending review, approve/reject and updated balances |
| 17-20 hours | Evidence output | Timeline, discrepancy handling and PDF report |
| 20-22 hours | End-to-end tests | Full scenario passes using API mode |
| 22-24 hours | Freeze and demo | Critical fixes, reset, rehearsal and submission |

These are integration checkpoints, not guarantees about how long each task takes. If a P0 checkpoint fails, fix it before adding optional features.

## 10. Environment configuration

Backend `backend/.env.example`:

```env
APP_ENV=development
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/ledgerlens
GEMINI_API_KEY=replace_me
UPLOAD_DIR=./uploads
MAX_UPLOAD_SIZE_MB=15
FRONTEND_URL=http://localhost:5173
```

Frontend `frontend/.env.example`:

```env
VITE_DATA_MODE=mock
VITE_API_BASE_URL=http://localhost:8000/api/v1
```

Never commit actual `.env` files. Vite variables are bundled into browser code; never put secrets such as Gemini API keys or database credentials in `VITE_*` variables.

## 11. Common development rules

- Use readable, modular code and avoid unnecessary abstractions.
- Use camelCase for JavaScript/TypeScript variables and functions.
- Use standard Python naming conventions for Python code.
- Validate uploaded file types and sizes.
- Handle failures from OCR and Gemini explicitly.
- Never hardcode financial results in the live application flow.
- Keep API and database credentials out of Git.
- Review AI-generated code and run it locally before committing.
- Ask AI coding assistants to inspect the repository, read the shared contracts and modify only the assigned work package.

## 12. Final acceptance checklist

### Main demonstration

- [ ] Upload the sample PO for INR 100,000.
- [ ] Upload the corresponding invoice for INR 100,000.
- [ ] Upload the bank statement with the INR 30,000 exact-reference payment.
- [ ] Upload the bank statement with the INR 20,000 unclear-reference payment.
- [ ] Extract document fields and retain source references.
- [ ] Link the PO, GRN and invoice where supported by the sample documents.
- [ ] Confirm the exact-reference INR 30,000 payment.
- [ ] Send the INR 20,000 unclear-reference payment to human review.
- [ ] Show INR 70,000 confirmed outstanding before approval.
- [ ] Approve the INR 20,000 payment.
- [ ] Show INR 50,000 confirmed outstanding after approval.
- [ ] Display a source-linked transaction timeline.
- [ ] Generate a PDF report distinguishing confirmed and pending information.

### Reliability checks

- [ ] Duplicate import does not double-count a bank transaction.
- [ ] Rejected matches do not affect confirmed balances.
- [ ] Over-allocation is blocked.
- [ ] Invalid or incomplete extraction is flagged.
- [ ] Database records persist after restart.
- [ ] API errors are handled meaningfully.
- [ ] Mock mode and API mode use the same frontend interface.
- [ ] The demo can be reset and repeated.

## 13. AI coding assistant handoff prompts

Give each member their own section and the shared schema/API contract. Do not ask every assistant to build the entire application.

### TEAM MEMBER 1 - Handoff prompt

You are implementing the Document Intelligence and Reconciliation work package for LedgerLens. Read `IMPLEMENTATION_PLAN.md`, `DATA_SCHEMA.md`, `API_CONTRACT.md` and `DATA_PREPARATION.md` before coding. The backend is Python and FastAPI. Implement Python modules that can be imported directly by the FastAPI application. Your scope is OCR/text extraction, Gemini structured extraction, Pydantic validation, record-link suggestions, exact/fuzzy payment matching, partial/split payment support and candidate explanations. Preserve source document references. Never invent missing fields. Never use Gemini to calculate final balances. Do not change shared database schemas or API contracts without agreement. Inspect the repository first, reuse its conventions, add tests using the supplied sample fixtures, and document the Python function/interface that the backend should call. Modify only your assigned modules.

### TEAM MEMBER 2 - Handoff prompt

You are implementing the Backend API and PostgreSQL work package for LedgerLens using Python FastAPI. Read `IMPLEMENTATION_PLAN.md`, `DATA_SCHEMA.md` and `API_CONTRACT.md` before coding. Implement FastAPI routes, SQLAlchemy models, PostgreSQL connectivity, Alembic migrations, Pydantic request/response schemas, upload/storage metadata, integration with extraction/matching modules, verification endpoints, dashboard and timeline endpoints. Use database transactions for approvals and balance-impacting operations. Pending/rejected matches must not count as confirmed payments. Prevent duplicate allocations and over-allocation. Keep routes thin and put business logic in services. Match the API contract and add tests. Do not create another backend or independently redesign shared schemas. Inspect the repository first and modify only your assigned modules.

### TEAM MEMBER 3 - Handoff prompt

You are implementing the LedgerLens frontend using React, Vite, TypeScript, Tailwind CSS and shadcn/ui. Read `IMPLEMENTATION_PLAN.md`, `DATA_SCHEMA.md` and `API_CONTRACT.md`. Implement dashboard, document upload/list/detail, extracted data view, transaction detail, verification queue, evidence timeline and PDF download. Implement a shared data-provider interface with `mockProvider` and `apiProvider`, selected by `VITE_DATA_MODE=mock|api`. All pages must call the provider rather than importing mock data or calling fetch directly. Both providers must use the same TypeScript types and operations. Mock approvals/rejections must update mock balances. Show a visible demo-data indicator in mock mode. Build loading, empty, success and error states. Do not modify the backend or database. Inspect the repository first and modify only frontend files.

### TEAM MEMBER 4 - Handoff prompt

You are implementing the LedgerLens data preparation, reporting, relationship graph and QA work package. Read `IMPLEMENTATION_PLAN.md`, `DATA_SCHEMA.md`, `API_CONTRACT.md` and `DATA_PREPARATION.md`. Prepare fictional source documents using the single source-of-truth values and manifest. Keep source documents separate from expected extraction outputs. Create exact, ambiguous, duplicate, unmatched and over-allocation test cases. Implement a source-linked PDF report that clearly distinguishes confirmed, pending and rejected items. Implement NetworkX relationship analysis using actual persisted IDs after the P0 data/reporting work is progressing. Do not change shared schemas or API contracts without agreement. Test the entire demo flow and document reproducible bugs. Inspect the repository first and modify only your assigned files/modules.

## 14. Final team rules

1. One repository, one PostgreSQL database and one shared schema.
2. Python FastAPI is the backend framework for this implementation.
3. Every module follows the agreed API contract.
4. Financial balances are calculated deterministically using decimal-safe arithmetic.
5. AI suggestions are not automatically treated as confirmed financial facts.
6. Uncertain payment matches require human verification.
7. Important findings link back to their source records.
8. Integrate continuously.
9. P0 features take priority over optional features.
10. Freeze new features before final testing.

**Final objective:** LedgerLens takes scattered financial documents, reconstructs their relationships, reconciles payments, explains outstanding amounts and provides traceable supporting records.\newpage

# LedgerLens - Shared Data Schema

This document defines the shared data representation used by the FastAPI backend, extraction/reconciliation modules, frontend and reporting/QA work. All members must use these names and meanings. Any change must be agreed and reflected in the API contract.

## 1. General conventions

- Database: PostgreSQL.
- Internal IDs: UUID.
- Money: PostgreSQL `NUMERIC(14,2)` and Python `Decimal`; never use float for arithmetic.
- Currency: ISO-style three-letter code such as `INR`.
- Dates: `DATE` when the source gives a date; timestamps use timezone-aware `TIMESTAMPTZ`.
- JSON: JSONB for document-specific extraction payloads and evidence metadata.
- Source traceability: every extracted record and payment must point to its source document.
- Status values are controlled strings/enums; do not invent new spelling variants.

## 2. Entity relationships

```text
parties
  +-- financial_records (buyer_party_id / seller_party_id)
  +-- bank_transactions (sender / receiver names retained as extracted text)

documents
  +-- financial_records
  +-- bank_transactions

financial_records
  +-- transaction_links (source and target records)
  +-- payment_matches (invoice side)

bank_transactions
  +-- payment_matches (payment side)

payment_matches
  +-- verification_events

documents / financial_records / bank_transactions
  +-- discrepancies (optional related entity references)
```

`parties` stores normalized business entities. `documents` stores original uploaded files and processing state. `financial_records` stores extracted PO, invoice, GRN and delivery-note data. `bank_transactions` stores individual transactions extracted from statements. `payment_matches` stores candidate/confirmed allocations between a bank transaction and an invoice.

## 3. Tables

### 3.1 `parties`

- ``id`` (UUID; required) - Internal party ID
- ``legal_name`` (VARCHAR(255); required) - Name as shown in source records
- ``normalized_name`` (VARCHAR(255); required) - Normalized name for matching
- ``tax_identifier`` (VARCHAR(50); optional) - Synthetic GSTIN or other identifier, if present
- ``created_at`` (TIMESTAMPTZ; required) - Creation time


Do not fabricate real tax identifiers. Demo identifiers must be clearly synthetic or omitted.

### 3.2 `documents`

- ``id`` (UUID; required) - Internal document ID
- ``original_filename`` (VARCHAR(255); required) - Uploaded filename
- ``storage_path`` (TEXT; required) - Local/cloud storage reference; never expose server filesystem paths to the browser
- ``mime_type`` (VARCHAR(100); required) - Detected MIME type
- ``file_size_bytes`` (BIGINT; required) - File size
- ``sha256_checksum`` (CHAR(64); required) - Duplicate-file detection checksum
- ``document_type`` (VARCHAR(40); required) - PO, invoice, GRN, statement, etc.
- ``processing_status`` (VARCHAR(30); required) - Upload and processing state
- ``error_message`` (TEXT; optional) - Safe failure description
- ``uploaded_at`` (TIMESTAMPTZ; required) - Upload time
- ``processed_at`` (TIMESTAMPTZ; optional) - Successful or terminal processing time


Allowed `document_type` values:

`purchase_order`, `invoice`, `grn`, `bank_statement`, `delivery_note`, `payment_receipt`, `contract`, `other`.

Allowed `processing_status` values:

`uploaded`, `queued`, `processing`, `processed`, `failed`.

The checksum should be indexed and used to warn about duplicate uploads. A duplicate file must not silently create duplicate payments.

### 3.3 `financial_records`

One row represents one extracted business record. A document may produce one or more records.

- ``id`` (UUID; required) - Internal record ID
- ``document_id`` (UUID FK; required) - Original source document
- ``record_type`` (VARCHAR(40); required) - `purchase_order`, `invoice`, `grn`, `delivery_note`
- ``record_number`` (VARCHAR(100); optional) - PO/invoice/GRN reference
- ``buyer_party_id`` (UUID FK; optional) - Buyer, if extracted
- ``seller_party_id`` (UUID FK; optional) - Seller, if extracted
- ``issue_date`` (DATE; optional) - Document date
- ``due_date`` (DATE; optional) - Invoice due date
- ``currency`` (CHAR(3); required) - Currency code
- ``total_amount`` (NUMERIC(14,2); optional) - Document total; nullable if unreadable
- ``extraction_status`` (VARCHAR(30); required) - `extracted`, `needs_review`, `verified`, `failed`
- ``extraction_data`` (JSONB; required) - Full normalized document-specific fields
- ``field_evidence`` (JSONB; optional) - Per-field page/region/text evidence where available
- ``created_at`` (TIMESTAMPTZ; required) - Creation time
- ``updated_at`` (TIMESTAMPTZ; required) - Last update


Do not use `0` to represent an unknown amount. Use `NULL` and a status/reason. Preserve original extracted text/evidence separately from normalized values where practical.

### 3.4 `bank_transactions`

One row represents one statement transaction or separately uploaded payment receipt.

- ``id`` (UUID; required) - Internal payment/transaction ID
- ``document_id`` (UUID FK; required) - Statement or receipt source
- ``external_reference`` (VARCHAR(120); optional) - UTR/bank transaction reference
- ``transaction_date`` (DATE; optional) - Bank transaction date
- ``amount`` (NUMERIC(14,2); required) - Transaction amount, positive magnitude
- ``currency`` (CHAR(3); required) - Currency code
- ``direction`` (VARCHAR(10); required) - `credit`, `debit`, `unknown`
- ``sender_name`` (VARCHAR(255); optional) - Extracted sender/payer
- ``receiver_name`` (VARCHAR(255); optional) - Extracted receiver/payee
- ``reference_text`` (TEXT; optional) - Narration/memo/reference as printed
- ``source_row_number`` (INTEGER; optional) - Statement row/page locator
- ``created_at`` (TIMESTAMPTZ; required) - Creation time


For receivables, incoming funds to the seller's account are normally `credit`. Confirm account perspective before interpreting direction.

### 3.5 `transaction_links`

Stores relationships between financial records, such as PO-to-invoice or PO-to-GRN.

- ``id`` (UUID; required) - Link ID
- ``source_record_id`` (UUID FK; required) - First record
- ``target_record_id`` (UUID FK; required) - Related record
- ``relationship_type`` (VARCHAR(40); required) - `po_to_invoice`, `po_to_grn`, `invoice_to_delivery`
- ``confidence_score`` (NUMERIC(5,4); optional) - Candidate score from 0 to 1
- ``status`` (VARCHAR(20); required) - `suggested`, `pending_review`, `confirmed`, `rejected`
- ``match_reasons`` (JSONB; optional) - Reasons/evidence for the proposed link
- ``created_at`` (TIMESTAMPTZ; required) - Creation time
- ``updated_at`` (TIMESTAMPTZ; required) - Last update


Prevent duplicate active links for the same pair and relationship type. Validate that source and target record types make sense for the relationship.

### 3.6 `payment_matches`

Stores a proposed or confirmed allocation of a bank transaction to an invoice. Multiple rows may reference one payment to support allocation across invoices. Multiple payments may reference one invoice.

- ``id`` (UUID; required) - Match ID
- ``payment_id`` (UUID FK; required) - `bank_transactions.id`
- ``invoice_record_id`` (UUID FK; required) - Invoice `financial_records.id`
- ``allocated_amount`` (NUMERIC(14,2); required) - Amount proposed/confirmed for this invoice
- ``confidence_score`` (NUMERIC(5,4); optional) - Candidate score from 0 to 1
- ``match_status`` (VARCHAR(20); required) - `pending_review`, `confirmed`, `rejected`, `unmatched`
- ``match_reasons`` (JSONB; optional) - Candidate reasons such as reference, party, date and amount
- ``created_at`` (TIMESTAMPTZ; required) - Creation time
- ``updated_at`` (TIMESTAMPTZ; required) - Last update


Rules:

- `allocated_amount` must be greater than zero.
- The invoice reference must point to a record whose type is `invoice`.
- Sum of confirmed allocations for a payment cannot exceed that payment's amount.
- Sum of confirmed allocations for an invoice cannot exceed the invoice's payable total in the MVP.
- A pending or rejected match is not included in confirmed paid totals.
- Reconciliation reruns must update/reuse candidate matches rather than creating duplicate rows.
- Enforce allocation constraints in transactional service logic; database constraints should be added where they can safely express the rule.

### 3.7 `verification_events`

Append-only history of human decisions.

- ``id`` (UUID; required) - Event ID
- ``payment_match_id`` (UUID FK; required) - Match being reviewed
- ``decision`` (VARCHAR(20); required) - `approved`, `rejected`
- ``reviewer_name`` (VARCHAR(120); optional) - Name/label; authentication is outside MVP
- ``notes`` (TEXT; optional) - Human explanation
- ``created_at`` (TIMESTAMPTZ; required) - Decision time


Do not overwrite the history of prior decisions. For the MVP, the current match status is kept on `payment_matches`, while every review action is recorded in `verification_events`.

### 3.8 `discrepancies`

- ``id`` (UUID; required) - Discrepancy ID
- ``related_record_id`` (UUID FK; optional) - Related financial record
- ``related_payment_id`` (UUID FK; optional) - Related bank transaction
- ``discrepancy_type`` (VARCHAR(40); required) - Controlled issue type
- ``description`` (TEXT; required) - Human-readable explanation
- ``severity`` (VARCHAR(20); required) - `low`, `medium`, `high`
- ``status`` (VARCHAR(20); required) - `open`, `resolved`, `dismissed`
- ``created_at`` (TIMESTAMPTZ; required) - Creation time
- ``resolved_at`` (TIMESTAMPTZ; optional) - Resolution time


Suggested discrepancy types: `unmatched_payment`, `missing_document`, `amount_mismatch`, `duplicate_document`, `ambiguous_relationship`, `over_allocation_attempt`.

## 4. Normalized extraction payload examples

### Invoice record

```json
{
  "document_type": "invoice",
  "invoice_number": "INV-1042",
  "buyer_name": "ABC Manufacturing Pvt Ltd",
  "seller_name": "XYZ Components Pvt Ltd",
  "invoice_date": "2026-12-01",
  "due_date": "2026-12-31",
  "currency": "INR",
  "total_amount": "100000.00",
  "line_items": [
    {
      "description": "Industrial Control Module",
      "quantity": "100",
      "unit_price": "1000.00",
      "line_total": "100000.00"
    }
  ]
}
```

### Payment candidate/result

```json
{
  "payment_id": "<bank-transaction-uuid>",
  "invoice_record_id": "<invoice-record-uuid>",
  "allocated_amount": "20000.00",
  "confidence_score": "0.6200",
  "match_status": "pending_review",
  "match_reasons": [
    "Payer name is consistent with the invoice buyer",
    "No invoice identifier appears in the bank reference"
  ]
}
```

The UUIDs above are placeholders. Use actual database UUIDs in the application.

## 5. Status lifecycle

### Document processing

`uploaded -> queued -> processing -> processed` or `failed`.

### Extraction review

`extracted`, `needs_review`, `verified`, `failed`.

### Transaction link

`suggested -> pending_review -> confirmed` or `rejected`.

### Payment match

`pending_review -> confirmed` or `rejected`; unmatched payments may remain `unmatched` until new data or a later reconciliation run.

Do not treat a high confidence score as a human approval unless the team explicitly implements an exact-reference auto-confirm rule and documents it. For the demo scenario, the exact invoice-reference payment can be marked confirmed by the configured deterministic rule; the unclear-reference payment must remain pending.

## 6. Balance calculation definitions

For a given invoice:

- `confirmed_paid` = sum of `allocated_amount` for matches with `match_status = confirmed`.
- `pending_payment` = sum of `allocated_amount` for matches with `match_status = pending_review`.
- `confirmed_outstanding` = invoice payable total minus `confirmed_paid`.
- `projected_outstanding_if_pending_approved` = invoice payable total minus `confirmed_paid` minus `pending_payment`.

The projected amount is informational and must never be labelled confirmed outstanding. Validate that the calculation cannot become negative in the MVP; flag over-allocation instead.

## 7. Source evidence requirements

Every important extracted value or match should be traceable to:

- `document_id`;
- original filename;
- page number or statement row where available;
- field name or matched reference;
- extracted text snippet or source locator where available.

A link to a source record is preferable to copying long document text into the UI. Keep original files unchanged.\newpage

# LedgerLens - API Contract

This is the shared contract between the React frontend and the Python FastAPI backend. Keep route names, request fields and response shapes stable. Any agreed changes must be reflected in this document and the frontend TypeScript types.

## 1. General conventions

- Base path: `/api/v1`
- Backend: Python FastAPI
- Content type: JSON unless an endpoint says multipart or returns a file.
- IDs: UUID strings.
- Dates: `YYYY-MM-DD`.
- Timestamps: ISO 8601 with timezone where available.
- Money: decimal values represented as JSON numbers in API responses and persisted as PostgreSQL `NUMERIC(14,2)`. Do not use JavaScript floating-point arithmetic for financial calculations; display values received from the backend and avoid client-side recomputation.
- Currency: three-letter code, e.g. `INR`.

## 2. Common error response

Use meaningful HTTP status codes and this response shape:

```json
{
  "error": {
    "code": "DOCUMENT_NOT_FOUND",
    "message": "The requested document was not found.",
    "details": null
  }
}
```

Suggested codes include `VALIDATION_ERROR`, `UNSUPPORTED_FILE_TYPE`, `FILE_TOO_LARGE`, `DOCUMENT_NOT_FOUND`, `RECORD_NOT_FOUND`, `MATCH_NOT_FOUND`, `INVALID_MATCH_STATE`, `ALLOCATION_LIMIT_EXCEEDED`, `PROCESSING_FAILED`, `DATABASE_ERROR`, and `INTERNAL_ERROR`.

Do not return stack traces, API keys, filesystem paths or database credentials to the client.

## 3. Health

### `GET /health`

Full path: `/api/v1/health`

Response `200`:

```json
{
  "status": "healthy",
  "application": "LedgerLens"
}
```

This endpoint confirms the API process is running. A separate readiness check may verify database availability if needed.

## 4. Documents

### 4.1 Upload document

`POST /api/v1/documents/upload`

Request: `multipart/form-data`

| Field | Type | Required | Notes |
|---|---|---:|---|
| `file` | File | Yes | PDF, PNG or JPEG for initial MVP |
| `document_type` | String | No | Optional hint: `purchase_order`, `invoice`, `grn`, `bank_statement`, `delivery_note`, `payment_receipt`, `contract`, `other` |

Response `201`:

```json
{
  "document_id": "<uuid>",
  "file_name": "invoice_1042.pdf",
  "document_type": "invoice",
  "processing_status": "uploaded",
  "uploaded_at": "2026-12-01T10:30:00+05:30"
}
```

### 4.2 List documents

`GET /api/v1/documents`

Optional query parameters: `document_type`, `processing_status`, `limit`, `offset`.

Response `200`:

```json
{
  "documents": [
    {
      "id": "<uuid>",
      "file_name": "invoice_1042.pdf",
      "document_type": "invoice",
      "processing_status": "processed",
      "uploaded_at": "2026-12-01T10:30:00+05:30"
    }
  ],
  "total": 1
}
```

### 4.3 Get document details

`GET /api/v1/documents/{document_id}`

Returns metadata, processing state and linked financial record IDs.

Response `200`:

```json
{
  "id": "<uuid>",
  "file_name": "invoice_1042.pdf",
  "document_type": "invoice",
  "mime_type": "application/pdf",
  "file_size_bytes": 245120,
  "processing_status": "processed",
  "record_ids": ["<uuid>"],
  "error_message": null
}
```

### 4.4 Retrieve original file

`GET /api/v1/documents/{document_id}/file`

Returns the original file with an appropriate content type and safe filename. Do not return a server storage path.

### 4.5 Start processing

`POST /api/v1/documents/{document_id}/process`

Response `202`:

```json
{
  "document_id": "<uuid>",
  "processing_status": "queued",
  "message": "Document processing has been queued."
}
```

For the MVP, FastAPI background tasks may be used for processing that fits the event's workload. If processing is synchronous in an initial prototype, keep the response contract/status semantics consistent and document the behaviour.

### 4.6 Get extraction result

`GET /api/v1/documents/{document_id}/extraction`

Response `200`:

```json
{
  "document_id": "<uuid>",
  "document_type": "invoice",
  "extraction_status": "extracted",
  "extracted_fields": {
    "invoice_number": "INV-1042",
    "buyer_name": "ABC Manufacturing Pvt Ltd",
    "seller_name": "XYZ Components Pvt Ltd",
    "amount": 100000.00,
    "currency": "INR",
    "invoice_date": "2026-12-01",
    "due_date": "2026-12-31"
  },
  "source_evidence": [
    {
      "field": "invoice_number",
      "page": 1,
      "text": "Invoice No: INV-1042"
    }
  ]
}
```

A field may be `null` when unreadable or absent. Never fill a missing field with a guessed value.

## 5. Financial records

### 5.1 List records

`GET /api/v1/records`

Optional query parameters: `record_type`, `party_name`, `document_id`, `limit`, `offset`.

Response `200`:

```json
{
  "records": [
    {
      "id": "<uuid>",
      "document_id": "<uuid>",
      "record_type": "invoice",
      "record_number": "INV-1042",
      "party_name": "ABC Manufacturing Pvt Ltd",
      "total_amount": 100000.00,
      "currency": "INR",
      "issue_date": "2026-12-01",
      "extraction_status": "extracted"
    }
  ],
  "total": 1
}
```

### 5.2 Get record

`GET /api/v1/records/{record_id}`

Returns normalized fields, source document metadata, relevant links and extraction status.

## 6. Record links

### 6.1 List link suggestions

`GET /api/v1/links/suggestions`

Optional query parameters: `record_id`, `relationship_type`, `status`.

Response `200`:

```json
{
  "links": [
    {
      "id": "<uuid>",
      "source_record_id": "<uuid>",
      "target_record_id": "<uuid>",
      "relationship_type": "po_to_invoice",
      "confidence_score": 0.94,
      "status": "suggested",
      "match_reasons": ["PO number referenced on invoice", "Buyer and seller names agree"]
    }
  ]
}
```

### 6.2 Review a link

`PATCH /api/v1/links/{link_id}`

Request:

```json
{
  "status": "confirmed",
  "notes": "PO reference and parties checked against source files."
}
```

Allowed new status: `confirmed` or `rejected`.

Response `200` returns the updated link.

## 7. Payment reconciliation

### 7.1 Run reconciliation

`POST /api/v1/reconciliation/run`

Request:

```json
{
  "invoice_ids": ["<invoice-record-uuid>"],
  "payment_ids": ["<bank-transaction-uuid>"]
}
```

Both fields may be omitted or set to `null` to mean all eligible records in the current demo dataset. An explicitly empty array means no records for that filter; document this consistently in implementation. The endpoint must be safe to run more than once and must not create duplicate allocations.

Response `200`:

```json
{
  "status": "completed",
  "matches_created": 1,
  "matches_updated": 1,
  "unmatched_payments": 0
}
```

### 7.2 List payment matches

`GET /api/v1/reconciliation/matches`

Optional query parameters: `status`, `invoice_record_id`, `payment_id`, `limit`, `offset`.

Response `200`:

```json
{
  "matches": [
    {
      "id": "<uuid>",
      "payment_id": "<uuid>",
      "invoice_record_id": "<uuid>",
      "allocated_amount": 30000.00,
      "currency": "INR",
      "confidence_score": 0.99,
      "match_status": "confirmed",
      "match_reasons": ["Exact invoice number found in bank reference"]
    }
  ],
  "total": 1
}
```

### 7.3 Invoice reconciliation summary

`GET /api/v1/reconciliation/invoices/{invoice_record_id}`

Response `200`:

```json
{
  "invoice_record_id": "<uuid>",
  "invoice_number": "INV-1042",
  "invoice_amount": 100000.00,
  "confirmed_paid": 30000.00,
  "pending_payment": 20000.00,
  "confirmed_outstanding": 70000.00,
  "projected_outstanding_if_pending_approved": 50000.00,
  "currency": "INR"
}
```

The projected value is informational. It must not be labelled confirmed outstanding.

## 8. Human verification

### 8.1 Approve match

`POST /api/v1/verification/{match_id}/approve`

Request:

```json
{
  "notes": "Verified against bank statement."
}
```

Response `200`:

```json
{
  "match_id": "<uuid>",
  "match_status": "confirmed",
  "invoice_record_id": "<uuid>",
  "updated_confirmed_outstanding": 50000.00,
  "currency": "INR"
}
```

### 8.2 Reject match

`POST /api/v1/verification/{match_id}/reject`

Request:

```json
{
  "notes": "Reference does not support this invoice."
}
```

Response `200` returns the updated `rejected` status and unchanged invoice balance summary.

Approval/rejection must be transactional: validate state and allocation, update the match, append a verification event and make the updated balance available. Repeating an identical approval must not create an additional allocation.

## 9. Discrepancies

### 9.1 List discrepancies

`GET /api/v1/discrepancies`

Optional query parameters: `status`, `severity`, `discrepancy_type`, `limit`, `offset`.

Response `200`:

```json
{
  "discrepancies": [
    {
      "id": "<uuid>",
      "discrepancy_type": "ambiguous_relationship",
      "description": "Payment reference does not identify an invoice.",
      "severity": "medium",
      "status": "open",
      "related_payment_id": "<uuid>"
    }
  ],
  "total": 1
}
```

### 9.2 Get discrepancy details

`GET /api/v1/discrepancies/{discrepancy_id}`

Returns the description, status, related records/payments and source documents.

## 10. Dashboard

### `GET /api/v1/dashboard/summary`

Response `200`:

```json
{
  "total_invoiced": 100000.00,
  "total_confirmed_paid": 30000.00,
  "total_confirmed_outstanding": 70000.00,
  "pending_review_amount": 20000.00,
  "open_discrepancies": 1,
  "currency": "INR"
}
```

These are example values for the focal invoice/demo dataset, not hardcoded values. If the dashboard aggregates multiple currencies, do not add unlike currencies together; group by currency or define a conversion policy outside the MVP.

## 11. Transaction timeline

### `GET /api/v1/transactions/{invoice_record_id}/timeline`

Response `200`:

```json
{
  "invoice_record_id": "<uuid>",
  "invoice_number": "INV-1042",
  "events": [
    {
      "event_type": "purchase_order_created",
      "event_date": "2026-11-28",
      "description": "Purchase order PO-2026-041 created.",
      "source_document_id": "<uuid>"
    },
    {
      "event_type": "invoice_created",
      "event_date": "2026-12-01",
      "description": "Invoice INV-1042 issued.",
      "source_document_id": "<uuid>"
    },
    {
      "event_type": "payment_received",
      "event_date": "2026-12-03",
      "description": "INR 30,000 payment confirmed.",
      "source_document_id": "<uuid>"
    }
  ]
}
```

Events should be ordered by event date. Where possible, each event points to a source document.

## 12. PDF report

### `GET /api/v1/reports/invoices/{invoice_record_id}/pdf`

Returns `application/pdf` as a downloadable file. The report should include invoice details, linked PO/GRN/delivery records, confirmed payments, pending/rejected matches, outstanding balance, discrepancies and supporting source-document references. It must distinguish verified/confirmed information from pending or unverified suggestions and must not describe itself as legally certified proof.

## 13. CORS and local development

Allow the configured frontend origin, normally `http://localhost:5173`, through backend settings. Do not use permissive wildcard CORS in a deployed environment unless there is an explicit reason.

FastAPI Swagger UI should be available at `/docs` during development.

## 14. Frontend provider contract

The frontend must use a shared provider abstraction so mock mode and API mode expose the same operations and TypeScript response types. The feature flag is described in `IMPLEMENTATION_PLAN.md`:

- `VITE_DATA_MODE=mock`: use local mock provider.
- `VITE_DATA_MODE=api`: use the FastAPI provider.

No page component should know which provider is active. All pages call the shared provider interface.\newpage

# LedgerLens - Data Preparation Plan

This guide explains how to prepare a small, consistent financial-document dataset that every team member can use for implementation, testing and the final demonstration. The goal is to avoid conflicting document values and make the data usable by OCR, extraction, matching, backend, frontend, reporting and QA work.

## 1. Data preparation objective

Prepare one fictional B2B transaction journey with source documents, a single source-of-truth register, expected extraction outputs and test cases.

The dataset must demonstrate:

1. A PO linked to an invoice.
2. A GRN supporting the delivery.
3. One payment with a clear invoice reference.
4. One payment with an unclear reference that requires human verification.
5. Outstanding balance before and after approval.
6. Source evidence for every important result.

Use fictional businesses and synthetic bank references only. Do not use real customer documents, bank statements, GSTINs, account numbers or personal details.

## 2. Dataset folder structure

Use this structure in the repository:

```text
sample_data/
+-- README.md
+-- source_documents/
|   +-- purchase_orders/
|   +-- grns/
|   +-- invoices/
|   +-- bank_statements/
|   +-- delivery_records/
+-- expected_outputs/
|   +-- source_truth.json
|   +-- expected_extraction.json
|   +-- expected_reconciliation.json
+-- templates/
    +-- document_manifest.csv
    +-- bank_transactions.csv
    +-- reconciliation_test_cases.csv
```

The starter pack includes the templates and initial expected values. Add the generated PDFs/images under `source_documents/`.

## 3. Single source of truth

Before creating any document, agree on the facts below. The source documents, CSV files, expected extraction JSON, mock frontend and backend fixtures must all use these values.

### 3.1 Fictional parties

| Role | Name | Notes |
|---|---|---|
| Buyer | ABC Manufacturing Pvt Ltd | Fictional buyer/customer |
| Seller | XYZ Components Pvt Ltd | Fictional seller/supplier |

Do not add real contact details, bank accounts, tax IDs or addresses. If a document needs an address, use a clearly fictional address such as `Demo Industrial Estate, Mysuru, Karnataka` and label the dataset as synthetic.

### 3.2 Focal transaction

| Document/record | Identifier | Date | Key facts |
|---|---|---|---|
| Purchase Order | PO-2026-041 | 2026-11-28 | Buyer ABC orders 100 Industrial Control Modules from XYZ at INR 1,000 each; total INR 100,000 |
| Goods Receipt Note | GRN-2026-088 | 2026-11-30 | 100 units received and accepted; references PO-2026-041 |
| Invoice | INV-1042 | 2026-12-01 | Seller XYZ invoices buyer ABC for 100 units; total payable INR 100,000; references PO-2026-041 |
| Bank payment 1 | UTR-DEMO-AX9-001 | 2026-12-03 | INR 30,000 incoming credit; reference includes `INV-1042 PART PAYMENT`; clear match |
| Bank payment 2 | UTR-DEMO-AX9-002 | 2026-12-05 | INR 20,000 incoming credit; reference `SETTLEMENT BATCH 7781`; payer name is ABC MFG but invoice reference is absent; candidate requires review |

Product/line item for PO, GRN and invoice:

- Description: `Industrial Control Module`
- Quantity: `100`
- Unit price: `INR 1,000.00`
- Line total: `INR 100,000.00`
- Currency: `INR`

For this demo, use the total payable amount as INR 100,000 in each source record. Do not introduce tax calculations or additional charges unless the entire source-of-truth register, extracted outputs and expected calculations are updated together.

### 3.3 Expected reconciliation result for INV-1042

Before the second payment is approved:

| Measure | Amount |
|---|---:|
| Invoice amount | INR 100,000 |
| Confirmed payment 1 | INR 30,000 |
| Pending payment 2 | INR 20,000 |
| Confirmed paid | INR 30,000 |
| Confirmed outstanding | INR 70,000 |
| Projected outstanding if pending payment is approved | INR 50,000 |

After approving payment 2:

| Measure | Amount |
|---|---:|
| Invoice amount | INR 100,000 |
| Confirmed payments | INR 50,000 |
| Pending payment | INR 0 |
| Confirmed outstanding | INR 50,000 |

After rejecting payment 2, confirmed outstanding remains INR 70,000.

Important: The unclear payment may be shown as a candidate for INV-1042, but it must remain `pending_review` until a person approves it. Its amount must not be counted as confirmed paid before approval.

## 4. Source documents to create

Prepare the following fictional files. PDF is preferred for business documents; the bank statement can be a simple table in PDF. At least one scanned/image-style document is useful for exercising OCR, but keep a clean digital-text version for predictable testing.

| File name | Document | Required content |
|---|---|---|
| `PO-2026-041.pdf` | Purchase order | PO number/date, buyer, seller, item, quantity, unit price, total and terms |
| `GRN-2026-088.pdf` | Goods receipt note | GRN number/date, PO reference, item, received quantity, accepted quantity and receiving party |
| `INV-1042.pdf` | Invoice | Invoice number/date, due date, PO reference, buyer, seller, line item and total payable |
| `BANK-STATEMENT-2026-12.pdf` | Bank statement | Account-holder name as fictional seller, statement period and both incoming payment rows with date, amount, reference and synthetic UTR |

Optional additional document:

| File name | Document | Use |
|---|---|---|
| `DELIVERY-DN-2026-088.pdf` | Delivery note | Additional source record linking the delivery to the PO/GRN/invoice |

The MVP does not need all optional documents to be processed if time is limited. The PO, invoice, GRN and bank statement are the priority set.

## 5. How to create consistent source documents

1. Start from `expected_outputs/source_truth.json` and the tables in this guide.
2. Use a single document template/style for each type so the values are easy to locate.
3. Use the exact IDs, names, dates, quantities and amounts in every related document.
4. Put references visibly on the documents: invoice should reference PO-2026-041; GRN should reference PO-2026-041.
5. The bank statement must contain both transactions as separate rows.
6. Include a page number or statement row location where possible.
7. Save files using the exact filenames listed above.
8. Add each file to `document_manifest.csv` with its document type and related business identifiers.
9. Do not write the expected extraction answer onto the source document as a hidden annotation or metadata field.
10. Mark the dataset itself as fictional/synthetic in a cover note or README where appropriate.

## 6. Digital and scanned document variants

For OCR testing, prepare two variants of one or two documents:

- **Digital PDF:** selectable text; useful for direct PDF text extraction.
- **Scanned-style PDF/image:** rasterised page; useful for OCR testing.

Both variants must contain exactly the same business facts. Give variants distinct filenames and mark them as alternate test inputs in the manifest. Do not upload both variants in the main end-to-end demo at the same time, or the same invoice/payment could be duplicated.

Suggested test variants:

- `INV-1042-digital.pdf`
- `INV-1042-scan.png`

The main demo should use only one variant of each logical document.

## 7. Expected outputs and ground truth

Keep expected extraction values separate from source documents. They are the test oracle used to check OCR/AI output; they must not be supplied to the extraction model as if they were source evidence.

For each document, record:

- expected document type;
- expected document number;
- party names;
- dates;
- currency and amount;
- line items where applicable;
- referenced related document IDs;
- source page/row for important fields;
- fields that are intentionally absent or ambiguous.

`expected_extraction.json` should describe the expected normalized output. `expected_reconciliation.json` should describe expected matches and balances before/after human review.

## 8. Bank transaction preparation rules

The statement should have two separate incoming credit rows:

| Field | Payment 1 | Payment 2 |
|---|---|---|
| Transaction ID | UTR-DEMO-AX9-001 | UTR-DEMO-AX9-002 |
| Date | 2026-12-03 | 2026-12-05 |
| Amount | INR 30,000 | INR 20,000 |
| Direction | Credit | Credit |
| Sender | ABC Manufacturing Pvt Ltd | ABC MFG |
| Receiver | XYZ Components Pvt Ltd | XYZ Components |
| Reference | INV-1042 PART PAYMENT | SETTLEMENT BATCH 7781 |
| Expected state | Confirmed exact-reference match | Candidate; human review required |

Do not add minus signs to credit amounts if the schema stores a positive amount plus a separate direction field. Make sure the statement perspective is clear: the statement is for the seller's account, so the incoming customer payments appear as credits.

## 9. Reconciliation and QA test cases

Prepare at least the following cases:

| Test ID | Scenario | Input variation | Expected result |
|---|---|---|---|
| TC-01 | Exact invoice reference | Payment 1 reference contains INV-1042 | Match confirmed by configured exact-reference rule; INR 30,000 counted |
| TC-02 | Unclear reference | Payment 2 has payer name but no invoice number | Candidate is pending review; INR 20,000 not counted as confirmed |
| TC-03 | Approve pending payment | Approve TC-02 match | Confirmed paid becomes INR 50,000; outstanding becomes INR 50,000 |
| TC-04 | Reject pending payment | Reject TC-02 match | Confirmed outstanding remains INR 70,000 |
| TC-05 | Duplicate document upload | Upload same statement/file twice | Duplicate warning/checksum prevents duplicate imported transactions |
| TC-06 | Duplicate transaction reference | Repeat UTR-DEMO-AX9-001 in a second import | Must not double-count the same bank transaction |
| TC-07 | Over-allocation | Attempt to allocate more than payment amount | Request is rejected; no balance changes |
| TC-08 | Invoice overpayment | Attempt confirmed allocations above invoice payable total | Request is rejected or flagged; no negative confirmed outstanding |
| TC-09 | Missing PO | Remove or omit PO source document | Invoice remains usable but PO relationship is absent/flagged; no invented link |
| TC-10 | Amount mismatch | Change invoice total in a test copy | Discrepancy is flagged; do not alter the main demo source document |
| TC-11 | OCR unreadable field | Blur/omit an optional field in a test copy | Field remains null/needs review; no invented value |
| TC-12 | Reconciliation rerun | Run matching twice on same dataset | No duplicate matches or payment allocations |

Use separate test copies/fixtures for altered documents. Never mutate the canonical main demo source files.

## 10. Responsibilities and shared usage

The member preparing the dataset should publish these items early:

1. `source_truth.json` - canonical facts.
2. Source documents - actual PDFs/images.
3. `document_manifest.csv` - filenames, types and identifiers.
4. `expected_extraction.json` - ground-truth extraction values.
5. `expected_reconciliation.json` - expected match statuses and balances.
6. `reconciliation_test_cases.csv` - scenarios and expected outcomes.

Every teammate uses them as follows:

- Document AI/reconciliation work: source documents + expected extraction + test cases.
- Backend/database work: source truth + manifest + expected reconciliation.
- Frontend work: same expected data mirrored in mock provider fixtures.
- Reporting/QA work: source documents + manifest + expected reconciliation + test cases.

The frontend mock data should be generated from the same canonical values, not independently retyped with different amounts or dates.

## 11. Dataset reset and versioning

- Assign a dataset ID, for example `LL-DEMO-001`.
- Keep the canonical files in Git because they are synthetic.
- Do not overwrite canonical inputs when testing an edge case; create a clearly named copy under a test-case folder.
- If a source value changes, update `source_truth.json`, source documents, expected outputs, manifest and mock data together in one reviewed change.
- Add a short `CHANGELOG.md` entry explaining the dataset revision.
- Provide a reset script or documented database reset procedure so the main scenario can be demonstrated repeatedly.

## 12. Final data readiness checklist

- [ ] Fictional buyer and seller names are consistent.
- [ ] PO, GRN and invoice reference each other correctly.
- [ ] Quantity, unit price and totals agree.
- [ ] Both bank rows are incoming credits from the seller's statement perspective.
- [ ] Payment 1 has a clear invoice reference.
- [ ] Payment 2 has an unclear reference and stays pending.
- [ ] Expected balances are written down and checked.
- [ ] Source documents are separate from expected-output JSON.
- [ ] Manifest lists every file and its logical role.
- [ ] Test cases cover approval, rejection, duplicates and over-allocation.
- [ ] All four members use the same dataset version.