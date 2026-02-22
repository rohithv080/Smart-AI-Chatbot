"""
schemas/source.py — Pydantic models for Source API boundary.
"""
import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class SourceType(str, Enum):
    PDF = "pdf"
    URL = "url"
    TEXT = "text"


class SourceStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class SourceCreate(BaseModel):
    """Used only internally after upload; clients hit multipart or JSON endpoints."""
    name: str = Field(..., min_length=1, max_length=255)
    type: SourceType
    origin: str | None = None


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    type: SourceType
    status: SourceStatus
    origin: str | None
    error_message: str | None
    chunk_count: int
    created_at: datetime
    updated_at: datetime
