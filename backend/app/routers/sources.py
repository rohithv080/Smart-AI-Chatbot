"""
routers/sources.py — Source management endpoints.

POST /sources/pdf    — Upload a PDF
POST /sources/url    — Provide a URL
POST /sources/text   — Paste raw text
GET  /sources        — List all sources
GET  /sources/{id}   — Get source status
DELETE /sources/{id} — Delete source + its Qdrant collection
"""
import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.config import get_settings
from app.database import get_db
from app.models.source import Source, SourceStatus, SourceType
from app.schemas.source import SourceRead
from app.services.ingestion.pipeline import run_ingestion_pipeline
from app.services.vector_store import qdrant_service

router = APIRouter(prefix="/sources", tags=["Sources"], redirect_slashes=False)
settings = get_settings()


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _get_source_or_404(db: AsyncSession, source_id: uuid.UUID) -> Source:
    result = await db.execute(select(Source).where(Source.id == source_id))
    source = result.scalar_one_or_none()
    if source is None or source.is_deleted:
        raise HTTPException(status_code=404, detail=f"Source {source_id} not found.")
    return source


def _background_ingest(source: Source, **kwargs) -> None:
    """
    Wrapper to run the async pipeline in a background task.
    BackgroundTasks runs in the same process; we create a new DB session.
    """
    from app.database import AsyncSessionLocal

    async def _run():
        async with AsyncSessionLocal() as db:
            # Re-load the source in this new session
            result = await db.execute(select(Source).where(Source.id == source.id))
            src = result.scalar_one()
            await run_ingestion_pipeline(db, src, **kwargs)
            await db.commit()

    asyncio.get_event_loop().run_until_complete(_run())


# ── PDF Upload ────────────────────────────────────────────────────────────────

@router.post("/pdf", response_model=SourceRead, status_code=status.HTTP_202_ACCEPTED)
async def upload_pdf(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="PDF file to ingest"),
    db: AsyncSession = Depends(get_db),
):
    """
    Upload a PDF. Ingestion runs asynchronously.
    Poll GET /sources/{id} for status == 'ready' before chatting.
    """
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    # Size guard
    file_bytes = await file.read()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Max size: {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    source = Source(
        name=file.filename,
        type=SourceType.PDF,
        status=SourceStatus.PENDING,
        origin=file.filename,
    )
    db.add(source)
    await db.flush()  # get source.id before background task

    background_tasks.add_task(
        _run_pipeline_background,
        source_id=source.id,
        file_bytes=file_bytes,
        file_name=file.filename,
    )

    return source


# ── URL Scrape ────────────────────────────────────────────────────────────────

@router.post("/url", response_model=SourceRead, status_code=status.HTTP_202_ACCEPTED)
async def ingest_url(
    background_tasks: BackgroundTasks,
    url: str = Form(..., description="Public URL to scrape"),
    name: str = Form(default="", description="Optional display name"),
    max_pages: int = Form(default=1, ge=1, le=100, description="Max pages to crawl (1-100)"),
    db: AsyncSession = Depends(get_db),
):
    """Scrape a URL (and optionally crawl up to max_pages same-domain links) and create a chatbot."""
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="URL must start with http:// or https://")

    display_name = name.strip() or url[:80]
    source = Source(
        name=display_name,
        type=SourceType.URL,
        status=SourceStatus.PENDING,
        origin=url,
    )
    db.add(source)
    await db.flush()

    background_tasks.add_task(
        _run_pipeline_background,
        source_id=source.id,
        url=url,
        max_pages=max_pages,
    )

    return source


# ── Raw Text ──────────────────────────────────────────────────────────────────

@router.post("/text", response_model=SourceRead, status_code=status.HTTP_202_ACCEPTED)
async def ingest_text(
    background_tasks: BackgroundTasks,
    text: str = Form(..., min_length=50, description="Raw text content (min 50 chars)"),
    name: str = Form(..., min_length=1, max_length=255, description="Display name for this source"),
    db: AsyncSession = Depends(get_db),
):
    """Ingest raw pasted text as a chatbot source."""
    source = Source(
        name=name.strip(),
        type=SourceType.TEXT,
        status=SourceStatus.PENDING,
        origin=text[:200],  # save a preview
    )
    db.add(source)
    await db.flush()

    background_tasks.add_task(
        _run_pipeline_background,
        source_id=source.id,
        raw_text=text,
    )

    return source


# ── List / Get ────────────────────────────────────────────────────────────────

@router.get("/", response_model=list[SourceRead])
async def list_sources(db: AsyncSession = Depends(get_db)):
    """List all non-deleted sources."""
    result = await db.execute(
        select(Source)
        .where(Source.deleted_at.is_(None))
        .order_by(Source.created_at.desc())
    )
    return result.scalars().all()


@router.get("/{source_id}", response_model=SourceRead)
async def get_source(source_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Get a single source by ID. Poll this to wait for status == 'ready'."""
    return await _get_source_or_404(db, source_id)


# ── Delete ────────────────────────────────────────────────────────────────────

@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(source_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """
    Delete a source and its associated Qdrant collection.
    All chat sessions for this source are cascade-deleted by PostgreSQL.
    """
    source = await _get_source_or_404(db, source_id)

    # 1. Delete vectors from Qdrant FIRST (prevent orphaned data)
    collection_name = source.qdrant_collection
    await qdrant_service.delete_collection(collection_name)

    # 2. Soft-delete in PostgreSQL (preserves audit trail)
    from datetime import datetime, timezone
    source.deleted_at = datetime.now(timezone.utc)
    await db.flush()


# ── Background pipeline runner ────────────────────────────────────────────────

async def _run_pipeline_background(
    source_id: uuid.UUID,
    file_bytes: bytes | None = None,
    file_name: str = "upload.pdf",
    url: str | None = None,
    raw_text: str | None = None,
    max_pages: int = 1,
) -> None:
    """
    Runs the ingestion pipeline in a new DB session.
    Designed to be called via FastAPI BackgroundTasks.
    """
    from app.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Source).where(Source.id == source_id))
        source = result.scalar_one()
        try:
            await run_ingestion_pipeline(
                db, source,
                file_bytes=file_bytes,
                file_name=file_name,
                url=url,
                raw_text=raw_text,
                max_pages=max_pages,
            )
            await db.commit()
        except Exception:
            await db.commit()  # commit the FAILED status update
