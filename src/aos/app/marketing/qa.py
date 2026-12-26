"""Content QA: the gate between a made post and his approval.

`check` runs the coded checks from `qa_checks` plus a strict-JSON proofreading pass and
keeps the result against the exact content version. `gate` is what the executor asks before
a publish approval is even requested: the latest version must have passed, and when it has
not been checked yet it is checked there and then. A failure goes back to whoever asked
(the manager), with the reasons; he is never asked to approve a post that failed QA.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from aos.app.marketing import qa_checks as checks
from aos.app.marketing import reel_qa
from aos.app.marketing.fetch_retry import with_retries
from aos.app.marketing.package import host_of, on_brand, version_of
from aos.app.marketing.studio import Studio, StudioError
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec
from aos.domain.marketing.asset import MOTION_EDIT, Asset, AssetKind, AssetStatus
from aos.domain.marketing.qa import QaResult
from aos.ports.media import MediaError
from aos.ports.persistence.social_qa import QaRepository
from aos.ports.web import WebError

log = logging.getLogger(__name__)

QA_CHECK = "marketing.qa_check"
Probe = Callable[[Path], tuple[int, int, float]]
"""A media file -> (width, height, seconds); seconds is 0 for an image."""
Proofread = Callable[[str], str]
"""The words of a post -> the model's raw reply, which must be the JSON verdict."""
PROOF_SYSTEM = (
    "You proofread social media posts for an Indian fashion and lifestyle shop. Check spelling "
    "and grammar only; Hinglish, brand names, hashtags and emoji are fine. Reply with JSON only, "
    'exactly {"ok": true, "problems": []} or {"ok": false, "problems": ["one short line each"]}.'
)
_JSON = re.compile(r"\{.*\}", re.DOTALL)

SPECS = (
    ToolSpec(
        QA_CHECK,
        "check a post's content package before it goes to the owner: media size, link, "
        "product, claims, caption limits, spelling",
        "records a QA result",
        Level.SAFE,
        inputs=("asset_id",),
        idempotent=True,
        reads_untrusted_content=False,
        guidance=(
            "Run it on the asset the manager made. Report pass or fail with each reason. "
            "A failed post never goes to the owner: say exactly what the manager must fix."
        ),
    ),
)


SILENT_DB = -60.0
RECENT_DAYS, RECENT_ASSETS = 7, 60


