"""Storage for the append-only event log."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from aos.domain.events.entry import LogEvent


class EventRepository(Protocol):
    def append(  # noqa: PLR0913, PLR0917 - the fields of one event
        self,
        at: datetime,
        type: str,
        member: str,
        job_id: str,
        project: str,
        data: dict[str, Any],
        *,
        parent_job: str = "",
    ) -> LogEvent: ...

    def after(self, after_id: int, limit: int = 500, type: str = "") -> list[LogEvent]:
        """Events with an id above `after_id`, oldest first."""
        ...

    def newest(self, limit: int = 100, type: str = "") -> list[LogEvent]:
        """The latest `limit` events, oldest first."""
        ...

    def for_project(self, project: str, limit: int = 30) -> list[LogEvent]:
        """The latest `limit` events of one project, oldest first."""
        ...

    def last_id(self) -> int: ...

    def first_id(self) -> int:
        """The oldest stored id, or 0 when the log is empty."""
        ...

    def prune(self, before: datetime) -> int: ...
