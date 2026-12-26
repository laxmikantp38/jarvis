"""What each member is doing this second, and what has been said.

Derived from the agents' own progress events rather than guessed, so the floor
shows a desk as busy only while a model call or a tool call is really in
flight. Held in memory: this is a live picture, and the job board is the
durable record.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

log = logging.getLogger(__name__)

ACTIVITY_KEPT = 200
TALK_KEPT = 60


class State(StrEnum):
    IDLE = "idle"
    THINKING = "thinking"
    WORKING = "working"
    WAITING = "waiting on you"
    BLOCKED = "blocked"
    REVIEWING = "reviewing"
    """QA working on a job someone handed over."""
    PAUSED = "paused"
    """Switched off, or idle with a paused job."""
    ERROR = "error"
    """Idle, and the last job of theirs failed a moment ago."""


ACTIVE = frozenset({State.THINKING, State.WORKING, State.WAITING, State.REVIEWING})
"""States that come from work in hand right now; nothing derived may cover them."""


@dataclass(frozen=True, slots=True)
class Presence:
    member: str
    state: State = State.IDLE
    doing: str = ""
    job_id: str = ""
    since: datetime | None = None
    jobs_today: int = 0


@dataclass(frozen=True, slots=True)
class Event:
    at: datetime
    member: str
    kind: str
    detail: str
    job_id: str = ""
    review: bool = False
    """The job checks someone else's work: busy shows as reviewing."""


@dataclass(frozen=True, slots=True)
class Line:
    """One utterance in a conversation between him and a member."""

    at: datetime
    member: str
    speaker: str
    """'you' or the member's key."""
    text: str
    job_id: str = ""


_STATE_FOR = {
    "thinking": State.THINKING,
    "tool": State.WORKING,
    "said": State.THINKING,
    "waiting": State.WAITING,
    "failed": State.BLOCKED,
}


@dataclass
class Presences:
    members: tuple[str, ...]
    _now: dict[str, Presence] = field(default_factory=dict)
    _events: deque[Event] = field(default_factory=lambda: deque(maxlen=ACTIVITY_KEPT))
    _talk: deque[Line] = field(default_factory=lambda: deque(maxlen=TALK_KEPT * 8))
    _lock: threading.Lock = field(default_factory=threading.Lock)
    on_change: Callable[[Presence, str], None] | None = None
    """Told (new presence, job id), under the lock so changes stay in order, on each real change."""

    def __post_init__(self) -> None:
        self._now = {key: Presence(member=key) for key in self.members}

    def note(self, event: Event) -> None:
        with self._lock:
            self._events.append(event)
            current = self._now.get(event.member, Presence(member=event.member))
            if event.kind == "done":
                after = Presence(member=event.member, jobs_today=current.jobs_today + 1)
                self._now[event.member] = after
                fresh = current.state is not State.IDLE
            else:
                state = _STATE_FOR.get(event.kind, State.WORKING)
                if event.review and state in {State.THINKING, State.WORKING}:
                    state = State.REVIEWING
                fresh = current.job_id != event.job_id or current.state is not state
                after = Presence(
                    member=event.member,
                    state=state,
                    doing=event.detail,
                    job_id=event.job_id,
                    since=event.at if fresh or current.since is None else current.since,
                    jobs_today=current.jobs_today,
                )
                self._now[event.member] = after
            if fresh:
                self._changed(after, event.job_id)

    def log(self, event: Event, *, idle: bool = False) -> None:
        """Record an event without changing what the member looks busy with."""
        with self._lock:
            self._events.append(event)
            current = self._now.get(event.member, Presence(member=event.member))
            went_idle = idle and current.job_id == event.job_id
            if went_idle:
                self._now[event.member] = Presence(
                    member=event.member, jobs_today=current.jobs_today
                )
                if current.state is not State.IDLE:
                    self._changed(self._now[event.member], event.job_id)

    def _changed(self, now: Presence, job_id: str) -> None:
        if self.on_change is None:
            return
        try:
            self.on_change(now, job_id)
        except Exception:  # a listener must never break the floor
            log.warning("presence listener failed", exc_info=True)

    def say(self, line: Line) -> None:
        with self._lock:
            self._talk.append(line)

    def presence(self, member: str) -> Presence:
        with self._lock:
            return self._now.get(member, Presence(member=member))

    def events(self, limit: int = 60) -> list[Event]:
        with self._lock:
            return list(self._events)[-limit:][::-1]

    def conversation(self, member: str, limit: int = TALK_KEPT) -> list[Line]:
        with self._lock:
            return [line for line in self._talk if line.member == member][-limit:]
