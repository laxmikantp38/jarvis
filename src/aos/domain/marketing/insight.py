"""The numbers one published post had at one moment.

A post is measured at about 48 hours and again at a week, by the daily run; the owner may
also ask by hand. Every metric the platform is expected to give is in `metrics`: a number,
or None when it was not available, with `reason` saying why. None is never 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

FIRST = "48h"
WEEK = "7d"
MANUAL = "manual"
STAGES = (FIRST, WEEK, MANUAL)

EXPECTED: dict[str, tuple[str, ...]] = {
    "instagram": ("reach", "likes", "comments", "shares", "saved", "views"),
    "facebook": ("reactions", "comments", "shares"),
}
"""What each platform is asked for; anything it does not answer is stored as None."""


@dataclass(frozen=True, slots=True)
class SocialInsight:
    publication_id: str
    stage: str
    fetched_at: datetime
    metrics: dict[str, int | None] = field(default_factory=dict)
    reason: str = ""
    """Why some or all metrics are None; empty when every one came back."""
    id: int = 0

    @property
    def available(self) -> dict[str, int]:
        """Only the numbers that came back."""
        return {name: value for name, value in self.metrics.items() if value is not None}

    @property
    def measured(self) -> bool:
        return bool(self.available)


def shaped(platform: str, numbers: dict[str, int]) -> dict[str, int | None]:
    """The expected metrics of a platform, each a number or None, plus any extra it gave."""
    expected = EXPECTED.get(platform, ())
    found: dict[str, int | None] = {name: numbers.get(name) for name in expected}
    found.update({name: value for name, value in numbers.items() if name not in found})
    return found
