"""What is going out, what is not, and the gap between footage and appetite.

The structural problem this exists for: seven uploads a week fed by three days
of filming. Nothing here solves that, and pretending otherwise would be the
worst thing it could do. What it does is make the arithmetic visible early
enough to act on - either film more, or accept that four of the seven days are
footage-light formats, which is a choice rather than a failure.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from aos.domain.content.item import ContentItem, Format, Stage

# Fewer ready items than this and the pipeline is running on fumes (FR-52).
HEALTHY_PIPELINE = 3


@dataclass(frozen=True, slots=True)
class Day:
    on: date
    items: tuple[ContentItem, ...]

    @property
    def has_something_ready(self) -> bool:
        return any(item.is_ready for item in self.items)

    @property
    def is_empty(self) -> bool:
        return not self.items

    def describe(self) -> str:
        if self.is_empty:
            return f"{self.on:%a %d %b}  - nothing"
        return f"{self.on:%a %d %b}  " + "; ".join(i.describe() for i in self.items)


@dataclass(frozen=True, slots=True)
class Gap:
    on: date
    reason: str
    suggestion: str

    def describe(self) -> str:
        return f"{self.on:%a %d %b}: {self.reason} {self.suggestion}"


@dataclass(frozen=True, slots=True)
class Calendar:
    days: tuple[Day, ...]
    gaps: tuple[Gap, ...]
    ready_count: int
    footage_clips: int

    @property
    def is_thin(self) -> bool:
        return self.ready_count < HEALTHY_PIPELINE

    def describe(self) -> list[str]:
        lines = [day.describe() for day in self.days]
        if self.gaps:
            lines.append("")
            lines.append("Days with nothing ready:")
            lines.extend(f"  {gap.describe()}" for gap in self.gaps)
        lines.append("")
        lines.append(
            f"{self.ready_count} ready in the pipeline"
            + (" - that is thin." if self.is_thin else ".")
        )
        return lines


def build(
    items: list[ContentItem],
    from_day: date,
    horizon_days: int,
    footage_clips: int,
    travel_days: frozenset[int] = frozenset(),
) -> Calendar:
    """The next `horizon_days`, and what is missing from each.

    `travel_days` are weekday numbers where filming actually happens, so a gap
    on one of those is worth suggesting real footage for and a gap on the
    others is not.
    """
    by_day: dict[date, list[ContentItem]] = {}
    for item in items:
        if item.publish_on is not None:
            by_day.setdefault(item.publish_on, []).append(item)

    days = []
    gaps = []
    for offset in range(horizon_days):
        on = from_day + timedelta(days=offset)
        day = Day(on=on, items=tuple(by_day.get(on, [])))
        days.append(day)
        if not day.has_something_ready:
            gaps.append(_gap_for(day, footage_clips, travel_days))

    ready = sum(1 for item in items if item.is_ready and not item.stage.is_out)
    return Calendar(
        days=tuple(days),
        gaps=tuple(gaps),
        ready_count=ready,
        footage_clips=footage_clips,
    )


def _gap_for(day: Day, footage_clips: int, travel_days: frozenset[int]) -> Gap:
    if day.items:
        stages = ", ".join(sorted({i.stage.value for i in day.items}))
        return Gap(
            on=day.on,
            reason=f"something exists but only at {stages}.",
            suggestion="Get it to drafted or it will not go out.",
        )

    if day.on.weekday() in travel_days and footage_clips > 0:
        return Gap(
            on=day.on,
            reason="nothing planned, and you have footage.",
            suggestion=f"{footage_clips} clips unused - cut one.",
        )

    if footage_clips > 0:
        return Gap(
            on=day.on,
            reason="nothing planned.",
            suggestion=f"{footage_clips} clips left, or use a footage-light format.",
        )

    return Gap(
        on=day.on,
        reason="nothing planned and no footage left.",
        suggestion=(
            "This is a talking-head or screen day. Deciding that now beats discovering it at 23:00."
        ),
    )


@dataclass(frozen=True, slots=True)
class SupplyGap:
    """Publish dates against clips actually in hand (FR-54)."""

    days_to_fill: int
    clips_available: int
    footage_light_planned: int

    @property
    def shortfall(self) -> int:
        needed = self.days_to_fill - self.footage_light_planned
        return max(0, needed - self.clips_available)

    @property
    def is_short(self) -> bool:
        return self.shortfall > 0

    def describe(self) -> str:
        if not self.is_short:
            return (
                f"{self.days_to_fill} days to fill, {self.clips_available} clips "
                f"and {self.footage_light_planned} footage-light. That covers it."
            )
        return (
            f"{self.days_to_fill} days to fill and only {self.clips_available} clips. "
            f"Short by {self.shortfall}. Either film, or commit {self.shortfall} more "
            f"days to a footage-light format."
        )


def supply_gap(items: list[ContentItem], days_to_fill: int, clips: int) -> SupplyGap:
    light = sum(
        1
        for item in items
        if item.content_format.is_footage_light and item.stage is not Stage.PUBLISHED
    )
    return SupplyGap(days_to_fill=days_to_fill, clips_available=clips, footage_light_planned=light)


def footage_light_formats() -> tuple[Format, ...]:
    return tuple(f for f in Format if f.is_footage_light)
