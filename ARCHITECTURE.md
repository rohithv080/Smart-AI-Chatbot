# Smart AI Chatbot — Multi-Source RAG Platform

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                          USER INTERFACE                         │
│                     Next.js  (App Router)                        │
│   /upload   →   /sources   →   /chat/[chat_id]                  │
└─────────────────────────┬───────────────────────────────────────┘
                          │ REST / SSE
┌─────────────────────────▼───────────────────────────────────────┐
│                      FastAPI BACKEND                             │
│                                                                  │
│  ┌──────────┐  ┌───────────┐  ┌──────────────┐  ┌──────────┐   │
│  │ /sources │  │ /chats    │  │ /messages    │  │ /health  │   │
│  └────┬─────┘  └─────┬─────┘  └──────┬───────┘  └──────────┘   │
│       │              │               │                           │
│  ┌────▼─────────────────────────────▼───────────────────────┐   │
│  │                  SERVICE LAYER                            │   │
│  │  IngestionService │ ChunkingService │ EmbeddingService    │   │
│  │  QdrantService    │ ChatService     │ TextCleaner         │   │
│  └────────────────────────────────────────────────────────── ┘   │
└──────────┬───────────────┬──────────────────┬───────────────────┘
           │               │                  │
┌──────────▼───┐  ┌────────▼───────┐  ┌──────▼──────────────┐
│  PostgreSQL  │  │     Qdrant     │  │       Redis          │
│              │  │                │  │  (Response Cache)    │
│  users       │  │  collection:   │  │                      │
│  sources     │  │  src_{id}      │  │  chat:{id}:history   │
│  chats       │  │  (isolated)    │  │                      │
│  messages    │  │                │  │                      │
└──────────────┘  └────────────────┘  └──────────────────────┘
```

## Isolation Guarantee

Every source gets:
- A unique `source_id` (UUID)
- A dedicated Qdrant collection named `src_{source_id}`
- Chat sessions are linked 1:1 to a source_id
- The retriever is instantiated with ONLY that collection
- Deleting a source triggers deletion of its Qdrant collection

## RAG Pipeline

```
Input (PDF / URL / Text)
    │
    ▼
ContentExtractor
    ├── PDF   → PyMuPDF page-by-page text + pdfplumber for tables
    ├── URL   → Playwright render → readability-lxml → BS4 clean
    └── Text  → Raw passthrough
    │
    ▼
TextCleaner
    └── Strip HTML, navigation, ads, headers, footers
        Normalize whitespace, unicode, encoding
    │
    ▼
SemanticChunker
    └── 600-token target, 75-token overlap (tiktoken)
        Metadata: source_id, chunk_index, page/url
    │
    ▼
EmbeddingService
    └── OpenAI text-embedding-3-large  (default)
        OR  BAAI/bge-large-en-v1.5     (OSS fallback)
    │
    ▼
QdrantService
    └── Upsert to collection: src_{source_id}
        Payload: {source_id, chunk_index, text, page, url}
    │
    ▼
  [STORED — ready for retrieval]


Query Flow
    │
    ▼
Embed user question
    │
    ▼
QdrantService.search(collection=src_{source_id}, top_k=6)
    │
    ▼
Build prompt:
    SYSTEM: "Answer ONLY from context. If not found: 'I don't know...'"
    CONTEXT: <retrieved chunks>
    USER: <question>
    │
    ▼
OpenAI GPT-4o (or other LLM)
    │
    ▼
Stream response to client
```

## Database Schema

```sql
sources (id, user_id, name, type, status, created_at, deleted_at)
chats   (id, source_id, title, created_at)
messages(id, chat_id, role, content, retrieved_chunks, created_at)
```

## Security & Isolation Checklist

- [x] No global Qdrant collection
- [x] Collection name includes source_id — impossible to cross-query
- [x] Chat→source_id is validated server-side on every message
- [x] Deleted source → collection dropped immediately
- [x] LLM prompt contains ONLY retrieved chunks, never raw DB data
- [x] System prompt forbids prior knowledge
