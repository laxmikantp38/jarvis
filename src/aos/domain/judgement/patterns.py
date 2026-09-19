"""What he cannot see from inside his own week.

Every signal here pairs the evidence with a concrete choice. "You keep putting
off Railzy SEO" is an accusation and gets ignored. "You have postponed it three
times this week - either drop it or give it a protected block tomorrow" is a
decision he can make in five seconds, which is the only kind he has time for.

Thresholds are constants rather than cleverness, so the reason a signal fired
is always something he can read and argue with.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

# Three times in a week is a pattern; twice is a busy week.
POSTPONEMENTS = 3
POSTPONEMENT_WINDOW_DAYS = 7

# More than five live fronts and none of them get a real run at it.
MAX_ACTIVE_PROJECTS = 5
UNTOUCHED_DAYS = 14

# Two weeks of losing the same protected block is not bad luck.
SACRIFICES_BEFORE_ESCALATING = 2

# A project taking a fifth of the time and returning almost nothing.
TIME_SINK_SHARE = Decimal("0.20")
POOR_RETURN_SHARE = Decimal("0.05")


class Severity(StrEnum):
    NOTE = "note"
    IMPORTANT = "important"


@dataclass(frozen=True, slots=True)
class Signal:
    kind: str
    evidence: str
    """What was observed, in numbers he can check."""

    choice: str
    """The concrete alternative. Never absent."""

    severity: Severity = Severity.NOTE
    project_key: str = ""

    def __post_init__(self) -> None:
        if not self.choice.strip():
            msg = f"{self.kind}: a signal without a choice attached is just a complaint"
            raise ValueError(msg)

    def describe(self) -> str:
        return f"{self.evidence} {self.choice}"


@dataclass(frozen=True, slots=True)
class Postponement:
    task_title: str
    project_key: str
    moved_on: date


@dataclass(frozen=True, slots=True)
class ProjectActivity:
    key: str
    name: str
    last_touched: date | None
    """None means nothing has ever been done on it."""

    open_tasks: int = 0


@dataclass(frozen=True, slots=True)
class TimeSpent:
    project_key: str
    minutes: int
    contribution: Decimal
    """Share of goal progress this project accounts for, 0..1."""


@dataclass(frozen=True, slots=True)
class ProtectedBlock:
    project_key: str
    week_of: date
    kept: bool
    displaced_by: str = ""


def repeated_postponement(moves: list[Postponement], today: date) -> list[Signal]:
    """The same thing pushed again and again inside one week (FR-67)."""
    cutoff = today - timedelta(days=POSTPONEMENT_WINDOW_DAYS)
    counts: dict[tuple[str, str], int] = {}
    for move in moves:
        if move.moved_on >= cutoff:
            key = (move.task_title, move.project_key)
            counts[key] = counts.get(key, 0) + 1

    return [
        Signal(
            kind="postponement",
            evidence=(
                f"You have moved '{title}' {count} times in the last "
                f"{POSTPONEMENT_WINDOW_DAYS} days."
            ),
            choice=(
                "Either take it off the plan, or give it a protected block tomorrow. "
                "Leaving it to drift is the one option that costs you twice."
            ),
            severity=Severity.IMPORTANT,
            project_key=project,
        )
        for (title, project), count in sorted(counts.items())
        if count >= POSTPONEMENTS
    ]


def proliferation(projects: list[ProjectActivity], today: date) -> list[Signal]:
    """Too many fronts, and which ones have gone quiet (FR-68)."""
    live = [p for p in projects if p.open_tasks > 0]
    if len(live) <= MAX_ACTIVE_PROJECTS:
        return []

    cutoff = today - timedelta(days=UNTOUCHED_DAYS)
    dormant = [p for p in live if p.last_touched is None or p.last_touched < cutoff]
    if not dormant:
        return [
            Signal(
                kind="proliferation",
                evidence=(
                    f"You have {len(live)} projects in flight and all of them moved recently."
                ),
                choice="Nothing to cut, but that is a lot of fronts to hold at once.",
            )
        ]

    names = ", ".join(p.name for p in dormant)
    return [
        Signal(
            kind="proliferation",
            evidence=(
                f"You have {len(live)} projects open. {len(dormant)} have had no "
                f"time in {UNTOUCHED_DAYS} days: {names}."
            ),
            choice="Pause them explicitly or close them. Carrying them costs attention either way.",
            severity=Severity.IMPORTANT,
        )
    ]


def time_sinks(spent: list[TimeSpent], names: dict[str, str]) -> list[Signal]:
    """Where the hours go versus what they return (FR-69)."""
    total = sum(entry.minutes for entry in spent)
    if total == 0:
        return []

    signals = []
    for entry in spent:
        share = Decimal(entry.minutes) / Decimal(total)
        if share < TIME_SINK_SHARE or entry.contribution >= POOR_RETURN_SHARE:
            continue
        name = names.get(entry.project_key, entry.project_key)
        signals.append(
            Signal(
                kind="time-sink",
                evidence=(
                    f"{name} took {_hours(entry.minutes)} - {share:.0%} of your time - "
                    f"and accounts for {entry.contribution:.0%} of your progress."
                ),
                choice=(
                    "Either cut it back, hand it to someone, or accept it is not about the money."
                ),
                severity=Severity.IMPORTANT,
                project_key=entry.project_key,
            )
        )
    return signals


def sacrificed_blocks(blocks: list[ProtectedBlock]) -> list[Signal]:
    """Protection that keeps getting overridden is not protection (FR-70)."""
    by_project: dict[str, list[ProtectedBlock]] = {}
    for block in sorted(blocks, key=lambda b: b.week_of):
        by_project.setdefault(block.project_key, []).append(block)

    signals = []
    for project, weeks in by_project.items():
        lost = _trailing_losses(weeks)
        if lost < SACRIFICES_BEFORE_ESCALATING:
            continue
        culprits = ", ".join(sorted({w.displaced_by for w in weeks[-lost:] if w.displaced_by}))
        blame = f" It went to {culprits}." if culprits else ""
        signals.append(
            Signal(
                kind="sacrificed-block",
                evidence=f"The {project} block has been given away {lost} weeks running.{blame}",
                choice=(
                    "Either move it somewhere it survives, or stop calling it protected. "
                    "A block you always lose is a lie you tell yourself on Sunday."
                ),
                severity=Severity.IMPORTANT,
                project_key=project,
            )
        )
    return signals


def _trailing_losses(weeks: list[ProtectedBlock]) -> int:
    lost = 0
    for block in reversed(weeks):
        if block.kept:
            break
        lost += 1
    return lost


MINUTES_PER_HOUR = 60


def _hours(minutes: int) -> str:
    if minutes < MINUTES_PER_HOUR:
        return f"{minutes} minutes"
    hours = minutes / MINUTES_PER_HOUR
    return f"{hours:.0f} hours" if hours >= 2 else "an hour"  # noqa: PLR2004
