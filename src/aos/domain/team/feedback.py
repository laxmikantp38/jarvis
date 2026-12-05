"""The owner's verdict on one reply: good or poor, and why.

Pure rules only: what a rating is, the lesson text a poor mark becomes, and the
per-member tally. Nothing here reads a database or calls a model.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

GOOD = "good"
POOR = "poor"
RATINGS = (GOOD, POOR)
MAX_REASON = 500
EXCERPT = 300
"""Characters of the request and of the reply kept with a rating."""
ASKED = 120
"""Characters of the request quoted in a lesson."""
LATEST_REASONS = 5
WINDOWS = (7, 30)


class FeedbackError(ValueError):
    """A rating that cannot be stored; the message says why."""


@dataclass(frozen=True, slots=True)
class Feedback:
    member: str
    rating: str
    created_at: datetime
    project: str = ""
    job_id: str = ""
    conversation_message_id: int | None = None
    reason: str = ""
    request_excerpt: str = ""
    reply_excerpt: str = ""
    id: int = 0

    def as_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "member": self.member,
            "rating": self.rating,
            "project": self.project,
            "job_id": self.job_id,
            "message_id": self.conversation_message_id,
            "reason": self.reason,
            "created_at": self.created_at.isoformat(),
        }


def rating_of(text: str) -> str:
    wanted = text.strip().lower()
    if wanted not in RATINGS:
        msg = f"a rating is good or poor, not {text!r}"
        raise FeedbackError(msg)
    return wanted


def one_line(text: str, limit: int) -> str:
    return " ".join(text.split())[:limit]


def lesson_text(reason: str, request: str, *, correction: bool = False) -> str:
    """What a poor mark (or a correction) becomes in the workspace memory."""
    head = "Owner correction" if correction else "Owner marked poor"
    asked = one_line(request, ASKED)
    return f"{head}: {one_line(reason, MAX_REASON)}" + (f" (asked: {asked})" if asked else "")


@dataclass
class MemberTally:
    member: str
    rated: dict[int, int] = field(default_factory=lambda: dict.fromkeys(WINDOWS, 0))
    poor: dict[int, int] = field(default_factory=lambda: dict.fromkeys(WINDOWS, 0))
    reasons: list[str] = field(default_factory=list)

    def as_json(self) -> dict[str, object]:
        windows = {
            f"days_{days}": {
                "rated": self.rated[days],
                "poor": self.poor[days],
                "poor_rate": poor_rate(self.poor[days], self.rated[days]),
            }
            for days in WINDOWS
        }
        return {"member": self.member, **windows, "reasons": self.reasons}


def poor_rate(poor: int, rated: int) -> float | None:
    """Poor marks over everything rated, as a percentage; None when nothing was rated."""
    return round(100 * poor / rated, 1) if rated else None


def tally(rows: Iterable[Feedback], now: datetime) -> list[MemberTally]:
    """Per member, counts for the last 7 and 30 days and the newest reasons, busiest first."""
    found: dict[str, MemberTally] = {}
    for row in sorted(rows, key=lambda r: (r.created_at, r.id), reverse=True):
        age = now - row.created_at
        if age > timedelta(days=max(WINDOWS)):
            continue
        member = found.setdefault(row.member, MemberTally(row.member))
        for days in WINDOWS:
            if age <= timedelta(days=days):
                member.rated[days] += 1
                member.poor[days] += int(row.rating == POOR)
        if row.reason and len(member.reasons) < LATEST_REASONS:
            member.reasons.append(row.reason)
    return sorted(found.values(), key=lambda m: (-m.rated[max(WINDOWS)], m.member))
