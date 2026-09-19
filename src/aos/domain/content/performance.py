"""What actually works, said with the sample size attached.

"Travel reels get 2.4x the subscribers" is a useful sentence only if it also
says how many reels that is drawn from. Four items is a hunch and forty is a
finding, and a system that states both the same way will eventually talk him
into restructuring his week around noise.

Below the threshold a pattern is reported as provisional rather than withheld.
A hunch he can see and discount is better than a hunch he cannot.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from aos.domain.content.item import ContentItem, Format, Performance, Platform

# Under this many items, a comparison is a hunch and says so.
CONFIDENT_SAMPLE = 5

# Below this the difference is not worth changing anything over.
MATERIAL_MULTIPLE = Decimal("1.5")


@dataclass(frozen=True, slots=True)
class Cohort:
    label: str
    items: int
    total_views: int
    total_followers: int

    @property
    def followers_per_thousand(self) -> Decimal | None:
        if self.total_views == 0:
            return None
        return (
            Decimal(self.total_followers) / (Decimal(self.total_views) / Decimal(1000))
        ).quantize(Decimal("0.01"))


@dataclass(frozen=True, slots=True)
class Pattern:
    better: Cohort
    worse: Cohort
    multiple: Decimal
    metric: str = "subscribers per 1,000 views"

    @property
    def sample(self) -> int:
        return self.better.items + self.worse.items

    @property
    def is_provisional(self) -> bool:
        return self.better.items < CONFIDENT_SAMPLE or self.worse.items < CONFIDENT_SAMPLE

    def describe(self) -> str:
        hedge = (
            f" Provisional - {self.better.items} and {self.worse.items} items, "
            f"which is not enough to bet the week on."
            if self.is_provisional
            else f" Across {self.sample} items."
        )
        return (
            f"{self.better.label} produce {self.multiple}x the {self.metric} of "
            f"{self.worse.label}.{hedge}"
        )


def by_format(items: list[ContentItem], readings: list[Performance]) -> list[Cohort]:
    formats: dict[Format, list[Performance]] = {}
    lookup = {item.id: item for item in items}
    for reading in readings:
        item = lookup.get(reading.item_id)
        if item is not None:
            formats.setdefault(item.content_format, []).append(reading)

    return [
        Cohort(
            label=f"{fmt.value} pieces",
            items=len(group),
            total_views=sum(r.views for r in group),
            total_followers=sum(r.followers_gained for r in group),
        )
        for fmt, group in sorted(formats.items(), key=lambda pair: pair[0].value)
    ]


def by_platform(readings: list[Performance]) -> list[Cohort]:
    platforms: dict[Platform, list[Performance]] = {}
    for reading in readings:
        platforms.setdefault(reading.platform, []).append(reading)

    return [
        Cohort(
            label=platform.value,
            items=len(group),
            total_views=sum(r.views for r in group),
            total_followers=sum(r.followers_gained for r in group),
        )
        for platform, group in sorted(platforms.items(), key=lambda pair: pair[0].value)
    ]


def compare(cohorts: list[Cohort]) -> Pattern | None:
    """The clearest difference worth mentioning, or nothing at all.

    Returning None is the common case early on and is the right answer. A
    system that always finds a pattern is a system finding noise.
    """
    rated = [
        (cohort, rate)
        for cohort in cohorts
        if (rate := cohort.followers_per_thousand) is not None and rate > 0
    ]
    if len(rated) < MIN_COHORTS:
        return None

    rated.sort(key=lambda pair: pair[1], reverse=True)
    (best, best_rate), (worst, worst_rate) = rated[0], rated[-1]

    multiple = (best_rate / worst_rate).quantize(Decimal("0.1"))
    if multiple < MATERIAL_MULTIPLE:
        return None
    return Pattern(better=best, worse=worst, multiple=multiple)


MIN_COHORTS = 2
