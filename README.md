# Smart AI Chatbot â€” Multi-Source RAG Platform

> **Startup-grade, hallucination-free, per-source isolated chatbot platform.**  
> Upload a PDF, URL, or paste text â†’ get a chatbot that answers *only* from that document.  
> 100% free APIs: Groq (LLM) + HuggingFace Inference API (embeddings).

---

## Features

| Feature | Detail |
|---|---|
| **Isolated namespaces** | Every source gets its own Qdrant collection â€” zero cross-bleed between documents |
| **3-in-1 ingestion** | PDF (PyMuPDF), URL (httpx + Playwright + readability-lxml), Raw text |
| **JS site support** | Playwright headless Chromium auto-triggers for React/Vue/Angular SPAs; scrolls for lazy-loaded content |
| **Multi-page crawling** | BFS crawler â€” pick 1, 5, 10, 20, 50, or 100 pages per URL source |
| **Semantic chunking** | 800-token target, 100-token overlap, tiktoken-accurate |
| **Free embeddings** | HuggingFace Inference API â€” `sentence-transformers/all-MiniLM-L6-v2` (384 dims) |
| **Free LLM** | Groq API â€” `llama-3.3-70b-versatile` (free tier, fast) |
| **Conversation memory** | Last 6 messages used for retrieval context â€” follow-up questions work naturally |
| **Strict RAG** | LLM answers *only* from retrieved chunks; explicit refusal if nothing found |
| **SSE Streaming** | Server-Sent Events streaming with real-time token output |
| **Source citations** | Every answer shows retrieved chunks with page numbers and similarity scores |
| **CORS flexible** | Works from `localhost`, LAN IPs, and custom domains |

---

## How It Works (RAG Pipeline)

```
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ INGESTION â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚                                                   â”‚
â”‚  PDF / URL / Text                                 â”‚
â”‚       â”‚                                           â”‚
â”‚       â–¼                                           â”‚
â”‚  Extract text (PyMuPDF / Playwright+BS4)          â”‚
â”‚       â”‚                                           â”‚
â”‚       â–¼                                           â”‚
â”‚  Chunk into ~800-token pieces (tiktoken)          â”‚
â”‚       â”‚                                           â”‚
â”‚       â–¼                                           â”‚
â”‚  Embed â†’ 384-dim vectors (HF all-MiniLM-L6-v2)   â”‚
â”‚       â”‚                                           â”‚
â”‚       â–¼                                           â”‚
â”‚  Store in Qdrant collection src_{uuid}            â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜

â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ QUERY â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚                                                   â”‚
â”‚  User question + last 6 chat turns                â”‚
â”‚       â”‚                                           â”‚
â”‚       â–¼                                           â”‚
â”‚  Embed question â†’ 384-dim vector                  â”‚
â”‚       â”‚                                           â”‚
â”‚       â–¼                                           â”‚
â”‚  Cosine similarity search in src_{uuid}           â”‚
â”‚  top-8 chunks, score â‰¥ 0.05                       â”‚
â”‚       â”‚                                           â”‚
â”‚       â–¼                                           â”‚
â”‚  Inject chunks + history into LLM prompt          â”‚
â”‚       â”‚                                           â”‚
â”‚       â–¼                                           â”‚
â”‚  Groq llama-3.3-70b â†’ streamed answer             â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
```

---

## Quick Start (Docker)

```bash
# 1. Clone
git clone <repo-url>
cd "Smart Ai Chatbot"

# 2. Configure secrets
cp backend/.env.example backend/.env
# Edit backend/.env:
#   OPENAI_API_KEY=gsk_...        â† Groq key (free at console.groq.com)
#   HF_API_TOKEN=hf_...           â† HuggingFace token (free at huggingface.co/settings/tokens)

# 3. Start infrastructure
docker compose up postgres qdrant redis -d

# 4. Run backend
cd backend
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
uvicorn app.main:app --reload --port 8000

# 5. Run frontend
cd ../frontend
npm install
npm run dev
```

| Service | URL |
|---|---|
| Frontend (Next.js) | http://localhost:3000 |
| Backend (FastAPI) | http://localhost:8000 |
| API Docs (Swagger) | http://localhost:8000/docs |
| Qdrant Dashboard | http://localhost:6333/dashboard |

---

## Local Development

### Backend

```bash
cd backend

# Create virtual environment
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux

# Install dependencies
pip install -r requirements.txt

# Install Playwright browser (needed for JS-heavy sites)
playwright install chromium

# Configure environment
cp .env.example .env
# Set OPENAI_API_KEY (Groq), HF_API_TOKEN, DATABASE_URL

# Start infrastructure only
docker compose up postgres qdrant redis -d

# Run server (auto-reload)
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
# â†’ http://localhost:3000
```

