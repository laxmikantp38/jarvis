"""The override and history half of an in-memory AI repository, shared by the test fakes."""

from __future__ import annotations

from datetime import datetime

from aos.domain.ai.registry import HistoryEntry, Override


class OverrideHistoryMemory:
    def __init__(self) -> None:
        self.held: dict[str, Override] = {}
        self.versions: list[HistoryEntry] = []

    def overrides(self) -> list[Override]:
        return list(self.held.values())

    def set_override(self, override: Override) -> None:
        self.held[override.member] = override

    def delete_override(self, member: str) -> None:
        self.held.pop(member, None)

    def add_history(self, member: str, refs: list[str], changed_at: datetime, source: str) -> None:
        self.versions.append(
            HistoryEntry(len(self.versions) + 1, member, tuple(refs), changed_at, source)
        )

    def history(self, member: str) -> list[HistoryEntry]:
        return [h for h in reversed(self.versions) if h.member == member]

    def history_entry(self, entry_id: int) -> HistoryEntry | None:
        return next((h for h in self.versions if h.id == entry_id), None)

    def prune_history(self, member: str, keep: int) -> None:
        mine = [h for h in self.versions if h.member == member]
        drop = {h.id for h in mine[: max(0, len(mine) - keep)]}
        self.versions = [h for h in self.versions if h.id not in drop]
