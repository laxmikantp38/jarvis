"""After a reel is live: the first comment, the stories, and what YouTube cannot do from here.

Runs only for a LIVE publish that the owner approved; in test mode nothing is sent at all. The
words posted are the copy stored on the asset and pinned by his approval, never job.json. Every
step is claimed in the job's state BEFORE its call and its outcome written after, so a restart,
a retry or a crash between the two can never post a comment or a story twice: a claimed step is
done.
A failure here is recorded on the step and never touches the publish itself.

Pinning is not in the Instagram, Facebook or YouTube APIs, so every comment carries
`pin_comment: "manual_required"`: the owner pins it in the app. Stories go up as a picture with the
price and "Shop at ghumr.in" baked in (the API cannot add a link sticker); YouTube has no
stories and its Data API has no Community post endpoint, so those are `manual_required` /
`not_supported`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from aos.app.marketing.chiku.comments import comment_for
from aos.app.marketing.chiku.files import Job, save_state, state_of
from aos.app.marketing.chiku.jobspec import BRAND, STORY_PLATFORMS, Spec
from aos.app.marketing.chiku.results import PIN_MANUAL, split_published
from aos.app.marketing.destinations import OWNER, as_owner
from aos.app.marketing.post_snapshot import approved_followups
from aos.app.marketing.studio import Studio
from aos.domain.execution.approval import Request
from aos.domain.marketing.asset import Asset, AssetKind
from aos.ports.comment import Commenter

log = logging.getLogger(__name__)

StoryMaker = Callable[[Path, Path, str, str, str], Path]
"""(reel video, out jpeg, product name, price text, sizes) -> the story picture."""
NO_STICKER = ("the API cannot add a link sticker; \"Shop at ghumr.in\" and the price are "
              "baked into the story picture")
YOUTUBE_NOTES = {
    "story": {"status": "not_supported", "reason": "YouTube has no Stories"},
    "community_post": {
        "status": "manual_required",
        "reason": "the YouTube Data API has no Community post endpoint; post it in YouTube Studio",
    },
}
CLAIMED = "claimed"
NOT_APPROVED = "it was not on the card he approved, so it was not posted"


@dataclass
class FollowUps:
    studio: Studio
    now: Callable[[], datetime]
    story_maker: StoryMaker | None = None

    def run(  # noqa: PLR0913, PLR0917 - one job's facts
        self, folder: Path, job: Job, spec: Spec, asset: Asset,
        request: Request, published: dict[str, str],
    ) -> bool:
        """Do what is still undone for each live platform; True when the job's state changed."""
        changed = False
        words = approved_followups(request, asset)
        for platform in spec.targets:
            if not published.get(platform):
                continue
            follow = dict(state_of(job).get("followups") or {})
            steps = dict(follow.get(platform) or {})
            _, post_id = split_published(published[platform])
            if "comment" not in steps:
                steps["comment"] = self._claimed()
                changed |= self._remember(folder, job, follow, platform, steps)
                steps["comment"] = self._comment(spec, platform, post_id, words.get(platform, ""))
                changed |= self._remember(folder, job, follow, platform, steps)
            if platform == "youtube":
                for key, value in YOUTUBE_NOTES.items():
                    if key not in steps:
                        steps[key] = dict(value)
                changed |= self._remember(folder, job, follow, platform, steps)
            elif "story" not in steps:
                steps["story"] = self._claimed()
                changed |= self._remember(folder, job, follow, platform, steps)
                steps["story"] = self._story(asset, platform, request, words)
                changed |= self._remember(folder, job, follow, platform, steps)
        return changed

    # --- the first comment ---------------------------------------------------------------

    def _comment(self, spec: Spec, platform: str, post_id: str, words: str) -> dict[str, Any]:
        """Post `words`, the approved copy; without one, say what he could post himself."""
        made = comment_for(spec, platform)
        base: dict[str, Any] = {
            "comment_text": words or made.text, "link": made.link, "pin_comment": PIN_MANUAL,
            "at": self.now().isoformat(),
        }
        if not words and made.blocked:
            return {**base, "status": "blocked", "reason": made.blocked}
        if not words:
            return {**base, "status": "manual_required", "reason": NOT_APPROVED}
        publisher = self.studio.publishers.get((BRAND, platform))
        if not isinstance(publisher, Commenter):
            return {**base, "status": "manual_required",
                    "reason": f"this {platform} connection cannot post comments"}
        try:
            sent = publisher.comment(post_id, words)
        except Exception as failure:  # a comment must never undo or hide a publish
            log.warning("first comment on %s failed: %s", platform, failure)
            return {**base, "status": "failed", "reason": str(failure)}
        if sent.ok:
            return {**base, "status": "posted", "comment_id": sent.comment_id}
        if sent.manual:
            return {**base, "status": "manual_required", "reason": sent.error}
        if sent.uncertain:
            return {**base, "status": "uncertain", "reason":
                    f"no answer came back, so it was NOT sent again: {sent.error}"}
        return {**base, "status": "failed", "reason": sent.error}

    # --- the story -------------------------------------------------------------------------

    def _story(self, asset: Asset, platform: str, request: Request,
               words: dict[str, str]) -> dict[str, Any]:
        base: dict[str, Any] = {"link_sticker": NO_STICKER, "at": self.now().isoformat()}
        if platform not in STORY_PLATFORMS:
            return {**base, "status": "not_supported", "reason": f"{platform} has no stories"}
        if not words.get("story_name"):
            return {**base, "status": "manual_required", "reason": NOT_APPROVED}
        if self.story_maker is None:
            return {**base, "status": "manual_required", "reason": "no story picture maker"}
        try:
            story = self._story_asset(asset, words)
            by = request.decided_by.value if request.decided_by else ""
            with as_owner():  # his Approve tap covers it: the same guarded, idempotent path
                results = self.studio.publishing.publish(
                    story.id, [platform], request.id, approved_by=by, member=OWNER)
        except Exception as failure:
            log.warning("%s story failed: %s", platform, failure)
            return {**base, "status": "failed", "reason": str(failure)}
        done = results[0] if results else None
        if done is not None and done.ok:
            return {**base, "status": "posted", "post_id": done.post_id, "url": done.url}
        return {**base, "status": "failed",
                "reason": (done.error or done.state) if done else "nothing was sent"}

    def _story_asset(self, asset: Asset, words: dict[str, str]) -> Asset:
        """One story picture and asset per reel; both platforms publish the same asset."""
        story_id = f"{asset.id}-story"
        existing = self.studio.assets.get(story_id)
        if existing is not None:
            return existing
        assert self.story_maker is not None  # noqa: S101 - checked by the caller
        relative = Path(asset.brand) / "chiku" / f"{story_id}.jpg"
        target = self.studio.root / relative
        if not target.is_file():
            self.story_maker(self.studio.file_of(asset), target, words["story_name"],
                             words.get("story_price", ""), words.get("story_sizes", ""))
        story = Asset(
            id=story_id, brand=asset.brand, kind=AssetKind.IMAGE, path=relative.as_posix(),
            created_at=self.now(), product_url=asset.product_url,
            product_title=asset.product_title, title=asset.title, made_by="chiku",
            provider="chiku-bridge", generator="chiku-story", format="story",
            link=asset.link, platforms=STORY_PLATFORMS,
            notes=(f"Story picture for reel {asset.id}: price and shop line baked in.",),
        )
        self.studio.assets.save(story)
        return story

    # --- bookkeeping ---------------------------------------------------------------------

    def _claimed(self) -> dict[str, Any]:
        return {"status": CLAIMED, "at": self.now().isoformat()}

    def _remember(self, folder: Path, job: Job, follow: dict[str, Any],
                  platform: str, steps: dict[str, Any]) -> bool:
        follow[platform] = dict(steps)
        state = state_of(job)
        if state.get("followups") == follow:
            return False
        save_state(folder, job, {**state, "followups": follow})
        return True
