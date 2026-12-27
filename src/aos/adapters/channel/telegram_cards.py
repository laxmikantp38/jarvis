"""A post's approval card on Telegram: its media, the card as Telegram HTML, real buttons.

A card too long for a media caption follows the media as its own message; one too long even
for that goes as plain text, so a card is never lost to a formatting error.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, InputMediaVideo
from telegram.error import TelegramError

from aos.adapters.channel.telegram_channel import (
    MAX_UPLOAD_BYTES,
    NAME,
    SEND_TIMEOUT,
    UPLOAD_TIMEOUT,
    VIDEO_SUFFIXES,
    Rows,
)
from aos.ports.channel import DeliveryResult

if TYPE_CHECKING:
    from aos.adapters.channel.telegram_channel import TelegramChannel

log = logging.getLogger(__name__)

CAPTION_LIMIT = 1024 - 40
"""Telegram's limit for a photo or video caption, less room for the name in front; a longer card
follows the media as text."""
MESSAGE_LIMIT = 4000
"""Under Telegram's 4,096 for a message; a card longer than this goes plain."""
SHORT_CAPTION = 900


class Cards:
    """A post's approval card: its media with the card as caption, and real buttons."""

    def __init__(self, channel: TelegramChannel) -> None:
        self._channel = channel

    def send(self, text: str, media: tuple[Path, ...], rows: Rows) -> DeliveryResult:
        channel = self._channel
        application = channel._application
        loop = channel._loop
        if loop is None or application is None:
            return DeliveryResult(NAME, delivered=False, detail="not started")
        bot, chat = application.bot, channel._chat_id
        keyboard = keyboard_of(rows)
        files = [f for f in media if f.is_file() and f.stat().st_size <= MAX_UPLOAD_BYTES]
        fits = len(text) <= CAPTION_LIMIT
        try:
            if len(files) > 1:
                self._group(files, loop)
            elif files:
                caption = text if fits else _short(text)
                markup = keyboard if fits else None
                self._one(files[0], caption, markup, loop, html=fits)
                if fits:
                    return DeliveryResult(NAME, delivered=True)
            body, mode = (text, "HTML") if len(text) <= MESSAGE_LIMIT else (_plain(text), None)
            call = bot.send_message(
                chat_id=chat, text=body[:MESSAGE_LIMIT], reply_markup=keyboard, parse_mode=mode
            )
            asyncio.run_coroutine_threadsafe(call, loop).result(SEND_TIMEOUT)
        except (TelegramError, TimeoutError, RuntimeError, OSError) as exc:
            log.warning("telegram card failed: %s", exc)
            return DeliveryResult(NAME, delivered=False, detail=str(exc))
        return DeliveryResult(NAME, delivered=True)

    def _one(
        self,
        file: Path,
        caption: str,
        markup: InlineKeyboardMarkup | None,
        loop: asyncio.AbstractEventLoop,
        *,
        html: bool,
    ) -> None:
        bot = self._channel._application.bot  # type: ignore[union-attr]
        chat = self._channel._chat_id
        mode = "HTML" if html else None
        with file.open("rb") as handle:
            if file.suffix.lower() in VIDEO_SUFFIXES:
                call = bot.send_video(
                    chat, handle, caption=caption, reply_markup=markup, parse_mode=mode
                )
            else:
                call = bot.send_photo(
                    chat, handle, caption=caption, reply_markup=markup, parse_mode=mode
                )
            asyncio.run_coroutine_threadsafe(call, loop).result(UPLOAD_TIMEOUT)

    def _group(self, files: list[Path], loop: asyncio.AbstractEventLoop) -> None:
        """A carousel as one album; the card and its buttons follow it as a message."""
        bot = self._channel._application.bot  # type: ignore[union-attr]
        chat = self._channel._chat_id
        album = [
            InputMediaVideo(f.read_bytes())
            if f.suffix.lower() in VIDEO_SUFFIXES
            else InputMediaPhoto(f.read_bytes())
            for f in files[:10]
        ]
        call = bot.send_media_group(chat, album)
        asyncio.run_coroutine_threadsafe(call, loop).result(UPLOAD_TIMEOUT)


def keyboard_of(rows: Rows) -> InlineKeyboardMarkup | None:
    built = [
        [InlineKeyboardButton(label, callback_data=data[:64]) for label, data in row]
        for row in rows
    ]
    return InlineKeyboardMarkup(built) if built else None


def _plain(text: str) -> str:
    """A card's HTML as plain text, for where its markup cannot go."""
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def _short(text: str) -> str:
    """The card's first lines, plain, for the media's caption; the full card follows at once."""
    head = _plain(text)[:SHORT_CAPTION].rsplit("\n", 1)[0]
    return f"{head}\n(full details below)"
