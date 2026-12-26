"""Growth ideas: how to grow sales and audience, each put to the owner before anything happens.

Kabir studies his data and brings a short list of concrete ideas. Each goes to the owner as an
approval (`growth.suggest_idea`, Level 2) whose card shows the idea, its reason, effect, effort and
cost. Approved: Kabir hands it to the team as a job (anything that goes out still needs its own
approval at that moment). Refused: remembered, and the same idea is not suggested again for 30
days. At most a few a day. Everything is read back from the approvals, so a restart loses nothing.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aos.app.growth.brevity import LIMIT, compact, one_line
from aos.domain.execution.approval import Outcome, Request
from aos.domain.execution.brief import POST_MARK
from aos.domain.execution.permission import IDEA_TOOL

PER_DAY = 3
MEMORY_DAYS = 30
FIELDS = ("title", "idea", "why", "effect", "effort", "cost", "who")
_WORDS = re.compile(r"[^a-z0-9]+")


class IdeaSnapshots:
    """What the idea approval pins and shows: the idea, word for word."""

    def __init__(self, limit: int = LIMIT) -> None:
        self._limit = limit

    def take(self, inputs: Mapping[str, str]) -> dict[str, str]:
        return {f: inputs.get(f, "").strip() for f in FIELDS}

    def describe(self, snap: Mapping[str, str]) -> str:
        """The card: the idea in one line, the one key reason, the cost. Nothing else."""
        shown = (("title", 80), ("idea", 160), ("why", 120), ("cost", 40))
        lines = [f"{f}: {one_line(snap[f], n)}" for f, n in shown if snap.get(f)]
        return POST_MARK + compact("\n".join(lines), self._limit)

    def diff(self, approved: str, snap: Mapping[str, str]) -> str | None:
        return None


def title_of(request: Request) -> str:
    if POST_MARK not in request.consequences:
        return ""
    for line in request.consequences.split(POST_MARK, 1)[1].splitlines():
        if line.startswith("title:"):
            return line.removeprefix("title:").strip()
    return ""


def norm(title: str) -> str:
    return _WORDS.sub(" ", title.lower()).strip()


def _status(request: Request, now: datetime) -> str:
    return {
        Outcome.PENDING: "waiting",
        Outcome.GRANTED: "approved",
        Outcome.USED: "approved",
        Outcome.REFUSED: "refused",
        Outcome.EXPIRED: "lapsed",
    }[request.status(now)]


def recent_ideas(
    approvals: Iterable[Request], now: datetime, memory_days: int = MEMORY_DAYS
) -> list[tuple[str, str, datetime]]:
    """(title, status, asked at) of every idea put to him within the memory window, newest first."""
    since = now - timedelta(days=memory_days)
    rows = [
        (title_of(r), _status(r, now), r.requested_at)
        for r in approvals
        if r.tool == IDEA_TOOL and r.requested_at >= since
    ]
    return sorted(rows, key=lambda row: row[2], reverse=True)


def ideas_text(approvals: Iterable[Request], now: datetime, memory_days: int = MEMORY_DAYS) -> str:
    rows = recent_ideas(approvals, now, memory_days)
    return "\n".join(f"[{s}] {t} ({w:%d %b})" for t, s, w in rows) or "none yet"


def idea_gate(
    approvals: Callable[[], Iterable[Request]],
    day_of: Callable[[], tuple[date, ZoneInfo, datetime]],
    per_day: int = PER_DAY,
    memory_days: int = MEMORY_DAYS,
) -> Callable[[Mapping[str, str]], str | None]:
    """Before he is asked: complete, not a repeat of a recent one, and not past today's cap."""

    def gate(inputs: Mapping[str, str]) -> str | None:
        missing = [f for f in ("title", "idea", "why", "effect", "effort", "cost", "who") if not inputs.get(f, "").strip()]
        if missing:
            return f"an idea needs: {', '.join(missing)}"
        day, zone, now = day_of()
        rows = recent_ideas(approvals(), now, memory_days)
        wanted = norm(inputs["title"])
        for title, status, _ in rows:
            if norm(title) == wanted and status in {"waiting", "approved", "refused"}:
                if status == "refused":
                    return f"he refused '{title}' within {memory_days} days; suggest something else"
                return f"'{title}' is already {status}; suggest something else"
        today = sum(1 for _, _, when in rows if when.astimezone(zone).date() == day)
        if today >= per_day:
            return f"{today} ideas went to him today, which is the limit; keep the rest for tomorrow"
        return None

    return gate
