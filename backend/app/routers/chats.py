"""
routers/chats.py

POST /chats            — Create a new chat for a source
GET  /chats            — List chats (optionally filter by source_id)
GET  /chats/{chat_id}  — Get a single chat
DELETE /chats/{chat_id}
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_db
from app.models.chat import Chat
from app.models.source import Source, SourceStatus
from app.schemas.chat import ChatCreate, ChatRead

router = APIRouter(prefix="/chats", tags=["Chats"], redirect_slashes=False)


async def _get_chat_or_404(db: AsyncSession, chat_id: uuid.UUID) -> Chat:
    result = await db.execute(select(Chat).where(Chat.id == chat_id))
    chat = result.scalar_one_or_none()
    if chat is None:
        raise HTTPException(status_code=404, detail=f"Chat {chat_id} not found.")
    return chat


@router.post("/", response_model=ChatRead, status_code=status.HTTP_201_CREATED)
async def create_chat(payload: ChatCreate, db: AsyncSession = Depends(get_db)):
    """
    Create a new chat session linked to an existing source.
    The source must be READY before chatting.
    """
    # Validate source exists and is ready
    result = await db.execute(
        select(Source).where(Source.id == payload.source_id)
    )
    source: Source | None = result.scalar_one_or_none()

    if source is None or source.is_deleted:
        raise HTTPException(status_code=404, detail=f"Source {payload.source_id} not found.")

    if source.status != SourceStatus.READY:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Source '{source.name}' is not ready yet "
                f"(current status: {source.status}). "
                "Please wait for ingestion to complete."
            ),
        )

    chat = Chat(source_id=payload.source_id, title=payload.title)
    db.add(chat)
    await db.flush()
    return chat


@router.get("/", response_model=list[ChatRead])
async def list_chats(
    source_id: uuid.UUID | None = Query(default=None, description="Filter by source"),
    db: AsyncSession = Depends(get_db),
):
    """List chats, optionally filtered by source_id."""
    stmt = select(Chat).order_by(Chat.created_at.desc())
    if source_id:
        stmt = stmt.where(Chat.source_id == source_id)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/{chat_id}", response_model=ChatRead)
async def get_chat(chat_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    return await _get_chat_or_404(db, chat_id)


@router.patch("/{chat_id}/title", response_model=ChatRead)
async def rename_chat(
    chat_id: uuid.UUID,
    title: str,
    db: AsyncSession = Depends(get_db),
):
    """Rename a chat session."""
    chat = await _get_chat_or_404(db, chat_id)
    chat.title = title[:255]
    await db.flush()
    return chat


@router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat(chat_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Delete a chat and all its messages."""
    chat = await _get_chat_or_404(db, chat_id)
    await db.delete(chat)
    await db.flush()
