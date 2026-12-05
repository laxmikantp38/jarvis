"""Storage for the model usage ledger (AD-2)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from aos.domain.ai.usage import Attempt, ModelHealth, Totals, UsageLine


class UsageRepository(Protocol):
    def record(self, attempt: Attempt) -> None: ...

    def totals(self, since: datetime) -> Totals: ...

    def today_by_member(self, since: datetime) -> list[UsageLine]: ...

    def today_by_model(self, since: datetime) -> list[UsageLine]:
        """Keyed `provider:model`."""
        ...

    def recent(self, limit: int) -> list[Attempt]: ...

    def attempts_since(self, since: datetime, limit: int = 50_000) -> list[Attempt]:
        """Attempts at or after `since`, newest first; a cap drops the oldest, never the newest."""
        ...

    def health(self, now: datetime) -> dict[str, ModelHealth]:
        """Per `provider:model`: last outcome, last success, failures in the last hour."""
        ...

    def prune(self, before: datetime) -> int:
        """Delete rows older than `before`; returns how many went."""
        ...
