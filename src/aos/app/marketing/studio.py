"""The marketing studio: products in, branded creative out, published on approval.

The agents bring judgement - which product, what to say, whether the render is
good enough. The studio brings the mechanics, and owns two rules the agents
cannot talk their way around: creative is always made from the real product's
own photos, and nothing reaches a public account except through `publish`,
which the registry holds at the approval level unless he has said otherwise.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from aos.app.marketing.destinations import PublishGuard
from aos.domain.marketing.asset import TEMPLATE, Asset, AssetKind, AssetStatus, Plan, PlanItem
from aos.ports.media import (
    BrandKit,
    ImageMaker,
    MediaError,
    PostDesign,
    Product,
    Rendered,
    Scene,
    SocialPublisher,
    VideoBrief,
    VideoEditor,
    VideoGenerator,
    Vision,
)
from aos.ports.persistence.studio import AssetRepository, PlanRepository
from aos.ports.web import Catalogue, Fetcher

log = logging.getLogger(__name__)

Overlay = Callable[[Path, PostDesign, BrandKit, Path], Rendered]
RECENTLY_FEATURED = timedelta(days=21)


class StudioError(RuntimeError):
    """Said to the agent as the reason a step failed."""


@dataclass(frozen=True)
class Brand:
    kit: BrandKit
    voice: str
    audience: str
    hashtags: tuple[str, ...]


@dataclass(frozen=True)
class Makers:
    """Whatever can make media on this machine, best first; any may be absent."""

    compositor: ImageMaker
    overlay: Overlay
    editor: VideoEditor
    animator: VideoGenerator | None = None
    """AI footage; None, or not `available`, means every video is a template video."""
    vision: Vision | None = None


@dataclass
class Studio:
    brands: dict[str, Brand]
    catalogue: Catalogue
    fetcher: Fetcher
    makers: Makers
    assets: AssetRepository
    plans: PlanRepository
    root: Path
    now: Callable[[], datetime]
    publishers: dict[tuple[str, str], SocialPublisher] = field(default_factory=dict)
    guard: PublishGuard | None = None
    """When set, a post goes only where its job's workspace and division allow."""

    # --- reading the shop --------------------------------------------------

    def brand(self, key: str) -> Brand:
        found = self.brands.get(key.strip().lower())
        if found is None:
            raise StudioError(f"unknown brand {key!r}; use one of {', '.join(self.brands)}")
        return found

    def products(self, brand: str, words: str = "", limit: int = 12) -> list[str]:
        """Product URLs; fresh ones first, so the feed does not repeat itself."""
        site = self.brand(brand).kit.site
        urls = self.catalogue.product_urls(site)
        if words.strip():
            wanted = [w for w in words.lower().split() if w]
            urls = [u for u in urls if all(w in u.lower() for w in wanted)]
        featured = self._recently_featured(brand)
        fresh = [u for u in urls if u not in featured]
        random.shuffle(fresh)
        return (fresh or urls)[:limit]

    def product(self, url: str) -> Product:
        return self.catalogue.product(url)

    # --- making ------------------------------------------------------------

    def make_image(self, brand: str, product_url: str, design: PostDesign) -> Asset:
        kit = self.brand(brand).kit
        product = self.product(product_url)
        rendered = self.makers.compositor.make_post(product, design, kit, self._slot(brand, "jpg"))
        return self._keep(brand, AssetKind.IMAGE, product, rendered, rendered.notes)

    def make_video(
        self, brand: str, product_url: str, brief: VideoBrief, animate: bool = True
    ) -> Asset:
        kit = self.brand(brand).kit
        product = self.product(product_url)
        stills = self._stills(product, len(brief.scenes))
        scenes = tuple(
            Scene(s.caption, s.seconds, s.image or stills[i % len(stills)], s.prompt)
            for i, s in enumerate(brief.scenes)
        )
        brief = VideoBrief(brief.title, scenes, brief.aspect, brief.voiceover, brief.end_card_text)
        out = self._slot(brand, "mp4")
        notes: list[str] = []
        rendered: Rendered | None = None
        animator = self.makers.animator
        if animate and animator is not None and animator.available:
            rendered = self._animated(animator, (product, brief, kit), (out, notes))
        if rendered is None:
            made = self.makers.editor.slideshow(brief, kit, out)
            rendered = replace(made, generator=made.generator or TEMPLATE)
        asset = self._keep(brand, AssetKind.VIDEO, product, rendered, (*notes, *rendered.notes))
        return asset.with_copy("", brief.title)

    def understand_product(self, product_url: str, question: str = "") -> str:
        """What the vision model sees in the product's own photos: the garment, scenes, captions."""
        vision = self.makers.vision
        if vision is None:
            raise StudioError("no vision model is connected")
        product = self.product(product_url)
        stills = tuple(self._stills(product, 3))
        ask = question.strip() or (
            "Describe this product: type, colours, fabric, pattern, details. Then suggest three "
            "short video scenes and two caption ideas. Describe only what is visible."
        )
        return vision.describe(stills, ask)

    def understand_video(self, asset_id: str, question: str = "") -> str:
        """What the vision model sees in a made video, from a few sampled frames."""
        vision = self.makers.vision
        if vision is None:
            raise StudioError("no vision model is connected")
        asset = self._asset(asset_id)
        if asset.kind is not AssetKind.VIDEO:
            raise StudioError(f"{asset_id} is not a video")
        ask = question.strip() or "Describe what happens, and note anything clipped or off-brand."
        return vision.describe_video(self.file_of(asset), ask)

    def caption(self, asset_id: str, caption: str, title: str = "") -> Asset:
        asset = self._asset(asset_id).with_copy(caption, title)
        self.assets.save(asset)
        return asset

    # --- publishing ----------------------------------------------------------

    def platforms_for(self, brand: str) -> list[str]:
        return sorted(p for (b, p) in self.publishers if b == brand)

    def publish(
        self,
        asset_id: str,
        platforms: list[str],
        *,
        project: str = "",
        member: str = "",
        workspace: str = "",
    ) -> Asset:
        asset = self._asset(asset_id)
        if not asset.caption.strip():
            raise StudioError("write a caption first with marketing.caption")
        ready = self.platforms_for(asset.brand)
        if not ready:
            raise StudioError(
                f"no social account is connected for {asset.brand} yet - "
                "add the page id and token (see config.toml [marketing])"
            )
        chosen = platforms or ready
        if self.guard is not None:
            refused = [
                reason
                for platform in chosen
                if (
                    reason := self.guard.check(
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
        for platform in chosen:
            asset = self._publish_one(asset, platform)
        self.assets.save(asset)
        return asset

    def insights(self, asset_id: str) -> dict[str, dict[str, int]]:
        asset = self._asset(asset_id)
        found: dict[str, dict[str, int]] = {}
        for platform, url in asset.published.items():
            publisher = self.publishers.get((asset.brand, platform))
            if publisher is not None:
                found[platform] = publisher.insights(url.rsplit("|", 1)[-1]).metrics
        return found

    def reject(self, asset_id: str) -> Asset:
        asset = self._asset(asset_id).rejected()
        self.assets.save(asset)
        return asset

    # --- plans ---------------------------------------------------------------

    def save_plan(self, brand: str, title: str, strategy: str, items: list[PlanItem]) -> Plan:
        self.brand(brand)
        plan = Plan(uuid4().hex[:8], brand, title, self.now(), strategy, tuple(items))
        self.plans.save(plan)
        return plan

    def file_of(self, asset: Asset) -> Path:
        return self.root / asset.path

    # --- internals -----------------------------------------------------------

    def _publish_one(self, asset: Asset, platform: str) -> Asset:
        publisher = self.publishers.get((asset.brand, platform))
        if publisher is None:
            return asset.outcome(platform, "", "not connected")
        file = self.file_of(asset)
        if asset.kind is AssetKind.VIDEO:
            result = publisher.publish_video(file, asset.caption, asset.title)
        else:
            result = publisher.publish_image(file, asset.caption)
        link = f"{result.url or result.post_id}|{result.post_id}" if result.ok else ""
        return asset.outcome(platform, link, "" if result.ok else result.error)

    def _animated(
        self,
        animator: VideoGenerator,
        material: tuple[Product, VideoBrief, BrandKit],
        job: tuple[Path, list[str]],
    ) -> Rendered | None:
        product, brief, kit = material
        out, notes = job
        images = product.images or tuple(str(s.image) for s in brief.scenes if s.image)
        clips: list[Path] = []
        try:
            for index, scene in enumerate(brief.scenes):
                clip = out.with_name(f"{out.stem}.clip{index}.mp4")
                seconds = 10 if scene.seconds > 7 else 5  # noqa: PLR2004 - model durations
                motion = scene.prompt or f"subtle natural motion, {scene.caption}"
                clips.append(
                    animator.animate(images[index % len(images)], motion, clip, seconds).path
                )
            finished = self.makers.editor.finish(tuple(clips), brief, kit, out)
            return replace(finished, generator=animator.generator)
        except MediaError as failure:
            notes.append(f"AI video failed, made a template video instead: {failure}")
            return None
        finally:
            for clip in clips:
                clip.unlink(missing_ok=True)

    def _stills(self, product: Product, wanted: int) -> list[Path]:
        if not product.images:
            raise StudioError(f"{product.url} has no product photos to work from")
        folder = self.root / ".cache" / product.slug
        stills = []
        for index, url in enumerate(product.images[: max(wanted, 1)]):
            target = folder / f"{index}.jpg"
            if not target.exists():
                self.fetcher.download(url, target)
            stills.append(target)
        return stills

    def _keep(
        self,
        brand: str,
        kind: AssetKind,
        product: Product,
        rendered: Rendered,
        notes: tuple[str, ...],
    ) -> Asset:
        asset = Asset(
            id=rendered.path.stem,
            brand=brand,
            kind=kind,
            path=rendered.path.relative_to(self.root).as_posix(),
            created_at=self.now(),
            product_url=product.url,
            product_title=product.title,
            provider=rendered.provider,
            generator=rendered.generator,
            notes=notes,
        )
        self.assets.save(asset)
        return asset

    def _slot(self, brand: str, suffix: str) -> Path:
        day = self.now().strftime("%Y-%m-%d")
        folder = self.root / brand / day
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{uuid4().hex[:8]}.{suffix}"

    def _asset(self, asset_id: str) -> Asset:
        asset = self.assets.get(asset_id.strip())
        if asset is None:
            raise StudioError(f"there is no asset {asset_id!r}; list them with marketing.assets")
        return asset

    def _recently_featured(self, brand: str) -> set[str]:
        since = self.now() - RECENTLY_FEATURED
        return {
            a.product_url
            for a in self.assets.recent(200, brand)
            if a.created_at >= since and a.status is not AssetStatus.REJECTED
        }
