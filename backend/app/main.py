"""
main.py — FastAPI application entry point.

Startup:
  1. Create PostgreSQL tables
  2. Verify Qdrant connectivity
  3. Register all routers
"""
import logging

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import create_all_tables
from app.routers import sources, chats, messages
from app.routers import telegram as telegram_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ───────────────────────────────────────────────────────────────
    logger.info("Starting %s v%s", settings.APP_NAME, settings.APP_VERSION)

    # Create DB tables (idempotent)
    await create_all_tables()
    logger.info("PostgreSQL tables ready.")

    # Verify Qdrant is reachable
    try:
        from app.services.vector_store.qdrant_service import get_qdrant_client
        client = get_qdrant_client()
        info = await client.get_collections()
        logger.info("Qdrant connected — %d collections found.", len(info.collections))
    except Exception as exc:
        logger.warning("Qdrant not reachable at startup: %s", exc)

    yield

    # ── Shutdown ──────────────────────────────────────────────────────────────
    logger.info("Shutting down %s.", settings.APP_NAME)


# ── Application factory ───────────────────────────────────────────────────────

def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "Multi-source RAG chatbot platform. "
            "Each source gets an isolated Qdrant namespace and chat session."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # ── Middleware ─────────────────────────────────────────────────────────────
    # When ALLOWED_ORIGINS contains "*" the CORS spec forbids allow_credentials=True.
    _wildcard = settings.ALLOWED_ORIGINS == ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=not _wildcard,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Routers ────────────────────────────────────────────────────────────────
    API_PREFIX = "/api/v1"
    app.include_router(sources.router, prefix=API_PREFIX)
    app.include_router(chats.router, prefix=API_PREFIX)
    app.include_router(messages.router, prefix=API_PREFIX)
    app.include_router(telegram_router.router, prefix=API_PREFIX)

    # ── Health check ───────────────────────────────────────────────────────────
    @app.get("/health", tags=["Health"])
    async def health():
        return {"status": "ok", "version": settings.APP_VERSION}

    return app


app = create_app()
