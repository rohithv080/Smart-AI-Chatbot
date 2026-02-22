"""
services/ingestion/pipeline.py

Full ingestion pipeline orchestrator.
Called by the background task when a new source is created.

Pipeline:
  ingest → clean → chunk → embed → store in Qdrant → update DB status
"""
import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.source import Source, SourceStatus, SourceType
from app.services.chunking.chunker import chunk_segments
from app.services.embedding.embedder import embed_texts
from app.services.ingestion import IngestionSource, ingest
from app.services.vector_store import qdrant_service

logger = logging.getLogger(__name__)
settings = get_settings()


async def run_ingestion_pipeline(
    db: AsyncSession,
    source: Source,
    *,
    file_bytes: bytes | None = None,
    file_name: str = "upload.pdf",
    url: str | None = None,
    raw_text: str | None = None,
    max_pages: int = 1,
) -> None:
    """
    Execute the full ingestion pipeline for a given Source.

    Updates source.status in DB at each stage:
      PENDING → PROCESSING → READY  (or FAILED on error)
    """
    source_id: uuid.UUID = source.id
    collection_name: str = source.qdrant_collection

    # ── Mark as PROCESSING ────────────────────────────────────────────────────
    source.status = SourceStatus.PROCESSING
    await db.flush()

    try:
        # ── Stage 1: Extract & clean text ─────────────────────────────────────
        logger.info("[%s] Stage 1: Ingestion", source_id)
        segments = await ingest(
            source_type=IngestionSource(source.type.value),
            source_id=source_id,
            file_bytes=file_bytes,
            file_name=file_name,
            url=url,
            raw_text=raw_text,
            max_pages=max_pages,
        )

        if not segments:
            raise RuntimeError("No text could be extracted from the provided source.")

        # ── Stage 2: Chunk ────────────────────────────────────────────────────
        logger.info("[%s] Stage 2: Chunking %d segments", source_id, len(segments))
        chunks = chunk_segments(
            segments,
            source_id=source_id,
            chunk_size=settings.CHUNK_SIZE_TOKENS,
            overlap=settings.CHUNK_OVERLAP_TOKENS,
        )

        if not chunks:
            raise RuntimeError("Chunking produced no chunks.")

        # ── Stage 3: Embed ────────────────────────────────────────────────────
        logger.info("[%s] Stage 3: Embedding %d chunks", source_id, len(chunks))
        texts_to_embed = [c["text"] for c in chunks]
        embeddings = await embed_texts(texts_to_embed)

        # ── Stage 4: Create Qdrant collection ─────────────────────────────────
        logger.info("[%s] Stage 4: Creating collection '%s'", source_id, collection_name)
        await qdrant_service.create_collection(collection_name)

        # ── Stage 5: Upsert vectors ───────────────────────────────────────────
        logger.info("[%s] Stage 5: Upserting %d vectors", source_id, len(chunks))
        upserted = await qdrant_service.upsert_chunks(
            collection_name=collection_name,
            chunks=chunks,
            embeddings=embeddings,
        )

        # ── Stage 6: Mark READY ───────────────────────────────────────────────
        source.status = SourceStatus.READY
        source.chunk_count = upserted
        await db.flush()

        logger.info(
            "[%s] Ingestion pipeline COMPLETE — %d chunks stored in '%s'",
            source_id, upserted, collection_name,
        )

    except Exception as exc:
        logger.exception("[%s] Ingestion pipeline FAILED: %s", source_id, exc)
        source.status = SourceStatus.FAILED
        source.error_message = str(exc)
        await db.flush()
        raise
