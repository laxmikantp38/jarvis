"""Real Telegram calls from the assistant's own user account (a bot cannot place calls).

Pyrogram (an MTProto user session) and py-tgcalls (private 1:1 calls) are optional: both are
imported only when a call is placed or the login runs, so the service starts without them.
It connects for a call and disconnects after it, on its own event loop, so nothing stays
connected while idle. A live call (`talk`) bridges the answered call to a voice conversation
(`telegram_live_call`) instead of playing a file.

Credentials live in the OS keychain only: the api id, the api hash and the session string the
one-time login (`run.py telegram-login`) creates. Nothing here writes them to a file or a log.
The target is fixed at construction: the configured username, and nobody else.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
import os
import shutil
from collections.abc import AsyncIterator, Callable, Coroutine
from pathlib import Path
from typing import Any, Protocol

from aos.adapters.channel.telegram_live_call import Bridge, live_stream
from aos.ports.caller import Caller, CallOutcome, CallResult, StartTalk

log = logging.getLogger(__name__)

API_ID = "telegram_caller_api_id"
API_HASH = "telegram_caller_api_hash"
SESSION = "telegram_caller_session"
CLIENT_NAME = "assistant-caller"
PLAYS = 2
PAUSE_SECONDS = 2.0
LONGEST_PLAY = 120.0
"""A reminder longer than this is cut short; a call is not the place for a speech."""
_DECLINED = ("declined", "busy", "discarded", "rejected")


class Secrets(Protocol):
    def get(self, name: str) -> str | None: ...


Library = Callable[[str], Any]
"""Imports a module by name: `importlib.import_module`, or a fake in tests."""
Length = Callable[[Path], float]


def _length(audio: Path) -> float:
    from aos.adapters.media.ffmpeg_tools import duration  # noqa: PLC0415 - only when calling

    return duration(audio)


class TelegramCaller:
    def __init__(  # noqa: PLR0913 - the credentials and the target, the rest for tests
        self,
        api_id: int,
        api_hash: str,
        session: str,
        target: str,
        *,
        library: Library = importlib.import_module,
        length: Length = _length,
    ) -> None:
        self._api_id = api_id
        self._api_hash = api_hash
        self._session = session
        self._target = target.strip().lstrip("@")
        self._library = library
        self._length = length

    def call(self, audio: Path, *, ring_seconds: int) -> CallResult:
        return self._run(lambda: self._call(audio, ring_seconds))

    def talk(self, start: StartTalk, *, ring_seconds: int) -> CallResult:
        """A live call: when he answers, the call's audio is bridged to `start(audio)`."""
        return self._run(lambda: self._talk(start, ring_seconds))

    def _run(self, work: Callable[[], Coroutine[Any, Any, CallResult]]) -> CallResult:
        if not self._target:
            return CallResult(CallOutcome.FAILED, "no call target is configured")
        try:
            return asyncio.run(work())
        except ImportError as missing:
            reason = f"calling needs kurigram (pyrogram) and py-tgcalls: {missing}"
            return CallResult(CallOutcome.FAILED, reason)
        except Exception as failure:  # never raise: the desk turns this into a voice note
            log.warning("telegram call failed: %s", type(failure).__name__)
            return CallResult(CallOutcome.FAILED, _reason(failure))

    @contextlib.asynccontextmanager
    async def _line(self) -> AsyncIterator[tuple[Any, int]]:
        """Signed in for one call, the call library started and the target resolved."""
        ensure_ffprobe()
        pyrogram = self._library("pyrogram")
        pytgcalls = self._library("pytgcalls")
        client = pyrogram.Client(
            CLIENT_NAME,
            api_id=self._api_id,
            api_hash=self._api_hash,
            session_string=self._session,
            in_memory=True,
        )
        calls = pytgcalls.PyTgCalls(client)
        await client.start()
        try:
            await calls.start()
            user = await client.get_users(self._target)
            yield calls, user.id
        finally:
            await _quietly(client.stop())

    async def _call(self, audio: Path, ring_seconds: int) -> CallResult:
        types = self._library("pytgcalls.types")
        seconds = min(self._length(audio), LONGEST_PLAY)
        async with self._line() as (calls, peer):
            stream = types.MediaStream(str(audio))
            missed = await _ring(calls, peer, stream, ring_seconds)
            if missed is not None:
                return missed
            await self._play_again(calls, peer, stream, seconds)
            return CallResult(CallOutcome.ANSWERED)

    async def _talk(self, start: StartTalk, ring_seconds: int) -> CallResult:
        types = self._library("pytgcalls.types")
        raw = self._library("pytgcalls.types.raw")
        async with self._line() as (calls, peer):
            missed = await _ring(calls, peer, live_stream(types, raw), ring_seconds)
            if missed is not None:
                return missed
            how = await Bridge(calls, types, raw, peer).run(start)
            return CallResult(CallOutcome.ANSWERED, f"live: {how}")

    async def _play_again(self, calls: Any, peer: int, stream: Any, seconds: float) -> None:
        """The first play is running; wait it out, pause, play once more, hang up."""
        await asyncio.sleep(seconds)
        for _ in range(PLAYS - 1):
            await asyncio.sleep(PAUSE_SECONDS)
            try:
                await calls.play(peer, stream)
            except Exception as gone:  # he hung up after hearing it once: still answered
                log.info("call ended before the repeat: %s", type(gone).__name__)
                return
            await asyncio.sleep(seconds)
        await _quietly(calls.leave_call(peer))


