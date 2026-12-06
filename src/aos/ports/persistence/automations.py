"""Storage for the owner's automations and the record of each run."""

from __future__ import annotations

from typing import Protocol

from aos.domain.scheduling.automation import Automation, Run


class AutomationRepository(Protocol):
    def all(self) -> list[Automation]: ...

    def get(self, automation_id: str) -> Automation | None: ...

    def save(self, automation: Automation) -> None:
        """Add it, or overwrite the one with the same id."""
        ...

    def delete(self, automation_id: str) -> bool:
        """Remove it and its runs; False when there was none."""
        ...

    def add_missing(self, automations: list[Automation]) -> list[str]:
        """Insert those whose id is not stored yet; never touches an existing one."""
        ...

    def add_run(self, run: Run) -> Run:
        """Record a run; it comes back with its id. Old runs beyond the kept number are dropped."""
        ...

    def save_run(self, run: Run) -> None: ...

    def runs(self, automation_id: str, limit: int = 50) -> list[Run]:
        """Newest first."""
        ...

    def open_runs(self) -> list[Run]:
        """Every run whose job is still running, across all automations."""
        ...

    def latest_runs(self) -> dict[str, Run]:
        """The newest run of each automation that has one, by automation id."""
        ...
