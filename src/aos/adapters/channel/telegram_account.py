"""The assistant's own Telegram account as a messenger: texts, voice notes and files to the owner,
and his replies in that one private chat.

The same account, credentials and library as the caller (`telegram_caller.py`): kurigram, imported
only when the first message goes, with the api id, api hash and session string read from the OS
keychain at every connection. It talks to the configured target only; nothing here takes another
chat id, so it cannot write to or read from anyone else.

It connects on demand, on a small event loop thread of its own, and disconnects once it has been
idle for `IDLE_SECONDS`, so nothing stays connected when no approval is waiting. While the replies
are polled (every 15 s) the one connection is kept, so his username is resolved once, not at
every poll.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import threading
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aos.adapters.channel.telegram_caller import (
    API_HASH,
    API_ID,
    CLIENT_NAME,
    SESSION,
    Library,
    Secrets,
)

from aos.common.assistant_name import NEUTRAL, signed

log = logging.getLogger(__name__)

IDLE_SECONDS = 60.0
SEND_SECONDS = 60.0
UPLOAD_SECONDS = 300.0
HISTORY = 20
"""How far back one read looks: his replies between two polls, with room to spare."""
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}

Step = Callable[[Any, int], Awaitable[Any]]
"""(client, his user id) -> the work to do on the connection."""


class NotSetUp(RuntimeError):
    """No call target, or the keychain lacks the api id, api hash or session."""


@dataclass(frozen=True, slots=True)
class AccountReply:
    id: int
    text: str
    reply_to: int = 0
    """The id of the message this one answers, 0 when it answers none."""
    forwarded: bool = False


class AccountClient:
    def __init__(
        self,
        secrets: Secrets,
        target: str,
        *,
        library: Library = importlib.import_module,
        idle: float = IDLE_SECONDS,
        signature: str = NEUTRAL,
    ) -> None:
        self._signature = signature
        """This computer's name, in front of everything it sends."""
        self._secrets = secrets
        self._target = target.strip().lstrip("@")
        self._library = library
        self._idle = idle
        self._lock = threading.Lock()
        """One step on the connection at a time; also guards opening and closing it."""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._client: Any = None
        self._peer = 0
        self._timer: threading.Timer | None = None
        self._uses = 0

    @property
    def ready(self) -> bool:
        """A target and all three credentials: whether a send can even be tried."""
        try:
            self._credentials()
        except NotSetUp:
            return False
        return True

    # --- what it does ----------------------------------------------------------------------

    def send_text(self, text: str) -> int:
        """The text as a plain message (no formatting); returns the sent message's id."""
        parse = self._plain()

        async def step(client: Any, peer: int) -> Any:
            return await client.send_message(peer, self._sign(text), parse_mode=parse)

        return _id(self._run(step, SEND_SECONDS))

    def send_voice(self, note: Path, caption: str = "") -> int:
        parse = self._plain()

        async def step(client: Any, peer: int) -> Any:
            return await client.send_voice(
                peer, str(note), caption=self._sign(caption), parse_mode=parse
            )

        return _id(self._run(step, UPLOAD_SECONDS))

    def send_file(self, path: Path, caption: str = "") -> int:
        parse = self._plain()
        photo = path.suffix.lower() in PHOTO_SUFFIXES

        async def step(client: Any, peer: int) -> Any:
            send = client.send_photo if photo else client.send_document
            return await send(peer, str(path), caption=self._sign(caption), parse_mode=parse)

        return _id(self._run(step, UPLOAD_SECONDS))

    def _sign(self, text: str) -> str:
        return signed(self._signature, text).rstrip()

    def read_new_replies(self, since: int) -> list[AccountReply]:
        """His text messages in the chat newer than message `since`, oldest first."""

        async def step(client: Any, peer: int) -> list[AccountReply]:
            found: list[AccountReply] = []
            async for message in client.get_chat_history(peer, limit=HISTORY):
                if message.id <= since:
                    break
                if _his(message, peer):
                    raw = getattr(message, "text", None) or getattr(message, "caption", None)
                    text = str(raw or "")
                    if text.strip():
                        reply_to = int(getattr(message, "reply_to_message_id", 0) or 0)
                        passed_on = getattr(message, "forward_date", None) is not None
                        found.append(AccountReply(int(message.id), text, reply_to, passed_on))
            return sorted(found, key=lambda r: r.id)

        replies: list[AccountReply] = self._run(step, SEND_SECONDS)
        return replies

    def latest_id(self) -> int:
        """The newest message id in the chat, either side; 0 for an empty chat."""

        async def step(client: Any, peer: int) -> int:
            async for message in client.get_chat_history(peer, limit=1):
                return int(message.id)
            return 0

        newest: int = self._run(step, SEND_SECONDS)
        return newest

    def close(self) -> None:
        """Disconnect and end the loop thread now; the next step opens them again."""
        with self._lock:
            self._cancel_timer()
            self._shut()

    # --- the connection --------------------------------------------------------------------

    def _run(self, step: Step, timeout: float) -> Any:
        with self._lock:
            self._cancel_timer()
            loop = self._open_loop()
            future = asyncio.run_coroutine_threadsafe(self._on_connection(step), loop)
            try:
                return future.result(timeout)
            except TimeoutError:
                future.cancel()
                self._shut()  # a hung connection is dropped; the next step reconnects
                raise
            finally:
                self._uses += 1
                self._arm_timer(self._uses)

    async def _on_connection(self, step: Step) -> Any:
        if self._client is None:
            await self._connect()
        try:
            return await step(self._client, self._peer)
        except Exception:
            await self._disconnect()  # a broken connection is not reused
            raise

    async def _connect(self) -> None:
        api_id, api_hash, session = self._credentials()
        pyrogram = self._library("pyrogram")
        client = pyrogram.Client(
            CLIENT_NAME,
            api_id=api_id,
            api_hash=api_hash,
            session_string=session,
            in_memory=True,
            no_updates=True,
        )
        await client.connect()
        try:
            user = await client.get_users(self._target)
        except Exception:
            await _quietly(client.disconnect())
            raise
        self._client, self._peer = client, int(user.id)

    async def _disconnect(self) -> None:
        client, self._client, self._peer = self._client, None, 0
        if client is not None:
            await _quietly(client.disconnect())

    def _credentials(self) -> tuple[int, str, str]:
        api_id, api_hash, session = (
            (self._secrets.get(name) or "").strip() for name in (API_ID, API_HASH, SESSION)
        )
        if not (self._target and api_id.isdigit() and api_hash and session):
            msg = "the assistant's Telegram account is not set up (run.py telegram-login)"
            raise NotSetUp(msg)
        return int(api_id), api_hash, session

    def _plain(self) -> Any:
        """No markdown or HTML: the words go exactly as written."""
        return self._library("pyrogram.enums").ParseMode.DISABLED

    def _open_loop(self) -> asyncio.AbstractEventLoop:
        """Call under the lock."""
        if self._loop is not None and self._thread is not None and self._thread.is_alive():
            return self._loop
        loop = asyncio.new_event_loop()
        thread = threading.Thread(target=_serve, args=(loop,), name="tg-account", daemon=True)
        thread.start()
        self._loop, self._thread = loop, thread
        return loop

    def _shut(self) -> None:
        """Disconnect, stop the loop and wait for its thread. Call under the lock."""
        loop, thread = self._loop, self._thread
        self._loop = self._thread = None
        if loop is None:
            return
        if thread is not None and thread.is_alive():
            try:
                asyncio.run_coroutine_threadsafe(self._disconnect(), loop).result(10)
            except Exception as failure:  # already gone: nothing to hang up
                log.debug("account disconnect: %s", type(failure).__name__)
            loop.call_soon_threadsafe(loop.stop)
            thread.join(5)
        self._client, self._peer = None, 0

    def _arm_timer(self, use: int) -> None:
        """Close after `idle` seconds unless something else used the connection meanwhile."""
        timer = threading.Timer(self._idle, lambda: self._close_if_idle(use))
        timer.daemon = True
        self._timer = timer
        timer.start()

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _close_if_idle(self, use: int) -> None:
        with self._lock:
            if self._uses == use:
                self._timer = None
                self._shut()


def _serve(loop: asyncio.AbstractEventLoop) -> None:
    asyncio.set_event_loop(loop)
    try:
        loop.run_forever()
    finally:
        loop.close()


def _his(message: Any, peer: int) -> bool:
    """Written by him, not by us: in his private chat that is every incoming message."""
    if getattr(message, "outgoing", False):
        return False
    sender = getattr(message, "from_user", None)
    return sender is None or int(getattr(sender, "id", peer)) == peer


def _id(message: Any) -> int:
    return int(getattr(message, "id", 0) or 0)


async def _quietly(step: Any) -> None:
    try:
        await step
    except Exception as failure:  # closing a dead connection is not news
        log.debug("ignored while disconnecting: %s", type(failure).__name__)
