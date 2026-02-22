"""
tests/test_isolation.py

Critical isolation tests.
These MUST pass for the system to be considered correct.

Tests:
1. Two sources get distinct Qdrant collection names
2. Chat is irrevocably linked to its source
3. QdrantService.search requires explicit collection_name (no default)
4. chat_service.get_chat_with_source raises on wrong/missing source
"""
import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.models.source import Source, SourceType, SourceStatus


# ── Test 1: Collection names are distinct per source ─────────────────────────

def test_collection_name_uniqueness():
    """Each source must produce a unique Qdrant collection name."""
    s1 = Source(id=uuid.uuid4(), name="Doc A", type=SourceType.PDF, status=SourceStatus.READY)
    s2 = Source(id=uuid.uuid4(), name="Doc B", type=SourceType.URL, status=SourceStatus.READY)

    assert s1.qdrant_collection != s2.qdrant_collection
    assert s1.qdrant_collection == f"src_{s1.id}"
    assert s2.qdrant_collection == f"src_{s2.id}"


def test_collection_name_contains_source_id():
    """Collection name must embed the source_id to prevent collision."""
    sid = uuid.uuid4()
    source = Source(id=sid, name="Test", type=SourceType.TEXT, status=SourceStatus.READY)
    assert str(sid) in source.qdrant_collection


# ── Test 2: Qdrant search requires explicit collection_name ──────────────────

def test_qdrant_search_requires_collection_name():
    """search() must require collection_name — no global fallback."""
    import inspect
    from app.services.vector_store.qdrant_service import search

    sig = inspect.signature(search)
    params = sig.parameters

    # collection_name must be a required parameter (no default)
    assert "collection_name" in params
    assert params["collection_name"].default is inspect.Parameter.empty


# ── Test 3: Deleted source raises on chat_service retrieval ──────────────────

@pytest.mark.asyncio
async def test_deleted_source_raises():
    """Chat service must refuse to answer if the source is deleted."""
    from app.services.chat.chat_service import get_chat_with_source

    deleted_source = Source(
        id=uuid.uuid4(),
        name="Deleted",
        type=SourceType.PDF,
        status=SourceStatus.READY,
    )
    deleted_source.deleted_at = __import__("datetime").datetime.utcnow()

    chat_mock = MagicMock()
    chat_mock.source = deleted_source

    db_mock = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = chat_mock
    db_mock.execute.return_value = result_mock

    with pytest.raises(ValueError, match="deleted"):
        await get_chat_with_source(db_mock, uuid.uuid4())


# ── Test 4: Non-ready source raises ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_non_ready_source_raises():
    """Chat service must refuse if source ingestion is still processing."""
    from app.services.chat.chat_service import get_chat_with_source

    processing_source = Source(
        id=uuid.uuid4(),
        name="Processing",
        type=SourceType.PDF,
        status=SourceStatus.PROCESSING,  # NOT ready
    )

    chat_mock = MagicMock()
    chat_mock.source = processing_source

    db_mock = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = chat_mock
    db_mock.execute.return_value = result_mock

    with pytest.raises(ValueError, match="not ready"):
        await get_chat_with_source(db_mock, uuid.uuid4())


# ── Test 5: System prompt contains refusal instruction ───────────────────────

def test_system_prompt_contains_refusal():
    """The mandatory refusal phrase must be in the system prompt."""
    from app.services.chat.chat_service import _SYSTEM_PROMPT

    assert "I don't know based on the provided document" in _SYSTEM_PROMPT
    assert "prior knowledge" in _SYSTEM_PROMPT.lower()
    assert "hallucinate" in _SYSTEM_PROMPT.lower()


# ── Test 6: No-context path returns refusal, not LLM call ────────────────────

@pytest.mark.asyncio
async def test_empty_retrieval_returns_refusal_without_llm():
    """
    If Qdrant returns no chunks, the service must return the refusal string
    WITHOUT calling the LLM (saves tokens, prevents hallucination).
    """
    from app.services.chat.chat_service import answer_question

    source = Source(
        id=uuid.uuid4(),
        name="Empty",
        type=SourceType.TEXT,
        status=SourceStatus.READY,
    )
    chat_mock = MagicMock()
    chat_mock.source = source

    db_mock = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = chat_mock
    db_mock.execute.return_value = result_mock

    with (
        patch("app.services.chat.chat_service.embed_query", new_callable=AsyncMock, return_value=[0.0] * 3072),
        patch("app.services.chat.chat_service.qdrant_service.search", new_callable=AsyncMock, return_value=[]),
        patch("app.services.chat.chat_service._persist_turn", new_callable=AsyncMock, return_value=(MagicMock(), MagicMock(id=uuid.uuid4()))),
        patch("app.services.chat.chat_service._call_openai") as mock_llm,
    ):
        result = await answer_question(db_mock, uuid.uuid4(), "What is the answer?")

        # LLM must NOT have been called
        mock_llm.assert_not_called()

        # Response must contain the refusal
        assert "I don't know" in result["answer"]
