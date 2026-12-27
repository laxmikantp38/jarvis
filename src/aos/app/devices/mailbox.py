"""The work waiting for one computer, on the main computer's side.

Work moves one way: queued, handed over, started, done. It counts as started only when the other
computer has asked and been told to go, so anything given up before that has surely not run, and
anything lost after it is unverified. Nothing is ever handed over twice.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from aos.app.computer.result import FAILED, NEEDS_APPROVAL, REFUSED, UNVERIFIED
from aos.app.devices.work import Answer, Work

QUEUED, HANDED, STARTED, OVER = "queued", "handed", "started", "over"
MAX_WAITING = 5
START_S = 10.0
RUN_S = 120.0
GRACE_S = 8.0
"""Between two polls a computer still counts as online."""
LOOK_S = 2.0

BUSY = "it still has other work waiting"
NOT_TAKEN = "it did not answer, so nothing was done"
NO_RESULT = "it started, but no result came back; look at that computer before trying again"
STOPPED = "stopped before it began"


@dataclass
class _Job:
    work: Work
    state: str = QUEUED
    since: float = 0.0
    answer: Answer | None = None


@dataclass
class Mailbox:
    clock: Callable[[], float] = time.monotonic
    start_s: float = START_S
    run_s: float = RUN_S
    _jobs: deque[_Job] = field(default_factory=deque)
    _changed: threading.Condition = field(default_factory=threading.Condition)
    _polls: int = 0
    _turn: int = 0
    _waiter: tuple[asyncio.AbstractEventLoop, asyncio.Event] | None = None
    _heard: float = -1e9
    _closed: bool = False

    # --- the main computer's own threads ------------------------------------------------------

    def online(self) -> bool:
        with self._changed:
            return self._online()

    def _online(self) -> bool:
        working = any(j.state == STARTED for j in self._jobs)
        return not self._closed and (
            self._polls > 0 or working or self.clock() - self._heard < GRACE_S
        )

    def put(self, work: Work) -> Answer:
        """Hand the work over and wait for its result, or for a true reason there is none."""
        job = _Job(work, since=self.clock())
        with self._changed:
            if self._closed or not self._online():
                return Answer(FAILED, NOT_TAKEN, "offline")
            if len(self._jobs) >= MAX_WAITING:
                return Answer(REFUSED, BUSY, "busy")
            self._jobs.append(job)
            self._wake()
            try:
                while job.answer is None:
                    left = self._left(job)
                    if left <= 0:
                        self._give_up(job)
                        break
                    self._changed.wait(min(left, 0.5))
            finally:
                job.state = OVER
                self._jobs.remove(job)
            return job.answer or Answer(UNVERIFIED, NO_RESULT, "no_result")

    def _left(self, job: _Job) -> float:
        waited = self.clock() - job.since
        if job.state == STARTED:
            return self.run_s - waited
        if job.state == HANDED:
            return self.start_s - waited
        if not self._online():
            return 0.0
        return job.work.expires - job.work.issued - waited

    def _give_up(self, job: _Job) -> None:
        if job.state == STARTED:
            job.answer = Answer(UNVERIFIED, NO_RESULT, "no_result")
        else:
            job.answer = Answer(FAILED, NOT_TAKEN, "not_taken")

    def stop(self, why: str = STOPPED) -> int:
        """Take back everything that has not started; what runs already is that computer's own."""
        with self._changed:
            held = [j for j in self._jobs if j.state in (QUEUED, HANDED)]
            for job in held:
                job.state, job.answer = OVER, Answer(REFUSED, why, "stopped")
            self._changed.notify_all()
            return len(held)

    def close(self, why: str) -> None:
        """The computer was removed, or this one is not the main one any more."""
        with self._changed:
            self._closed = True
            for job in self._jobs:
                if job.state == STARTED:
                    job.answer = Answer(UNVERIFIED, NO_RESULT, "no_result")
                elif job.answer is None:
                    job.answer = Answer(REFUSED, why, "stopped")
                job.state = OVER
            self._changed.notify_all()
            self._wake()

    # --- what the other computer asks ---------------------------------------------------------

    def heard(self) -> None:
        with self._changed:
            self._heard = self.clock()

    def start(self, ident: str) -> bool:
        """It is about to run this: go, unless the work was taken back or is over."""
        with self._changed:
            job = next((j for j in self._jobs if j.work.id == ident), None)
            if self._closed or job is None or job.state != HANDED:
                return False
            job.state, job.since = STARTED, self.clock()
            self._changed.notify_all()
            return True

    def result(self, ident: str, answer: Answer) -> bool:
        """A result counts once, for work that started; before that only a refusal does."""
        with self._changed:
            job = next((j for j in self._jobs if j.work.id == ident), None)
            if job is None or job.answer is not None:
                return False
            before = job.state == HANDED and answer.status in (REFUSED, NEEDS_APPROVAL)
            if job.state != STARTED and not before:
                return False
            job.state, job.answer = OVER, answer
            self._changed.notify_all()
            return True

    async def next(self, hold_s: float, gone: Callable[[], Awaitable[bool]]) -> Work | None:
        """The next work, waiting up to `hold_s`. A newer poll of the same computer ends this one,
        and work is never put into a connection that is already closed."""
        event = asyncio.Event()
        with self._changed:
            self._turn += 1
            turn, self._polls = self._turn, self._polls + 1
            self._wake()
            self._waiter = (asyncio.get_running_loop(), event)
        until = self.clock() + hold_s
        lost = False
        try:
            while True:
                event.clear()
                lost = await gone()
                if lost:
                    return None
                work, over = self._take(turn)
                left = until - self.clock()
                if work is not None or over or left <= 0:
                    return work
                try:
                    await asyncio.wait_for(event.wait(), min(left, LOOK_S))
                except TimeoutError:
                    continue
        finally:
            with self._changed:
                self._polls -= 1
                if turn == self._turn:
                    self._waiter = None
                self._heard = -1e9 if lost and not self._polls else self.clock()
                self._changed.notify_all()

    def _take(self, turn: int) -> tuple[Work | None, bool]:
        with self._changed:
            if self._closed or turn != self._turn:
                return None, True
            job = next((j for j in self._jobs if j.state == QUEUED), None)
            if job is None:
                return None, False
            job.state, job.since = HANDED, self.clock()
            return job.work, False

    def _wake(self) -> None:
        if self._waiter is None:
            return
        loop, event = self._waiter
        if not loop.is_closed():
            loop.call_soon_threadsafe(event.set)
