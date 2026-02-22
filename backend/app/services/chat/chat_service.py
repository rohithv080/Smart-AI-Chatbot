"""
services/chat/chat_service.py

The RAG query pipeline — the most security-critical service.

ISOLATION CONTRACT (enforced here)
-----------------------------------
1. Receive chat_id
2. Load chat → get source_id from DB (server-authoritative, not client-supplied)
3. Load source → get qdrant_collection (== src_{source_id})
4. Embed user question
5. Search ONLY that collection with ONLY that source_id as a filter
6. Build prompt: system instruction + ONLY retrieved context + user question
7. Call LLM — stream or collect response
8. Persist message + retrieved_chunks

The client NEVER specifies which collection to search.
"""
import logging
import uuid
from typing import AsyncIterator

from sqlalchemy import desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.chat import Chat
from app.models.message import Message, MessageRole
from app.models.source import Source, SourceStatus
from app.services.embedding.embedder import embed_query
from app.services.vector_store import qdrant_service

logger = logging.getLogger(__name__)
settings = get_settings()

# ── System prompt — MUST NOT be modified without security review ──────────────
_SYSTEM_PROMPT = """You are a document-grounded assistant.

Answer using ONLY the provided context below. Give thorough, detailed answers.
If the answer is not explicitly present in the context, reply EXACTLY:
"I don't know based on the provided document."

Rules you must never break:
- Do not use prior knowledge.
- Do not guess or infer beyond the context.
- Do not refer to other documents or sources.
- Quote or paraphrase ONLY from the given context.
- Be as thorough and complete as the context allows.
"""


async def get_chat_with_source(
    db: AsyncSession,
    chat_id: uuid.UUID,
) -> tuple[Chat, Source]:
    """
    Load a Chat and its associated Source in one query.
    Raises ValueError if chat / source is missing, deleted, or not ready.
    """
    stmt = (
        select(Chat)
        .where(Chat.id == chat_id)
        .options(selectinload(Chat.source))
    )
    result = await db.execute(stmt)
    chat: Chat | None = result.scalar_one_or_none()

    if chat is None:
        raise ValueError(f"Chat {chat_id} not found.")

    source: Source = chat.source
    if source.is_deleted:
        raise ValueError(f"Source for chat {chat_id} has been deleted.")
    if source.status != SourceStatus.READY:
        raise ValueError(
            f"Source '{source.name}' is not ready (status: {source.status}). "
            "Please wait for ingestion to complete."
        )
    return chat, source


async def answer_question(
    db: AsyncSession,
    chat_id: uuid.UUID,
    question: str,
) -> dict:
    """
    Non-streaming RAG pipeline.

    Returns
    -------
    {
        "answer": str,
        "retrieved_chunks": list[dict],
        "message_id": UUID,
    }
    """
    chat, source = await get_chat_with_source(db, chat_id)

    # ── Step 1: Load recent history for context ───────────────────────────────
    history = await _load_recent_history(db, chat_id, limit=6)

    # ── Step 2: Build contextualized query for retrieval ─────────────────────
    # Prepend last assistant + user turns so vague follow-ups ("say all the ones")
    # embed with enough context to find relevant chunks.
    retrieval_query = _build_retrieval_query(history, question)
    query_vector = await embed_query(retrieval_query)

    # ── Step 3: Retrieve from source's ISOLATED collection ──────────────────
    retrieved = await qdrant_service.search(
        collection_name=source.qdrant_collection,
        query_vector=query_vector,
        top_k=settings.RETRIEVER_TOP_K,
        score_threshold=settings.RETRIEVER_SCORE_THRESHOLD,
        source_id_filter=str(source.id),
    )

    # ── Step 4: Build context block ───────────────────────────────────────────
    if not retrieved:
        answer = "I don't know based on the provided document."
        user_msg, asst_msg = await _persist_turn(
            db, chat_id, question, answer, retrieved_chunks=[]
        )
        return {
            "answer": answer,
            "retrieved_chunks": [],
            "message_id": asst_msg.id,
        }

    context_block = _build_context_block(retrieved)

    # ── Step 5: Build prompt with conversation history ───────────────────────
    messages = _build_messages(history, context_block, question)

    # ── Step 6: Call LLM ──────────────────────────────────────────────────────
    answer = await _call_openai(messages)

    # ── Step 6: Persist turn ──────────────────────────────────────────────────
    _user_msg, asst_msg = await _persist_turn(
        db, chat_id, question, answer, retrieved_chunks=retrieved
    )

    logger.info(
        "RAG answer generated: chat_id=%s source_id=%s chunks_used=%d",
        chat_id, source.id, len(retrieved),
    )
    return {
        "answer": answer,
        "retrieved_chunks": retrieved,
        "message_id": asst_msg.id,
    }


