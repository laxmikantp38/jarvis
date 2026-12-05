"""The in-process event bus: persist first, then fan out.

Every emitter calls `emit`. The event is written to the log (which gives it its
id), then offered to each live subscriber's bounded queue. A slow or dead
subscriber can only lose its own oldest events, and is told so; it never holds
up an emitter. Emitting never raises: a failing log must not stop the work that
caused the event.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from aos.domain.events.entry import TRANSIENT, TYPES, LogEvent, trimmed
from aos.ports.persistence.events import EventRepository

log = logging.getLogger(__name__)

QUEUE_SIZE = 256
PROGRESS_EVERY = timedelta(seconds=2)
_THROTTLE_KEPT = 500


class Gap:
    """Handed to a subscriber whose queue overflowed: events were dropped."""


GAP = Gap()


class Subscription:
    """One listener's bounded queue."""

    def __init__(self, size: int = QUEUE_SIZE) -> None:
        self._items: deque[LogEvent] = deque()
        self._size = size
        self._missed = False
        self._closed = False
        self._ready = threading.Condition()

    def put(self, event: LogEvent) -> None:
        with self._ready:
            if self._closed:
                return
            if len(self._items) >= self._size:
                self._items.popleft()
                self._missed = True
            self._items.append(event)
            self._ready.notify()

    def get(self, timeout: float) -> LogEvent | Gap | None:
        """The next event, `GAP` once after an overflow, or None when nothing came in time."""
        with self._ready:
            if not self._items and not self._missed and not self._closed:
                self._ready.wait(timeout)
            if self._missed:
                self._missed = False
                return GAP
            return self._items.popleft() if self._items else None

    def close(self) -> None:
        with self._ready:
            self._closed = True
            self._items.clear()
            self._ready.notify_all()

    @property
    def closed(self) -> bool:
        return self._closed


