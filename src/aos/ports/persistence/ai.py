"""Storage for the AI registry (AD-2)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from aos.domain.ai.registry import HistoryEntry, ModelEntry, Override, Provider


class AiRepository(Protocol):
    def providers(self) -> list[Provider]: ...

    def save_provider(self, provider: Provider) -> None: ...

    def delete_provider(self, provider_id: str) -> None:
        """Also removes its models and any assignment of them. Never touches a key."""
        ...

    def models(self) -> list[ModelEntry]: ...

    def save_model(self, model: ModelEntry) -> None: ...

    def delete_model(self, ref: str) -> None: ...

    def assignments(self) -> dict[str, list[str]]:
        """Member key to model refs, primary first."""
        ...

    def set_assignments(self, member: str, refs: list[str]) -> None: ...

    def overrides(self) -> list[Override]:
        """Every stored override, expired or not."""
        ...

    def set_override(self, override: Override) -> None:
        """Replaces the member's override."""
        ...

    def delete_override(self, member: str) -> None: ...

    def add_history(
        self, member: str, refs: list[str], changed_at: datetime, source: str
    ) -> None: ...

    def history(self, member: str) -> list[HistoryEntry]:
        """Newest first."""
        ...

    def history_entry(self, entry_id: int) -> HistoryEntry | None: ...

    def prune_history(self, member: str, keep: int) -> None:
        """Drop all but the newest `keep` rows of this list."""
        ...
