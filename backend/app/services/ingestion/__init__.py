"""
services/ingestion/__init__.py

Top-level ingestion orchestrator.
Accepts PDF bytes, URL, or raw text.
Returns list[{"text": str, "page": int | None, "url": str | None}]
ready for chunking.
"""
import logging
import uuid
from enum import Enum

from app.services.ingestion.pdf_processor import extract_pdf
from app.services.ingestion.url_scraper import scrape_url_crawl
from app.utils.text_cleaner import clean_text

logger = logging.getLogger(__name__)


class IngestionSource(str, Enum):
    PDF = "pdf"
    URL = "url"
    TEXT = "text"


async def ingest(
    *,
    source_type: IngestionSource,
    source_id: uuid.UUID,
    # supply exactly one of:
    file_bytes: bytes | None = None,
    file_name: str = "upload.pdf",
    url: str | None = None,
    raw_text: str | None = None,
    max_pages: int = 1,
) -> list[dict]:
    """
    Ingest a source and return a list of cleaned page/section dicts.

    Each dict: {"text": str, "page": int | None, "url": str | None}
    """
    segments: list[dict] = []

    if source_type == IngestionSource.PDF:
        if not file_bytes:
            raise ValueError("file_bytes required for PDF ingestion")
        pages = extract_pdf(file_bytes, file_name)
        for p in pages:
            cleaned = clean_text(p["text"], remove_urls=False)
            if cleaned:
                segments.append({"text": cleaned, "page": p["page"], "url": None})

    elif source_type == IngestionSource.URL:
        if not url:
            raise ValueError("url required for URL ingestion")
        pages = await scrape_url_crawl(url, max_pages=max_pages)
        for pg in pages:
            cleaned = clean_text(pg["text"], remove_urls=False)
            if cleaned:
                segments.append({"text": cleaned, "page": None, "url": pg["url"]})

    elif source_type == IngestionSource.TEXT:
        if not raw_text:
            raise ValueError("raw_text required for TEXT ingestion")
        cleaned = clean_text(raw_text)
        if cleaned:
            segments.append({"text": cleaned, "page": None, "url": None})

    else:
        raise ValueError(f"Unknown source_type: {source_type}")

    logger.info(
        "Ingestion complete: source_id=%s type=%s → %d segments",
        source_id, source_type, len(segments),
    )
    return segments
