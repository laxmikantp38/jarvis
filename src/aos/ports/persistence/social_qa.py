"""Storage for content QA results."""

from __future__ import annotations

from typing import Protocol

from aos.domain.marketing.qa import QaResult


class QaRepository(Protocol):
    def save(self, result: QaResult) -> None: ...

    def latest(self, asset_id: str, content_version: str = "") -> QaResult | None:
        """The newest check of the asset, of that version when one is named."""
        ...
