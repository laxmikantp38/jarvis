"""A standby computer's side: it connects out to the main computer and waits there for work.

One thread. It listens on nothing. Each reply must be signed by the paired main computer and name
this very request, so an old or copied reply is worth nothing. Work runs through this computer's
own rules (`runner`), at most once per id, and only after the main computer has said "go".
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from aos.app.computer.result import REFUSED, UNVERIFIED
from aos.app.devices.book import About, DeviceBook, Peer
from aos.app.devices.envelope import (
    POLL,
    RESULT,
    START,
    WAKE,
    Refused,
    check,
    parse,
    reply_to,
    seal,
)
from aos.app.devices.keys import Identity
from aos.app.devices.ledger import Ledger
from aos.app.devices.wake import Verdict
from aos.app.devices.work import Answer, Work, fingerprint, read_work

log = logging.getLogger(__name__)

HELLO_S = 5.0
POLL_S = 32.0
"""Longer than the main computer holds a poll, so an idle poll never looks like a fault."""
SEND_S = 10.0
WAKE_S = 1.0
RETRY_S = (2.0, 5.0, 15.0, 30.0, 60.0)
RESULT_TRIES = 3

NO_HUB = "No paired computer is the main one now, or none can be reached."
TURNED_AWAY = (
    "{name} refused this computer. Check that both clocks are right; if they are, it was "
    "removed there: pair the two again."
)
ODD_ANSWER = "An answer from {name} failed a check and was ignored."
EXPIRED = "it came too late, so it was not done"
WRONG_APPROVAL = "the approval was for something else"
CUT_OFF = Answer(REFUSED, "that computer was stopping, so it was not done", "stopped")
HUB_SILENT = "the main computer cannot be reached, so this one stays silent"


class Unreachable(OSError):
    """No answer: off, asleep, not the main one, or no network."""


class TurnedAway(RuntimeError):
    """It answered, and refused."""


class Client(Protocol):
    def post(self, peer: Peer, purpose: str, raw: bytes, timeout: float) -> bytes:
        """The answer's bytes; `Unreachable` or `TurnedAway` otherwise."""
        ...

    def abort(self) -> None:
        """End a call another thread is waiting in."""
        ...


Runner = Callable[[Work, Peer], Answer]


