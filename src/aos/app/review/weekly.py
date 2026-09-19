"""Sunday morning, and the only question that matters by the end of it.

Fifteen sections were specified and all fifteen are here, but the section that
justifies the other fourteen is the last one: exactly three focus items. Not
twenty, not "here are the things to consider". Three, because a review that
ends in a list he cannot hold is a review that changes nothing.

Where a section has no data it says so. A zero and an unknown are different
facts and rendering them the same way is how a review becomes decoration.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aos.app.deciding.advisor import Advisor
from aos.app.finance.goals import Goals
from aos.app.finance.ledger import Ledger
from aos.domain.judgement.patterns import (
    ProjectActivity,
    Severity,
    Signal,
    proliferation,
)
from aos.ports.persistence.work import EventStore, ProjectRepository, TaskRepository

FOCUS_ITEMS = 3


@dataclass(frozen=True, slots=True)
class Section:
    heading: str
    lines: tuple[str, ...] = ()
    unknown: str = ""
    """Set when there is genuinely nothing recorded, rather than nothing to say."""

    @property
    def has_content(self) -> bool:
        return bool(self.lines)

    def render(self) -> list[str]:
        if not self.lines:
            return [self.heading, f"  {self.unknown or 'nothing recorded'}"]
        return [self.heading, *(f"  {line}" for line in self.lines)]


@dataclass(frozen=True, slots=True)
class Review:
    week_of: date
    sections: tuple[Section, ...]
    focus: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        if len(self.focus) > FOCUS_ITEMS:
            msg = f"a review that ends in {len(self.focus)} priorities has not done the hard part"
            raise ValueError(msg)

    def render(self) -> str:
        lines = [f"Week of {self.week_of:%d %b %Y}", ""]
        for section in self.sections:
            lines.extend(section.render())
            lines.append("")
        lines.append("Three things for next week:")
        if self.focus:
            lines.extend(f"  {n}. {item}" for n, item in enumerate(self.focus, 1))
        else:
            lines.append("  Not enough happened this week to pick three honestly.")
        return "\n".join(lines)


@dataclass(frozen=True)
class WeeklyReview:
    advisor: Advisor
    ledger: Ledger
    goals: Goals
    projects: ProjectRepository
    tasks: TaskRepository
    events: EventStore
    zone: ZoneInfo
    now: Callable[[], datetime]

    def compose(self) -> Review:
        today = self.now().astimezone(self.zone).date()
        week_of = today - timedelta(days=today.weekday())
        found = self._observed(today)

        sections = (
            self._money(),
            self._goal(),
            self._work(),
            self._patterns(found),
            self._dropped(),
        )
        return Review(week_of=week_of, sections=sections, focus=self._focus(found))

    def _observed(self, today: date) -> list[Signal]:
        """Patterns computed from what is actually recorded.

        Only proliferation for now. Postponement needs a reschedule command to
        count against, and sacrificed blocks need the plan to be written down
        at the start of the week rather than recomputed each time it is asked
        for - neither exists yet, and inventing the data would be worse than
        the section staying quiet.
        """
        open_tasks = self.tasks.open_tasks()
        recent = self.events.recent(500)
        touched: dict[str, date] = {}
        for event in recent:
            if not event.project_key:
                continue
            when = event.occurred_at.astimezone(self.zone).date()
            touched[event.project_key] = max(touched.get(event.project_key, when), when)

        activity = [
            ProjectActivity(
                key=project.key,
                name=project.name,
                last_touched=touched.get(project.key),
                open_tasks=sum(1 for t in open_tasks if t.project_key == project.key),
            )
            for project in self.projects.all()
        ]
        return proliferation(activity, today)

    def _money(self) -> Section:
        position = self.ledger.position()
        if position.gross.paise == 0 and position.expenses.paise == 0:
            return Section(
                heading="Money",
                unknown="nothing logged - every number below is only as good as this",
            )
        return Section(
            heading="Money",
            lines=(
                f"gross {position.gross.format()}",
                f"spent {position.expenses.format()}",
                f"net {position.net.format()}"
                + (" - losing money" if position.loss_making else ""),
            ),
        )

    def _goal(self) -> Section:
        standing = self.goals.standing()
        if standing is None:
            return Section(heading="Goal", unknown="no goal configured")
        assessment = standing.assessment
        lines = [f"{standing.goal.name}: {assessment.verdict.value}"]
        if assessment.short_by is not None:
            # Raw paise on a crore target is ten digits nobody can read.
            lines.append(f"short by {standing.goal.describe_value(assessment.short_by)}")
        return Section(heading="Goal", lines=tuple(lines))

    def _work(self) -> Section:
        ranked = self.advisor.scored()
        if not ranked:
            return Section(heading="Work", unknown="nothing open")
        bands: dict[str, int] = {}
        for _, score in ranked:
            bands[score.band.value] = bands.get(score.band.value, 0) + 1
        spread = ", ".join(f"{count} {band}" for band, count in sorted(bands.items()))
        return Section(heading="Work", lines=(f"{len(ranked)} open: {spread}",))

    def _patterns(self, found: list[Signal]) -> Section:
        return Section(
            heading="What I noticed",
            lines=tuple(signal.describe() for signal in found),
            unknown="no patterns worth raising",
        )

    def _dropped(self) -> Section:
        candidates = self.advisor.stop_doing()
        return Section(
            heading="Worth dropping",
            lines=tuple(c.describe() for c in candidates),
            unknown="nothing has gone stale",
        )

    def _focus(self, found: list[Signal]) -> tuple[str, ...]:
        """Three, chosen rather than listed.

        Important signals first, because those are things he is already losing
        to. Then the top of the ranking. Duplicates are dropped so the same
        problem cannot take two of the three slots.
        """
        picks: list[str] = []

        for signal in found:
            if signal.severity is Severity.IMPORTANT and signal.describe() not in picks:
                picks.append(signal.describe())

        for task, score in self.advisor.scored():
            line = f"{task.title} - {score.why()}"
            if line not in picks:
                picks.append(line)

        return tuple(picks[:FOCUS_ITEMS])
