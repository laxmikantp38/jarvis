"""One signed message between two of his computers, and the checks every one must pass.

Signed over the sender, the computer it is for, the purpose, the request it answers, the body's
hash, the time and a nonce, so a message cannot be changed, sent on to another computer, used for
another purpose, or used twice. A failed check raises `Refused` with a reason for this computer's
own log; the sender is never told it.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from aos.app.devices.keys import IDENT, SIGNATURE, Identity, signed_by

VERSION = "aos-devices-1"
MAX_BYTES = 32_768
CLOCK_WINDOW_MS = 60_000
MAX_TIME_MS = 2**53
"""Beyond any clock; a larger number cannot even be compared with one."""
NONCE = re.compile(r"[0-9a-f]{32}")
FIELDS = frozenset({"from", "to", "purpose", "re", "time", "nonce", "body", "sig"})
PAIR, POLL, START, RESULT, WAKE = "pair", "poll", "start", "result", "wake"
PURPOSES = frozenset({PAIR, POLL, START, RESULT, WAKE})
MAX_NONCES = 2_000
MAX_KEYS = 256

Clock = Callable[[], float]


class Refused(Exception):
    """A message that failed a check. The text is for this computer's record only."""


@dataclass(frozen=True, slots=True)
class Message:
    sender: str
    to: str
    purpose: str
    re: str
    at_ms: int
    nonce: str
    body: str
    signature: str

    def signed(self) -> bytes:
        digest = hashlib.sha256(self.body.encode()).hexdigest()
        parts = [VERSION, self.sender, self.to, self.purpose, self.re, digest, self.at_ms]
        return json.dumps([*parts, self.nonce], separators=(",", ":")).encode()

    def content(self) -> dict[str, Any]:
        try:
            found = json.loads(self.body)
        except (ValueError, RecursionError):
            raise Refused("the body is not JSON") from None
        if not isinstance(found, dict):
            raise Refused("the body is not an object")
        if not _writable(json.dumps(found, ensure_ascii=False)):
            raise Refused("the body holds broken text")
        return found


def _writable(text: str) -> bool:
    """False for half a character (a lone surrogate), which JSON lets through and UTF-8 not."""
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True


def reply_to(purpose: str) -> str:
    return f"reply:{purpose}"


def seal(  # noqa: PLR0913 - what is signed
    identity: Identity,
    to: str,
    purpose: str,
    body: Mapping[str, Any],
    *,
    re: str = "",
    now: Clock = time.time,
) -> tuple[bytes, str]:
    """The bytes to send, and their nonce (the answer must name it)."""
    text = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    nonce = secrets.token_hex(16)
    unsigned = Message(identity.id, to, purpose, re, int(now() * 1000), nonce, text, "")
    wire = {
        "from": unsigned.sender,
        "to": to,
        "purpose": purpose,
        "re": re,
        "time": unsigned.at_ms,
        "nonce": nonce,
        "body": text,
        "sig": identity.sign(unsigned.signed()),
    }
    return json.dumps(wire, ensure_ascii=False).encode(), nonce


def parse(raw: bytes) -> Message:
    """The message, by shape only: nothing in it is to be believed before `check`."""
    if len(raw) > MAX_BYTES:
        raise Refused("too large")
    try:
        wire = json.loads(raw)
    except (ValueError, RecursionError):
        raise Refused("not JSON") from None
    if not isinstance(wire, dict) or set(wire) != FIELDS:
        raise Refused("wrong fields")
    at_ms = wire.pop("time")
    if type(at_ms) is not int or not all(isinstance(v, str) for v in wire.values()):
        raise Refused("wrong types")
    if not 0 <= at_ms <= MAX_TIME_MS:
        raise Refused("no such time")
    if not all(_writable(v) for v in wire.values()):
        raise Refused("broken text")
    for name, pattern in (("from", IDENT), ("nonce", NONCE), ("sig", SIGNATURE)):
        if not pattern.fullmatch(wire[name]):
            raise Refused(f"bad {name}")
    return Message(
        wire["from"], wire["to"], wire["purpose"], wire["re"], at_ms, wire["nonce"], wire["body"],
        wire["sig"],
    )  # fmt: skip


def check(  # noqa: PLR0913 - what must match
    message: Message, public: str, *, to: str, purpose: str, re: str, now: float
) -> None:
    """Signature first, so nothing else is said about a message its sender did not write."""
    if not signed_by(public, message.signature, message.signed()):
        raise Refused("bad signature")
    if message.to != to:
        raise Refused("meant for another computer")
    if message.purpose != purpose:
        raise Refused("wrong purpose")
    if message.re != re:
        raise Refused("answers another request")
    if abs(now * 1000 - message.at_ms) > CLOCK_WINDOW_MS:
        raise Refused("outside the 60 second window (check both clocks)")


class ReplayCache:
    """Each nonce once. Kept for longer than a message can be valid; when full it refuses.

    It starts empty, so a message signed before the start is refused too: a restart opens no gap.
    """

    def __init__(self, now: Clock = time.time) -> None:
        self._now = now
        self._since = now()
        self._seen: dict[str, dict[str, float]] = {}
        self._lock = threading.Lock()

    def take(self, message: Message) -> None:
        """Call only after `check`: strangers must not be able to fill it."""
        now = self._now()
        if message.at_ms < int(self._since * 1000):
            raise Refused("signed before this listener started")
        with self._lock:
            seen = self._seen.setdefault(message.sender, {})
            old = now - 2.5 * CLOCK_WINDOW_MS / 1000
            for nonce in [n for n, at in seen.items() if at < old]:
                del seen[nonce]
            if message.nonce in seen:
                raise Refused("replayed")
            if len(seen) >= MAX_NONCES:
                raise Refused("too many messages")
            seen[message.nonce] = now


class RateLimit:
    """So many calls a minute for each key, with a short burst."""

    def __init__(
        self, per_minute: int, burst: int, now: Callable[[], float] = time.monotonic
    ) -> None:
        self._rate, self._burst, self._now = per_minute / 60, float(burst), now
        self._left: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allows(self, key: str) -> bool:
        with self._lock:
            now = self._now()
            if key not in self._left and len(self._left) >= MAX_KEYS:
                full = self._burst / self._rate
                self._left = {k: v for k, v in self._left.items() if now - v[1] < full}
                if len(self._left) >= MAX_KEYS:
                    return False
            left, at = self._left.get(key, (self._burst, now))
            left = min(self._burst, left + (now - at) * self._rate)
            allowed = left >= 1
            self._left[key] = (left - 1 if allowed else left, now)
            return allowed