@dataclass
class ContentQa:
    studio: Studio
    results: QaRepository
    now: Callable[[], datetime]
    probe: Probe | None = None
    proofread: Proofread | None = None
    volume: Callable[[Path], float | None] | None = None
    """A video's mean loudness in dB (None: no audio); a reel quieter than -60 dB is silent."""
    sleep: Callable[[float], None] = time.sleep
    """The wait between tries of a page fetch that failed for a passing reason."""

    def check(self, asset_id: str, by: str = "qa") -> QaResult:
        asset = self._asset(asset_id)
        problems: list[str] = []
        notes: list[str] = []
        price = self._product(asset, problems)
        self._link(asset, problems)
        self._media(asset, problems, notes)
        words = checks.words_of(asset)
        problems += checks.caption_problems(asset)
        problems += checks.claim_problems(words, price)
        problems += checks.internal_problems(words)
        found, warned = reel_qa.poster_checks(asset, self._recent_headlines(asset))
        problems += found
        notes += warned
        self._proofread(words, problems, notes)
        result = QaResult(
            id=uuid4().hex[:12],
            asset_id=asset.id,
            content_version=version_of(self.studio.root, asset),
            passed=not problems,
            checked_at=self.now(),
            problems=tuple(dict.fromkeys(problems)),
            notes=tuple(notes),
            checked_by=by,
        )
        self.results.save(result)
        return result

    def current(self, asset: Asset) -> QaResult | None:
        """The check of the asset's current version, if it has had one."""
        return self.results.latest(asset.id, version_of(self.studio.root, asset))

    def gate(self, inputs: Mapping[str, str]) -> str | None:
        """Why this post may not go to him for approval yet, or None when it may."""
        asset = self.studio.assets.get(inputs.get("asset_id", "").strip())
        if asset is None:
            return None  # the snapshot says it is missing, in its own words
        if asset.status is AssetStatus.REJECTED:
            return f"{asset.id} was rejected; a rejected post can never be published"
        result = self.current(asset)
        if result is None or not result.passed:  # a failure is re-checked: the fix may be ours,
            result = self.check(asset.id, by="qa (automatic)")  # or a page that was down
        if result.passed:
            return None
        reasons = "\n".join(f"- {p}" for p in result.problems)
        return (
            f"QA failed for {asset.id} (version {result.content_version[:8]}), so it was not "
            f"sent to the owner. Fix these, then ask again:\n{reasons}"
        )

    def tool(self, inputs: Mapping[str, str]) -> dict[str, str]:
        result = self.check(inputs["asset_id"])
        return {
            "passed": "yes" if result.passed else "no",
            "version": result.content_version,
            "result": result.describe(),
            "landed": f"QA {'passed' if result.passed else 'failed'} for {result.asset_id}",
        }

    # --- the checks that need the outside world -----------------------------------------

    def _recent_headlines(self, asset: Asset) -> list[str]:
        """The poster headlines of this brand's reels from the last week, for the repeat check."""
        if asset.generator != MOTION_EDIT:  # only a motion-edit reel carries poster words
            return []
        since = self.now() - timedelta(days=RECENT_DAYS)
        out: list[str] = []
        for other in self.studio.assets.recent(RECENT_ASSETS, asset.brand):
            if other.id != asset.id and other.created_at >= since:
                out += [h for h, _ in reel_qa.headlines_of(other)]
        return out

    def _asset(self, asset_id: str) -> Asset:
        asset = self.studio.assets.get(asset_id.strip())
        if asset is None:
            raise StudioError(f"there is no asset {asset_id!r}")
        return asset

    def _product(self, asset: Asset, problems: list[str]) -> str:
        if not asset.product_url:
            problems.append("no product is named, so nothing can be checked against the catalogue")
            return ""
        try:
            product = with_retries(lambda: self.studio.product(asset.product_url), self.sleep)
        except (WebError, MediaError, StudioError) as failure:
            problems.append(f"the product is not in the live catalogue: {failure}")
            return ""
        if not product.title:
            problems.append("the product page has no title; it may have been removed")
        return product.price

    def _link(self, asset: Asset, problems: list[str]) -> None:
        site = self.studio.brand(asset.brand).kit.site
        link = asset.link or asset.product_url  # one product: its own page is the link
        if not link:
            problems.append(f"there is no link; it must be a page on {host_of(site)}")
            return
        if not on_brand(link, site):
            problems.append(f"the link {link} is not on this brand's site {host_of(site)}")
            return
        try:
            with_retries(lambda: self.studio.fetcher.text(link), self.sleep)
        except WebError as failure:
            problems.append(f"the link does not open: {failure}")

    def _silence(self, file: Path) -> list[str]:
        if self.volume is None:
            return []
        try:
            loudness = self.volume(file)
        except (MediaError, OSError, ValueError):
            return []  # could not be measured: not a reason to hold the post
        if loudness is None or loudness < SILENT_DB:
            return [f"{file.name} is silent: remake it with the music left empty"]
        return []

    def _media(self, asset: Asset, problems: list[str], notes: list[str]) -> None:
        files = [self.studio.root / f for f in (asset.path, *asset.slides)]
        missing = [f.name for f in files if not f.is_file()]
        if missing:
            problems.append(f"the media file is missing: {', '.join(missing)}")
            return
        if self.probe is None:
            notes.append("media size and length were not checked on this machine")
            return
        platforms = asset.platforms or ("instagram", "facebook")
        for file in files:
            try:
                width, height, seconds = self.probe(file)
            except (MediaError, OSError, ValueError) as failure:
                problems.append(f"{file.name} could not be read: {failure}")
                continue
            if asset.kind is AssetKind.VIDEO:
                found = checks.video_problems(
                    asset.post_format, (width, height), seconds, platforms
                )
                found += self._silence(file)
            else:
                found = checks.image_problems(asset.post_format, (width, height), platforms)
            problems += found

    def _proofread(self, words: str, problems: list[str], notes: list[str]) -> None:
        if not words.strip():
            return
        if self.proofread is None:
            notes.append("spelling and grammar were not checked: no model is connected")
            return
        try:
            reply = self.proofread(words)
        except Exception as failure:  # a model failure is a reason, never a pass
            log.warning("proofreading failed: %s", failure)
            problems.append(f"spelling and grammar could not be checked ({failure}); run QA again")
            return
        problems += verdict(reply)


def verdict(reply: str) -> list[str]:
    """The proofreader's strict JSON verdict as problems; anything else is itself a problem."""
    found = _JSON.search(reply or "")
    try:
        data = json.loads(found.group(0)) if found else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("ok"), bool):
        return ["the spelling check gave no clear verdict; run QA again"]
    if data["ok"]:
        return []
    raw = data.get("problems")
    listed = [str(p).strip() for p in raw if str(p).strip()] if isinstance(raw, list) else []
    return [f"spelling/grammar: {p}" for p in listed] or ["spelling/grammar: not good enough"]
