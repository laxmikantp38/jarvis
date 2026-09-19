"""The reel pipeline, driven from a phone.

Ideas get captured in four words or they do not get captured. Everything else
- the concept, the copy, the schedule - can be filled in later from anywhere,
which is the only way a pipeline survives a week like his.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from aos.domain.content import calendar
from aos.domain.content.footage import FootageReserve
from aos.domain.content.item import (
    ContentItem,
    Copy,
    Format,
    Performance,
    Platform,
    Stage,
)
from aos.domain.content.performance import by_format, by_platform, compare
from aos.ports.persistence.content import FootageRepository
from aos.ports.persistence.content_pipeline import ContentRepository

HORIZON_DAYS = 7

# Tue, Fri, Sat - the days he is actually out with a camera.
TRAVEL_DAYS = frozenset({1, 4, 5})

_FORMAT_WORDS = {
    "travel": Format.TRAVEL,
    "office": Format.OFFICE,
    "talking": Format.TALKING_HEAD,
    "head": Format.TALKING_HEAD,
    "screen": Format.SCREEN,
}

_WHEN = re.compile(r"\b(today|tomorrow|mon|tue|wed|thu|fri|sat|sun)\b", re.IGNORECASE)
_WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass(frozen=True, slots=True)
class ContentCommands:
    content: ContentRepository
    footage: FootageRepository
    zone: ZoneInfo
    now: Callable[[], datetime]

    def idea(self, raw: str) -> str:
        """`idea <anything>` - and nothing else is required."""
        text = _after(raw, "idea", "reel", "capture")
        if not text:
            return "Say: idea <what it is about>."

        item = ContentItem(
            id=uuid4().hex[:8],
            idea=text,
            created_at=self.now(),
            content_format=_format_in(text),
            # All three by default, because that is where he posts. It means
            # `missing copy` says something true from the moment of capture
            # rather than staying silent until platforms are declared.
            platforms=ALL_PLATFORMS,
        )
        self.content.save(item)
        return f"Noted ({item.id}), {item.content_format.value}. Nothing else needed yet."

    def ideas(self, _: str = "") -> str:
        items = self._items()
        if not items:
            return "No ideas yet. Say: idea <what it is about>."
        return "\n".join(f"{i.id}  {i.describe()}" for i in items[:LIST_LIMIT])

    def schedule(self, raw: str) -> str:
        """`schedule <id> <day>` - and it refuses if nothing is written."""
        parts = _after(raw, "schedule").split()
        if len(parts) < MIN_SCHEDULE:
            return "Say: schedule <id> <today|tomorrow|mon..sun>."

        item = self.content.get(parts[0])
        if item is None:
            return "Which one? Use the id from 'ideas'."

        when = _day_in(" ".join(parts[1:]), self.now().astimezone(self.zone))
        if when is None:
            return "When? today, tomorrow, or a weekday."
        if item.content_format.needs_footage and not item.footage_ref:
            return (
                f"'{item.idea}' is a travel piece with no footage attached. "
                "Either attach some or change the format - scheduling it now "
                "just moves the problem to that evening."
            )
        self.content.save(item.scheduled_for(when))
        return f"{item.idea} -> {when:%a %d %b}."

    def calendar(self, _: str = "") -> str:
        today = self.now().astimezone(self.zone).date()
        plan = calendar.build(
            items=self._items(),
            from_day=today,
            horizon_days=HORIZON_DAYS,
            footage_clips=self._clips(),
            travel_days=TRAVEL_DAYS,
        )
        return "\n".join(plan.describe())

    def supply(self, _: str = "") -> str:
        gap = calendar.supply_gap(
            items=self._items(), days_to_fill=HORIZON_DAYS, clips=self._clips()
        )
        return gap.describe()

    def bundle(self, raw: str) -> str:
        """Everything needed to publish, in one place (FR-55)."""
        item = self.content.get(_after(raw, "bundle", "publish"))
        if item is None:
            return "Which one? Use the id from 'ideas'."
        return item.publication_bundle()

    def write(self, raw: str) -> str:
        """`write <id> <platform> <title> | <hook>` - one platform at a time."""
        parts = _after(raw, "write").split(maxsplit=2)
        if len(parts) < MIN_WRITE:
            return "Say: write <id> <youtube|instagram|facebook> <title> | <hook>."

        item = self.content.get(parts[0])
        if item is None:
            return "Which one? Use the id from 'ideas'."
        try:
            platform = Platform(parts[1].lower())
        except ValueError:
            return "Platform is youtube, instagram or facebook."

        title, _, hook = parts[2].partition("|")
        written = Copy(platform=platform, title=title.strip(), hook=hook.strip())
        updated = item.with_copy(written)
        self.content.save(updated)

        missing = updated.missing_copy
        if missing:
            names = ", ".join(p.value for p in missing)
            return f"{platform.value} written. Still nothing for: {names}."
        return f"{platform.value} written. Every platform has its own copy."

    def measured(self, raw: str) -> str:
        """`measured <id> <platform> <views> <followers>`.

        By hand, because there is no analytics integration yet and inventing
        the numbers would be worse than typing them.
        """
        parts = _after(raw, "measured", "measure").split()
        if len(parts) < MIN_MEASURED:
            return "Say: measured <id> <platform> <views> <followers>."

        item = self.content.get(parts[0])
        if item is None:
            return "Which one? Use the id from 'ideas'."
        try:
            platform = Platform(parts[1].lower())
        except ValueError:
            return "Platform is youtube, instagram or facebook."
        try:
            views = int(parts[2].replace(",", ""))
            followers = int(parts[3].replace(",", "")) if len(parts) > MIN_MEASURED else 0
        except ValueError:
            return "I need whole numbers for views and followers."

        self.content.record(
            Performance(
                item_id=item.id,
                platform=platform,
                measured_on=self.now().astimezone(self.zone).date(),
                views=views,
                followers_gained=followers,
            )
        )
        if item.stage is not Stage.MEASURED and item.stage.can_advance_to(Stage.MEASURED):
            self.content.save(item.advanced_to(Stage.MEASURED))
        rate = followers / (views / 1000) if views else 0
        return f"{item.idea} on {platform.value}: {views} views, {rate:.1f} per 1,000."

    def patterns(self, _: str = "") -> str:
        items = self._items()
        readings = self.content.readings()
        if not readings:
            return "Nothing measured yet. Say: measured <id> <platform> <views> <followers>."

        findings = [
            found.describe()
            for cohorts in (by_format(items, readings), by_platform(readings))
            if (found := compare(cohorts)) is not None
        ]
        if not findings:
            return (
                f"{len(readings)} items measured, and nothing stands out yet. "
                "That is a real answer, not a missing one."
            )
        return "\n".join(findings)

    def _items(self) -> list[ContentItem]:
        return self.content.all()

    def _clips(self) -> int:
        reserve: FootageReserve = self.footage.get()
        return reserve.clips_available


ALL_PLATFORMS = (Platform.YOUTUBE, Platform.INSTAGRAM, Platform.FACEBOOK)

LIST_LIMIT = 15
MIN_SCHEDULE = 2
MIN_WRITE = 3
MIN_MEASURED = 3


def _after(raw: str, *verbs: str) -> str:
    lowered = raw.lower()
    for verb in sorted(verbs, key=len, reverse=True):
        if lowered.startswith(verb):
            return raw[len(verb) :].strip(" :,")
    return raw.strip()


def _format_in(text: str) -> Format:
    lowered = text.lower()
    for word, fmt in _FORMAT_WORDS.items():
        if word in lowered:
            return fmt
    # The safe default is the one that does not need footage he may not have.
    return Format.TALKING_HEAD


def _day_in(text: str, local: datetime) -> date | None:
    match = _WHEN.search(text)
    if not match:
        return None
    word = match.group(1).lower()
    if word == "today":
        return local.date()
    if word == "tomorrow":
        return (local + timedelta(days=1)).date()

    wanted = _WEEKDAYS.index(word)
    ahead = (wanted - local.weekday()) % 7 or 7
    return (local + timedelta(days=ahead)).date()


def stage_of(text: str) -> Stage | None:
    try:
        return Stage(text.lower())
    except ValueError:
        return None
