"""Reads for the activity log: jobs, their events and their model calls, by job id."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from typing import Protocol

from aos.domain.ai.usage import Attempt
from aos.domain.events.entry import LogEvent
from aos.domain.team.job import Job


class ActivityRepository(Protocol):
    def roots(
        self,
        *,
        before: datetime | None,
        since: datetime | None,
        until: datetime | None,
        project: str,
        limit: int,
    ) -> list[Job]:
        """Top-level jobs (no parent), newest first, created before `before` when given."""
        ...

    def jobs(self, ids: Collection[str]) -> list[Job]: ...

    def children(self, ids: Collection[str]) -> list[Job]:
        """Jobs whose parent is one of `ids`, as the job records say (older events lack it)."""
        ...

    def events(self, ids: Collection[str]) -> list[LogEvent]:
        """Events of these jobs or of their direct children, oldest first, minus presence noise."""
        ...

    def usage(self, ids: Collection[str]) -> list[Attempt]:
        """Model attempts made for these jobs, oldest first."""
        ...
