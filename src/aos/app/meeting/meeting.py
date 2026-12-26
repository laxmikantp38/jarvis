"""The team meeting: called by the owner, shown in the Virtual Office, minutes from the job board.

A meeting is presentational plus minutes. Nobody's running job is paused or changed: the chief only
reads each attendee's real status (current job, last finished job, anything waiting on the owner or
blocked) and writes it down. The state lives in one small file, so a restart keeps a meeting that is
still on and nothing in the database changes.

Business and personal never mix: the minutes go into the chief's own thread with no workspace tag,
which only the chief and the owner ever see (an employee's context carries only messages about their
own workspaces), and to the owner's own channel. A personal item (a personal-division workspace) is
marked as such, and never reaches a business member's context.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from aos.domain.team.job import Job, JobStatus
from aos.domain.work.project import Division, Project

if TYPE_CHECKING:
    from aos.app.events.bus import EventBus
    from aos.app.team.team import Team

log = logging.getLogger(__name__)

CHIEF = "chief"
MAX_MEETING = timedelta(minutes=10)
AFTER_MINUTES = timedelta(minutes=2)
TOPIC_CHARS = 120
SCAN = 200
EVERYONE = ("engineer", "qa", "manager", "producer")
"""The four employees, in the office's order; the default attendees."""

RUNNING = {
    JobStatus.PLANNING,
    JobStatus.IN_PROGRESS,
    JobStatus.AWAITING_SERVICE,
    JobStatus.UNDER_REVIEW,
}
WAITING = {JobStatus.WAITING_APPROVAL, JobStatus.WAITING_INPUT}


class MeetingError(Exception):
    """A meeting that cannot be called or ended; the message is fit to show him."""


@dataclass(frozen=True, slots=True)
class Meeting:
    id: str
    topic: str
    attendees: tuple[str, ...]
    started_at: datetime
    minutes_at: datetime | None = None

    def ends_at(self) -> datetime:
        """The earlier of ten minutes after the start and two minutes after the minutes."""
        limit = self.started_at + MAX_MEETING
        return min(limit, self.minutes_at + AFTER_MINUTES) if self.minutes_at else limit

    def as_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "topic": self.topic,
            "attendees": list(self.attendees),
            "started_at": self.started_at.isoformat(),
            "minutes_at": self.minutes_at.isoformat() if self.minutes_at else None,
            "ends_at": self.ends_at().isoformat(),
        }

    @staticmethod
    def from_json(raw: dict[str, Any]) -> Meeting:
        minutes = raw.get("minutes_at")
        return Meeting(
            id=str(raw["id"]),
            topic=str(raw.get("topic", "")),
            attendees=tuple(str(a) for a in raw.get("attendees", ())),
            started_at=datetime.fromisoformat(str(raw["started_at"])),
            minutes_at=datetime.fromisoformat(str(minutes)) if minutes else None,
        )


Send = Callable[[str], None]
"""Sends text to the owner's own channel (his phone when it is set up)."""


