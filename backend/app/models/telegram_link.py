"""
models/telegram_link.py

One-to-one link between an app Chat and a user-supplied Telegram bot.

Lifecycle:
  1. User creates a Telegram bot via @BotFather and copies the token + username.
  2. Web app calls POST /telegram/link/{chat_id} with {bot_token, bot_username}.
     → Backend registers a per-chat webhook pointing to
       /api/v1/telegram/webhook/{chat_id}
     → TelegramLink row is stored with the bot credentials.
  3. User opens their Telegram bot and sends any message (or /start).
     → Webhook fires → RAG pipeline answers → bot replies.
  4. DELETE /telegram/unlink/{chat_id} removes the link and deletes the webhook.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class TelegramLink(Base):
    __tablename__ = "telegram_links"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # One link per chat — enforced by unique constraint
    chat_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chats.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    # User-supplied bot credentials (entered in the web UI)
    bot_token: Mapped[str] = mapped_column(String(256), nullable=False)
    bot_username: Mapped[str] = mapped_column(String(128), nullable=False)

    # True after the webhook is successfully registered with Telegram
    webhook_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )

    # Relationship back to Chat
    chat: Mapped["Chat"] = relationship(back_populates="telegram_link")  # noqa: F821

    @property
    def is_linked(self) -> bool:
        return self.webhook_active

    def __repr__(self) -> str:
        return (
            f"<TelegramLink chat_id={self.chat_id} "
            f"bot=@{self.bot_username} active={self.webhook_active}>"
        )
