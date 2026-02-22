"""
routers/messages.py

POST /chats/{chat_id}/messages         — Ask a question (non-streaming)
GET  /chats/{chat_id}/messages         — Get message history
POST /chats/{chat_id}/messages/stream  — Ask a question (SSE streaming)
"""
import json
import uuid
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_db
from app.models.message import Message
from app.schemas.message import ChatRequest, ChatResponse, MessageRead
from app.services.chat.chat_service import answer_question, stream_answer

router = APIRouter(tags=["Messages"], redirect_slashes=False)


@router.get("/chats/{chat_id}/messages", response_model=list[MessageRead])
async def get_history(chat_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Return all messages for a chat in chronological order."""
    result = await db.execute(
        select(Message)
        .where(Message.chat_id == chat_id)
        .order_by(Message.created_at.asc())
    )
    return result.scalars().all()


@router.post("/chats/{chat_id}/messages", response_model=ChatResponse)
async def ask_question(
    chat_id: uuid.UUID,
    payload: ChatRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Ask a question and get a complete answer.

    The retriever queries ONLY the source namespace bound to this chat.
    The LLM answers strictly from retrieved context.
    """
    try:
        result = await answer_question(db, chat_id, payload.question)
        return ChatResponse(
            answer=result["answer"],
            retrieved_chunks=result["retrieved_chunks"],
            message_id=result["message_id"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/chats/{chat_id}/messages/stream")
async def ask_question_stream(
    chat_id: uuid.UUID,
    payload: ChatRequest,
):
    """
    Ask a question with a streaming response (Server-Sent Events).
    Manages its own DB session so the connection is not closed when
    FastAPI returns the StreamingResponse before the generator finishes.
    """
    from app.database import AsyncSessionLocal

    async def event_generator() -> AsyncIterator[bytes]:
        async with AsyncSessionLocal() as db:
            try:
                async for token in stream_answer(db, chat_id, payload.question):
                    data = json.dumps({"token": token})
                    yield f"data: {data}\n\n".encode()
                await db.commit()
                yield "data: [DONE]\n\n".encode()
            except Exception as exc:
                await db.rollback()
                error_data = json.dumps({"error": str(exc)})
                yield f"data: {error_data}\n\n".encode()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Content-Encoding": "identity",  # prevent any proxy/middleware from buffering
        },
    )
