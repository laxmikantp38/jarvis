"""Storage for the team board and the marketing studio (AD-2)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Protocol

from aos.domain.marketing.asset import Asset, Plan
from aos.domain.team.job import Job, JobStatus


class JobRepository(Protocol):
    def save(self, job: Job) -> None: ...

    def get(self, job_id: str) -> Job | None: ...

    def recent(self, limit: int = 60) -> list[Job]: ...

    def open(self) -> list[Job]: ...

    def by_status(self, statuses: Iterable[JobStatus]) -> list[Job]: ...

    def retries_of(self, job_id: str) -> list[Job]: ...

    def finished_since(self, start: datetime, limit: int = 20_000) -> list[Job]:
        """Completed or failed jobs that finished at or after `start`, newest first."""
        ...

    def for_project(self, project: str, limit: int = 20) -> list[Job]:
        """The newest jobs carrying this project, newest first."""
        ...


class AssetRepository(Protocol):
    def save(self, asset: Asset) -> None: ...

    def get(self, asset_id: str) -> Asset | None: ...

    def recent(self, limit: int = 60, brand: str = "") -> list[Asset]: ...

    def delete(self, asset_id: str) -> None:
        """Remove the asset and everything kept about its posts: publications, their
        numbers and its QA checks."""
        ...


class PlanRepository(Protocol):
    def save(self, plan: Plan) -> None: ...

    def get(self, plan_id: str) -> Plan | None: ...

    def recent(self, limit: int = 20, brand: str = "") -> list[Plan]: ...
