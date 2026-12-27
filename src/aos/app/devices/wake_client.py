"""What the voice asks when it hears a name: may this computer answer?

With no other computer paired nothing is asked, sent or waited for. Otherwise there is one worker
thread, so an "it is over" always goes out after the question it belongs to, and the voice waits
`LIMIT_S` at most. No answer means no: two computers talking over each other is worse than one
that stays silent and shows why.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Protocol

from aos.app.devices.wake import Verdict

log = logging.getLogger(__name__)

LIMIT_S = 0.4
"""The main computer's round takes 250 ms; the rest is the way there and back."""
SLOW = "the main computer did not say in time which computer answers"
FAILED = "it is not known which computer answers"


class Desk(Protocol):
    """The service's side (`DeviceCenter`)."""

    @property
    def shared(self) -> bool: ...
    def wake(self, body: Mapping[str, Any]) -> Verdict: ...


_current: list[Desk] = []


def publish(desk: Desk) -> None:
    """The service's one desk, for the live voice in the same process."""
    _current[:] = [desk]


def published() -> Desk | None:
    return _current[0] if _current else None


class WakeTurn:
    def __init__(
        self, desk: Callable[[], Desk | None] = published, limit_s: float = LIMIT_S
    ) -> None:
        self._desk, self._limit_s = desk, limit_s
        self._worker: ThreadPoolExecutor | None = None
        self._held = False
        """The talk is, or may be, ours: `done` has something to give back."""

    @property
    def shared(self) -> bool:
        """Whether there is another computer at all; reads memory only."""
        desk = self._desk()
        return desk is not None and desk.shared

    async def ask(self, name: str, loudness: float, age_ms: float = 0.0) -> Verdict:
        """Before anything is shown, played or opened. `loudness` is 0 to 1."""
        if not self.shared:
            return Verdict(True)
        self._held = True  # until it says no: it may still say yes after we stopped waiting
        body = {"event": "heard", "name": name[:40], "loudness": loudness, "age_ms": age_ms}
        answer = asyncio.wrap_future(self._send(body))
        finished, _ = await asyncio.wait({answer}, timeout=self._limit_s)
        if not finished:
            self.done()
            return Verdict(False, SLOW)
        verdict = answer.result()
        if not verdict.answer:
            self.done()
        return verdict

    def opened(self) -> None:
        """A talk he opened himself (the button, a clap): told, never waited for."""
        if self.shared and not self._held:
            self._held = True
            self._send({"event": "opened"})

    def done(self) -> None:
        """The talk is over, however it ended. Safe to call at any time; never waits."""
        if self._held:
            self._held = False
            self._send({"event": "done"})

    def _send(self, body: dict[str, Any]) -> Future[Verdict]:
        if self._worker is None:
            self._worker = ThreadPoolExecutor(1, "wake-turn")
        return self._worker.submit(self._tell, body)

    def _tell(self, body: dict[str, Any]) -> Verdict:
        desk = self._desk()
        try:
            return desk.wake(body) if desk is not None else Verdict(True)
        except Exception:  # whatever went wrong, silence is the safe answer
            log.warning("could not ask which computer answers", exc_info=True)
            return Verdict(False, FAILED)