async def _ring(calls: Any, peer: int, stream: Any, ring_seconds: int) -> CallResult | None:
    """Ring until he answers (None), or the missed or declined result."""
    try:
        await asyncio.wait_for(calls.play(peer, stream), timeout=ring_seconds)
    except TimeoutError:
        await _quietly(calls.leave_call(peer))
        return CallResult(CallOutcome.MISSED, f"no answer in {ring_seconds} s")
    except Exception as refused:
        if any(word in type(refused).__name__.lower() for word in _DECLINED):
            return CallResult(CallOutcome.DECLINED, _reason(refused))
        raise
    return None


async def _quietly(step: Any) -> None:
    try:
        await step
    except Exception as failure:  # hanging up or stopping a dead connection is not news
        log.debug("ignored while ending a call: %s", type(failure).__name__)


def _reason(failure: BaseException) -> str:
    text = str(failure).strip()
    return f"{type(failure).__name__}: {text}"[:200] if text else type(failure).__name__


def caller_from(secrets: Secrets, target: str, *, enabled: bool) -> Caller | None:
    """The caller when switched on and fully set up; None otherwise (calls become voice notes).

    Read at every call, so a login done while the service runs is used at the next reminder.
    """
    if not enabled or not target.strip():
        return None
    api_id, api_hash, session = (secrets.get(name) or "" for name in (API_ID, API_HASH, SESSION))
    if not (api_id.strip().isdigit() and api_hash and session):
        return None
    return TelegramCaller(int(api_id), api_hash, session, target)


# --- the one-time login ------------------------------------------------------------------------


class LoginError(Exception):
    """A sentence for the terminal."""


class Login:
    """Sign the assistant's account in once and hand back the session string.

    Steps: `send_code(phone)`, then `sign_in(code)` (False: the code was wrong, try again), and
    `password(...)` only if the account has two-step verification. `finish()` returns the
    session and disconnects.
    """

    def __init__(
        self, api_id: int, api_hash: str, library: Library = importlib.import_module
    ) -> None:
        pyrogram = library("pyrogram")
        self._errors = library("pyrogram.errors")
        self._client = pyrogram.Client(
            CLIENT_NAME, api_id=api_id, api_hash=api_hash, in_memory=True
        )
        self._loop = asyncio.new_event_loop()
        self._phone = ""
        self._hash = ""
        self.needs_password = False

    def send_code(self, phone: str) -> None:
        self._phone = phone.strip()
        self._run(self._client.connect())
        sent = self._run(self._client.send_code(self._phone))
        self._hash = sent.phone_code_hash

    def sign_in(self, code: str) -> bool:
        """True when signed in or a password is needed next; False for a wrong code."""
        errors = self._errors
        try:
            self._run(self._client.sign_in(self._phone, self._hash, code.strip()))
        except errors.SessionPasswordNeeded:
            self.needs_password = True
            return True
        except (errors.PhoneCodeInvalid, errors.PhoneCodeEmpty):
            return False
        except errors.PhoneCodeExpired as expired:
            msg = "That code has expired. Run the login again for a new one."
            raise LoginError(msg) from expired
        self.needs_password = False
        return True

    def password(self, secret: str) -> bool:
        try:
            self._run(self._client.check_password(secret))
        except self._errors.PasswordHashInvalid:
            return False
        self.needs_password = False
        return True

    def finish(self) -> str:
        try:
            session: str = self._run(self._client.export_session_string())
        finally:
            self.close()
        return session

    def close(self) -> None:
        try:
            self._run(self._client.disconnect())
        except Exception as failure:  # already disconnected
            log.debug("login disconnect: %s", type(failure).__name__)
        finally:
            self._loop.close()

    def _run(self, step: Any) -> Any:
        return self._loop.run_until_complete(step)


def ensure_ffprobe() -> None:
    """The call library needs ffprobe on PATH; a service started before ffmpeg was installed
    has an old PATH, so look in the usual install places and add the first one found."""
    if shutil.which("ffprobe"):
        return
    home = Path.home()
    candidates = [
        *sorted((home / "AppData/Local/Microsoft/WinGet/Packages").glob("*FFmpeg*/*/bin")),
        Path("C:/ffmpeg/bin"),
        Path("C:/Program Files/ffmpeg/bin"),
        Path("/usr/local/bin"),
        Path("/opt/homebrew/bin"),
    ]
    for folder in candidates:
        if (folder / "ffprobe.exe").is_file() or (folder / "ffprobe").is_file():
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"
            log.info("using ffprobe from %s", folder)
            return
    log.warning("ffprobe was not found; calls need ffmpeg installed")
