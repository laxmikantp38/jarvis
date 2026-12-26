"""One post going to one platform: the record that makes publishing safe to repeat.

A publication is keyed by (asset, content version, platform). The row is written before
the platform is called, so a crash, a restart or a second "yes" finds it and does not
post again. Only a failed (or still waiting) row may be tried again; a published or an
in-flight one never is.

In test mode the whole flow runs and the row says so: mode "test", and a URL that cannot
be mistaken for a real post.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

TEST = "test"
LIVE = "live"
MODES = (TEST, LIVE)
TEST_MARK = "TEST"
"""Put in front of every test result he sees, on Telegram, in the UI and in the notes."""


class PublicationStatus(StrEnum):
    PENDING = "pending"
    """Approved and waiting for its scheduled time."""
    IN_FLIGHT = "in_flight"
    """Being sent now, or sent with an outcome not yet known."""
    PUBLISHED = "published"
    """Sent and fetched back from the platform."""
    FAILED = "failed"


SETTLED = (PublicationStatus.PUBLISHED, PublicationStatus.IN_FLIGHT)
"""A key in one of these states is never sent again."""


def idempotency_key(asset_id: str, content_version: str, platform: str, mode: str = LIVE) -> str:
    """(asset, version, platform). A test row carries its own suffix, so a post tried in test
    mode never blocks the same post from going live once he switches."""
    key = f"{asset_id.strip()}:{content_version.strip()}:{platform.strip().lower()}"
    return key if mode == LIVE else f"{key}:{TEST}"


def digest(parts: list[str]) -> str:
    """A short, stable digest of the parts that make up one content version."""
    material = "\0".join(parts)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class Publication:
    id: str
    asset_id: str
    content_version: str
    platform: str
    mode: str
    created_at: datetime
    updated_at: datetime
    status: PublicationStatus = PublicationStatus.PENDING
    attempts: int = 0
    platform_post_id: str = ""
    url: str = ""
    error: str = ""
    """What went wrong, in words. Never a token."""
    approved_by: str = ""
    approval_id: str = ""
    scheduled_for: datetime | None = None
    published_at: datetime | None = None

    @property
    def key(self) -> str:
        return idempotency_key(self.asset_id, self.content_version, self.platform, self.mode)

    @property
    def is_test(self) -> bool:
        return self.mode != LIVE

    def sent(self, post_id: str, url: str, at: datetime) -> Publication:
        return replace(
            self,
            status=PublicationStatus.PUBLISHED,
            platform_post_id=post_id,
            url=url,
            error="",
            published_at=at,
            updated_at=at,
        )

    def failed(self, error: str, at: datetime) -> Publication:
        return replace(self, status=PublicationStatus.FAILED, error=error[:500], updated_at=at)

    def unsure(self, why: str, at: datetime, post_id: str = "") -> Publication:
        """Left in flight: the reconcile pass checks the platform for it later."""
        return replace(
            self,
            status=PublicationStatus.IN_FLIGHT,
            error=why[:500],
            platform_post_id=post_id or self.platform_post_id,
            updated_at=at,
        )

    def describe(self) -> str:
        mark = f"{TEST_MARK} " if self.is_test else ""
        where = self.url or self.platform_post_id
        tail = f" {where}" if where else ""
        shown = self.error and self.status is not PublicationStatus.PUBLISHED
        error = f" ({self.error})" if shown else ""
        return f"{mark}{self.platform}: {self.status.value}{tail}{error}"
