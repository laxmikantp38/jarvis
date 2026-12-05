#!/usr/bin/env python
"""Deployable FastAPI webhook example for python-telegram-bot v22.8+.

Run with: uvicorn examples.telegram_webhook_example:app --host 127.0.0.1 --port 8080
The reverse proxy must provide HTTPS and forward requests to port 8080.
See docs/TELEGRAM_WEBHOOK.md for configuration and registration.
"""

from __future__ import annotations

import hmac
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request, Response, status
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

logger = logging.getLogger(__name__)
MAX_BODY_BYTES = 1_048_576
TELEGRAM_SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


@dataclass(frozen=True, slots=True)
class Settings:
    token: str
    webhook_url: str
    webhook_secret: str

    @classmethod
    def from_environment(cls) -> Settings:
        return cls(
            token=os.getenv("AOS_TELEGRAM_TOKEN", "").strip(),
            webhook_url=os.getenv("AOS_TELEGRAM_WEBHOOK_URL", "").strip().rstrip("/"),
            webhook_secret=os.getenv("AOS_TELEGRAM_WEBHOOK_SECRET", "").strip(),
        )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message:
        await update.effective_message.reply_text("Webhook bot is running. Send a message to echo it.")


async def echo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Example handler; replace this with the existing Jarvis intake when integrating."""
    if update.effective_message and update.effective_message.text:
        await update.effective_message.reply_text(f"Echo: {update.effective_message.text}")


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Telegram update failed: %r", update, exc_info=context.error)


def build_bot(settings: Settings) -> Application:
    """Build without polling or a job queue; the HTTP app owns delivery and lifecycle."""
    application = Application.builder().token(settings.token).updater(None).job_queue(None).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, echo))
    application.add_error_handler(on_error)
    return application


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings.from_environment()
    missing = [
        name
        for name, value in (
            ("AOS_TELEGRAM_TOKEN", settings.token),
            ("AOS_TELEGRAM_WEBHOOK_URL", settings.webhook_url),
            ("AOS_TELEGRAM_WEBHOOK_SECRET", settings.webhook_secret),
        )
        if not value
    ]
    if missing:
        raise RuntimeError(f"Missing configuration: {', '.join(missing)}")
    if not settings.webhook_url.startswith("https://"):
        raise RuntimeError("AOS_TELEGRAM_WEBHOOK_URL must use HTTPS")
    if not 1 <= len(settings.webhook_secret) <= 256:
        raise RuntimeError("AOS_TELEGRAM_WEBHOOK_SECRET must be 1-256 characters")
    if any(character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-" for character in settings.webhook_secret):
        raise RuntimeError("AOS_TELEGRAM_WEBHOOK_SECRET may contain only A-Z, a-z, 0-9, _ and -")

    application = build_bot(settings)
    app.state.bot = application
    app.state.webhook_secret = settings.webhook_secret
    app.state.webhook_registered = False

    try:
        await application.initialize()
        await application.start()
        registered = await application.bot.set_webhook(
            url=f"{settings.webhook_url}/telegram",
            secret_token=settings.webhook_secret,
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=False,
        )
        if not registered:
            raise RuntimeError("Telegram rejected webhook registration")
        app.state.webhook_registered = True
        logger.info("Telegram webhook registered")
        yield
    finally:
        # Only remove the registration if this process actually registered it.
        if app.state.webhook_registered:
            await application.bot.delete_webhook(drop_pending_updates=False)
        if application.running:
            await application.stop()
        await application.shutdown()
        logger.info("Telegram webhook stopped")


app = FastAPI(title="Telegram webhook example", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.post("/telegram")
async def telegram_webhook(
    request: Request,
    secret: str | None = Header(default=None, alias=TELEGRAM_SECRET_HEADER),
) -> Response:
    expected = request.app.state.webhook_secret
    if secret is None or not hmac.compare_digest(secret, expected):
        # Deliberately do not reveal whether the path or secret was wrong.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    content_length = request.headers.get("content-length")
    if content_length and (not content_length.isdigit() or int(content_length) > MAX_BODY_BYTES):
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)

    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("Update must be a JSON object")
        application: Application = request.app.state.bot
        update = Update.de_json(data=data, bot=application.bot)
    except (ValueError, TypeError) as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid update") from error

    # PTB's queue is in-memory. This 200 means accepted for processing, not completed.
    # A production integration must persist/dedupe update_id before acknowledgement.
    await application.update_queue.put(update)
    return Response(status_code=status.HTTP_200_OK)


@app.get("/healthz")
async def healthz() -> dict[str, bool]:
    """Local process health only; this never sends a Telegram message."""
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8080)
