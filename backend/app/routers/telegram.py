"""
routers/telegram.py

Each chat stores its OWN Telegram bot credentials (token + username).
The user creates a bot via @BotFather, enters the credentials in the web UI,
and the backend registers a per-chat webhook for that bot.

Endpoints:
  POST   /telegram/link/{chat_id}    — Save bot_token + bot_username, register webhook
  GET    /telegram/status/{chat_id}  — Is this chat linked? Returns bot_username if so
  DELETE /telegram/unlink/{chat_id}  — Remove link + delete webhook from Telegram
  POST   /telegram/webhook/{chat_id} — Per-chat webhook endpoint Telegram calls
"""
import logging
import uuid

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.config import get_settings
from app.database import AsyncSessionLocal, get_db
from app.models.chat import Chat
from app.models.telegram_link import TelegramLink
from app.services.chat.chat_service import answer_question

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/telegram", tags=["Telegram"])


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class LinkRequest(BaseModel):
    bot_token: str
    bot_username: str


class LinkResponse(BaseModel):
    linked: bool
    bot_username: str
    message: str


class TelegramStatusResponse(BaseModel):
    linked: bool
    bot_username: str | None


# ── Low-level Telegram API helpers ────────────────────────────────────────────

async def _send_message(bot_token: str, tg_chat_id: int, text: str) -> None:
    """Send a plain-text message to a Telegram chat via Bot API."""
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            resp = await client.post(url, json={"chat_id": tg_chat_id, "text": text})
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Telegram send failed (chat_id=%s): %s", tg_chat_id, exc)


async def _register_webhook(bot_token: str, webhook_url: str) -> dict:
    """Register a webhook URL with Telegram for the given bot token."""
    url = f"https://api.telegram.org/bot{bot_token}/setWebhook"
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(url, json={"url": webhook_url, "drop_pending_updates": True})
        return resp.json()


async def _delete_webhook(bot_token: str) -> None:
    """Remove the webhook from Telegram for the given bot token."""
    url = f"https://api.telegram.org/bot{bot_token}/deleteWebhook"
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            await client.post(url)
        except Exception as exc:
            logger.warning("Failed to delete Telegram webhook: %s", exc)


async def _validate_bot_token(bot_token: str) -> str | None:
    """
    Call getMe to verify the token is valid.
    Returns the bot username on success, None on failure.
    """
    url = f"https://api.telegram.org/bot{bot_token}/getMe"
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            resp = await client.get(url)
            data = resp.json()
            if data.get("ok"):
                return data["result"].get("username", "")
            return None
        except Exception:
            return None


# ── Background task: run RAG and reply ───────────────────────────────────────

async def _rag_and_reply(
    bot_token: str, tg_chat_id: int, chat_id: uuid.UUID, question: str
) -> None:
    """Run the RAG pipeline and send the answer back to Telegram."""
    async with AsyncSessionLocal() as db:
        try:
            response = await answer_question(db, chat_id, question)
            answer = response["answer"]
            await db.commit()
        except Exception as exc:
            logger.error("RAG error for chat_id=%s: %s", chat_id, exc)
            answer = "⚠️ Something went wrong. Please try again."

    await _send_message(bot_token, tg_chat_id, answer)


# ── Per-chat webhook endpoint (called by Telegram) ───────────────────────────

@router.post("/webhook/{chat_id}", include_in_schema=False)
async def telegram_webhook(
    chat_id: uuid.UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Telegram calls this endpoint for every incoming message to the linked bot.
    Must respond within 5 seconds — actual work is dispatched to a background task.
    """
    # Load the link (and bot_token) for this chat
    result = await db.execute(
        select(TelegramLink).where(TelegramLink.chat_id == chat_id)
    )
    link: TelegramLink | None = result.scalar_one_or_none()
    if not link or not link.webhook_active:
        return {"ok": True}

    update: dict = await request.json()
    message: dict | None = update.get("message") or update.get("edited_message")
    if not message:
        return {"ok": True}

    tg_chat_id: int = message["chat"]["id"]
    text: str = (message.get("text") or "").strip()
    if not text:
        return {"ok": True}

    # Respond to /start with a friendly greeting
    if text.startswith("/start"):
        await _send_message(
            link.bot_token,
            tg_chat_id,
            f"👋 Hi! I'm connected to a document.\n\n"
            f"Just send me any question and I'll answer based on the document content.",
        )
        return {"ok": True}

    # Regular message → RAG pipeline in background
    background_tasks.add_task(
        _rag_and_reply, link.bot_token, tg_chat_id, chat_id, text
    )
    return {"ok": True}


# ── REST endpoints (called by the web UI) ─────────────────────────────────────

@router.post("/link/{chat_id}", response_model=LinkResponse)
async def link_telegram(
    chat_id: uuid.UUID,
    payload: LinkRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Save a bot token + username for a chat and register the webhook with Telegram.
    Called when the user submits the 'Link to Telegram' form in the web UI.
    """
    if not settings.TELEGRAM_WEBHOOK_BASE_URL:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "TELEGRAM_WEBHOOK_BASE_URL is not set on this server. "
                "Set it to your public HTTPS backend URL in .env."
            ),
        )

    # Verify chat exists
    chat_result = await db.execute(select(Chat).where(Chat.id == chat_id))
    if chat_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Chat not found.")

    # Validate the bot token against Telegram
    bot_token = payload.bot_token.strip()
    validated_username = await _validate_bot_token(bot_token)
    if validated_username is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid bot token. Please check the token from @BotFather and try again.",
        )

    bot_username = validated_username or payload.bot_username.strip().lstrip("@")

    # Register the per-chat webhook
    webhook_url = (
        settings.TELEGRAM_WEBHOOK_BASE_URL.rstrip("/")
        + f"/api/v1/telegram/webhook/{chat_id}"
    )
    reg_result = await _register_webhook(bot_token, webhook_url)
    if not reg_result.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Telegram webhook registration failed: {reg_result.get('description', 'unknown error')}",
        )

    # Upsert TelegramLink
    result = await db.execute(
        select(TelegramLink).where(TelegramLink.chat_id == chat_id)
    )
    link: TelegramLink | None = result.scalar_one_or_none()
    if link is None:
        link = TelegramLink(chat_id=chat_id, bot_token=bot_token, bot_username=bot_username)
        db.add(link)
    else:
        link.bot_token = bot_token
        link.bot_username = bot_username

    link.webhook_active = True
    await db.flush()

    logger.info("Telegram linked: chat_id=%s bot=@%s webhook=%s", chat_id, bot_username, webhook_url)

    return LinkResponse(
        linked=True,
        bot_username=bot_username,
        message=f"✅ Bot @{bot_username} is now linked. Open it in Telegram and send any message!",
    )


@router.get("/status/{chat_id}", response_model=TelegramStatusResponse)
async def get_link_status(
    chat_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Check whether a chat is currently linked to a Telegram bot."""
    result = await db.execute(
        select(TelegramLink).where(TelegramLink.chat_id == chat_id)
    )
    link: TelegramLink | None = result.scalar_one_or_none()

    if link is None or not link.webhook_active:
        return TelegramStatusResponse(linked=False, bot_username=None)
    return TelegramStatusResponse(linked=True, bot_username=link.bot_username)


@router.delete("/unlink/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_telegram(
    chat_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Remove the Telegram link and delete the webhook from Telegram."""
    result = await db.execute(
        select(TelegramLink).where(TelegramLink.chat_id == chat_id)
    )
    link: TelegramLink | None = result.scalar_one_or_none()
    if link:
        await _delete_webhook(link.bot_token)
        await db.delete(link)
        await db.flush()
