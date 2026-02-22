"""
schemas/message.py
"""
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MessageCreate(BaseModel):
    role: str
    content: str


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chat_id: uuid.UUID
    role: str
    content: str
    retrieved_chunks: list[Any] | None
    token_count: int | None
    created_at: datetime


class ChatRequest(BaseModel):
    """Payload sent by the frontend to ask a question."""
    question: str = Field(..., min_length=1, max_length=4096)


class ChatResponse(BaseModel):
    """Returned by the non-streaming endpoint."""
    answer: str
    retrieved_chunks: list[dict[str, Any]]
    message_id: uuid.UUID