---

## Environment Variables

### Required (`backend/.env`)

```env
# â”€â”€ LLM â€” Groq (free at console.groq.com) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
OPENAI_API_KEY=gsk_...
OPENAI_BASE_URL=https://api.groq.com/openai/v1
OPENAI_CHAT_MODEL=llama-3.3-70b-versatile
OPENAI_MAX_TOKENS=2048

# â”€â”€ Embeddings â€” HuggingFace Inference API (free at huggingface.co) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
EMBEDDING_PROVIDER=hf
HF_API_TOKEN=hf_...

# â”€â”€ Infrastructure â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/smart_chatbot
QDRANT_HOST=localhost
QDRANT_PORT=6333
REDIS_URL=redis://localhost:6379/0
```

### Optional

```env
# â”€â”€ CORS (default: localhost:3000 only) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
ALLOWED_ORIGINS=["*"]                    # or ["https://yourdomain.com"]

# â”€â”€ Retrieval tuning â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
RETRIEVER_TOP_K=8                        # chunks retrieved per query
RETRIEVER_SCORE_THRESHOLD=0.05           # min cosine similarity (0.0â€“1.0)
CHUNK_SIZE_TOKENS=800
CHUNK_OVERLAP_TOKENS=100

# â”€â”€ Qdrant Cloud (optional) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
QDRANT_API_KEY=...
QDRANT_HTTPS=true
```

### Embedding Providers

| Provider | Config | Speed | Cost | Dims |
|---|---|---|---|---|
| `hf` (default) | `HF_API_TOKEN=hf_...` | Fast (API) | Free | 384 |
| `bge` | *(no token needed)* | Slow (CPU) | Free | 384 |
| `openai` | `OPENAI_API_KEY=sk-...` | Fastest | Paid | 3072 |

> **Note:** Switching providers requires wiping all Qdrant collections (vector dimensions change).

---

## Project Structure

