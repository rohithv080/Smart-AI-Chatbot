"""
services/ingestion/pdf_processor.py

Extractor: PyMuPDF (fitz) — fast, handles prose, headings, columns, and
tables. For sparse pages (< 20 chars from the normal text layer) we retry
with PyMuPDF's block-extraction mode, which reconstructs reading order
from raw draw commands and catches text embedded in table cells.

Returns a list of page-level dicts:
    {"page": int, "text": str}
"""
import logging

logger = logging.getLogger(__name__)


def _blocks_to_text(page) -> str:  # type: ignore[no-untyped-def]
    """Reconstruct page text from PyMuPDF block objects (handles tables)."""
    blocks = page.get_text("blocks")  # list of (x0,y0,x1,y1, text, block_no, block_type)
    # Sort top-to-bottom, then left-to-right
    blocks_sorted = sorted(blocks, key=lambda b: (round(b[1] / 10), b[0]))
    lines = [b[4].strip() for b in blocks_sorted if b[6] == 0 and b[4].strip()]
    return "\n".join(lines)


def extract_pdf(file_bytes: bytes, filename: str = "upload.pdf") -> list[dict]:
    """
    Extract text from a PDF byte stream, page by page.

    Strategy
    --------
    1. PyMuPDF ``get_text("text")`` — best for prose, headings, columns.
    2. If a page yields < 20 characters, retry with block-extraction mode
       which reconstructs reading order from raw draw commands and captures
       text inside table cells that the text layer misses.
    3. Pages that remain empty after both passes are silently dropped
       (OCR not implemented; add Tesseract via pytesseract if needed).

    Returns
    -------
    list of {"page": int, "text": str}  (1-indexed pages)
    """
    import fitz  # PyMuPDF

    pages: list[dict] = []

    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise RuntimeError(f"Could not open PDF '{filename}'") from exc

    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text("text")  # type: ignore[attr-defined]

        # Sparse page — retry with block mode (better for tables / columns)
        if len(text.strip()) < 20:
            block_text = _blocks_to_text(page)
            if len(block_text.strip()) > len(text.strip()):
                logger.debug(
                    "Block mode improved page %d (%d → %d chars)",
                    page_num + 1,
                    len(text.strip()),
                    len(block_text.strip()),
                )
                text = block_text

        pages.append({"page": page_num + 1, "text": text or ""})

    doc.close()
    logger.info("PyMuPDF extracted %d pages from '%s'", len(pages), filename)

    # Filter out completely empty pages
    filled = [p for p in pages if p["text"].strip()]
    logger.info("'%s' → %d/%d pages with content", filename, len(filled), len(pages))
    return filled
