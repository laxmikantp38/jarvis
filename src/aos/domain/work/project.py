"""The ventures competing for the same evenings.

A project is not a folder for tasks. It carries an objective and a status,
because the point of the system is deciding between them.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ProjectStatus(StrEnum):
    ACTIVE = "active"
    NOT_YET_FORMED = "not-yet-formed"
    """A venture that does not legally or practically exist yet."""
    PAUSED = "paused"
    ARCHIVED = "archived"


class Division(StrEnum):
    """Which side of his life a workspace belongs to. Business and personal never mix."""

    BUSINESS = "business"
    PERSONAL = "personal"


ALIASES = {"content": "etu"}
"""Old project keys that still resolve: `content` became the Explore The Unmapped workspace."""


def resolve_key(key: str) -> str:
    wanted = key.strip().lower()
    return ALIASES.get(wanted, wanted)


def keys_of(key: str) -> tuple[str, ...]:
    """The key and every old key that meant it, for reading rows written before a rename."""
    current = resolve_key(key)
    return (current, *(old for old, new in ALIASES.items() if new == current))


@dataclass(frozen=True, slots=True)
class Project:
    key: str
    name: str
    objective: str
    status: ProjectStatus = ProjectStatus.ACTIVE
    site: str = ""
    """The public website, as a URL."""
    repo: str = ""
    """A key in `[access.repos]`."""
    brand: str = ""
    """A key in `[[marketing.brands]]`."""
    summary: str = ""
    division: Division | None = None
    """Set on a workspace; a plain project (a client, the parent company) has none."""

    @property
    def is_workspace(self) -> bool:
        return self.division is not None

    @property
    def exists_yet(self) -> bool:
        return self.status is not ProjectStatus.NOT_YET_FORMED

    def describe(self) -> str:
        if not self.exists_yet:
            return f"{self.name} (not formed yet) - {self.objective}"
        return f"{self.name} - {self.objective}"

    def workspace_lines(self) -> list[str]:
        """The linked site, repository and brand, for a brief or a page."""
        pairs = (
            ("Division", self.division.value if self.division else ""),
            ("Site", self.site),
            ("Repository", self.repo),
            ("Marketing brand", self.brand),
            ("About", self.summary),
        )
        return [f"{label}: {value}" for label, value in pairs if value]