async def stream_answer(
    db: AsyncSession,
    chat_id: uuid.UUID,
    question: str,
) -> AsyncIterator[str]:
    """
    Streaming RAG pipeline — yields SSE-ready string tokens.

    Usage in router:
        async for token in stream_answer(db, chat_id, q):
            yield f"data: {token}\n\n"
    """
    chat, source = await get_chat_with_source(db, chat_id)

    history = await _load_recent_history(db, chat_id, limit=6)
    retrieval_query = _build_retrieval_query(history, question)
    query_vector = await embed_query(retrieval_query)

    retrieved = await qdrant_service.search(
        collection_name=source.qdrant_collection,
        query_vector=query_vector,
        top_k=settings.RETRIEVER_TOP_K,
        score_threshold=settings.RETRIEVER_SCORE_THRESHOLD,
        source_id_filter=str(source.id),
    )

    if not retrieved:
        yield "I don't know based on the provided document."
        await _persist_turn(db, chat_id, question,
                            "I don't know based on the provided document.", [])
        return

    context_block = _build_context_block(retrieved)
    messages = _build_messages(history, context_block, question)

    import openai
    client = openai.AsyncOpenAI(
        api_key=settings.OPENAI_API_KEY,
        base_url=settings.OPENAI_BASE_URL,
    )
    full_answer_parts: list[str] = []

    stream = await client.chat.completions.create(
        model=settings.OPENAI_CHAT_MODEL,
        messages=messages,  # type: ignore[arg-type]
        max_tokens=settings.OPENAI_MAX_TOKENS,
        temperature=settings.OPENAI_TEMPERATURE,
        stream=True,
    )
    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            delta = chunk.choices[0].delta.content
            full_answer_parts.append(delta)
            yield delta

    full_answer = "".join(full_answer_parts)
    await _persist_turn(db, chat_id, question, full_answer, retrieved)


# ── Private helpers ────────────────────────────────────────────────────────────

async def _load_recent_history(
    db: AsyncSession,
    chat_id: uuid.UUID,
    limit: int = 6,
) -> list[Message]:
    """Return the last `limit` messages (oldest first) for conversation context."""
    stmt = (
        select(Message)
        .where(Message.chat_id == chat_id)
        .order_by(desc(Message.created_at))
        .limit(limit)
    )
    result = await db.execute(stmt)
    msgs = result.scalars().all()
    return list(reversed(msgs))  # oldest → newest


def _build_retrieval_query(history: list[Message], question: str) -> str:
    """
    Build a richer query string for embedding by prepending the last assistant
    reply and the last user message. This makes follow-up queries like
    "say all the ones" find the right chunks.
    """
    parts: list[str] = []
    # Include up to the last 2 turns (4 messages) as context
    for msg in history[-4:]:
        if msg.role == MessageRole.ASSISTANT:
            parts.append(f"Assistant: {msg.content[:300]}")
        else:
            parts.append(f"User: {msg.content}")
    parts.append(f"User: {question}")
    return " ".join(parts)


def _build_messages(
    history: list[Message],
    context_block: str,
    question: str,
) -> list[dict]:
    """Build the full messages array: system + history turns + current question."""
    messages: list[dict] = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"Here is the document context you must use to answer:\n\n{context_block}\n\n---",
        },
        {"role": "assistant", "content": "Understood. I will answer only from the provided context."},
    ]
    # Append prior conversation turns
    for msg in history:
        role = "user" if msg.role == MessageRole.USER else "assistant"
        messages.append({"role": role, "content": msg.content})
    # Append current question
    messages.append({"role": "user", "content": question})
    return messages


def _build_context_block(chunks: list[dict]) -> str:
    """Format retrieved chunks into a numbered context block for the prompt."""
    parts = []
    for i, c in enumerate(chunks, start=1):
        location = ""
        if c.get("page"):
            location = f" [Page {c['page']}]"
        elif c.get("url"):
            location = f" [Source: {c['url']}]"
        parts.append(f"[{i}]{location}\n{c['text']}")
    return "\n\n---\n\n".join(parts)


async def _call_openai(messages: list[dict]) -> str:
    """Non-streaming OpenAI completion."""
    import openai
    client = openai.AsyncOpenAI(
        api_key=settings.OPENAI_API_KEY,
        base_url=settings.OPENAI_BASE_URL,
    )
    response = await client.chat.completions.create(
        model=settings.OPENAI_CHAT_MODEL,
        messages=messages,  # type: ignore[arg-type]
        max_tokens=settings.OPENAI_MAX_TOKENS,
        temperature=settings.OPENAI_TEMPERATURE,
    )
    return response.choices[0].message.content or ""


async def _persist_turn(
    db: AsyncSession,
    chat_id: uuid.UUID,
    question: str,
    answer: str,
    retrieved_chunks: list[dict],
) -> tuple[Message, Message]:
    """
    Save user and assistant messages to PostgreSQL.
    Returns (user_message, assistant_message).
    """
    user_msg = Message(
        chat_id=chat_id,
        role=MessageRole.USER,
        content=question,
    )
    asst_msg = Message(
        chat_id=chat_id,
        role=MessageRole.ASSISTANT,
        content=answer,
        retrieved_chunks=retrieved_chunks,
    )
    db.add(user_msg)
    db.add(asst_msg)
    await db.flush()  # get IDs without committing (session commit happens in get_db)
    return user_msg, asst_msg
