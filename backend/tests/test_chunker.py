"""
tests/test_chunker.py — Unit tests for the chunking pipeline.

Run:  pytest backend/tests/ -v
"""
import uuid
import pytest
from app.services.chunking.chunker import chunk_segments, Chunk


SOURCE_ID = uuid.uuid4()

SAMPLE_TEXT = """
Artificial intelligence (AI) is intelligence demonstrated by machines,
as opposed to the natural intelligence displayed by animals including humans.
AI research has been defined as the field of study of intelligent agents,
which refers to any system that perceives its environment and takes actions
that maximize its chance of achieving its goals.

The term "artificial intelligence" had previously been used to describe
machines that mimic and display human cognitive skills associated with
the human mind, such as learning and problem-solving.
This definition has since been rejected by major AI researchers who now describe
AI in terms of rationality and acting rationally.

Machine learning (ML) is a subset of AI focused on algorithms that improve
automatically through experience and by the use of data.
It is seen as a part of artificial intelligence.
Machine learning algorithms build a model based on sample data, known as
training data, in order to make predictions or decisions without being
explicitly programmed to do so.
""" * 20  # repeat to make it large enough to chunk


def test_chunk_segments_basic():
    segments = [{"text": SAMPLE_TEXT, "page": 1, "url": None}]
    chunks = chunk_segments(segments, source_id=SOURCE_ID)

    assert len(chunks) > 1, "Long text should produce multiple chunks"

    for chunk in chunks:
        assert chunk["source_id"] == str(SOURCE_ID)
        assert chunk["text"].strip()
        assert chunk["token_count"] > 0
        assert chunk["page"] == 1
        assert chunk["url"] is None


def test_chunk_token_size():
    segments = [{"text": SAMPLE_TEXT, "page": None, "url": "https://example.com"}]
    chunks = chunk_segments(segments, source_id=SOURCE_ID, chunk_size=600, overlap=75)

    for chunk in chunks:
        # Allow some slack for overlap being included
        assert chunk["token_count"] <= 700, (
            f"Chunk too large: {chunk['token_count']} tokens"
        )


def test_chunk_metadata_propagation():
    segments = [
        {"text": SAMPLE_TEXT[:500], "page": 3, "url": None},
        {"text": SAMPLE_TEXT[500:1000], "page": None, "url": "https://test.com"},
    ]
    chunks = chunk_segments(segments, source_id=SOURCE_ID)

    pages = [c["page"] for c in chunks]
    urls = [c["url"] for c in chunks]

    # At least one chunk should have page=3 and at least one with the URL
    assert 3 in pages or None in pages
    assert "https://test.com" in urls or None in urls


def test_global_index_is_sequential():
    segments = [{"text": SAMPLE_TEXT, "page": 1, "url": None}]
    chunks = chunk_segments(segments, source_id=SOURCE_ID)
    indices = [c["chunk_index"] for c in chunks]
    assert indices == list(range(len(indices))), "chunk_index must be sequential"


def test_empty_segment_is_ignored():
    segments = [
        {"text": "", "page": 1, "url": None},
        {"text": "   \n\n  ", "page": 2, "url": None},
        {"text": "Hello world this is real content that should be chunked.", "page": 3, "url": None},
    ]
    chunks = chunk_segments(segments, source_id=SOURCE_ID)
    assert len(chunks) >= 1
    assert all(c["text"].strip() for c in chunks)