@dataclass
class Meetings:
    team: Team
    path: Path
    now: Callable[[], datetime]
    bus: EventBus | None = None
    projects: Callable[[], list[Project]] = lambda: []
    send: Send | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    # --- the state file ----------------------------------------------------

    def _read(self) -> Meeting | None:
        try:
            return Meeting.from_json(json.loads(self.path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError):
            log.warning("the meeting state file is unreadable; treating it as no meeting")
            return None

    def _write(self, meeting: Meeting | None) -> None:
        if meeting is None:
            self.path.unlink(missing_ok=True)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(meeting.as_json()), encoding="utf-8")
        temp.replace(self.path)

    # --- reading -----------------------------------------------------------

    def current(self) -> Meeting | None:
        """The meeting that is on, ending it first if its time is up."""
        with self._lock:
            meeting = self._read()
            if meeting is not None and self.now() >= meeting.ends_at():
                self._finish(meeting, "time")
                return None
            return meeting

    # --- calling and ending ------------------------------------------------

    def call(self, topic: str = "", members: list[str] | None = None) -> Meeting:
        """Start a meeting: write the state, announce it, then gather the minutes."""
        with self._lock:
            held = self._read()
            if held is not None and self.now() < held.ends_at():
                raise MeetingError("A meeting is already on.")
            who = self._attendees(members)
            meeting = Meeting(uuid4().hex[:8], topic.strip()[:TOPIC_CHARS], who, self.now())
            self._write(meeting)
            self._emit("meeting.started", meeting, {"topic": meeting.topic, "attendees": list(who)})
            meeting = self._post_minutes(meeting)
            return meeting

    def end(self, reason: str = "owner") -> Meeting:
        with self._lock:
            meeting = self._read()
            if meeting is None:
                raise MeetingError("There is no meeting on.")
            self._finish(meeting, reason)
            return meeting

    def _finish(self, meeting: Meeting, reason: str) -> None:
        self._write(None)
        self._emit("meeting.ended", meeting, {"reason": reason})

    def _attendees(self, members: list[str] | None) -> tuple[str, ...]:
        known = {m.key for m in self.team.members if m.key != CHIEF}
        wanted = [m for m in (members or EVERYONE) if m in known]
        if members and not wanted:
            raise MeetingError("None of those people are on the team.")
        ordered = [k for k in EVERYONE if k in wanted] + [k for k in wanted if k not in EVERYONE]
        return tuple(dict.fromkeys(ordered))

    def _emit(self, kind: str, meeting: Meeting, data: dict[str, Any]) -> None:
        if self.bus is not None:
            self.bus.emit(kind, member=CHIEF, data={"meeting": meeting.id, **data})

    # --- minutes -----------------------------------------------------------

    def _post_minutes(self, meeting: Meeting) -> Meeting:
        text = self.minutes(meeting)
        done = Meeting(meeting.id, meeting.topic, meeting.attendees, meeting.started_at, self.now())
        self._write(done)
        conversation = self.team.wiring.conversation
        if conversation is not None:
            try:  # no workspace tag: only the chief's thread, never an employee's context
                conversation.assistant_said(CHIEF, text, channel="local-ui")
            except Exception:
                log.warning("could not store the meeting minutes", exc_info=True)
        if self.send is not None:
            try:
                self.send(text)
            except Exception:
                log.warning("could not send the meeting minutes", exc_info=True)
        return done

    def _personal_keys(self) -> set[str]:
        return {p.key for p in self.projects() if p.division is Division.PERSONAL}

    def minutes(self, meeting: Meeting) -> str:
        """What each attendee is really doing, from the job board; nothing is invented."""
        jobs = self.team.board(SCAN)
        personal = self._personal_keys()
        head = f"Team meeting: {meeting.topic}" if meeting.topic else "Team meeting"
        lines = [head]
        for key in meeting.attendees:
            who = self.team.member(key)
            if who is None:
                continue
            mine = [j for j in jobs if j.member == key]
            lines.append(self._line(who.name.split()[0], _short_title(who.title), mine, personal))
        return "\n".join(lines)

    @staticmethod
    def _tag(job: Job, personal: set[str]) -> str:
        return " (personal)" if job.project in personal else ""

    def _line(self, name: str, title: str, mine: list[Job], personal: set[str]) -> str:
        open_jobs = [j for j in mine if j.status.is_open]
        running = next((j for j in open_jobs if j.status in RUNNING), None)
        waiting = [j for j in open_jobs if j.status in WAITING]
        failed = next((j for j in mine if j.status is JobStatus.FAILED), None)
        finished = next((j for j in mine if j.status.succeeded), None)
        parts: list[str] = []
        if running is not None:
            parts.append(
                f"working on {running.title[:70]}{self._tag(running, personal)} "
                f"({running.status.value.replace('_', ' ')}, {len(running.steps)} steps so far)"
            )
        elif not open_jobs:
            parts.append("nothing running")
        parts.extend(f"waiting on you: {j.title[:60]}{self._tag(j, personal)}" for j in waiting[:2])
        if failed is not None and (finished is None or _later(failed, finished)):
            parts.append(f"blocked: {failed.title[:60]}{self._tag(failed, personal)} failed")
        if finished is not None:
            parts.append(f"last finished: {finished.title[:60]}{self._tag(finished, personal)}")
        return f"- {name} ({title}): " + "; ".join(parts)


def _short_title(title: str) -> str:
    """ "Chief Technical Officer (CTO)" -> "CTO"; "A / B" -> "A"."""
    found = re.search(r"\(([^)]+)\)", title)
    return found.group(1) if found else title.partition(" / ")[0]


def _later(a: Job, b: Job) -> bool:
    """Whether `a` finished after `b` (jobs without a time count as older)."""
    return (a.finished_at or a.created_at) > (b.finished_at or b.created_at)


def words_say_meeting(text: str) -> str | None:
    """The topic when the words call a meeting ("" for a bare call), else None.

    Matches only a clear request: "call a meeting", "team meeting", "start a meeting", each with an
    optional "about ..." topic. A sentence that merely mentions a meeting is left for the chief.
    """
    plain = text.strip().rstrip(".!?, ").lower()
    for opener in (
        "call a meeting",
        "call the team",
        "team meeting",
        "start a meeting",
        "start a team meeting",
        "hold a meeting",
        "meeting",
    ):
        if plain in {opener, f"{opener} please"}:
            return ""
        if opener != "meeting" and plain.startswith(opener + " about "):
            return text.strip()[len(opener) :].strip().split(" ", 1)[1].strip(" .!?")
    return None


def words_end_meeting(text: str) -> bool:
    plain = text.strip().rstrip(".!?, ").lower()
    ends = {"end meeting", "end the meeting", "end team meeting", "meeting over", "stop meeting"}
    return plain in ends
