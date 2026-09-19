"""Recording why, and what was tried.

Both are captured in one sentence, because anything that takes a form will not
get filled in. The grammar is "X because Y" for a decision and "if X then Y"
for an experiment - the way he would say it out loud.

What cannot be skipped is the reasoning on a decision and the baseline on an
experiment. Those are the two things that make the record worth keeping, and a
system that accepts them as blank collects rows nobody can use.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from zoneinfo import ZoneInfo

from aos.domain.judgement.decision import Decision, ReviewTrigger, TriggerKind
from aos.domain.judgement.experiment import Conclusion, Experiment, Phase
from aos.ports.persistence.judgement import DecisionRepository, ExperimentRepository

DEFAULT_RUN_DAYS = 14

# "decide we will not build the app because there are no android users"
_BECAUSE = re.compile(r"\bbecause\b", re.IGNORECASE)

# "experiment if I post daily then views go from 400 to 1000"
_NUMBERS = re.compile(r"(-?\d[\d,]*\.?\d*)\s*(?:to|->)\s*(-?\d[\d,]*\.?\d*)", re.IGNORECASE)

_REVISIT = re.compile(
    r"\brevisit (?:if|when) (?P<metric>[a-z ]+?) (?:passes|hits|reaches) (?P<value>[\d,.]+)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class JudgementCommands:
    decisions: DecisionRepository
    experiments: ExperimentRepository
    zone: ZoneInfo
    now: Callable[[], datetime]

    # --- decisions -------------------------------------------------------

    def decide(self, raw: str) -> str:
        body = _after(raw, "decide", "decided", "decision")
        if not body:
            return "Say: decide <what> because <why>."

        parts = _BECAUSE.split(body, maxsplit=1)
        if len(parts) < MIN_PARTS or not parts[1].strip():
            return (
                "I need the reasoning too - that is the only part that is any "
                "use in six months. Say: decide <what> because <why>."
            )

        statement, reasoning = parts[0].strip(), parts[1].strip()
        review, reasoning = _review_in(reasoning)
        local = self.now().astimezone(self.zone)

        decision = Decision(
            id=uuid4().hex[:8],
            statement=statement,
            reasoning=reasoning,
            decided_on=local.date(),
            recorded_at=self.now(),
            review=review,
        )
        self.decisions.save(decision)
        return f"Recorded ({decision.id}). {review.describe()}."

    def why_not(self, raw: str) -> str:
        """`why <anything>` that is not a ranking number lands here."""
        phrase = _after(raw, "why did we", "why didn't we", "why did not we", "why")
        found = self.decisions.matching(phrase)
        if not found:
            return f"I have nothing recorded about {phrase or 'that'}."
        return "\n\n".join(decision.why() for decision in found[:TOP_MATCHES])

    def decisions_list(self, _: str = "") -> str:
        found = self.decisions.all()
        if not found:
            return "No decisions recorded. Say: decide <what> because <why>."
        return "\n\n".join(d.describe() for d in found[:TOP_LIST])

    # --- experiments -----------------------------------------------------

    def experiment(self, raw: str) -> str:
        body = _after(raw, "experiment", "try")
        numbers = _NUMBERS.search(body)
        if not numbers:
            return (
                "An experiment needs a number to move. Say: "
                "experiment <what> <metric> <baseline> to <target>."
            )
        try:
            baseline = Decimal(numbers.group(1).replace(",", ""))
            target = Decimal(numbers.group(2).replace(",", ""))
        except InvalidOperation:
            return "I could not read those numbers."

        hypothesis = body[: numbers.start()].strip(" ,:-")
        metric = _metric_in(hypothesis)
        if not hypothesis:
            return "Tell me what you are testing, not just the numbers."

        local = self.now().astimezone(self.zone)
        run = Experiment(
            id=uuid4().hex[:8],
            hypothesis=hypothesis,
            action=hypothesis,
            metric=metric,
            baseline=baseline,
            target=target,
            started_on=local.date(),
            ends_on=local.date() + timedelta(days=DEFAULT_RUN_DAYS),
        )
        self.experiments.save(run)
        return (
            f"Running until {run.ends_on:%d %b} ({run.id}). "
            f"{metric}: {baseline} now, {target} to call it a win."
        )

    def experiments_list(self, _: str = "") -> str:
        found = self.experiments.all()
        if not found:
            return "Nothing running. Say: experiment <what> <baseline> to <target>."
        today = self.now().astimezone(self.zone).date()
        lines = [f"{e.id}  [{e.phase(today).value}] {e.describe()}" for e in found[:TOP_LIST]]
        return "\n".join(lines)

    def conclude(self, raw: str) -> str:
        """`conclude <id> <result> <what you learned>`."""
        parts = _after(raw, "conclude").split(maxsplit=2)
        if len(parts) < MIN_CONCLUDE:
            return "Say: conclude <id> <result> <what you learned>."

        run = self.experiments.get(parts[0])
        if run is None:
            return "Which one? Use the id from 'experiments'."
        try:
            result = Decimal(parts[1].replace(",", ""))
        except InvalidOperation:
            return "I need the number it reached."

        learned = parts[2] if len(parts) > MIN_CONCLUDE else ""
        if not learned.strip():
            return "What did it teach you? An experiment without that taught nothing."

        suggested = run.suggest(result)
        self.experiments.save(run.concluded(result, suggested, learned))
        return f"{run.hypothesis}: {suggested.value} at {result}. Noted."

    def prior_art(self, proposal: str) -> list[str]:
        """Cited before the agent proposes something similar (FR-50)."""
        return [run.citation() for run in self.experiments.concluded() if run.bears_on(proposal)]

    def due(self) -> list[Experiment]:
        today = self.now().astimezone(self.zone).date()
        return [run for run in self.experiments.all() if run.phase(today) is Phase.DUE]


MIN_PARTS = 2
MIN_CONCLUDE = 2
TOP_MATCHES = 3
TOP_LIST = 10


def _after(raw: str, *verbs: str) -> str:
    lowered = raw.lower()
    for verb in sorted(verbs, key=len, reverse=True):
        if lowered.startswith(verb):
            return raw[len(verb) :].strip(" :,")
    return raw.strip()


def _review_in(reasoning: str) -> tuple[ReviewTrigger, str]:
    """Pulls "revisit if X passes N" out of the reasoning if it is there."""
    match = _REVISIT.search(reasoning)
    if not match:
        return ReviewTrigger(kind=TriggerKind.NEVER), reasoning
    try:
        crosses = Decimal(match.group("value").replace(",", ""))
    except InvalidOperation:
        return ReviewTrigger(kind=TriggerKind.NEVER), reasoning
    trigger = ReviewTrigger(
        kind=TriggerKind.THRESHOLD,
        metric=match.group("metric").strip(),
        crosses=crosses,
    )
    return trigger, reasoning[: match.start()].strip(" ,.")


_KNOWN_METRICS = ("views", "subscribers", "revenue", "signups", "traffic", "users", "clicks")


def _metric_in(hypothesis: str) -> str:
    lowered = hypothesis.lower()
    for metric in _KNOWN_METRICS:
        if metric in lowered:
            return metric
    return "the number"


def conclusion_of(text: str) -> Conclusion | None:
    try:
        return Conclusion(text.lower())
    except ValueError:
        return None