class EventBus:
    def __init__(
        self,
        repository: EventRepository,
        now: Callable[[], datetime],
        *,
        queue_size: int = QUEUE_SIZE,
        progress_every: timedelta = PROGRESS_EVERY,
        parent_of: Callable[[str], str] | None = None,
    ) -> None:
        self._repo = repository
        self._parent_of = parent_of
        """job id -> its parent's id, or empty; stored beside each event so a lifecycle is one
        indexed query. Without it no parent is recorded."""
        self._now = now
        self._queue_size = queue_size
        self._progress_every = progress_every
        self._subscribers: list[Subscription] = []
        self._lock = threading.Lock()
        self._closed = False
        self._progress_at: dict[str, datetime] = {}
        self._pending: dict[str, tuple[str, str, str, str]] = {}
        """The latest progress held back by the throttle: (member, project, detail, kind)."""

    def emit(
        self,
        type: str,
        *,
        member: str = "",
        job_id: str = "",
        project: str = "",
        data: dict[str, Any] | None = None,
    ) -> LogEvent | None:
        """Log the event, then hand it to every subscriber. None when it could not be logged."""
        if type in TRANSIENT:
            return self.broadcast(type, data)
        if type not in TYPES:
            log.warning("refused an event of unknown type %r", type[:60])
            return None
        try:
            parent = self._parent(job_id)
            # One lock around both steps keeps every subscriber's order the same as the ids.
            with self._lock:
                event = self._repo.append(
                    self._now(),
                    type,
                    member,
                    job_id,
                    project,
                    trimmed(data or {}),
                    parent_job=parent,
                )
                for sub in self._subscribers:
                    sub.put(event)
            return event
        except Exception:
            log.warning("could not log event %s", type, exc_info=True)
            return None

    def broadcast(self, type: str, data: dict[str, Any] | None = None) -> LogEvent | None:
        """Hand a passing state to the live streams only: not logged, so its id is 0.

        For the voice's state and level, which change many times a second and mean nothing
        once they have passed. A reconnecting page reads the current state instead.
        """
        if type not in TRANSIENT:
            log.warning("refused a broadcast of type %r", type[:60])
            return None
        event = LogEvent(id=0, at=self._now(), type=type, data=trimmed(data or {}))
        with self._lock:
            for sub in self._subscribers:
                sub.put(event)
        return event

    def _parent(self, job_id: str) -> str:
        if not job_id or self._parent_of is None:
            return ""
        try:
            return self._parent_of(job_id)
        except Exception:  # the event still goes in, only without its parent
            log.warning("could not find the parent of job %s", job_id, exc_info=True)
            return ""

    def progress(
        self, job_id: str, member: str, project: str, detail: str, kind: str = ""
    ) -> LogEvent | None:
        """`task.progress_updated`, at most once per job per window.

        A step inside the window is held, not dropped: `flush` and `flush_due` send the
        latest one once the window has closed.
        """
        now = self._now()
        with self._lock:
            last = self._progress_at.get(job_id)
            if last is not None and now - last < self._progress_every:
                self._pending[job_id] = (member, project, detail, kind)
                return None
            self._pending.pop(job_id, None)
            self._stamp(job_id, now)
        return self._send_progress(job_id, (member, project, detail, kind))

    def flush(self, job_id: str) -> None:
        """Send the held progress of one job now (it is ending)."""
        with self._lock:
            held = self._pending.pop(job_id, None)
        if held is not None:
            self._send_progress(job_id, held)

    def flush_due(self) -> None:
        """Send held progress whose window has closed; called from the host's tick."""
        now = self._now()
        with self._lock:
            due = [
                j
                for j in self._pending
                if now - self._progress_at.get(j, now) >= self._progress_every
            ]
            held = [(j, self._pending.pop(j)) for j in due]
            for job_id, _ in held:
                self._stamp(job_id, now)
        for job_id, step in held:
            self._send_progress(job_id, step)

    def _stamp(self, job_id: str, now: datetime) -> None:
        self._progress_at.pop(job_id, None)
        self._progress_at[job_id] = now  # newest last, so the oldest is evicted first
        while len(self._progress_at) > _THROTTLE_KEPT:
            oldest = next(iter(self._progress_at))
            del self._progress_at[oldest]
            self._pending.pop(oldest, None)

    def _send_progress(self, job_id: str, step: tuple[str, str, str, str]) -> LogEvent | None:
        member, project, detail, kind = step
        event = self.emit(
            "task.progress_updated",
            member=member,
            job_id=job_id,
            project=project,
            data={"kind": kind, "detail": detail},
        )
        if event is None:  # not logged, so it must not use up the window
            with self._lock:
                self._progress_at.pop(job_id, None)
        return event

    def forget(self, job_id: str) -> None:
        with self._lock:
            self._progress_at.pop(job_id, None)
            self._pending.pop(job_id, None)

    # --- listening ---------------------------------------------------------

    def subscribe(self) -> Subscription:
        sub = Subscription(self._queue_size)
        with self._lock:
            if self._closed:
                sub.close()
            else:
                self._subscribers.append(sub)
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        sub.close()
        with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)

    def close(self) -> None:
        """End every live stream, so a shutdown is not held up by open connections."""
        with self._lock:
            self._closed = True
            for sub in self._subscribers:
                sub.close()
            self._subscribers.clear()

    def subscribers(self) -> int:
        with self._lock:
            return len(self._subscribers)

    # --- reading the log ---------------------------------------------------

    def after(self, after_id: int, limit: int = 500, type: str = "") -> list[LogEvent]:
        return self._repo.after(after_id, limit, type)

    def newest(self, limit: int = 100, type: str = "") -> list[LogEvent]:
        return self._repo.newest(limit, type)

    def for_project(self, project: str, limit: int = 30) -> list[LogEvent]:
        return self._repo.for_project(project, limit)

    def last_id(self) -> int:
        return self._repo.last_id()

    def first_id(self) -> int:
        return self._repo.first_id()

    def prune(self, keep_days: int) -> int:
        return self._repo.prune(self._now() - timedelta(days=keep_days))


def announcer(bus: EventBus) -> Callable[[str, dict[str, Any]], None]:
    """The bus as a plain `(type, data)` callable, for code that only announces."""

    def announce(event: str, data: dict[str, Any]) -> None:
        bus.emit(event, data=data)

    return announce
