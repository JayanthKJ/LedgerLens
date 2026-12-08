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

**Final objective:** LedgerLens takes scattered financial documents, reconstructs their relationships, reconciles payments, explains outstanding amounts and provides traceable supporting records.
