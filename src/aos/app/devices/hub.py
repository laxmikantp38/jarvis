"""The main computer's side: every message from another computer comes through `handle`.

The checks run in this order and the first that fails ends it: rate, shape, known computer,
signature, addressee, purpose, clock, replay. Only then is the body read. The sender hears
"refused" and nothing more; the reason goes to this computer's record.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from aos.app.computer.result import REFUSED
from aos.app.devices.book import About, BookError, DeviceBook, Peer
from aos.app.devices.envelope import (
    PAIR,
    POLL,
    PURPOSES,
    RESULT,
    START,
    Message,
    RateLimit,
    Refused,
    ReplayCache,
    check,
    parse,
    reply_to,
    seal,
)
from aos.app.devices.keys import Identity
from aos.app.devices.mailbox import Mailbox
from aos.app.devices.pairing import Pairing, answer_body
from aos.app.devices.wake import WakeDesk
from aos.app.devices.work import Answer, Work, read_answer

log = logging.getLogger(__name__)

POLL_HOLD_S = 20.0
PER_MINUTE, BURST = 240, 60
UNKNOWN = "unknown computer"
REMOVED = "that computer was removed"
NOT_MAIN = "this is not the main computer any more"

Tell = Callable[[str, dict[str, object]], None]


async def _never() -> bool:
    return False


def _number(body: Mapping[str, Any], name: str) -> float:
    value = body.get(name)
    return float(value) if type(value) in (int, float) else float("nan")  # type: ignore[arg-type]


@dataclass
class Hub:
    identity: Identity
    book: DeviceBook
    pairing: Pairing
    about: Callable[[], About]
    may_send: Callable[[], bool] = lambda: True
    """False while the system is switched off: work that has not started is not let go."""
    tell: Tell = lambda _kind, _facts: None
    now: Callable[[], float] = time.time
    today: Callable[[], str] = str
    hold_s: float = POLL_HOLD_S
    box: Callable[[], Mailbox] = Mailbox
    desk: WakeDesk = field(init=False)
    _boxes: dict[str, Mailbox] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self._replays = ReplayCache(self.now)
        self._rate = RateLimit(PER_MINUTE, BURST)
        self.desk = WakeDesk(self.online, self.identity.id)

    # --- the main computer's own use ----------------------------------------------------------

    def online(self) -> set[str]:
        with self._lock:
            boxes = dict(self._boxes)
        return {ident for ident, box in boxes.items() if box.online()}

    def send(self, ident: str, work: Work) -> Answer:
        """Blocks until the result, or a true reason there is none."""
        if self.book.get(ident) is None:
            return Answer(REFUSED, UNKNOWN, "unknown")
        answer = self._mailbox(ident).put(work)
        if answer.stage not in ("offline", "not_taken"):
            self.desk.used(ident)
        return answer

    def stop(self) -> int:
        """The emergency stop: take back all work that has not started."""
        with self._lock:
            boxes = list(self._boxes.values())
        return sum(box.stop() for box in boxes)

    def forget(self, ident: str) -> None:
        with self._lock:
            box = self._boxes.pop(ident, None)
        if box is not None:
            box.close(REMOVED)

    def close(self) -> None:
        self.pairing.cancel()
        with self._lock:
            boxes, self._boxes = list(self._boxes.values()), {}
        for box in boxes:
            box.close(NOT_MAIN)

    # --- one message --------------------------------------------------------------------------

    async def handle(
        self,
        purpose: str,
        raw: bytes,
        address: str,
        gone: Callable[[], Awaitable[bool]] = _never,
    ) -> bytes:
        """The signed answer; `Refused` when any check fails."""
        if not self._rate.allows(address):
            raise Refused("too many messages")
        if purpose not in PURPOSES:
            raise Refused("no such purpose")
        message = parse(raw)
        if purpose == PAIR:
            return await asyncio.to_thread(self._pair, message, address)
        peer = self._known(message, purpose)
        body = message.content()
        box = self._mailbox(peer.id)
        box.heard()
        about = About.read(body["about"]) if "about" in body else None
        self.book.seen(peer.id, self.now(), address, about)
        said = await self._answer(purpose, peer.id, body, box, gone)
        if self.book.get(peer.id) is None:  # removed while it waited: not one more word
            raise Refused(UNKNOWN)
        return self._sealed(message, said)

    def _known(self, message: Message, purpose: str) -> Peer:
        peer = self.book.get(message.sender)
        if peer is None:
            raise Refused(UNKNOWN)
        check(message, peer.public, to=self.identity.id, purpose=purpose, re="", now=self.now())
        self._replays.take(message)
        return peer

    async def _answer(
        self,
        purpose: str,
        ident: str,
        body: Mapping[str, Any],
        box: Mailbox,
        gone: Callable[[], Awaitable[bool]],
    ) -> dict[str, Any]:
        if purpose == POLL:
            if body.get("hello") is True:  # only "I am here": work given to it would be lost
                return {"work": None}
            work = await box.next(self.hold_s, gone)
            return {"work": work.as_json() if work is not None else None}
        if purpose == START:
            go = self.may_send() and box.start(str(body.get("id", "")))
            return {"go": go}
        if purpose == RESULT:
            taken = box.result(str(body.get("id", "")), read_answer(body))
            if not taken:
                log.info("a result came for work that is over, from %s", ident)
            return {"ok": True}
        return await asyncio.to_thread(self._wake, ident, body)  # WAKE: the last purpose left

    def _wake(self, ident: str, body: Mapping[str, Any]) -> dict[str, Any]:
        event = body.get("event")
        if event == "done":
            self.desk.done(ident)
            return {"answer": True, "why": ""}
        if event == "opened":
            verdict = self.desk.opened(ident)
        elif event == "heard":
            verdict = self.desk.ask(ident, _number(body, "loudness"), _number(body, "age_ms"))
        else:
            raise Refused("no such wake event")
        return {"answer": verdict.answer, "why": verdict.why}

    def _pair(self, message: Message, address: str) -> bytes:
        peer, key = self.pairing.accept(message, self.identity.public, self.now())
        self._replays.take(message)
        try:
            kept = self.book.add(
                replace(peer, address=address, paired_at=self.today(), last_seen=self.now())
            )
        except BookError as problem:
            raise Refused(f"could not be paired: {problem}") from None
        self.forget(kept.id)  # an earlier pairing of the same computer starts afresh
        self.tell("system.device_paired", {"computer": kept.name, "id": kept.id})
        body = answer_body(key, peer.public, self.identity.public, self.about())
        return self._sealed(message, body)

    def _sealed(self, message: Message, body: Mapping[str, Any]) -> bytes:
        raw, _nonce = seal(
            self.identity,
            message.sender,
            reply_to(message.purpose),
            body,
            re=message.nonce,
            now=self.now,
        )
        return raw

    def _mailbox(self, ident: str) -> Mailbox:
        with self._lock:
            return self._boxes.setdefault(ident, self.box())
