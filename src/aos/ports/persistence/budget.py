"""Storage for monthly AI budgets, and the month's spend read from the usage ledger."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from aos.domain.ai.budget import Budget, SpendRow


class BudgetRepository(Protocol):
    def all(self) -> list[Budget]: ...

    def save(self, budget: Budget) -> Budget:
        """Add it, or change the limit and alert of the one with the same scope and key."""
        ...

    def delete(self, budget_id: int) -> bool: ...

    def mark_alerted(self, budget_id: int, month: str, level: str) -> None: ...

    def spend_since(self, since: datetime) -> list[SpendRow]:
        """The ledger's cost since `since`, grouped by provider, model, member and workspace."""
        ...
