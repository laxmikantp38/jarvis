"""Storage for publications: one row per (asset, content version, platform)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from aos.domain.marketing.publication import Publication


class PublicationRepository(Protocol):
    def get(self, key: str) -> Publication | None:
        """The row with this idempotency key, or None."""
        ...

    def claim(self, publication: Publication) -> Publication | None:
        """Mark this key in flight, atomically, and return the claimed row.

        A new key is inserted in flight with one attempt. A pending or failed row moves to
        in flight with one more attempt (keeping its approval and schedule unless the new
        one names them). A published or in-flight row is left alone and None comes back:
        it must never be sent again.
        """
        ...

    def add_pending(self, publication: Publication) -> Publication | None:
        """Add an approved row waiting for its time; None when the key already exists."""
        ...

    def save(self, publication: Publication) -> None:
        """Replace the row with the same key."""
        ...

    def for_asset(self, asset_id: str) -> list[Publication]: ...

    def in_flight_since(self, before: datetime) -> list[Publication]:
        """In-flight rows last touched before this moment."""
        ...

    def due(self, now: datetime) -> list[Publication]:
        """Pending rows whose scheduled time has come."""
        ...

    def recent(self, limit: int = 50) -> list[Publication]: ...
