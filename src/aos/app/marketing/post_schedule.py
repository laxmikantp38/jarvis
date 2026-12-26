"""Scheduled posts: checked from the existing scheduler loop, once a minute, no worker of its own.

A post approved for a time is a waiting row in `social_publication` (its `scheduled_for`).
When it comes due:
- under 2 hours late, it is published through the one publishing entry point, whose
  idempotency makes a second trigger a no-op;
- more than 2 hours late (the machine was off), it is not published; he gets a card:
  publish now, pick a new time, or cancel;
- if the post changed after he approved it, it is not published and he is told.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aos.app.marketing.destinations import OWNER, as_owner
from aos.app.marketing.package import version_of
from aos.app.marketing.post_card import Rows, schedule_rows
from aos.app.marketing.post_report import report_text
from aos.app.marketing.studio import Studio
from aos.domain.marketing.publication import Publication, PublicationStatus

log = logging.getLogger(__name__)

LATE_LIMIT = timedelta(hours=2)
EVERY = timedelta(minutes=1)
SLOT = "slot"
"""The words a missed-post button sends: `slot <asset id> now|pick|cancel|at <time>`."""

Send = Callable[[str, Rows], None]


def missed_rows(asset_id: str) -> Rows:
    tap = f"{SLOT} {asset_id}"
    return (
        (("Publish now", f"{tap} now"), ("Pick a new time", f"{tap} pick")),
        (("Cancel", f"{tap} cancel"),),
    )


@dataclass
class ScheduledPosts:
    studio: Studio
    send: Send
    zone: ZoneInfo
    _last: datetime | None = None
    _asked: set[str] = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def tick(self, now: datetime) -> int:
        """At most once a minute, from the scheduler loop; how many posts were sent."""
        if self._last is not None and now - self._last < EVERY:
            return 0
        self._last = now
        try:
            return self.run_due(now)
        except Exception:  # a failed check is retried next minute, never stops the loop
            log.exception("scheduled posts failed")
            return 0

    def run_due(self, now: datetime) -> int:
        with self._lock:
            sent = 0
            for rows in self._groups(self.studio.publications.due(now)):
                sent += self._one(rows, now)
            return sent

    # --- one approved post ---------------------------------------------------------------

    def _one(self, rows: list[Publication], now: datetime) -> int:
        first = rows[0]
        asset = self.studio.assets.get(first.asset_id)
        if asset is None or version_of(self.studio.root, asset) != first.content_version:
            self._void(rows, now, "it changed (or is gone) after he approved it")
            return 0
        due = min(r.scheduled_for or now for r in rows)
        if now - due > LATE_LIMIT:
            self._ask(first, due)
            return 0
        self._publish(rows)
        return 1

    def publish_now(self, asset_id: str) -> str:
        """His 'publish now' on a missed post: the waiting rows go out, still idempotent."""
        rows = self.waiting(asset_id)
        if not rows:
            return "Nothing is waiting to go out for that post."
        asset = self.studio.assets.get(asset_id)
        if asset is None or version_of(self.studio.root, asset) != rows[0].content_version:
            self._void(rows, self.studio.now(), "it changed after he approved it")
            return "That post changed after you approved it, so it was not published."
        self._asked.discard(asset_id)
        self._publish(rows)
        return "Publishing it now; the report follows."

    def move(self, asset_id: str, when: datetime) -> str:
        rows = self.waiting(asset_id)
        if not rows:
            return "Nothing is waiting to go out for that post."
        for row in rows:
            self.studio.publications.save(
                replace(row, scheduled_for=when, updated_at=self.studio.now())
            )
        self._asked.discard(asset_id)
        return f"Moved to {when.astimezone(self.zone):%a %d %b %H:%M}."

    def cancel(self, asset_id: str) -> str:
        rows = self.waiting(asset_id)
        if not rows:
            return "Nothing is waiting to go out for that post."
        self._void(rows, self.studio.now(), "cancelled by the owner", tell=False)
        self._asked.discard(asset_id)
        return "Cancelled; it will not be published."

    def pick(self, asset_id: str) -> Rows:
        return schedule_rows(asset_id, self.studio.now(), self.zone, verb=SLOT)

    def waiting(self, asset_id: str) -> list[Publication]:
        return [
            r
            for r in self.studio.publications.for_asset(asset_id)
            if r.status is PublicationStatus.PENDING and r.scheduled_for is not None
        ]

    # --- helpers -------------------------------------------------------------------------

    def _publish(self, rows: list[Publication]) -> None:
        first = rows[0]
        with as_owner():  # he approved this exact post for this time; the guard still runs
            results = self.studio.publishing.publish(
                first.asset_id,
                [r.platform for r in rows],
                first.approval_id,
                approved_by=first.approved_by,
                member=OWNER,
            )
        asset = self.studio.assets.get(first.asset_id)
        story = asset.link if asset is not None and asset.is_story else ""
        self.send(report_text([r.line() for r in results], story_link=story), ())

    def _ask(self, first: Publication, due: datetime) -> None:
        if first.asset_id in self._asked:
            return
        self._asked.add(first.asset_id)
        asset = self.studio.assets.get(first.asset_id)
        what = (asset.product_title or asset.title) if asset else first.asset_id
        self.send(
            f"Missed {due.astimezone(self.zone):%a %H:%M}: the post '{what}' ({first.asset_id}) "
            "did not go out at its time (more than 2 hours ago), so it was held back. "
            "Publish now, pick a new time, or cancel?",
            missed_rows(first.asset_id),
        )

    def _void(self, rows: list[Publication], now: datetime, why: str, *, tell: bool = True) -> None:
        for row in rows:
            self.studio.publications.save(row.failed(why, now))
        if tell:
            self.send(
                f"A scheduled post ({rows[0].asset_id}) was not published: {why}. "
                "It needs a new approval.",
                (),
            )

    @staticmethod
    def _groups(due: list[Publication]) -> list[list[Publication]]:
        """One group per approved post: same asset, same version, same approval."""
        groups: dict[tuple[str, str, str], list[Publication]] = {}
        for row in due:
            groups.setdefault((row.asset_id, row.content_version, row.approval_id), []).append(row)
        return list(groups.values())
