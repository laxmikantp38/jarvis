"""Storage for the numbers of published posts."""

from __future__ import annotations

from typing import Protocol

from aos.domain.marketing.insight import SocialInsight


class SocialInsightRepository(Protocol):
    def add(self, insight: SocialInsight) -> None: ...

    def for_publications(self, ids: list[str]) -> list[SocialInsight]:
        """Every reading of these publications, oldest first."""
        ...