```
Smart Ai Chatbot/
â”œâ”€â”€ ARCHITECTURE.md              â† System design & RAG pipeline diagram
â”œâ”€â”€ docker-compose.yml           â† PostgreSQL + Qdrant + Redis
â”œâ”€â”€ backend/
â”‚   â”œâ”€â”€ app/
â”‚   â”‚   â”œâ”€â”€ main.py              â† FastAPI app factory + CORS + lifespan
â”‚   â”‚   â”œâ”€â”€ config.py            â† Pydantic-settings (all env vars)
â”‚   â”‚   â”œâ”€â”€ database.py          â† Async SQLAlchemy engine + session factory
â”‚   â”‚   â”œâ”€â”€ models/
â”‚   â”‚   â”‚   â”œâ”€â”€ source.py        â† Source ORM (type, status, qdrant_collection)
â”‚   â”‚   â”‚   â”œâ”€â”€ chat.py          â† Chat ORM (source_id FK â€” immutable)
â”‚   â”‚   â”‚   â””â”€â”€ message.py       â† Message ORM (role, content, retrieved_chunks)
â”‚   â”‚   â”œâ”€â”€ schemas/             â† Pydantic request/response schemas
â”‚   â”‚   â”œâ”€â”€ routers/
â”‚   â”‚   â”‚   â”œâ”€â”€ sources.py       â† POST /pdf, /url (+ max_pages), /text; GET/DELETE
â”‚   â”‚   â”‚   â”œâ”€â”€ chats.py         â† CRUD /chats
â”‚   â”‚   â”‚   â””â”€â”€ messages.py      â† POST /messages + /stream (SSE)
â”‚   â”‚   â”œâ”€â”€ services/
â”‚   â”‚   â”‚   â”œâ”€â”€ ingestion/
â”‚   â”‚   â”‚   â”‚   â”œâ”€â”€ __init__.py  â† ingest() orchestrator (accepts max_pages)
â”‚   â”‚   â”‚   â”‚   â”œâ”€â”€ pipeline.py  â† 5-stage pipeline: extractâ†’chunkâ†’embedâ†’store
â”‚   â”‚   â”‚   â”‚   â”œâ”€â”€ pdf_processor.py  â† PyMuPDF page-by-page extraction
â”‚   â”‚   â”‚   â”‚   â””â”€â”€ url_scraper.py    â† 3-tier: httpx â†’ Playwright â†’ broad BS4
â”‚   â”‚   â”‚   â”‚                           BFS multi-page crawler (scrape_url_crawl)
â”‚   â”‚   â”‚   â”œâ”€â”€ chunking/
â”‚   â”‚   â”‚   â”‚   â””â”€â”€ chunker.py   â† Sentence-aware tiktoken chunker
â”‚   â”‚   â”‚   â”œâ”€â”€ embedding/
â”‚   â”‚   â”‚   â”‚   â””â”€â”€ embedder.py  â† HF API / BGE local / OpenAI â€” unified interface
â”‚   â”‚   â”‚   â”œâ”€â”€ vector_store/
â”‚   â”‚   â”‚   â”‚   â””â”€â”€ qdrant_service.py  â† Per-source isolated collection CRUD + search
â”‚   â”‚   â”‚   â””â”€â”€ chat/
â”‚   â”‚   â”‚       â””â”€â”€ chat_service.py    â† RAG pipeline: historyâ†’embedâ†’retrieveâ†’LLM
â”‚   â”‚   â””â”€â”€ utils/
â”‚   â”‚       â””â”€â”€ text_cleaner.py  â† Deterministic text normalisation
â”‚   â”œâ”€â”€ tests/
â”‚   â”‚   â”œâ”€â”€ test_chunker.py      â† Chunk size, overlap, metadata
â”‚   â”‚   â”œâ”€â”€ test_text_cleaner.py â† Boilerplate removal, unicode
â”‚   â”‚   â””â”€â”€ test_isolation.py    â† CRITICAL â€” isolation guarantees
â”‚   â”œâ”€â”€ requirements.txt
â”‚   â”œâ”€â”€ pyproject.toml
â”‚   â””â”€â”€ Dockerfile
â””â”€â”€ frontend/
    â”œâ”€â”€ app/
    â”‚   â”œâ”€â”€ layout.tsx           â† Root layout (Tailwind dark theme)
    â”‚   â”œâ”€â”€ page.tsx             â† Landing / upload page
    â”‚   â””â”€â”€ chat/[chat_id]/
    â”‚       â””â”€â”€ page.tsx         â† Per-chat session page
    â”œâ”€â”€ components/
    â”‚   â”œâ”€â”€ SourceUploader.tsx   â† PDF drop-zone / URL (+ page count picker) / text
    â”‚   â”œâ”€â”€ ChatInterface.tsx    â† SSE streaming chat UI with citations
    â”‚   â”œâ”€â”€ MessageBubble.tsx    â† Markdown renderer + chunk citation cards
    â”‚   â””â”€â”€ Sidebar.tsx          â† Source + chat navigation with error retry
    â”œâ”€â”€ lib/
    â”‚   â”œâ”€â”€ api.ts               â† Typed FastAPI client (all endpoints)
    â”‚   â”œâ”€â”€ types.ts             â† Shared TypeScript types
    â”‚   â””â”€â”€ utils.ts             â† cn(), formatDate(), pollUntil()
    â””â”€â”€ Dockerfile
```

---

## API Reference

### Sources

| Method | Path | Body | Description |
|---|---|---|---|
| `POST` | `/api/v1/sources/pdf` | multipart: `file`, `name?` | Upload PDF |
| `POST` | `/api/v1/sources/url` | form: `url`, `name?`, `max_pages=1` | Ingest URL (1â€“100 pages) |
| `POST` | `/api/v1/sources/text` | form: `content`, `name?` | Ingest raw text |
| `GET` | `/api/v1/sources/` | â€” | List all active sources |
| `GET` | `/api/v1/sources/{id}` | â€” | Get source + ingestion status |
| `DELETE` | `/api/v1/sources/{id}` | â€” | Delete source + Qdrant collection |

**Source status lifecycle:** `pending` â†’ `processing` â†’ `ready` | `failed`

### Chats

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/chats/` | Create chat for a source |
| `GET` | `/api/v1/chats/` | List chats (filter by `source_id`) |
| `GET` | `/api/v1/chats/{id}` | Get chat |
| `PATCH` | `/api/v1/chats/{id}/title` | Rename chat |
| `DELETE` | `/api/v1/chats/{id}` | Delete chat + messages |

### Messages

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/chats/{id}/messages` | Get message history |
| `POST` | `/api/v1/chats/{id}/messages` | Ask question (JSON response) |
| `POST` | `/api/v1/chats/{id}/messages/stream` | Ask question (SSE streaming) |

---

## Isolation Architecture

