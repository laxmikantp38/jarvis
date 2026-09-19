"""Asking what to do, and arguing with the answer.

Kept apart from the router so the router stays a dispatch table. The replies
are short on purpose: these are read on a phone, mid-commute, one-handed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from aos.app.deciding import day_shape
from aos.app.deciding.advisor import Advisor

DEFAULT_WINDOW_MINUTES = 60


def _minutes_in(text: str, fallback: int = DEFAULT_WINDOW_MINUTES) -> int:
    """`now`, `now 20`, `now 20m` and `now 20 minutes` all mean the same."""
    digits = "".join(c for c in text if c.isdigit())
    return int(digits) if digits else fallback


@dataclass(frozen=True, slots=True)
class DecidingCommands:
    advisor: Advisor
    zone: ZoneInfo
    now: Callable[[], datetime]
    protected: frozenset[str] = frozenset({"railzy"})

    def what_now(self, raw: str) -> str:
        recommendation = self.advisor.what_now(_minutes_in(raw))
        return recommendation.describe()

    def plan(self, _: str = "") -> str:
        today = self.now().astimezone(self.zone).date()
        plan = self.advisor.plan_today(
            commitments=day_shape.for_day(today),
            day_start=day_shape.DAY_START,
            day_end=day_shape.DAY_END,
            protected=self.protected,
            on=today,
        )
        if not plan.placements:
            return "Nothing to schedule. The day is yours."
        header = f"{today:%a %d %b} - {plan.buffer_minutes} minutes held back."
        return header + "\n" + "\n".join(plan.describe())

    def replan(self, _: str = "") -> str:
        local = self.now().astimezone(self.zone)
        return self.advisor.replan(
            commitments=day_shape.for_day(local.date()),
            day_start=day_shape.DAY_START,
            day_end=day_shape.DAY_END,
            from_time=local.time(),
            protected=self.protected,
        ).describe()

    def why(self, raw: str) -> str:
        """`why 2` explains the second item from the ranking, in full."""
        ranked = self.advisor.scored()
        reference = raw.removeprefix("why").strip()
        try:
            task, result = ranked[int(reference) - 1]
        except (ValueError, IndexError):
            return "Which one? Use the number from 'now' or 'tasks'."

        lines = [f"{task.title} - {result.band} at {result.value:.2f}"]
        lines.extend(f"  {line}" for line in result.breakdown())
        if not result.fully_measured:
            lines.append(f"  {result.estimated_inputs} of these are estimates, not measurements.")
        return "\n".join(lines)

    def stop(self, _: str = "") -> str:
        candidates = self.advisor.stop_doing()
        if not candidates:
            return "Nothing obviously worth dropping."
        return "Worth dropping:\n" + "\n".join(f"  {c.describe()}" for c in candidates)
