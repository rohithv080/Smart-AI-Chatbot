"""
models/source.py — Represents a user-uploaded data source.

Each source maps 1-to-1 with:
  - A Qdrant collection named  src_{id}
  - One or more Chat sessions
"""
import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Enum, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class SourceType(str, enum.Enum):
    PDF = "pdf"
    URL = "url"
    TEXT = "text"


class SourceStatus(str, enum.Enum):
    PENDING = "pending"       # just created, ingestion not started
    PROCESSING = "processing" # chunking / embedding in progress
    READY = "ready"           # vectors stored, ready to chat
    FAILED = "failed"         # ingestion error


class Source(Base):
    __tablename__ = "sources"

    # ── Primary key ──────────────────────────────────────────────────────────
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="Also used as Qdrant collection suffix: src_{id}",
    )

    # ── Metadata ─────────────────────────────────────────────────────────────
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[SourceType] = mapped_column(Enum(SourceType), nullable=False)
    status: Mapped[SourceStatus] = mapped_column(
        Enum(SourceStatus), nullable=False, default=SourceStatus.PENDING
    )

    # Original reference (saved filename, URL, or first 200 chars of text)
    origin: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Error detail when status == FAILED
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Number of chunks successfully embedded
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)

    # ── Timestamps ───────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="Soft delete timestamp"
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    chats: Mapped[list["Chat"]] = relationship(  # noqa: F821
        back_populates="source", cascade="all, delete-orphan"
    )

    # ── Helpers ───────────────────────────────────────────────────────────────
    @property
    def qdrant_collection(self) -> str:
        """
        Deterministic Qdrant collection name.
        Having source_id in the name makes accidental cross-source
        queries structurally impossible.
        """
        return f"src_{self.id}"

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def __repr__(self) -> str:
        return f"<Source id={self.id} name={self.name!r} type={self.type} status={self.status}>"
