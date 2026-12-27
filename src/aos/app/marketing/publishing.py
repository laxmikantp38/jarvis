"""The one way a post reaches a platform: guarded, recorded first, sent once, read back.

`Publishing.publish(asset_id, platforms, approval_id, scheduled_for)` is the single entry
point (the publish tool and the scheduler both call it). For each platform:

1. The idempotency key is (asset id, content version, platform). The row is claimed in
   `social_publication` *before* the platform is called. A key that is published or in
   flight is never sent again; only a failed or a waiting one is, so a retry after a
   partial failure touches just the platforms that failed.
2. In test mode (the default) only a test publisher may be called; a live one is refused
   before anything is sent. The row, the links and every line he sees say TEST.
3. A post is published only once it has been fetched back from the platform (`verify`).
   A post the platform accepted but that cannot be read back yet, or a publishing call
   that timed out, stays in flight; `reconcile` checks it against the platform after
   30 minutes and settles it as published or failed.

YouTube goes the same way, with two more rules: only a video, and only with his approval
on Telegram (`youtube_post.refusal`); its title, privacy and the rest come from the asset's
YouTube details. A thumbnail that could not be set is a note on the live result.

A `scheduled_for` in the future only records approved, waiting rows; the caller sends
them when they are due by calling `publish` again with the same arguments.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from aos.app.marketing.errors import StudioError
from aos.app.marketing.youtube_post import YOUTUBE, refusal, youtube_post
from aos.common.workhold import HOLD
from aos.domain.marketing.asset import Asset, AssetKind, AssetStatus
from aos.domain.marketing.publication import (
    LIVE,
    TEST,
    TEST_MARK,
    Publication,
    PublicationStatus,
    digest,
)
from aos.ports.media import MediaError, Post, PostPublisher, Published, SocialPublisher
from aos.ports.persistence.publication import PublicationRepository

if TYPE_CHECKING:
    from aos.app.marketing.studio import Studio

log = logging.getLogger(__name__)

STALE_IN_FLIGHT = timedelta(minutes=30)
POSTED_RECHECK = timedelta(minutes=3)

PUBLISHED = "published"
ALREADY = "already published"
FAILED = "failed"
UNSURE = "not confirmed yet"
SCHEDULED = "scheduled"
IN_FLIGHT = "already being sent"


@dataclass(frozen=True, slots=True)
class PublicationResult:
    platform: str
    state: str
    mode: str
    url: str = ""
    post_id: str = ""
    error: str = ""
    publication_id: str = ""

    @property
    def ok(self) -> bool:
        """It is live (now or before). Waiting, unconfirmed and failed are not."""
        return self.state in {PUBLISHED, ALREADY}

    @property
    def settled(self) -> bool:
        """Nothing more to do now: live, waiting for its time, or being checked."""
        return self.state != FAILED

    def line(self) -> str:
        mark = f"{TEST_MARK} " if self.mode == TEST else ""
        where = f" {self.url or self.post_id}" if (self.url or self.post_id) else ""
        why = f" - {self.error}" if self.error else ""  # on a live post: a note (thumbnail)
        return f"{mark}{self.platform}: {self.state}{where}{why}"


def default_post(asset: Asset, platform: str, files: tuple[Path, ...]) -> Post:
    """The post an asset makes on one platform.

    Uses the content package when the asset has one (its per-platform text, format and
    link), else the plain caption and a format from the asset kind.
    """
    text_for = getattr(asset, "text_for", None)
    words = text_for(platform) if callable(text_for) else asset.caption
    kind = "video" if asset.kind is AssetKind.VIDEO else "image"
    named = str(getattr(asset, "post_format", "") or kind)
    link = str(getattr(asset, "link", "") or "")
    return Post(named, files, words, asset.title, link)


def content_version(asset: Asset, files: tuple[Path, ...]) -> str:
    """The digest a publication is keyed by: the package's version over the media's sha."""
    media = "+".join(file_hash(f) for f in files)
    version = getattr(asset, "version", None)
    if callable(version):
        return str(version(media))
    return digest([media, asset.caption, asset.title, asset.kind.value])


def file_hash(path: Path) -> str:
    if not path.is_file():
        return "missing"
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            sha.update(chunk)
    return sha.hexdigest()


class Publishing:
    def __init__(
        self,
        studio: Studio,
        publications: PublicationRepository,
        mode_of: Callable[[str], str],
    ) -> None:
        self._studio = studio
        self._rows = publications
        self._mode_of = mode_of

    def publish(  # noqa: PLR0913 - one publish's facts, all keyword after the platforms
        self,
        asset_id: str,
        platforms: list[str],
        approval_id: str = "",
        scheduled_for: datetime | None = None,
        *,
        approved_by: str = "",
        project: str = "",
        member: str = "",
        workspace: str = "",
    ) -> list[PublicationResult]:
        """Publish (or schedule) one asset on the named platforms; [] names every connected one.
        `project`/`member`/`workspace` go to the publish guard, as the publish tool passes them.
        """
        studio = self._studio
        if studio.hold is not None and (held := studio.hold()):
            raise StudioError(held)
        asset = studio._asset(asset_id)
        chosen = self._chosen(asset, platforms, (project, member, workspace))
        # A story has no caption, and YouTube uses the YouTube title instead.
        wordless = [p for p in chosen if p != "youtube" and not asset.caption_for(p).strip()]
        if wordless and not asset.is_story:
            raise StudioError("write a caption first with marketing.caption")
        self.reconcile(asset.id)
        results = []
        for platform in chosen:
            HOLD.rest()  # one platform is one step: finished once begun, never cut
            results.append(self._one(asset, platform, (approval_id, approved_by), scheduled_for))
        self._record_on_asset(asset.id, results)
        return results

    def reconcile(self, asset_id: str = "") -> list[Publication]:
        """Settle in-flight rows by asking the platform; returns them.

        A row the platform gave an id for is read back after a few minutes; one without an id
        waits 30 minutes, because then the only way to find it is to search recent posts.
        """
        now = self._studio.now()
        settled: list[Publication] = []
        for row in self._rows.in_flight_since(now - POSTED_RECHECK):
            if asset_id and row.asset_id != asset_id:
                continue
            if not row.platform_post_id and row.updated_at > now - STALE_IN_FLIGHT:
                continue
            try:
                checked = self._check(row, now)
            except MediaError as failure:
                log.info("could not check publication %s yet: %s", row.id, failure)
                continue
            if checked is not None:
                self._rows.save(checked)
                settled.append(checked)
        if settled:
            for asset in {r.asset_id for r in settled}:
                self._record_on_asset(asset, [_result(r) for r in settled if r.asset_id == asset])
        return settled

    def for_asset(self, asset_id: str) -> list[Publication]:
        return self._rows.for_asset(asset_id)

    # --- one platform --------------------------------------------------------

    def _chosen(self, asset: Asset, platforms: list[str], scope: tuple[str, str, str]) -> list[str]:
        ready = self._studio.platforms_for(asset.brand)
        if not ready:
            raise StudioError(
                f"no social account is connected for {asset.brand} yet - "
                "add the page id and token (see config.toml [marketing])"
            )
        chosen = list(dict.fromkeys(p.strip().lower() for p in platforms if p.strip())) or ready
        guard = self._studio.guard
        if guard is not None:
            project, member, workspace = scope
            refused = [
                reason
                for platform in chosen
                if (
                    reason := guard.check(
                        job_project=project,
                        member=member,
                        brand=asset.brand,
                        platform=platform,
                        workspace=workspace,
                    )
                )
            ]
            if refused:
                raise StudioError("; ".join(refused))
        return chosen

    def _one(
        self,
        asset: Asset,
        platform: str,
        approval: tuple[str, str],
        scheduled_for: datetime | None,
    ) -> PublicationResult:
        mode = LIVE if self._mode_of(asset.brand) == LIVE else TEST
        publisher = self._studio.publishers.get((asset.brand, platform))
        if publisher is None:
            return PublicationResult(platform, FAILED, mode, error="not connected")
        if platform == YOUTUBE and (why := refusal(asset, approval[1])):
            return PublicationResult(platform, FAILED, mode, error=why)
        if mode == TEST and not getattr(publisher, "is_test", False):
            return PublicationResult(
                platform, FAILED, mode, error="test mode: a live account is never called"
            )
        if mode == LIVE and (earlier := self._live_on(asset.id, platform)) is not None:
            return PublicationResult(platform, ALREADY, mode, earlier.url, earlier.platform_post_id)
        files = self._files(asset)
        version = content_version(asset, files)
        if self._legacy_live(asset, platform):
            url, _, post_id = asset.published[platform].partition("|")
            return PublicationResult(platform, ALREADY, mode, url, post_id)
        row = self._row(
            asset.id, version, platform, mode=mode, approval=approval, scheduled_for=scheduled_for
        )
        now = self._studio.now()
        if scheduled_for is not None and scheduled_for > now:
            return self._schedule(row)
        claimed = self._rows.claim(row)
        if claimed is None:
            return self._not_again(row.key, mode)
        if platform == YOUTUBE:
            post = youtube_post(asset, files, self._studio.root)
        else:
            post = default_post(asset, platform, files)
        return self._send(claimed, publisher, post)

    def _send(self, row: Publication, publisher: SocialPublisher, post: Post) -> PublicationResult:
        sent = _publish(publisher, post)
        now = self._studio.now()
        if not sent.ok:
            if sent.uncertain:
                row = row.unsure(f"outcome unknown, will be checked: {sent.error}", now)
            else:
                row = row.failed(sent.error or "the platform refused it", now)
            self._rows.save(row)
            return _result(row)
        if isinstance(publisher, PostPublisher):
            back = publisher.verify(sent.post_id)
            if back.ok:
                row = row.sent(sent.post_id, back.url or sent.url, now)
                row = replace(row, error=sent.error[:500]) if sent.error else row  # a note
            else:
                why = f"posted; {row.platform} is still processing it, confirmed shortly"
                why = f"{why} ({back.error})"
                row = row.unsure(why, now, sent.post_id)
        else:  # a platform with no read-back is taken at its word
            row = row.sent(sent.post_id, sent.url, now)
        self._rows.save(row)
        return _result(row)

    def _schedule(self, row: Publication) -> PublicationResult:
        added = self._rows.add_pending(row)
        if added is not None:
            return _result(added)
        return self._not_again(row.key, row.mode)

    def _not_again(self, key: str, mode: str) -> PublicationResult:
        held = self._rows.get(key)
        if held is None:  # lost a race to a row that is gone again; say so, send nothing
            return PublicationResult(key.split(":")[2], FAILED, mode, error="try again")
        if held.status is PublicationStatus.PUBLISHED:
            return replace_state(_result(held), ALREADY)
        if held.status is PublicationStatus.IN_FLIGHT:
            return replace_state(_result(held), IN_FLIGHT)
        return _result(held)

    def _check(self, row: Publication, now: datetime) -> Publication | None:
        asset = self._studio.assets.get(row.asset_id)
        publisher: object = (
            self._studio.publishers.get((asset.brand, row.platform)) if asset else None
        )
        if asset is None or not isinstance(publisher, PostPublisher):
            return row.failed("could not be checked against the platform", now)
        test_publisher: bool = getattr(publisher, "is_test", False) is True
        if row.is_test is not test_publisher:
            return None  # the mode changed since; leave it for him to look at
        if row.platform_post_id:
            back = publisher.verify(row.platform_post_id)
            if back.ok:
                return row.sent(row.platform_post_id, back.url or row.url, now)
            return None if back.uncertain else row.failed(f"not on the platform: {back.error}", now)
        caption = default_post(asset, row.platform, ()).caption
        found = publisher.find(caption, row.created_at)
        if found is not None and found.ok:
            return row.sent(found.post_id, found.url, now)
        return row.failed("not found on the platform after 30 minutes", now)

    # --- bookkeeping ---------------------------------------------------------

    def _row(  # noqa: PLR0913 - the facts of one new row
        self,
        asset_id: str,
        version: str,
        platform: str,
        *,
        mode: str,
        approval: tuple[str, str],
        scheduled_for: datetime | None,
    ) -> Publication:
        now = self._studio.now()
        approval_id, approved_by = approval
        return Publication(
            id=uuid4().hex[:16],
            asset_id=asset_id,
            content_version=version,
            platform=platform,
            mode=mode,
            created_at=now,
            updated_at=now,
            approval_id=approval_id,
            approved_by=approved_by,
            scheduled_for=scheduled_for,
        )

    def _files(self, asset: Asset) -> tuple[Path, ...]:
        slides = tuple(self._studio.root / str(f) for f in getattr(asset, "slides", ()) or ())
        return (self._studio.file_of(asset), *slides)

    def _legacy_live(self, asset: Asset, platform: str) -> bool:
        """Live from before publications were kept: on the asset, with no row for it."""
        if platform not in asset.published:
            return False
        return not any(p.platform == platform for p in self._rows.for_asset(asset.id))

    def _record_on_asset(self, asset_id: str, results: list[PublicationResult]) -> None:
        asset = self._studio.assets.get(asset_id)
        if asset is None:
            return
        live: dict[str, str] = {}
        for result in results:
            if result.state in {SCHEDULED, IN_FLIGHT, ALREADY}:
                continue
            if result.ok:
                link = f"{result.url or result.post_id}|{result.post_id}"
                cleared = {k: v for k, v in asset.errors.items() if k != result.platform}
                asset = replace(asset, errors=cleared).outcome(result.platform, link, "")
                if result.mode == LIVE:
                    live[result.platform] = link
            else:
                asset = asset.outcome(result.platform, "", result.line())
        self._studio.assets.save(self._complete_only_everywhere(asset))
        results_store = self._studio.results
        if live and results_store is not None:  # a test post is never measured
            results_store.published(asset.id, live, self._studio.now())

    def _live_on(self, asset_id: str, platform: str) -> Publication | None:
        """A real post of this asset already on the platform, of any version: an edit made
        after it went live (new music, a new caption) never posts it there a second time."""
        for row in self._rows.for_asset(asset_id):
            live = row.mode == LIVE and row.status is PublicationStatus.PUBLISHED
            if live and row.platform == platform:
                return row
        return None

    def _complete_only_everywhere(self, asset: Asset) -> Asset:
        """Published means live on every account the brand has connected (YouTube counts
        for videos only); live on some of them is partial, so it stays on his to-do list."""
        if asset.status is not AssetStatus.PUBLISHED:
            return asset
        targets = {
            p
            for p in self._studio.platforms_for(asset.brand)
            if p != YOUTUBE or asset.kind is AssetKind.VIDEO
        }
        missing = targets - set(asset.published)
        return replace(asset, status=AssetStatus.PARTIAL) if missing else asset


def replace_state(result: PublicationResult, state: str) -> PublicationResult:
    return replace(result, state=state, error="" if state == ALREADY else result.error)


def _result(row: Publication) -> PublicationResult:
    state = {
        PublicationStatus.PUBLISHED: PUBLISHED,
        PublicationStatus.FAILED: FAILED,
        PublicationStatus.IN_FLIGHT: UNSURE,
        PublicationStatus.PENDING: SCHEDULED,
    }[row.status]
    return PublicationResult(
        row.platform, state, row.mode, row.url, row.platform_post_id, row.error, row.id
    )


def _publish(publisher: SocialPublisher, post: Post) -> Published:
    if isinstance(publisher, PostPublisher):
        if post.format not in publisher.formats:
            return Published(False, publisher.platform, error=f"cannot post a {post.format}")
        return publisher.publish(post)
    if not post.files:
        return Published(False, publisher.platform, error="this platform needs a media file")
    if post.format in {"video", "reel"}:
        return publisher.publish_video(post.files[0], post.caption, post.title)
    return publisher.publish_image(post.files[0], post.caption)


class MemoryPublications:
    """Publications held in memory, for a studio built without a database (tests, tools)."""

    def __init__(self) -> None:
        self._rows: dict[str, Publication] = {}

    def get(self, key: str) -> Publication | None:
        return self._rows.get(key)

    def claim(self, publication: Publication) -> Publication | None:
        held = self._rows.get(publication.key)
        if held is None:
            claimed = _claimed(publication, publication, 1)
        elif held.status in {PublicationStatus.PENDING, PublicationStatus.FAILED}:
            claimed = _claimed(held, publication, held.attempts + 1)
        else:
            return None
        self._rows[claimed.key] = claimed
        return claimed

    def add_pending(self, publication: Publication) -> Publication | None:
        if publication.key in self._rows:
            return None
        self._rows[publication.key] = publication
        return publication

    def save(self, publication: Publication) -> None:
        self._rows[publication.key] = publication

    def for_asset(self, asset_id: str) -> list[Publication]:
        return [p for p in self._rows.values() if p.asset_id == asset_id]

    def in_flight_since(self, before: datetime) -> list[Publication]:
        return [
            p
            for p in self._rows.values()
            if p.status is PublicationStatus.IN_FLIGHT and p.updated_at < before
        ]

    def due(self, now: datetime) -> list[Publication]:
        return [
            p
            for p in self._rows.values()
            if p.status is PublicationStatus.PENDING
            and p.scheduled_for is not None
            and p.scheduled_for <= now
        ]

    def recent(self, limit: int = 50) -> list[Publication]:
        return sorted(self._rows.values(), key=lambda p: p.created_at, reverse=True)[:limit]


def _claimed(base: Publication, asked: Publication, attempts: int) -> Publication:
    return replace(
        base,
        status=PublicationStatus.IN_FLIGHT,
        attempts=attempts,
        mode=asked.mode,
        error="",
        approval_id=asked.approval_id or base.approval_id,
        approved_by=asked.approved_by or base.approved_by,
        updated_at=asked.updated_at,
    )
