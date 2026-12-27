"""Pairing two computers with a one-time code he reads from one screen and types on the other.

The code is never sent. Each side proves it knows it with a keyed hash over both public keys, so
a computer in between can neither pair itself nor swap a key. The code is slow to test (scrypt),
lives five minutes, allows five tries and works once.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from aos.app.devices.book import About, Peer
from aos.app.devices.envelope import NONCE, PAIR, Message, Refused, check
from aos.app.devices.keys import PUBLIC, id_of

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
CODE_CHARS = 8
CODE_FOR_S = 300.0
TRIES = 5
_PROOF = re.compile(r"[0-9a-f]{64}")
_SALT = b"aos-devices-pairing-1:"


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_CHARS))


def cleaned(code: str) -> str:
    """As typed: small letters, spaces and dashes do not matter."""
    return re.sub(r"[\s\-]", "", code).upper()


def stretched(code: str, salt: str) -> bytes:
    """About 50 ms and 16 MB for each guess."""
    return hashlib.scrypt(code.encode(), salt=_SALT + salt.encode(), n=2**14, r=8, p=1, dklen=32)


def proof(key: bytes, side: str, agent: str, hub: str, about: object) -> str:
    material = json.dumps([side, agent, hub, about], sort_keys=True, ensure_ascii=False)
    return hmac.new(key, material.encode(), hashlib.sha256).hexdigest()


@dataclass
class _Open:
    code: str
    until: float
    tries: int = TRIES


class Pairing:
    """The main computer's side: at most one code at a time."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._open: _Open | None = None

    def open(self) -> str:
        with self._lock:
            code = new_code()
            self._open = _Open(code, self._clock() + CODE_FOR_S)
            return code

    def cancel(self) -> None:
        with self._lock:
            self._open = None

    def state(self) -> dict[str, int] | None:
        """Seconds and tries left, never the code."""
        with self._lock:
            found = self._current()
            if found is None:
                return None
            return {"seconds": int(found.until - self._clock()), "tries": found.tries}

    def accept(self, message: Message, own_public: str, now: float) -> tuple[Peer, bytes]:
        """The other computer, once it has proved the code; and the key for proving it back."""
        body = message.content()
        public, given = str(body.get("public", "")), str(body.get("proof", ""))
        if not PUBLIC.fullmatch(public) or id_of(public) != message.sender:
            raise Refused("the key does not match the id")
        if public == own_public:
            raise Refused("a computer cannot pair with itself")
        check(message, public, to="", purpose=PAIR, re="", now=now)
        salt = str(body.get("salt", ""))
        if not _PROOF.fullmatch(given) or not NONCE.fullmatch(salt):
            raise Refused("no proof of the code")
        with self._lock:  # one guess at a time, counted before it is tested
            found = self._current()
            if found is None:
                raise Refused("no pairing is open")
            found.tries -= 1
            key = stretched(found.code, salt)
            right = hmac.compare_digest(proof(key, "agent", public, "", body.get("about")), given)
            if right or found.tries <= 0:
                self._open = None
            if not right:
                raise Refused("wrong pairing code")
        return _peer(message.sender, public, About.read(body.get("about"))), key

    def _current(self) -> _Open | None:
        if self._open is not None and self._clock() >= self._open.until:
            self._open = None
        return self._open


def request_body(code: str, public: str, about: About) -> tuple[dict[str, Any], bytes]:
    """What the joining computer sends, and the key the answer must prove."""
    salt, said = secrets.token_hex(16), about.as_json()
    key = stretched(cleaned(code), salt)
    told = proof(key, "agent", public, "", said)
    return {"public": public, "about": said, "salt": salt, "proof": told}, key


def answer_body(key: bytes, agent: str, hub: str, about: About) -> dict[str, Any]:
    said = about.as_json()
    return {"public": hub, "about": said, "proof": proof(key, "hub", agent, hub, said)}


def main_computer(message: Message, key: bytes, own_public: str) -> Peer:
    """The main computer, once its answer has proved the code too."""
    body = message.content()
    public, given = str(body.get("public", "")), str(body.get("proof", ""))
    if not PUBLIC.fullmatch(public) or id_of(public) != message.sender:
        raise Refused("the key does not match the id")
    right = proof(key, "hub", own_public, public, body.get("about"))
    if not _PROOF.fullmatch(given) or not hmac.compare_digest(right, given):
        raise Refused("it did not prove the code")
    return _peer(message.sender, public, About.read(body.get("about")))


def _peer(ident: str, public: str, about: About) -> Peer:
    return Peer(
        id=ident,
        public=public,
        name=about.host,
        host=about.host,
        os=about.os,
        capabilities=about.capabilities,
        aliases=("mac",) if about.os == "mac" else (),
        port=about.port,
    )