@dataclass
class Agent:
    identity: Identity
    book: DeviceBook
    client: Callable[[], Client]
    runner: Runner
    ledger: Ledger
    about: Callable[[], About]
    now: Callable[[], float] = time.time
    tell: Callable[[str, dict[str, object]], None] = lambda _kind, _facts: None
    hub: Peer | None = None
    """The main computer it is connected to now."""
    problem: str = NO_HUB
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None
    _line: Client | None = None
    _last: str = ""

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="devices-agent", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """No new work from here on; a command already running finishes by itself."""
        self._stop.set()
        self.hub = None
        if self._line is not None:
            self._line.abort()
        if self._thread is not None:
            self._thread.join(2.0)

    # --- the thread ---------------------------------------------------------------------------

    def _run(self) -> None:
        misses = 0
        while not self._stop.is_set():
            try:
                served = self.serve_once()
            except Exception:  # one bad turn must not end the thread
                log.exception("the connection to the main computer failed")
                served = False
            self.hub = None
            self.problem = self.problem or NO_HUB
            if served:
                misses = 0
            self._stop.wait(RETRY_S[min(misses, len(RETRY_S) - 1)])
            misses += 1

    def serve_once(self) -> bool:
        """Find the main computer and work for it until the connection ends; False if none."""
        problem = NO_HUB
        for peer in self._candidates():
            if self._stop.is_set():
                return False
            self._line = self.client()
            try:
                self._poll(peer, hello=True)
                self.hub, self.problem, self._last = peer, "", peer.id
                self._catch_up(peer)
                while not self._stop.is_set() and self.book.get(peer.id) is not None:
                    work = self._poll(peer)
                    if work is not None and not self._stop.is_set():
                        self._do(peer, work)
                return True
            except Unreachable:
                if self.hub is not None:  # it was there a moment ago
                    return True
            except TurnedAway:
                problem = TURNED_AWAY.format(name=peer.name)
                self.hub = None
            except Refused as why:
                self._refused(peer, str(why))
                problem = ODD_ANSWER.format(name=peer.name)
                self.hub = None
        self.problem = problem
        return False

    def _candidates(self) -> list[Peer]:
        """Every paired computer it can call, the last main one first."""
        known = [p for p in self.book.peers() if p.address and p.port and p.public]
        return sorted(known, key=lambda p: p.id != self._last)

    def _refused(self, peer: Peer, why: str) -> None:
        log.warning("an answer from a paired computer was refused: %s", why)
        self.tell("system.device_refused", {"computer": peer.name, "reason": why})

    # --- messages -----------------------------------------------------------------------------

    def _call(
        self, client: Client, peer: Peer, purpose: str, body: Mapping[str, Any], timeout: float
    ) -> dict[str, Any]:
        raw, nonce = seal(self.identity, peer.id, purpose, body, now=self.now)
        answer = parse(client.post(peer, purpose, raw, timeout))
        check(
            answer,
            peer.public,
            to=self.identity.id,
            purpose=reply_to(purpose),
            re=nonce,
            now=self.now(),
        )
        self.book.seen(peer.id, self.now(), "")
        return answer.content()

    def _poll(self, peer: Peer, *, hello: bool = False) -> Work | None:
        assert self._line is not None  # noqa: S101 - set by `serve_once`
        body: dict[str, Any] = {"hello": True, "about": self.about().as_json()} if hello else {}
        said = self._call(self._line, peer, POLL, body, HELLO_S if hello else POLL_S)
        raw = said.get("work")
        return read_work(raw) if raw is not None else None

    def _catch_up(self, peer: Peer) -> None:
        """Results it could not deliver before, and work a restart cut off (unverified)."""
        for ident, answer in self.ledger.untold(peer.id):
            self._report(peer, ident, answer)

    def _report(self, peer: Peer, ident: str, answer: Answer) -> None:
        assert self._line is not None  # noqa: S101 - set by `serve_once`
        for attempt in range(RESULT_TRIES):
            try:
                self._call(self._line, peer, RESULT, {"id": ident, **answer.as_json()}, SEND_S)
                self.ledger.told(ident)
                return
            except Unreachable:
                if attempt == RESULT_TRIES - 1 or self._stop.wait(0.5):
                    raise  # kept, and told at the next connection

    # --- one piece of work --------------------------------------------------------------------

    def _do(self, peer: Peer, work: Work) -> None:
        assert self._line is not None  # noqa: S101 - set by `serve_once`
        problem = self._problem(work)
        if problem:
            self.tell("system.device_refused", {"computer": peer.name, "reason": problem})
            answer = Answer(REFUSED, problem, "checked")
            self._call(self._line, peer, RESULT, {"id": work.id, **answer.as_json()}, SEND_S)
            return
        if not self.ledger.begin(work, peer.id):
            log.warning("work %s was offered again and not run", work.id)
            return
        go = False
        try:
            go = self._call(self._line, peer, START, {"id": work.id}, SEND_S).get("go") is True
        finally:
            if not go:  # taken back, or nobody said go: surely not run
                self.ledger.finish(work.id, Answer(REFUSED, "it was taken back", "taken_back"))
                self.ledger.told(work.id)
        if not go:
            return
        try:
            stopping = self._stop.is_set()
            answer = CUT_OFF if stopping else self.runner(work, peer)
        except Exception as failure:  # nobody knows how far it got
            log.exception("work from the main computer raised")
            answer = Answer(UNVERIFIED, f"{type(failure).__name__} on that computer", "invoke")
        self.ledger.finish(work.id, answer)
        self._report(peer, work.id, answer)

    def _problem(self, work: Work) -> str:
        if self.now() >= work.expires:
            return EXPIRED
        given = work.approval
        if given is not None:
            mine = fingerprint(self.identity.id, work.tool, work.inputs)
            if given.fingerprint != mine:
                return WRONG_APPROVAL
        return ""

    # --- the wake word ------------------------------------------------------------------------

    def wake(self, body: Mapping[str, Any]) -> Verdict:
        """Ask the main computer who answers, on its own short connection."""
        peer = self.hub
        if peer is None:
            return Verdict(False, HUB_SILENT)
        try:
            said = self._call(self.client(), peer, WAKE, body, WAKE_S)
        except (Unreachable, TurnedAway, Refused):
            return Verdict(False, HUB_SILENT)
        return Verdict(said.get("answer") is True, str(said.get("why", ""))[:200])
