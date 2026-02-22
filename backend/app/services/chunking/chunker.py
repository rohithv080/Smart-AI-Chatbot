"""
services/chunking/chunker.py

Semantic-aware chunking with tiktoken for accurate token counting.

Design choices
--------------
- Target: 600 tokens, overlap: 75 tokens (within the 500-800 / 50-100 spec)
- We prefer splitting on paragraph / sentence boundaries, not hard mid-word cuts
- Each chunk carries full metadata for Qdrant payload

Output
------
list[Chunk]  where Chunk is a TypedDict:
{
    "chunk_index": int,
    "text": str,
    "token_count": int,
    "source_id": str,
    "page": int | None,
    "url": str | None,
}
"""
import logging
import uuid
from typing import TypedDict

import tiktoken

logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
_ENCODING_NAME = "cl100k_base"   # matches text-embedding-3-large + GPT-4o
_CHUNK_SIZE    = 600             # target tokens
_OVERLAP       = 75              # overlap tokens


class Chunk(TypedDict):
    chunk_index: int
    text: str
    token_count: int
    source_id: str
    page: int | None
    url: str | None


def _get_encoder() -> tiktoken.Encoding:
    return tiktoken.get_encoding(_ENCODING_NAME)


def _split_into_sentences(text: str) -> list[str]:
    """
    Naive sentence splitter: split on double newlines (paragraphs) first,
    then on ". " / "? " / "! "
    This preserves semantic units better than pure token-count slicing.
    """
    # Split on blank lines (paragraphs)
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    sentences: list[str] = []
    for para in paragraphs:
        # Further split long paragraphs on sentence boundaries
        for sent in _split_paragraph(para):
            if sent.strip():
                sentences.append(sent.strip())
    return sentences


def _split_paragraph(para: str) -> list[str]:
    """Split a paragraph on sentence-ending punctuation."""
    import re
    # Split after '. ', '? ', '! ' but keep the delimiter attached
    parts = re.split(r"(?<=[.!?])\s+", para)
    return parts


def chunk_segments(
    segments: list[dict],
    source_id: uuid.UUID,
    chunk_size: int = _CHUNK_SIZE,
    overlap: int = _OVERLAP,
) -> list[Chunk]:
    """
    Convert ingested segments (page-level or whole-document) into
    fixed-size token chunks with overlap.

    Parameters
    ----------
    segments  : list of {"text", "page", "url"} dicts from ingestion layer
    source_id : UUID of the parent Source record
    chunk_size: target token count per chunk
    overlap   : number of overlap tokens between consecutive chunks

    Returns
    -------
    Flat list of Chunk dicts, globally indexed.
    """
    enc = _get_encoder()
    all_chunks: list[Chunk] = []
    global_index = 0

    for seg in segments:
        raw_text: str = seg["text"]
        page: int | None = seg.get("page")
        url: str | None = seg.get("url")

        # Tokenise the whole segment
        sentences = _split_into_sentences(raw_text)
        token_buffer: list[int] = []  # token ids in current chunk
        text_buffer: list[str] = []   # corresponding sentence strings

        for sentence in sentences:
            sent_tokens = enc.encode(sentence)

            # If this single sentence already exceeds chunk_size, force-split it
            if len(sent_tokens) > chunk_size:
                # First flush current buffer
                if token_buffer:
                    _flush_chunk(
                        all_chunks, enc, token_buffer, text_buffer,
                        global_index, source_id, page, url
                    )
                    global_index += 1
                    # retain overlap
                    token_buffer = token_buffer[-overlap:]
                    text_buffer = [enc.decode(token_buffer)]

                # Chunk the oversized sentence in token-count windows
                for start in range(0, len(sent_tokens), chunk_size - overlap):
                    window = sent_tokens[start: start + chunk_size]
                    if window:
                        chunk_text = enc.decode(window)
                        all_chunks.append(
                            Chunk(
                                chunk_index=global_index,
                                text=chunk_text,
                                token_count=len(window),
                                source_id=str(source_id),
                                page=page,
                                url=url,
                            )
                        )
                        global_index += 1
                token_buffer = []
                text_buffer = []
                continue

            # Normal case — accumulate until chunk_size
            if len(token_buffer) + len(sent_tokens) > chunk_size:
                # Flush current chunk
                if token_buffer:
                    _flush_chunk(
                        all_chunks, enc, token_buffer, text_buffer,
                        global_index, source_id, page, url
                    )
                    global_index += 1
                    # Seed next chunk with overlap tokens
                    overlap_tokens = token_buffer[-overlap:]
                    token_buffer = list(overlap_tokens) + list(sent_tokens)
                    text_buffer = [enc.decode(token_buffer)]
                else:
                    token_buffer = list(sent_tokens)
                    text_buffer = [sentence]
            else:
                token_buffer.extend(sent_tokens)
                text_buffer.append(sentence)

        # Flush remaining tokens in buffer
        if token_buffer:
            _flush_chunk(
                all_chunks, enc, token_buffer, text_buffer,
                global_index, source_id, page, url
            )
            global_index += 1

    logger.info(
        "Chunking complete: source_id=%s → %d chunks", source_id, len(all_chunks)
    )
    return all_chunks


def _flush_chunk(
    chunks: list[Chunk],
    enc: tiktoken.Encoding,
    token_buffer: list[int],
    text_buffer: list[str],
    index: int,
    source_id: uuid.UUID,
    page: int | None,
    url: str | None,
) -> None:
    """Append the current buffer as a new Chunk."""
    text = enc.decode(token_buffer)
    chunks.append(
        Chunk(
            chunk_index=index,
            text=text,
            token_count=len(token_buffer),
            source_id=str(source_id),
            page=page,
            url=url,
        )
    )