```
Source A (PDF)              Source B (URL)              Source C (Text)
     â”‚                           â”‚                           â”‚
     â–¼                           â–¼                           â–¼
Qdrant: src_{uuid-A}      Qdrant: src_{uuid-B}      Qdrant: src_{uuid-C}
     â”‚                           â”‚                           â”‚
     â””â”€â”€ Chat 1, Chat 2          â””â”€â”€ Chat 3, Chat 4          â””â”€â”€ Chat 5

Chat 1 query â†’ searches ONLY src_{uuid-A}
Chat 3 query â†’ searches ONLY src_{uuid-B}
No query can reach another source's collection.
```

**Enforcement layers:**
1. Qdrant collection name derived server-side from `source_id` â€” structural isolation
2. `chat.source_id` resolved from DB; never trusted from client
3. Extra Qdrant `source_id` metadata filter on every search â€” belt-and-suspenders
4. Deleting a source immediately destroys its Qdrant collection

---

## Web Scraping Tiers

The URL scraper automatically picks the right strategy:

| Tier | Trigger | Method |
|---|---|---|
| **1. httpx** | Always tried first | Fast static HTTP fetch |
| **2. Playwright** | Visible text < 800 chars OR SPA markers detected (`id="root"`, `__NEXT_DATA__`, `ng-version`, etc.) | Headless Chromium, scrolls to bottom, 2.5s JS hydration wait |
| **3. Broad extraction** | readability-lxml gives < 1500 chars | Scrapes all `<p>`, `<li>`, `<h1â€“h4>`, `<td>`, `<blockquote>` from full HTML |

Works with: Wikipedia, news sites, documentation, Next.js/React/Vue/Angular SPAs, e-commerce, etc.

---

## Running Tests

```bash
cd backend
pytest tests/ -v
```

| File | What it tests |
|---|---|
| `test_chunker.py` | Chunk size, overlap, metadata propagation |
| `test_text_cleaner.py` | Boilerplate removal, URL handling, unicode |
| `test_isolation.py` | **Critical** â€” isolation contract guarantees |

---

## Tech Stack

### Backend
| Package | Version | Purpose |
|---|---|---|
| FastAPI | 0.115.0 | REST API + SSE streaming |
| SQLAlchemy | 2.0.35 | Async ORM |
| asyncpg | 0.30.0 | PostgreSQL async driver |
| Qdrant client | 1.12.0 | Vector database |
| openai | 1.51.0 | Groq API (OpenAI-compatible) |
| huggingface_hub | latest | HF Inference API embeddings |
| sentence-transformers | 3.2.0 | Local BGE embedding fallback |
| PyMuPDF | 1.24.11 | PDF extraction |
| Playwright | 1.48.0 | JS-rendered site scraping |
| httpx | 0.27.2 | Async HTTP client |
| beautifulsoup4 | 4.12.3 | HTML parsing |
| readability-lxml | 0.8.1 | Reader-mode content extraction |
| tiktoken | 0.8.0 | Token-accurate chunking |

### Frontend
| Package | Version | Purpose |
|---|---|---|
| Next.js | 15.2.0 | React framework + routing |
| React | 19.0.0 | UI |
| Tailwind CSS | 3.4.x | Styling |
| react-markdown | 9.0.1 | Markdown rendering in chat |
| react-dropzone | 14.3.4 | Drag-and-drop PDF upload |
| swr | 2.2.5 | Data fetching + caching |

---

## Production Deployment

### Environment hardening

```env
DEBUG=false
ALLOWED_ORIGINS=["https://yourdomain.com"]
OPENAI_API_KEY=<from secrets manager>   # Groq key
HF_API_TOKEN=<from secrets manager>
DATABASE_URL=<managed postgres url>
QDRANT_HOST=<qdrant cloud host>
QDRANT_API_KEY=<qdrant cloud key>
QDRANT_HTTPS=true
```

### Recommended stack

- **Reverse proxy:** Nginx or Caddy (TLS termination)
- **Backend:** Gunicorn + Uvicorn workers (`gunicorn -k uvicorn.workers.UvicornWorker`)
- **DB:** Managed PostgreSQL (Supabase, Neon, AWS RDS)
- **Vectors:** Qdrant Cloud
- **Cache:** Managed Redis (Upstash, ElastiCache)
- **Frontend:** Vercel, Cloudflare Pages, or self-hosted Docker

---

## Security Notes

- All secrets via environment variables â€” never hardcoded
- Upload size limit: 50 MB (configurable via `MAX_UPLOAD_SIZE_MB`)
- URL validation: only `http://` and `https://` accepted
- Soft-delete: sources are marked `deleted_at`, not removed (audit trail preserved)
- Hard-delete: Qdrant collection destroyed immediately on source deletion
- CORS: set `ALLOWED_ORIGINS` to your domain in production (not `["*"]`)
- No auth layer in MVP â€” add JWT / OAuth2 before production use

