from datetime import datetime
from typing import Protocol

from aos.domain.memory.classification import Confidentiality
from aos.domain.work.event import Event
from aos.domain.work.memory import MemoryEntry, MemoryKind
from aos.domain.work.project import Project
from aos.domain.work.social import SocialAccount
from aos.domain.work.task import Task


class ProjectRepository(Protocol):
    def all(self) -> list[Project]: ...

    def get(self, key: str) -> Project | None: ...

    def add_missing(
        self, projects: list[Project], superseded: dict[str, dict[str, str]] | None = None
    ) -> list[str]:
        """Seed without overwriting anything the user has edited.

        A known project only gains workspace fields that are still blank, and a name or
        objective that still holds an old seed value (`superseded`: key -> field -> value).
        """
        ...


class SocialAccountRepository(Protocol):
    """Each workspace's social accounts. Tokens are never stored here."""

    def all(self) -> list[SocialAccount]: ...

    def for_project(self, project: str) -> list[SocialAccount]: ...

    def get(self, project: str, platform: str) -> SocialAccount | None: ...

    def add_missing(self, accounts: list[SocialAccount]) -> int: ...

    def set_connected(self, project: str, platform: str, *, connected: bool) -> None: ...


class TaskRepository(Protocol):
    def open_tasks(self, project_key: str | None = None) -> list[Task]: ...

    def get(self, task_id: str) -> Task | None: ...

    def save(self, task: Task) -> None: ...

    def remove(self, task_id: str) -> bool:
        """Delete one task for good; False when there was none."""
        ...


class EventStore(Protocol):
    """Append-only. There is no update and no delete, here or in the database."""

    def append(self, event: Event) -> None: ...

    def recent(self, limit: int = 50) -> list[Event]: ...


class UserFactRepository(Protocol):
    def get(self, key: str) -> tuple[str, Confidentiality] | None: ...

    def set(self, key: str, value: str, confidentiality: Confidentiality) -> None: ...

    def all(self) -> dict[str, str]: ...


class ProjectMemoryRepository(Protocol):
    def add(
        self, project: str, kind: MemoryKind, text: str, source: str, at: datetime
    ) -> MemoryEntry: ...

    def get(self, entry_id: int) -> MemoryEntry | None: ...

    def for_project(self, project: str) -> list[MemoryEntry]:
        """Every entry of one project: pinned first, then newest first."""
        ...

    def set_pinned(self, entry_id: int, *, pinned: bool) -> bool: ...

    def remove(self, entry_id: int) -> bool: ...

    def count(self, project: str) -> int: ...

    def search(
        self, projects: tuple[str, ...], match: str, limit: int
    ) -> list[tuple[MemoryEntry, float]]:
        """Entries of these projects matching a query from `memory_search.match_query`.

        Best first; the number is a relevance, larger is better.
        """
        ...
