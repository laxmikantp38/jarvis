"""A thing tried on purpose, with a number attached before it starts.

The baseline is mandatory and cannot be filled in afterwards. Deciding what
"better" means once you already know the outcome is not an experiment, it is a
story about one, and the whole point here is to stop paying twice for the same
lesson.

Inconclusive is a first-class answer. Forcing every run into worked or failed
is how a system accumulates confident nonsense.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum


class Conclusion(StrEnum):
    WORKED = "worked"
    DID_NOT = "did not work"
    INCONCLUSIVE = "inconclusive"
    """Not a failure to conclude. Often the honest reading."""

    ABANDONED = "abandoned"
    """Stopped early. Says so rather than pretending it ran."""


class Phase(StrEnum):
    RUNNING = "running"
    DUE = "due a verdict"
    CONCLUDED = "concluded"


@dataclass(frozen=True, slots=True)
class Experiment:
    id: str
    hypothesis: str
    action: str
    metric: str
    baseline: Decimal
    target: Decimal
    started_on: date
    ends_on: date
    project_key: str = ""
    result: Decimal | None = None
    conclusion: Conclusion | None = None
    learned: str = ""
    decision_id: str = ""
    """The decision this produced, if it produced one."""

    def __post_init__(self) -> None:
        if not self.metric.strip():
            msg = "an experiment without a metric cannot conclude anything"
            raise ValueError(msg)
        if not self.hypothesis.strip():
            msg = "an experiment without a hypothesis is just a change"
            raise ValueError(msg)
        if self.ends_on <= self.started_on:
            msg = "an experiment needs a duration to run over"
            raise ValueError(msg)
        if self.conclusion is not None and not self.learned.strip():
            msg = "a concluded experiment must say what was learned, or it taught nothing"
            raise ValueError(msg)

    def phase(self, today: date) -> Phase:
        if self.conclusion is not None:
            return Phase.CONCLUDED
        return Phase.DUE if today >= self.ends_on else Phase.RUNNING

    @property
    def direction(self) -> str:
        return "up" if self.target >= self.baseline else "down"

    def reached_target(self, result: Decimal) -> bool:
        return result >= self.target if self.direction == "up" else result <= self.target

    def moved_at_all(self, result: Decimal) -> bool:
        return result != self.baseline

    def suggest(self, result: Decimal) -> Conclusion:
        """A reading, not a ruling. The user can disagree and often should."""
        if self.reached_target(result):
            return Conclusion.WORKED
        if not self.moved_at_all(result):
            return Conclusion.DID_NOT
        # It moved but fell short. Calling that a failure discards the signal.
        return Conclusion.INCONCLUSIVE

    def concluded(self, result: Decimal, conclusion: Conclusion, learned: str) -> Experiment:
        return replace(self, result=result, conclusion=conclusion, learned=learned)

    def abandoned(self, why: str) -> Experiment:
        return replace(self, conclusion=Conclusion.ABANDONED, learned=why)

    def describe(self) -> str:
        head = f"{self.hypothesis} ({self.metric}: {plain(self.baseline)} -> {plain(self.target)})"
        if self.conclusion is None:
            return f"{head}, ends {self.ends_on:%d %b}"
        reading = f" at {plain(self.result)}" if self.result is not None else ""
        return f"{head}: {self.conclusion.value}{reading}. {self.learned}"

    def bears_on(self, proposed_action: str) -> bool:
        """Whether this should be cited before trying something similar.

        Crude on purpose: overlapping words. A near-miss that surfaces a prior
        result costs a sentence, and a missed one costs the whole experiment
        being run again.
        """
        mine = _words(self.action)
        theirs = _words(proposed_action)
        overlap = mine & theirs
        return len(overlap) >= MIN_OVERLAP

    def citation(self) -> str:
        if self.conclusion is None:
            return f"'{self.hypothesis}' is still running until {self.ends_on:%d %b}."
        return (
            f"You tried this before: '{self.hypothesis}' - {self.conclusion.value}. {self.learned}"
        )


def plain(value: Decimal) -> str:
    """A number as he typed it.

    The database column is Numeric, so 400 comes back as 400.0000000000. Ten
    decimal places on a view count is noise that makes the real figure harder
    to read.
    """
    normalised = value.normalize()
    # normalize() turns 1000 into 1E+3, which is worse than what it fixed.
    return f"{normalised:f}"


MIN_OVERLAP = 2

# Words that overlap between any two sentences and mean nothing.
_NOISE = frozenset(
    {
        "the",
        "a",
        "an",
        "and",
        "or",
        "to",
        "of",
        "for",
        "on",
        "in",
        "with",
        "at",
        "by",
        "from",
        "is",
        "it",
        "this",
        "that",
        "my",
        "our",
        "more",
        "less",
        "post",
        "do",
        "try",
        "run",
        "make",
        "get",
        "use",
    }
)


def _words(text: str) -> set[str]:
    return {w for w in text.lower().split() if w.isalpha() and w not in _NOISE}
