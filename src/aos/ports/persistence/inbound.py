"""Storage for which inbound messages were already handled."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class InboundRepository(Protocol):
    def seen_or_record(self, channel: str, external_id: str, at: datetime) -> bool:
        """True when this message was recorded before; otherwise record it and return False."""
        ...

    def prune(self, before: datetime) -> int: ...
