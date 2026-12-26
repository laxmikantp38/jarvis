"""The day's marketing plan, put to the owner before anything is produced.

Kabir turns the team's discussion into one plan and asks with `growth.propose_plan` (Level 2): the
approval card shows the plan itself, and the usual reminders and calls apply to it like to any L2
approval. His job parks on it, so nothing is made before the answer. The state of the plan is read
back from the approvals (nothing separate to lose in a restart): the latest plan asked for today
decides - waiting, approved, refused, or lapsed unanswered.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aos.app.growth.brevity import LIMIT, compact
from aos.domain.execution.approval import Outcome, Request
from aos.domain.execution.brief import POST_MARK
from aos.domain.execution.permission import PLAN_TOOL

NOT_NEEDED = "not_needed"
NOT_PROPOSED = "not_proposed"
WAITING = "waiting"
APPROVED = "approved"
REFUSED = "refused"
LAPSED = "lapsed"
"""Asked, and not answered before it expired."""

MAX_PROPOSALS = 4
"""Plans the owner may be asked for in one day (`[marketing] plan_max_per_day`)."""
PLAN_GAP = timedelta(minutes=20)
"""The least time between two proposals (`[marketing] plan_gap_minutes`)."""


@dataclass(frozen=True)
class PlanState:
    state: str
    approval_id: str = ""
    text: str = ""
    proposals: int = 0
    previous: tuple[str, ...] = ()
    """The plans he refused today, oldest first: the next one must be different from all of them."""
    last_asked: datetime | None = None

    @property
    def go(self) -> bool:
        """Production may start: approved, or no approval is asked for."""
        return self.state in {APPROVED, NOT_NEEDED}


class PlanSnapshots:
    """What the plan approval pins and shows: the plan, word for word."""

    def __init__(self, limit: int = LIMIT) -> None:
        self._limit = limit

    def take(self, inputs: Mapping[str, str]) -> dict[str, str]:
        return {"plan": inputs.get("plan", "").strip()}

    def describe(self, snap: Mapping[str, str]) -> str:
        return POST_MARK + compact(snap.get("plan", ""), self._limit)

    def diff(self, approved: str, snap: Mapping[str, str]) -> str | None:
        return None


def plan_text(request: Request) -> str:
    return request.consequences.split(POST_MARK, 1)[1].strip() if POST_MARK in request.consequences else ""


def _today(request: Request, day: date, zone: ZoneInfo) -> bool:
    return request.tool == PLAN_TOOL and request.requested_at.astimezone(zone).date() == day


def plan_state(  # noqa: PLR0913 - the facts of one reading
    approvals: Iterable[Request],
    day: date,
    zone: ZoneInfo,
    now: datetime,
    *,
    required: bool = True,
) -> PlanState:
    """Where today's plan stands, from the latest plan asked for today."""
    if not required:
        return PlanState(NOT_NEEDED)
    asked = sorted(
        (r for r in approvals if _today(r, day, zone)), key=lambda r: r.requested_at, reverse=True
    )
    if not asked:
        return PlanState(NOT_PROPOSED)
    latest = asked[0]
    status = latest.status(now)
    state = {
        Outcome.PENDING: WAITING,
        Outcome.GRANTED: APPROVED,
        Outcome.USED: APPROVED,
        Outcome.REFUSED: REFUSED,
        Outcome.EXPIRED: LAPSED,
    }[status]
    refused = tuple(
        plan_text(r) for r in reversed(asked) if r.status(now) is Outcome.REFUSED and plan_text(r)
    )
    return PlanState(state, latest.id, plan_text(latest), len(asked), refused, latest.requested_at)


def plan_gate(
    approvals: Callable[[], Iterable[Request]],
    day_of: Callable[[], tuple[date, ZoneInfo, datetime]],
    max_per_day: int = MAX_PROPOSALS,
    gap: timedelta = PLAN_GAP,
    limit: int = LIMIT,
) -> Callable[[Mapping[str, str]], str | None]:
    """Before he is asked: one plan waiting at a time, spaced, capped, and never the same twice.

    A refusal or a change request does not end the day: Kabir discusses again and sends a
    different plan. The cap and the spacing are what stop it looping.
    """

    def gate(inputs: Mapping[str, str]) -> str | None:
        plan = inputs.get("plan", "").strip()
        if not plan:
            return "write the plan first"
        day, zone, now = day_of()
        state = plan_state(approvals(), day, zone, now)
        if state.state == APPROVED:
            return "today's plan is already approved; carry it out"
        if state.state == WAITING:
            return "today's plan is already waiting on him; do not ask twice"
        if state.proposals >= max_per_day:
            return (
                f"he has had {state.proposals} plans today, which is the limit; stop here, the "
                "system asks him which direction he prefers"
            )
        if state.last_asked is not None and now - state.last_asked < gap:
            left = int((gap - (now - state.last_asked)).total_seconds() // 60) + 1
            return f"the last plan went to him a moment ago; wait {left} more minutes, then send it"
        if _same(compact(plan, limit), state.previous):
            return "this is the plan he already refused; discuss it again and send a different one"
        return None

    return gate


def _same(plan: str, before: Iterable[str]) -> bool:
    squash = lambda text: " ".join(text.lower().split())  # noqa: E731
    return any(squash(plan) == squash(old) for old in before)
