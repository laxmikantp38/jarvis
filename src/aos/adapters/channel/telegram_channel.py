"""Telegram, bridged into a synchronous host.

python-telegram-bot is asyncio-only, so it gets one background thread with its
own event loop. Everything crossing that boundary does so through two narrow
calls, which keeps the rest of the system free of async colouring.

Long polling means the connection is outbound: no port is opened, no router is
configured, and nothing about this works differently behind home NAT (AD-5).
Telegram permits one polling connection per token: the single-instance lock keeps it to one per
computer (AD-17), and `app/system/role.py` to one computer. The poller reports conflicts there.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.error import Conflict, TelegramError
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
)
from telegram.request import HTTPXRequest

from aos.adapters.channel.signed_bot import SignedBot
from aos.common.assistant_name import NEUTRAL, unsigned
from aos.common.timeutil import utc_now
from aos.ports.channel import SLASH_COMMANDS, DeliveryResult, InboundMessage, OutboundMessage
from aos.ports.channel import MessageHandler as InboundHandler

if TYPE_CHECKING:
    from collections.abc import Coroutine

from collections.abc import Callable

log = logging.getLogger(__name__)

NAME = "telegram"
STARTUP_TIMEOUT = 30.0
SEND_TIMEOUT = 20.0
UPLOAD_TIMEOUT = 300.0
MAX_VOICE_BYTES = 12 * 1024 * 1024
# Telegram's bot upload ceiling; anything larger is announced by path instead.
MAX_UPLOAD_BYTES = 49 * 1024 * 1024
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_SUFFIXES = {".mp4", ".mov"}
Rows = tuple[tuple[tuple[str, str], ...], ...]
"""Button rows of (label, the words a tap sends)."""



class PollWatch(Protocol):
    """Told how each poll went."""

    def polled(self) -> None: ...

    def conflict(self) -> None: ...

    def interrupted(self) -> None: ...


class _WatchedRequest(HTTPXRequest):
    """The polling connection, telling each answer: the library itself reports only failures."""

    def __init__(self, watch: PollWatch) -> None:
        super().__init__(connection_pool_size=1)
        self._watch = watch

    async def do_request(self, *args: Any, **kwargs: Any) -> tuple[int, bytes]:
        code, payload = await super().do_request(*args, **kwargs)
        if code == HTTPStatus.OK:
            self._watch.polled()
        elif code == HTTPStatus.CONFLICT:
            self._watch.conflict()
        return code, payload


Transcribe = Callable[[Path], str]
VoiceNote = Callable[[str], Path]
"""Text in, an OGG/Opus file out; raises on any failure so the caller can fall back to text."""


class TelegramChannel:
    def __init__(  # noqa: PLR0913, PLR0917 - the bot, then optional helpers
        self,
        token: str,
        chat_id: str,
        transcribe: Transcribe | None = None,
        voice_note: VoiceNote | None = None,
        inbox: Path | None = None,
        owner_id: str = "",
        watch: PollWatch | None = None,
        signature: str = NEUTRAL,
    ) -> None:
        self._signature = signature
        """This computer's name, in front of everything the bot sends."""
        self._watch = watch
        self._token = token
        self._chat_id = chat_id
        self._owner_id = owner_id or chat_id
        """His own Telegram user id; in a private chat it is the chat id."""
        self._transcribe = transcribe
        self._voice_note = voice_note
        self._inbox = inbox or Path.home() / ".aos-voice"
        self._loop: asyncio.AbstractEventLoop | None = None
        self._application: Application[Any, Any, Any, Any, Any, Any] | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._failure: BaseException | None = None
        self._handler: InboundHandler | None = None
        self._username = ""

    @property
    def name(self) -> str:
        return NAME

    @property
    def reaches_a_real_person(self) -> bool:
        return True

    @property
    def connected(self) -> bool:
        """Polling started and its thread is still alive."""
        thread = self._thread
        return (
            self._ready.is_set()
            and self._failure is None
            and thread is not None
            and thread.is_alive()
        )

    # --- lifecycle -------------------------------------------------------

    def start(self, on_message: InboundHandler) -> None:
        self._handler = on_message
        self._ready.clear()  # it can be stopped and started again (standby and back)
        self._failure = None
        self._thread = threading.Thread(target=self._run_loop, name="telegram", daemon=True)
        self._thread.start()
        if not self._ready.wait(STARTUP_TIMEOUT):
            msg = "Telegram did not finish starting within 30s"
            raise TimeoutError(msg)
        if self._failure is not None:
            raise self._failure
        log.info("telegram connected by long polling")

    def stop(self) -> None:
        loop, thread = self._loop, self._thread
        self._loop = self._application = self._thread = None
        if loop is None or thread is None:
            return
        with contextlib.suppress(RuntimeError):  # already closed
            loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=10)
        log.info("telegram stopped")

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        application = None
        try:
            application = loop.run_until_complete(self._start_polling())
            self._ready.set()
            loop.run_forever()
        except BaseException as exc:
            self._failure = exc
            self._ready.set()
        finally:
            with contextlib.suppress(Exception):
                loop.run_until_complete(self._shutdown(application))
            loop.close()

    async def _start_polling(self) -> Any:
        polling = _WatchedRequest(self._watch) if self._watch is not None else None
        bot = SignedBot(self._token, self._signature, polling)
        application = ApplicationBuilder().bot(bot).build()
        # Only his chat. The bot can run commands on this machine, so a
        # stranger who finds it must get silence, not a refusal to probe.
        # And only him in it: the sender must be his own user id, never a bot.
        mine = filters.Chat(chat_id=int(self._chat_id)) & filters.User(user_id=int(self._owner_id))
        # Commands too: the intake reads a leading slash, so none is dropped here.
        application.add_handler(MessageHandler(mine & filters.TEXT, self._on_update))
        application.add_handler(
            MessageHandler(mine & (filters.VOICE | filters.AUDIO), self._on_voice)
        )
        application.add_handler(CallbackQueryHandler(self._on_button))
        await application.initialize()
        await application.start()
        self._username = application.bot.username or ""
        if application.updater is not None:
            await application.updater.start_polling(
                drop_pending_updates=False, error_callback=self._poll_failed
            )
        self._application = application
        await self._register_menu(application)
        return application

    def _poll_failed(self, failure: TelegramError) -> None:
        """No traceback: a conflict is the other computer (told once by the role keeper), and
        anything else is retried by the library. Only the kind is logged, never an address."""
        if isinstance(failure, Conflict):
            return
        if self._watch is not None:
            self._watch.interrupted()
        log.warning("telegram polling failed: %s; trying again", type(failure).__name__)

    async def _register_menu(self, application: Any) -> None:
        """The command menu in the chat. A failure is logged, never fatal."""
        try:
            await application.bot.set_my_commands(
                [BotCommand(name, what) for name, what in SLASH_COMMANDS]
            )
        except Exception as failure:  # the menu is a convenience; typing a command still works
            log.warning("could not register the telegram command menu: %s", failure)

    async def _shutdown(self, application: Any) -> None:
        if application is None:
            return
        if application.updater is not None:
            await application.updater.stop()
        await application.stop()
        await application.shutdown()

    # --- inbound ---------------------------------------------------------

    async def _on_update(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.message
        if message is None or message.text is None or self._handler is None:
            return
        if self._stranger(message):
            return
        text = addressed_text(message.text, self._username)
        if text is None:
            return  # a command aimed at some other bot
        quoted = getattr(message, "reply_to_message", None)
        inbound = InboundMessage(
            channel=NAME,
            external_id=str(message.message_id),
            sender=str(message.chat_id),
            text=text,
            received_at=utc_now(),
            reply_to_text=unsigned(self._signature, quoted.text or quoted.caption or "")
            if quoted is not None
            else "",
            secondhand=_secondhand(message),
        )
        # Hand back to the synchronous world; intake owns what happens next.
        await asyncio.get_running_loop().run_in_executor(None, self._handler, inbound)

    async def _on_voice(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message = update.message
        if message is None or self._handler is None:
            return
        voice = message.voice or message.audio
        if voice is None or self._stranger(message):
            return
        if self._transcribe is None:
            await message.reply_text("I cannot hear voice notes until a speech key is set up.")
            return
        if (getattr(voice, "file_size", 0) or 0) > MAX_VOICE_BYTES:
            await message.reply_text("That voice note is too long; keep it under a minute or two.")
            return
        self._inbox.mkdir(parents=True, exist_ok=True)
        target = self._inbox / f"{message.message_id}.ogg"
        loop = asyncio.get_running_loop()
        try:
            handle = await context.bot.get_file(voice.file_id)
            await handle.download_to_drive(target)
            text = await loop.run_in_executor(None, self._transcribe, target)
        except Exception as failure:  # a download or speech failure is said, never a crash
            log.warning("could not read a voice note: %s", failure)
            await message.reply_text(f"I could not read that voice note: {failure}")
            return
        finally:
            target.unlink(missing_ok=True)
        if not text.strip():
            await message.reply_text("I could not make out that voice note.")
            return
        await message.reply_text(f"Heard: {text}")
        inbound = InboundMessage(
            channel=NAME,
            external_id=str(message.message_id),
            sender=str(message.chat_id),
            text=text,
            received_at=utc_now(),
            voice=True,
            secondhand=_secondhand(message),
        )
        await loop.run_in_executor(None, self._handler, inbound)

    async def _on_button(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        """A button tap arrives as the same words he could have typed."""
        query = update.callback_query
        if query is None or self._handler is None or query.data is None:
            return
        if query.message is None or str(query.message.chat.id) != self._chat_id:
            return
        if not self.from_owner(query.from_user):  # another person's tap in the chat
            await query.answer("Only the owner can answer this.")
            return
        await query.answer()
        inbound = InboundMessage(
            channel=NAME,
            external_id=f"cb-{query.id}",
            sender=self._chat_id,
            text=query.data,
            received_at=utc_now(),
        )
        await asyncio.get_running_loop().run_in_executor(None, self._handler, inbound)

    def from_owner(self, user: Any) -> bool:
        """His own account: the owner's user id, and never a bot (nor this bot's own echo)."""
        if user is None or getattr(user, "is_bot", False):
            return False
        return str(getattr(user, "id", "")) == self._owner_id

    def _stranger(self, message: Any) -> bool:
        """Sent by someone else, or by a bot. The polling filter already holds the chat to his
        user id; this is the second check, on the message itself."""
        sender = getattr(message, "from_user", None)
        return sender is not None and not self.from_owner(sender)

    # --- outbound --------------------------------------------------------

    def send_card(self, text: str, media: tuple[Path, ...], rows: Rows) -> DeliveryResult:
        """A post's approval card: the media, the card as its caption, and the buttons."""
        from aos.adapters.channel.telegram_cards import Cards  # noqa: PLC0415 - one-way import

        return Cards(self).send(text, media, rows)

    def send(self, message: OutboundMessage) -> DeliveryResult:
        application = self._application
        if self._loop is None or application is None:
            return DeliveryResult(NAME, delivered=False, detail="not started")
        try:
            text = message.rendered()
            self._await(
                application.bot.send_message(
                    chat_id=self._chat_id,
                    text=text[:4000],
                    reply_markup=_buttons(message.approvals, message.feedback),
                )
            )
        except (TelegramError, TimeoutError, RuntimeError) as exc:
            log.warning("telegram delivery failed: %s", exc)
            return DeliveryResult(NAME, delivered=False, detail=str(exc))
        if message.voice:
            # Speaking takes seconds to minutes; the caller holds the scheduler lock, so it
            # must not wait. The text is already out; the voice follows on its own thread.
            threading.Thread(
                target=self._send_voice, args=(message,), name="telegram-voice", daemon=True
            ).start()
        return DeliveryResult(NAME, delivered=True)

    def _send_voice(self, message: OutboundMessage) -> str | None:
        """The message spoken, after its text went out; a failure is noted, never raised."""
        application = self._application
        if self._voice_note is None or application is None:
            return "text sent; voice is not set up"
        spoken = ". ".join(part for part in (message.title, message.body) if part)
        try:
            note = self._voice_note(spoken)
            with note.open("rb") as handle:
                self._await_upload(application.bot.send_voice(self._chat_id, handle))
        except Exception as failure:  # text already went; the voice is the extra
            log.warning("voice version of %s not sent: %s", message.dedupe_key, failure)
            return f"text sent; voice failed: {failure}"
        return None

    def send_voice_note(self, note: Path, caption: str = "") -> DeliveryResult:
        """A voice message with its text as the caption. Blocks for the upload."""
        application = self._application
        if self._loop is None or application is None:
            return DeliveryResult(NAME, delivered=False, detail="not started")
        try:
            with note.open("rb") as handle:
                self._await_upload(
                    application.bot.send_voice(self._chat_id, handle, caption=caption[:1000])
                )
        except (TelegramError, TimeoutError, RuntimeError, OSError) as exc:
            log.warning("telegram voice note failed: %s", exc)
            return DeliveryResult(NAME, delivered=False, detail=str(exc))
        return DeliveryResult(NAME, delivered=True)

    def _await_upload(self, coroutine: Coroutine[Any, Any, Any]) -> Any:
        assert self._loop is not None  # noqa: S101 - guarded by the caller
        return asyncio.run_coroutine_threadsafe(coroutine, self._loop).result(UPLOAD_TIMEOUT)

    def _await(self, coroutine: Coroutine[Any, Any, Any]) -> Any:
        assert self._loop is not None  # noqa: S101 - guarded by the caller
        return asyncio.run_coroutine_threadsafe(coroutine, self._loop).result(SEND_TIMEOUT)

    def send_file(self, path: Path, caption: str = "") -> DeliveryResult:
        """A render or a screenshot, so he can judge it on the phone; `detail` is its message id."""
        application = self._application
        if self._loop is None or application is None:
            return DeliveryResult(NAME, delivered=False, detail="not started")
        if not path.is_file() or path.stat().st_size > MAX_UPLOAD_BYTES:
            return DeliveryResult(NAME, delivered=False, detail=f"cannot upload {path.name}")
        bot = application.bot
        suffix = path.suffix.lower()
        try:
            with path.open("rb") as handle:
                if suffix in PHOTO_SUFFIXES:
                    call = bot.send_photo(self._chat_id, handle, caption=caption[:1000])
                elif suffix in VIDEO_SUFFIXES:
                    call = bot.send_video(self._chat_id, handle, caption=caption[:1000])
                else:
                    call = bot.send_document(self._chat_id, handle, caption=caption[:1000])
                sent = asyncio.run_coroutine_threadsafe(call, self._loop).result(UPLOAD_TIMEOUT)
        except (TelegramError, TimeoutError, RuntimeError, OSError) as exc:
            log.warning("telegram upload failed: %s", exc)
            return DeliveryResult(NAME, delivered=False, detail=str(exc))
        return DeliveryResult(NAME, delivered=True, detail=str(getattr(sent, "message_id", "")))


def addressed_text(text: str, username: str) -> str | None:
    """The message with our own `@bot` suffix removed; None if it names another bot.

    While our username is unknown only a command with no suffix is accepted.
    """
    if not text.startswith("/"):
        return text
    head, space, rest = text.partition(" ")
    command, at, bot = head.partition("@")
    if not at:
        return text
    if username and bot.lower() == username.lower():
        return f"{command}{space}{rest}"
    return None


def _secondhand(message: Any) -> bool:
    """Forwarded from elsewhere, or not in a private chat."""
    forwarded = getattr(message, "forward_origin", None) is not None
    return forwarded or getattr(getattr(message, "chat", None), "type", "private") != "private"


def _buttons(approvals: tuple[str, ...], feedback: str = "") -> InlineKeyboardMarkup | None:
    """One-tap answers under an approval message, or a good / poor pair under a final reply."""
    ids = list(dict.fromkeys(approvals))
    if not ids:
        if not feedback:
            return None
        return InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("👍", callback_data=f"/rate good {feedback}"),
                    InlineKeyboardButton("👎", callback_data=f"/rate poor {feedback}"),
                ]
            ]
        )
    rows: list[list[InlineKeyboardButton]] = []
    several = len(ids) > 1  # the id on the button only when one message asks about several
    for i in ids[:4]:
        mark = f" {i}" if several else ""
        rows.append(
            [
                InlineKeyboardButton(f"✅ Approve{mark}", callback_data=f"approve {i}"),
                InlineKeyboardButton(f"❌ Decline{mark}", callback_data=f"deny {i}"),
            ]
        )
        rows.append([InlineKeyboardButton("Request changes", callback_data=f"changes {i}")])
    return InlineKeyboardMarkup(rows)
