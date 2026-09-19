"""What to do now, and what to stop doing.

One recommendation, not a ranked backlog. Handing back a sorted list is how a
system avoids having an opinion, and having an opinion is the entire point.

Every answer carries its reasoning and what it displaces, because a
recommendation nobody can argue with is one nobody should follow.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal

from aos.domain.planning.plan import Attention, Candidate, Commitment, Plan
from aos.domain.planning.plan import build as build_plan
from aos.domain.priority.scoring import Band, Inputs, Score, score
from aos.domain.work.task import Attention as TaskAttention
from aos.domain.work.task import Task
from aos.ports.persistence.work import ProjectRepository, TaskRepository

log = logging.getLogger(__name__)

# Work untouched for this long, at the bottom band, has answered the question
# of whether it will ever be done.
STALE_AFTER_DAYS = 21

# Below this many minutes there is nothing worth starting.
USABLE_WINDOW_MINUTES = 10


@dataclass(frozen=True, slots=True)
class Recommendation:
    task: Task | None
    score: Score | None
    reason: str
    displaces: tuple[str, ...] = ()
    fits_in_minutes: int | None = None

    @property
    def is_rest(self) -> bool:
        """Recommending nothing is a real answer, not a failure to find one."""
        return self.task is None

    def describe(self) -> str:
        if self.task is None:
            return self.reason
        lines = [self.task.title, self.reason]
        if self.displaces:
            lines.append(f"Ahead of: {', '.join(self.displaces)}")
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class StopDoing:
    task: Task
    reason: str
    disposition: str
    """Delete, defer, delegate or shrink. Never a bare "do not do this"."""

    def describe(self) -> str:
        return f"{self.task.title} - {self.reason} ({self.disposition})"


# A product with real users on it matters more than one that does not exist
# yet. That is alignment, not emergency.
LIVE_PRODUCT_ALIGNMENT = Decimal("0.7")


def _inputs_for(task: Task, project_is_live: bool) -> Inputs:
    """What is known about a task today.

    Most of this is unsupplied and therefore estimated, which the score marks.
    It gets better as the system learns, and is honest in the meantime.

    Note what is deliberately not inferred: `affects_live_users`. Running this
    with the flag set per project made a button-radius tweak on a live product
    outrank incorporation paperwork, and told him it was "affecting live
    users", which was a lie. That floor belongs to the task, and no task
    carries the flag yet, so nothing claims it.
    """
    return Inputs(
        urgency=Decimal("0.7") if task.attention is TaskAttention.DEEP else None,
        strategic_alignment=LIVE_PRODUCT_ALIGNMENT if project_is_live else None,
    )


@dataclass(frozen=True)
class Advisor:
    tasks: TaskRepository
    projects: ProjectRepository
    now: Callable[[], datetime]
    live_projects: frozenset[str] = frozenset({"railzy"})

    def scored(self) -> list[tuple[Task, Score]]:
        return sorted(
            (
                (task, score(_inputs_for(task, task.project_key in self.live_projects)))
                for task in self.tasks.open_tasks()
            ),
            key=lambda pair: pair[1].value,
            reverse=True,
        )

    def what_now(self, minutes_available: int) -> Recommendation:
        if minutes_available < USABLE_WINDOW_MINUTES:
            return Recommendation(
                task=None,
                score=None,
                reason=f"Only {minutes_available} minutes - not worth starting anything.",
            )

        ranked = self.scored()
        if not ranked:
            return Recommendation(None, None, "Nothing is open. Genuinely nothing to do.")

        fitting = [(task, result) for task, result in ranked if _fits(task, minutes_available)]
        if not fitting:
            best = ranked[0][0]
            return Recommendation(
                task=None,
                score=None,
                reason=(
                    f"Nothing fits in {minutes_available} minutes. The thing worth doing "
                    f"is '{best.title}', which needs a longer run at it."
                ),
            )

        task, result = fitting[0]
        displaced = tuple(other.title for other, _ in fitting[1:3])
        return Recommendation(
            task=task,
            score=result,
            reason=f"Because {result.why()}.",
            displaces=displaced,
            fits_in_minutes=minutes_available,
        )

    def stop_doing(self) -> list[StopDoing]:
        """What to drop. Each with a disposition, never a bare instruction.

        Low value alone is not the signal - most work starts out looking
        unremarkable. Neglect is. Something that has sat below the "this week"
        line for three weeks has already answered the question of whether it
        will ever be done.
        """
        today = self.now().date()
        found: list[StopDoing] = []

        for task, result in self.scored():
            if result.band not in {Band.P3, Band.P4}:
                continue
            age = (today - task.created_at.date()).days
            if age < STALE_AFTER_DAYS:
                continue
            if result.band is Band.P4:
                found.append(
                    StopDoing(
                        task=task,
                        reason=f"bottom band and untouched for {age} days",
                        disposition="delete",
                    )
                )
            else:
                found.append(
                    StopDoing(
                        task=task,
                        reason=f"untouched for {age} days and nothing argues for it",
                        disposition="defer with a trigger",
                    )
                )
        return found

    def warn_if_wasting(self, chosen: Task) -> str | None:
        """Said once when a low-value task is started while a high one waits.

        Once. Repeating it until compliance is nagging, and nagging is how a
        system gets muted.
        """
        ranked = self.scored()
        if not ranked:
            return None

        chosen_score = next((s for t, s in ranked if t.id == chosen.id), None)
        best_task, best_score = ranked[0]

        if chosen_score is None or best_task.id == chosen.id:
            return None
        # A band gap, not a P1 in particular. Nothing reaches P1 until a task
        # is explicitly marked as harming live users, and a warning that can
        # never fire is not a feature.
        if chosen_score.band in {Band.P1, Band.P2}:
            return None
        if best_score.band not in {Band.P1, Band.P2}:
            return None

        return (
            f"'{chosen.title}' is {chosen_score.band}. '{best_task.title}' is "
            f"{best_score.band} and still open - {best_score.why()}. Your call."
        )

    def plan_today(
        self,
        commitments: list[Commitment],
        day_start: time,
        day_end: time,
        protected: frozenset[str] = frozenset(),
        on: date | None = None,
    ) -> Plan:
        candidates = [
            Candidate(
                task_id=task.id,
                title=task.title,
                project_key=task.project_key,
                band=result.band,
                score=result.value,
                minutes=_estimated_minutes(task),
                attention=Attention(task.attention.value),
                protected=task.project_key in protected,
            )
            for task, result in self.scored()
        ]
        return build_plan(on or self.now().date(), candidates, commitments, day_start, day_end)

    def replan(
        self,
        commitments: list[Commitment],
        day_start: time,
        day_end: time,
        from_time: time | None = None,
        protected: frozenset[str] = frozenset(),
    ) -> Replan:
        """Rebuild the rest of the day after it has already gone wrong.

        A plan made at 6 AM stops being a plan the moment something runs long.
        Replanning from the current moment, with what is genuinely left, is the
        difference between a schedule and a reproach.
        """
        local = self.now()
        start = from_time or local.time()
        on = local.date()

        full = self.plan_today(commitments, day_start, day_end, protected, on)
        remaining = [c for c in commitments if c.end > start]
        revised = self.plan_today(remaining, start, day_end, protected, on)

        kept = {p.candidate.task_id for p in revised.placements}
        lost = tuple(
            p.candidate.title for p in full.placements if p.candidate.task_id not in kept
        )
        return Replan(plan=revised, from_time=start, lost=lost)


@dataclass(frozen=True, slots=True)
class Replan:
    plan: Plan
    from_time: time
    lost: tuple[str, ...]

    def describe(self) -> str:
        head = f"From {self.from_time:%H:%M}, what is still possible:"
        lines = [head, *self.plan.describe()]
        if self.lost:
            lines.append("")
            lines.append("Gone with the time: " + ", ".join(self.lost))
        if not self.plan.placements:
            return f"{head}\n  nothing, realistically. Call it a day."
        return "\n".join(lines)


DEFAULT_MINUTES = 30
DEEP_MINUTES = 60


def _estimated_minutes(task: Task) -> int:
    """No estimate is recorded yet, so infer one from the attention it needs."""
    return DEEP_MINUTES if task.attention is TaskAttention.DEEP else DEFAULT_MINUTES


def _fits(task: Task, minutes_available: int) -> bool:
    return _estimated_minutes(task) <= minutes_available
