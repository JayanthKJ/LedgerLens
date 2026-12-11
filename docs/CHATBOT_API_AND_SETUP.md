# LedgerLens AI Financial Assistant — Backend API & Setup Guide

## 1. Documented Repository Integration & Gap Notes

During repository inspection prior to chatbot implementation, the following architecture alignment points were verified:

1. **Authentication & Multi-Tenant Gap (`users` / `organizations`):**
   - `DATA_SCHEMA.md` v1.0-mvp explicitly marks authentication as outside MVP, and the initial schema (`20261210_0001_initial_schema.py`) has no `users`, `organizations`, or `documents.organization_id`.
   - **Compatible Implementation:** Added a nullable `organization_id` UUID column on `documents`, non-null `organization_id` / `user_id` scoping on all chatbot/RAG tables, and an HS256 `Authorization: Bearer <access_token>` verifier (`app.chatbot.security.auth`) that derives `(user_id, organization_id, role)` strictly from signed JWT claims without duplicating core auth tables. Set `CHAT_AUTH_SECRET` in production; single-tenant legacy rows (`organization_id IS NULL`) remain denied unless `CHAT_ALLOW_UNSCOPED_MVP_DOCUMENTS=true` is explicitly configured.

2. **Phase 2 Forecasting Engine Gap (`backend/app/services/forecasting/`):**
   - No Phase 2 forecasting package exists in this build.
   - **Compatible Implementation:** `app.chatbot.tools.forecasting_tools` exposes a pluggable `ForecastingProvider` adapter. Until Phase 2 forecasting is installed or registered, `get_collection_forecast` explicitly reports `available: false` and instructs Gemini never to fabricate predictions or treat historical delays as unconditional forecast probabilities.

3. **pgvector & Embedding Model Configuration:**
   - Added `pgvector>=0.3.6` to `backend/requirements.txt` and Alembic migration `20261211_0002_chatbot_rag_pgvector.py` (`CREATE EXTENSION IF NOT EXISTS vector`, `document_chunks` with HNSW cosine index `vector_cosine_ops`).
   - Uses `GEMINI_EMBEDDING_MODEL=gemini-embedding-001` with `output_dimensionality=768` (`GEMINI_EMBEDDING_DIMENSION=768`, compatible with pgvector `< 2000` dimension HNSW limits) and `GEMINI_CHAT_MODEL=gemini-3.5-flash-lite`, completely independent from document extraction's `GEMINI_MODEL=gemini-3.5-flash-lite`.

---

## 2. Environment Variables

Configure these in root `.env` (never commit `.env`):

```env
GEMINI_API_KEY=<your-google-ai-studio-key>
GEMINI_CHAT_MODEL=gemini-3.5-flash-lite
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
GEMINI_EMBEDDING_DIMENSION=768
GEMINI_TIMEOUT_SECONDS=30
CHAT_AUTH_SECRET=<strong-random-32+-byte-secret>
CHAT_ALLOW_UNSCOPED_MVP_DOCUMENTS=false
CHAT_RATE_LIMIT_REQUESTS=30
CHAT_RATE_LIMIT_WINDOW_SECONDS=60
RAG_CHUNK_SIZE_TOKENS=600
RAG_CHUNK_OVERLAP_TOKENS=80
RAG_TOP_K=5
RAG_MIN_RELEVANCE_SCORE=0.35
```

---

## 3. Running Migrations & Local Server

```powershell
# Install dependencies (from repository root)
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Apply PostgreSQL + pgvector migrations
Set-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade head

# Start FastAPI backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Swagger UI is available at `http://127.0.0.1:8000/docs`.

---

## 4. How Documents Enter the RAG Pipeline

1. **Primary Extraction First:** Documents continue flowing exclusively through `POST /api/v1/documents/upload` and `POST /api/v1/documents/{id}/process` (PyPDF / RapidOCR + Gemini extraction).
2. **Automatic & On-Demand Indexing:**
   - Upon completion (`processing_status = "processed"`), `try_auto_index_on_extraction` indexes documents that have an `organization_id` when Gemini credentials are configured.
   - Users/admins can also trigger `POST /api/v1/chat/knowledge/documents/{document_id}/index` (`{"force_reindex": false}`) or `POST /api/v1/chat/knowledge/reindex` cleanly.
   - `ingestion_service` splits extracted text by `--- Page N (...) ---` headers into configurable ~600-token chunks with ~80-token overlap, generates MRL vectors via `GeminiEmbeddingService`, and replaces rows atomically in `document_chunks` & `chat_document_index_states`.

---

## 5. Frozen Endpoint Reference (`/api/v1`)

All endpoints (except `/api/v1/chat/health`) require `Authorization: Bearer <access_token>`.

- `POST /api/v1/chat/conversations` — Create conversation
- `GET /api/v1/chat/conversations?limit=20&cursor=...` — Cursor-paginated list
- `GET /api/v1/chat/conversations/{conversation_id}` — Conversation metadata
- `PATCH /api/v1/chat/conversations/{conversation_id}` — Rename conversation
- `DELETE /api/v1/chat/conversations/{conversation_id}` — Soft delete
- `GET /api/v1/chat/conversations/{conversation_id}/messages?limit=50&cursor=...` — Message history with sources
- `POST /api/v1/chat/conversations/{conversation_id}/messages` — Synchronous RAG/tool-grounded reply
- `POST /api/v1/chat/conversations/{conversation_id}/messages/stream` — SSE stream (`message_start`, `text_delta`, `sources`, `message_complete`, `error`)
- `GET /api/v1/chat/messages/{message_id}/sources` — Message source citations
- `POST /api/v1/chat/messages/{message_id}/feedback` — Save `positive` / `negative` rating
- `POST /api/v1/chat/knowledge/documents/{document_id}/index` — Queue single-doc RAG indexing (`202`)
- `POST /api/v1/chat/knowledge/reindex` — Bulk reindex (`202`)
- `GET /api/v1/chat/knowledge/documents/{document_id}/status` — Indexing status
- `DELETE /api/v1/chat/knowledge/documents/{document_id}/index` — Delete chunks only
- `GET /api/v1/chat/health` — Chatbot DB, `vector` extension & Gemini config readiness
- `GET /api/v1/chat/knowledge/stats` — Organization-scoped chunk & index stats
- `GET /api/v1/chat/admin/metrics?from=YYYY-MM-DD&to=YYYY-MM-DD` — Usage & feedback metrics (`admin` role required)

---

## 6. Testing Gemini, RAG & Security

Run the isolated PostgreSQL (`pgserver` + pgvector) test suite (uses deterministic mocks, no live API calls required):

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -v
```
