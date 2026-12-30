"""Where Zara keeps her reports, recommendations and budget ledger."""

from __future__ import annotations

from typing import Any, Protocol

from aos.domain.growth.budget import Entry
from aos.domain.growth.recommendation import Recommendation


class GrowthStore(Protocol):
    def save_report(self, kind: str, report: dict[str, Any]) -> str:
        """Keep a report (kind daily or weekly); returns where."""
        ...

    def latest_report(self, kind: str) -> dict[str, Any] | None: ...

    def daily_revenue(self, days: int) -> list[dict[str, str]]:
        """[{day, revenue}] of the last daily reports, oldest first."""
        ...

    def recommendations(self) -> list[Recommendation]: ...

    def save_recommendations(self, items: list[Recommendation]) -> None: ...

    def entries(self) -> list[Entry]: ...

    def append_entry(self, entry: Entry) -> None:
        """Append only: the ledger is never rewritten."""
        ...

    def last_run(self, kind: str) -> str:
        """The local date (YYYY-MM-DD) the scheduled report last ran, or empty."""
        ...

    def mark_run(self, kind: str, day: str) -> None: ...
