"""The thing he hears when the car starts.

Spoken, so it is written to be spoken: short sentences, no lists that only
work on a page, no identifiers he cannot repeat back, and a recommendation
rather than a menu. The whole thing is budgeted to fit the drive.

It ends on one instruction. A briefing that ends on options is a briefing that
gets ignored while he decides, and the deciding is what this is for.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo

from aos.app.deciding.advisor import Advisor, Recommendation
from aos.app.finance.goals import Goals, Standing
from aos.domain.context.mode import Mode
from aos.domain.priority.scoring import Score
from aos.domain.work.task import Task

# Roughly what a person says in a second, reading aloud at a normal pace.
WORDS_PER_SECOND = 2.5

# FR-58: the briefing has to be over well before he arrives.
MAX_SPOKEN_SECONDS = 90

TOP_PRIORITIES = 3


@dataclass(frozen=True, slots=True)
class Briefing:
    text: str
    minutes_remaining: int | None

    @property
    def spoken_seconds(self) -> int:
        return int(len(self.text.split()) / WORDS_PER_SECOND)

    @property
    def fits_the_drive(self) -> bool:
        return self.spoken_seconds <= MAX_SPOKEN_SECONDS


@dataclass(frozen=True)
class CommuteBriefing:
    advisor: Advisor
    goals: Goals
    zone: ZoneInfo
    now: Callable[[], datetime]

    def compose(self, arriving_at: time | None = None) -> Briefing:
        local = self.now().astimezone(self.zone)
        minutes = _minutes_until(local, arriving_at)

        parts = [_greeting(local), _time_remaining(minutes)]

        ranked = self.advisor.scored()[:TOP_PRIORITIES]
        recommendation = self.advisor.what_now(minutes or 60)

        # With one thing open, listing the priorities and then recommending
        # that same thing says it twice. Spoken, that is worse than on a page.
        if len(ranked) != 1:
            parts.append(_priorities(ranked))
        parts.append(_recommendation(recommendation, sole=len(ranked) == 1))

        standing = self.goals.standing()
        if standing is not None:
            parts.append(_money(standing))

        return Briefing(text=" ".join(p for p in parts if p), minutes_remaining=minutes)


def _greeting(local: datetime) -> str:
    hour = local.hour
    if hour < NOON:
        return "Good morning."
    if hour < EVENING:
        return "Good afternoon."
    return "Good evening."


NOON, EVENING = 12, 17


def _minutes_until(local: datetime, arriving_at: time | None) -> int | None:
    if arriving_at is None:
        return None
    minutes = (arriving_at.hour * 60 + arriving_at.minute) - (local.hour * 60 + local.minute)
    return minutes if minutes > 0 else None


def _time_remaining(minutes: int | None) -> str:
    if minutes is None:
        return ""
    return f"You have {minutes} minutes before you arrive."


def _priorities(ranked: list[tuple[Task, Score]]) -> str:
    if not ranked:
        return "Nothing is open, which is either very good or a sign you have not told me."

    # Spelled out, because this is read aloud and "3" is a glyph, not a word.
    count = len(ranked)
    spelled = {1: "one", 2: "two", 3: "three"}.get(count, str(count))
    noun = "priority" if count == 1 else "priorities"
    word = f"{spelled} important {noun}"
    titles = [task.title for task, _ in ranked]
    return f"You have {word} today. {_sentence(_listed(titles))}."


def _recommendation(recommendation: Recommendation, *, sole: bool = False) -> str:
    task, score = recommendation.task, recommendation.score
    if task is None or score is None:
        return recommendation.reason
    # "I recommend wire up the repo tools" is not a sentence. A task title is
    # an imperative phrase, so it needs a verb in front of it to be spoken.
    opener = "The only thing open is" if sole else "I recommend starting with"
    return f"{opener} {_lowered(task.title)}, because of {score.why()}."


def _money(standing: Standing) -> str:
    goal = standing.goal
    verdict = standing.assessment.verdict.value
    if verdict == "unreachable-under-current-assumptions":
        return "On the money target, the current numbers do not reach it. Worth a look tonight."
    return f"On the money, you are {verdict} on {_lowered(goal.name)}."


def _listed(items: list[str]) -> str:
    """Spoken lists need "and", not commas all the way to the end."""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def _lowered(title: str) -> str:
    """Mid-sentence, so a capitalised task title would read as a shout."""
    return title[0].lower() + title[1:] if title else title


def _sentence(text: str) -> str:
    """Starting a sentence, so it gets a capital however it was typed in."""
    return text[0].upper() + text[1:] if text else text


def briefing_is_allowed(mode: Mode) -> bool:
    """Spoken by default only where a screen is not available anyway."""
    return mode.is_hands_free
