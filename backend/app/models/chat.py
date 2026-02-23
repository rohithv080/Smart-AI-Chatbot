"""
models/chat.py — A chat session tied to exactly ONE source.

Isolation anchor: every chat carries source_id.
The retriever service always reads chat.source.qdrant_collection.
No chat can ever be re-linked to a different source.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # ── ISOLATION CONSTRAINT ─────────────────────────────────────────────────
    # Foreign key to sources.id — non-nullable, never changeable after creation
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        comment="Immutable link to source. Determines which Qdrant collection is queried.",
    )

    # User-editable display name
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="New Chat")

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

    # ── Relationships ─────────────────────────────────────────────────────────
    source: Mapped["Source"] = relationship(back_populates="chats")  # noqa: F821
    messages: Mapped[list["Message"]] = relationship(  # noqa: F821
        back_populates="chat", cascade="all, delete-orphan", order_by="Message.created_at"
    )
    telegram_link: Mapped["TelegramLink | None"] = relationship(  # noqa: F821
        back_populates="chat", cascade="all, delete-orphan", uselist=False
    )

    def __repr__(self) -> str:
        return f"<Chat id={self.id} source_id={self.source_id} title={self.title!r}>"
