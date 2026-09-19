"""Who is at which desk, derived rather than invented.

There are no background workers. Nothing runs in parallel, and the honest
picture of this system is one agent doing one thing at a time. So a role here
is a lens over the registry and the action log - the engineer's desk is busy
because a repo tool ran two minutes ago, not because a thread exists.

Saying that plainly matters. An office full of animated figures suggesting
work that is not happening would be the most dishonest thing in the codebase.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import Outcome, Request

# A desk stays warm this long after its last action, then reads idle.
RECENTLY_ACTIVE = timedelta(minutes=10)


class Role(StrEnum):
    ENGINEER = "engineer"
    ANALYST = "analyst"
    WRITER = "writer"
    OPERATOR = "operator"
    ASSISTANT = "assistant"

    @property
    def describe(self) -> str:
        return _WHAT_THEY_DO[self]


_WHAT_THEY_DO = {
    Role.ENGINEER: "repositories, code and deployment",
    Role.ANALYST: "reading, research and the numbers",
    Role.WRITER: "drafts, documents and content",
    Role.OPERATOR: "files, the shell and the machine itself",
    Role.ASSISTANT: "tasks, messages and everything else",
}

# Which desk a tool lands on. A prefix, so a new tool in a known family needs
# no change here - and an unknown family goes to the assistant rather than
# being dropped.
_BY_PREFIX = {
    "repo.": Role.ENGINEER,
    "deploy.": Role.ENGINEER,
    "web.": Role.ANALYST,
    "browser.": Role.ANALYST,
    "doc.": Role.WRITER,
    "content.": Role.WRITER,
    "files.": Role.OPERATOR,
    "shell.": Role.OPERATOR,
}


def role_for(tool: str) -> Role:
    for prefix, role in _BY_PREFIX.items():
        if tool.startswith(prefix):
            return role
    return Role.ASSISTANT


class DeskState(StrEnum):
    IDLE = "idle"
    WORKING = "working"
    AWAITING_APPROVAL = "awaiting approval"
    BLOCKED = "blocked"
    """Its last attempt failed or was refused and nothing has succeeded since."""


@dataclass(frozen=True, slots=True)
class Desk:
    role: Role
    state: DeskState
    doing: str = ""
    since: datetime | None = None
    actions_today: int = 0
    failures_today: int = 0

    @property
    def needs_attention(self) -> bool:
        return self.state in {DeskState.AWAITING_APPROVAL, DeskState.BLOCKED}

    def elapsed(self, now: datetime) -> str:
        if self.since is None:
            return "-"
        seconds = int((now - self.since).total_seconds())
        if seconds < MINUTE:
            return f"{seconds}s"
        if seconds < HOUR:
            return f"{seconds // MINUTE}m"
        return f"{seconds // HOUR}h"

    def describe(self, now: datetime) -> str:
        if self.state is DeskState.IDLE:
            return f"{self.role.value}: idle"
        return f"{self.role.value}: {self.state.value} - {self.doing} ({self.elapsed(now)})"


MINUTE, HOUR = 60, 3600


@dataclass(frozen=True, slots=True)
class Floor:
    desks: tuple[Desk, ...]
    now: datetime

    @property
    def busy(self) -> int:
        return sum(1 for desk in self.desks if desk.state is not DeskState.IDLE)

    @property
    def waiting_on_you(self) -> tuple[Desk, ...]:
        return tuple(d for d in self.desks if d.state is DeskState.AWAITING_APPROVAL)

    @property
    def is_quiet(self) -> bool:
        return self.busy == 0

    def describe(self) -> list[str]:
        if self.is_quiet:
            return ["Nobody is working. Nothing has been asked for."]
        return [desk.describe(self.now) for desk in self.desks if desk.state is not DeskState.IDLE]


def build_floor(actions: list[Action], pending: list[Request], now: datetime) -> Floor:
    """The floor as it actually is, from the record.

    Ordered by role so the layout does not jump around between refreshes,
    which is the difference between a dashboard and a distraction.
    """
    today = now.date()
    desks = []

    # An expired request is not waiting on him, whatever the row still says.
    # Expiry is a fact about the clock rather than an event someone fires, so
    # every reader has to apply it or the floor shows a desk blocked on
    # something that stopped mattering an hour ago.
    live = [r for r in pending if r.status(now) is Outcome.PENDING]

    for role in Role:
        mine = [a for a in actions if role_for(a.tool) is role]
        waiting = [r for r in live if role_for(r.tool) is role]
        todays = [a for a in mine if a.finished_at.date() == today]
        desks.append(
            _desk_for(
                role=role,
                latest=mine[0] if mine else None,
                waiting=waiting[0] if waiting else None,
                tally=_Tally(
                    actions_today=len(todays),
                    failures_today=sum(
                        1 for a in todays if a.result in {Result.FAILED, Result.REFUSED}
                    ),
                ),
                now=now,
            )
        )
    return Floor(desks=tuple(desks), now=now)


@dataclass(frozen=True, slots=True)
class _Tally:
    """Bundled so the helper stays inside the parameter limit (AD-20)."""

    actions_today: int
    failures_today: int


def _desk_for(
    role: Role,
    latest: Action | None,
    waiting: Request | None,
    tally: _Tally,
    now: datetime,
) -> Desk:
    if waiting is not None:
        return Desk(
            role=role,
            state=DeskState.AWAITING_APPROVAL,
            doing=waiting.action,
            since=waiting.requested_at,
            actions_today=tally.actions_today,
            failures_today=tally.failures_today,
        )

    if latest is None or now - latest.finished_at > RECENTLY_ACTIVE:
        return Desk(
            role=role,
            state=DeskState.IDLE,
            actions_today=tally.actions_today,
            failures_today=tally.failures_today,
        )

    blocked = latest.result in {Result.FAILED, Result.REFUSED}
    return Desk(
        role=role,
        state=DeskState.BLOCKED if blocked else DeskState.WORKING,
        doing=latest.error if blocked else latest.tool,
        since=latest.started_at,
        actions_today=tally.actions_today,
        failures_today=tally.failures_today,
    )
