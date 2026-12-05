"""What the team has learned about one project, kept between jobs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

MAX_TEXT = 1000
OWNER = "owner"


class MemoryKind(StrEnum):
    FACT = "fact"
    DECISION = "decision"
    NOTE = "note"
    PREFERENCE = "preference"
    BRAND = "brand"
    PRODUCT = "product"
    TECHNICAL = "technical"
    TASK = "task"
    WORKED = "worked"
    FAILED = "failed"


class ProjectMemoryError(ValueError):
    """A memory request that cannot be carried out; the message says why."""


@dataclass(frozen=True, slots=True)
class MemoryEntry:
    id: int
    project: str
    kind: MemoryKind
    text: str
    source: str
    """A team member's key, or `owner`."""
    created_at: datetime
    pinned: bool = False

    def as_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "project": self.project,
            "kind": self.kind.value,
            "text": self.text,
            "source": self.source,
            "created_at": self.created_at.isoformat(),
            "pinned": self.pinned,
        }
