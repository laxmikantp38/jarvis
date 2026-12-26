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
from aos.app.marketing.errors import StudioError
from aos.app.marketing.publishing import MemoryPublications, Publishing
from aos.app.marketing.reel_words import beats, recent_headlines
from aos.app.marketing.render_limit import RenderLimit
from aos.app.marketing.results import PostResults
from aos.app.marketing.studio_import import ExternalVideo, import_video
from aos.app.marketing.video_style import chosen_style
from aos.app.marketing.what_works import report
from aos.domain.marketing.asset import TEMPLATE, Asset, AssetKind, AssetStatus, Plan, PlanItem
from aos.domain.marketing.publication import PublicationStatus
from aos.ports.media import (
    BrandKit,
    ImageMaker,
    MediaError,
    MotionBrief,
    MotionEditor,
    OutOfCredit,
    PaidVideoGenerator,
    PostDesign,
    Product,
    Rendered,
    SocialPublisher,
    VideoBrief,
    VideoEditor,
    VideoGenerator,
    Vision,
)
from aos.ports.persistence.publication import PublicationRepository
from aos.ports.persistence.studio import AssetRepository, PlanRepository
from aos.ports.web import Catalogue, Fetcher, WebError

__all__ = ["Brand", "ExternalVideo", "Makers", "Studio", "StudioError"]

log = logging.getLogger(__name__)

Overlay = Callable[[Path, PostDesign, BrandKit, Path], Rendered]
Offer = Callable[[Asset, Product, VideoBrief], None]
"""(the free video just made, its product, its brief) -> a paid version offered, if any."""
RECENTLY_FEATURED = timedelta(days=21)
MOTION_PHOTOS = 5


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
    """Free AI footage (NVIDIA); None, or not `available`, means the free motion edit."""
    vision: Vision | None = None
    motion: MotionEditor | None = None
    """The free motion edit of the product's photos; None falls back to the slideshow."""
    paid: PaidVideoGenerator | None = None
    """Paid AI footage (Higgsfield), used only for a video whose cost he approved."""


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
    results: PostResults | None = None
    """Where the look and later the numbers of each image post are kept."""
    publications: PublicationRepository = field(default_factory=MemoryPublications)
    """One row per post per platform, written before it is sent (see publishing.py)."""
    publish_mode: Callable[[str], str] = lambda brand: "test"
    """brand -> "test" or "live". Test is the default: nothing real is ever sent in it."""
    offers: Offer | None = None
    """Told of each free video made, so a paid version can be offered for his approval."""
    hold: Callable[[], str | None] | None = None
    """Why nothing may be published from this computer now (standby); None when it may."""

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
        asset = self._keep(brand, AssetKind.IMAGE, product, rendered, rendered.notes)
        if self.results is not None:
            self.results.designed(asset.id, asset.brand, (product, design), self.now())
        return asset

    def make_video(
        self,
        brand: str,
        product_url: str,
        brief: VideoBrief,
        animate: bool = True,
        *,
        paid: bool = False,
    ) -> Asset:
        """Free engines unless `paid` (his approved Higgsfield cost): NVIDIA footage when its
        probe passes, otherwise the motion edit of the product's own photos."""
        kit = self.brand(brand).kit
        limit = RenderLimit(self.root / ".renders.json")
        if not paid:
            try:
                limit.check(brand, product_url.strip(), self.now())
            except ValueError as full:
                raise StudioError(str(full)) from None
        product = self.product(product_url)
        if not paid:
            self._one_reel_per_product(brand, product.url)
        stills = self._stills(product, max(len(brief.scenes), MOTION_PHOTOS), needed=1)
        scenes = tuple(
            replace(s, image=s.image or stills[i % len(stills)]) for i, s in enumerate(brief.scenes)
        )
        style = chosen_style(brief.style, product, brand)
        brief = replace(brief, scenes=scenes, style=style)
        out = self._slot(brand, "mp4")
        notes: list[str] = []
        rendered: Rendered | None = None
        engine = self._engine(animate=animate, paid=paid)
        if engine is not None:
            rendered = self._animated(engine, (product, brief, kit, stills), (out, notes))
        if rendered is None:
            rendered = self._edited(self.brand(brand), (product, brief, tuple(stills)), out)
        asset = self._keep(brand, AssetKind.VIDEO, product, rendered, (*notes, *rendered.notes))
        asset = asset.with_copy("", brief.title)
        if not paid:
            limit.count(brand, product_url.strip(), self.now())
            self._replace_drafts(asset)
        if animate and not paid and self.offers is not None:
            try:
                self.offers(asset, product, brief)
            except Exception:  # an offer that fails must never cost him the free video
                log.exception("could not offer a paid version of %s", asset.id)
        return asset

    def _one_reel_per_product(self, brand: str, product_url: str) -> None:
        """One reel per product: a draft may be remade (it is replaced), but once a reel is
        waiting for his approval or is live, the product gets no second one."""
        held = (AssetStatus.QUEUED, AssetStatus.PUBLISHED, AssetStatus.PARTIAL)
        for old in self.assets.recent(500, brand):
            same = old.kind is AssetKind.VIDEO and old.product_url == product_url
            if same and old.status in held:
                msg = (
                    f"this product already has a reel ({old.id}, {old.status.value}); "
                    "one reel per product - use that one or pick another product"
                )
                raise StudioError(msg)

    def _replace_drafts(self, newest: Asset) -> None:
        """One draft reel per product: the new one replaces older drafts of the same product.
        Anything queued, published or rejected is his to decide on and is left alone."""
        for old in self.assets.recent(500, newest.brand):
            same = old.product_url == newest.product_url and old.kind is AssetKind.VIDEO
            if same and old.id != newest.id and old.status is AssetStatus.DRAFT:
                try:
                    self.delete(old.id)
                except StudioError:
                    log.warning("could not replace draft %s", old.id)

    def _engine(self, *, animate: bool, paid: bool) -> VideoGenerator | None:
        if paid:
            if self.makers.paid is None or not self.makers.paid.available:
                raise StudioError("Higgsfield is not set up on this machine")
            return self.makers.paid
        animator = self.makers.animator
        return animator if animate and animator is not None and animator.available else None

    def _edited(
        self, brand: Brand, material: tuple[Product, VideoBrief, tuple[Path, ...]], out: Path
    ) -> Rendered:
        product, brief, stills = material
        motion = self.makers.motion
        if motion is None:
            made = self.makers.editor.slideshow(brief, brand.kit, out)
            return replace(made, generator=made.generator or TEMPLATE)
        recent = recent_headlines(self.assets.recent(60, brand.kit.key))
        poster = beats(product, brief, recent, self.now().date())
        look = MotionBrief(
            brief.style, (), brief.end_card_text, brief.voiceover, brief.voice, brief.music, poster
        )
        return motion.edit(stills, look, brand.kit, out)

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
        ask = question.strip() or (
            "Describe what happens, and note anything clipped or off-brand. Check the poster "
            "style too: the GHUMR logo shows, a headline and a tagline are readable, no price or "
            "discount words, and the text is not over the face or the garment."
        )
        return vision.describe_video(self.file_of(asset), ask)

    def caption(self, asset_id: str, caption: str, title: str = "") -> Asset:
        asset = self._asset(asset_id).with_copy(caption, title)
        self.assets.save(asset)
        return asset

    def import_external_video(self, source: Path, spec: ExternalVideo) -> Asset:
        """Keep an already-rendered video as a draft asset (see studio_import.py)."""
        return import_video(self, source, spec)

    # --- publishing ----------------------------------------------------------

    def platforms_for(self, brand: str) -> list[str]:
        return sorted(p for (b, p) in self.publishers if b == brand)

    @property
    def publishing(self) -> Publishing:
        """The publishing service: guarded, idempotent, verified. The one way out."""
        return Publishing(self, self.publications, self.publish_mode)

    def publish(  # noqa: PLR0913 - the publish tool's facts
        self,
        asset_id: str,
        platforms: list[str],
        *,
        project: str = "",
        member: str = "",
        workspace: str = "",
        approval_id: str = "",
        approved_by: str = "",
    ) -> Asset:
        """Publish through `publishing`, then return the asset with each platform's outcome."""
        self.publishing.publish(
            asset_id,
            platforms,
            approval_id,
            approved_by=approved_by,
            project=project,
            member=member,
            workspace=workspace,
        )
        return self._asset(asset_id)

    def insights(self, asset_id: str) -> dict[str, dict[str, int]]:
        asset = self._asset(asset_id)
        found: dict[str, dict[str, int]] = {}
        for platform, url in asset.published.items():
            publisher = self.publishers.get((asset.brand, platform))
            if publisher is not None:
                found[platform] = publisher.insights(url.rsplit("|", 1)[-1]).metrics
        return found

    def what_works(self, brand: str, refresh: bool = False) -> str:
        """What the brand's measured posts say; `refresh` first reads the numbers that are due."""
        key = self.brand(brand).kit.key
        if self.results is None:
            return "No post results are kept on this machine."
        if refresh:
            self.results.refresh(key)
        return report(self.results.records(key))

    def measure(self, brand: str, platform: str, post_id: str) -> dict[str, int] | None:
        """A post's numbers from its platform; None when no account is connected for it."""
        publisher = self.publishers.get((brand, platform))
        if publisher is None:
            return None
        return publisher.insights(post_id).metrics

    def reject(self, asset_id: str) -> Asset:
        asset = self._asset(asset_id).rejected()
        self.assets.save(asset)
        return asset

    def delete(self, asset_id: str) -> Asset:
        """Gone for good: the record, its files, its scheduled posts, checks and numbers.
        Posts already live stay on the platforms; only a send under way stops it."""
        asset = self._asset(asset_id)
        sending = self.publications.for_asset(asset.id)
        if any(p.status is PublicationStatus.IN_FLIGHT for p in sending):
            raise StudioError("it is being posted right now; try again in a minute")
        self.assets.delete(asset.id)
        if self.results is not None:
            self.results.forget(asset.id)
        for relative in {asset.path, *asset.slides, asset.youtube.get("thumbnail", "")}:
            self._remove_file(relative)
        log.info("asset %s deleted", asset.id)
        return asset

    def _remove_file(self, relative: str) -> None:
        """Only files inside the media folder; a file someone else may use is left alone."""
        if not relative:
            return
        root = self.root.resolve()
        target = (root / relative).resolve()
        if not target.is_relative_to(root) or target == root or not target.is_file():
            return
        if any(a.path == relative or relative in a.slides for a in self.assets.recent(500)):
            return
        try:
            target.unlink()
        except OSError:
            log.warning("could not delete %s", target)

    # --- plans ---------------------------------------------------------------

    def save_plan(self, brand: str, title: str, strategy: str, items: list[PlanItem]) -> Plan:
        self.brand(brand)
        plan = Plan(uuid4().hex[:8], brand, title, self.now(), strategy, tuple(items))
        self.plans.save(plan)
        return plan

    def file_of(self, asset: Asset) -> Path:
        return self.root / asset.path

    # --- internals -----------------------------------------------------------

    def _animated(
        self,
        animator: VideoGenerator,
        material: tuple[Product, VideoBrief, BrandKit, list[Path]],
        job: tuple[Path, list[str]],
    ) -> Rendered | None:
        """One AI clip per scene, joined and finished. A clip the provider will not make is
        stood in for by a moving shot of its photo; an empty balance stops at once."""
        product, brief, kit, stills = material
        out, notes = job
        images = product.images or tuple(str(s.image) for s in brief.scenes if s.image)
        clips: list[Path] = []
        try:
            for index, scene in enumerate(brief.scenes):
                clip = out.with_name(f"{out.stem}.clip{index}.mp4")
                motion = scene.prompt or f"subtle natural motion, {scene.caption}"
                seconds = max(4, round(scene.seconds))
                try:
                    made = animator.animate(images[index % len(images)], motion, clip, seconds)
                    clips.append(made.path)
                except OutOfCredit:
                    raise
                except MediaError as failure:
                    still = stills[index % len(stills)]
                    clips.append(self._stand_in((still, brief.style, scene.seconds), clip, failure))
                    notes.append(f"clip {index + 1} is a moving photo: {failure}")
            finished = self.makers.editor.finish(tuple(clips), brief, kit, out)
            return replace(finished, generator=animator.generator)
        except OutOfCredit:
            raise
        except MediaError as failure:
            instead = "the free edit" if self.makers.motion else "a template video"
            notes.append(f"AI video failed, made {instead} instead: {failure}")
            return None
        finally:
            for clip in clips:
                clip.unlink(missing_ok=True)

    def _stand_in(self, shot: tuple[Path, str, float], clip: Path, failure: Exception) -> Path:
        """A clip the provider would not make, as a free moving shot of the same photo."""
        if self.makers.motion is None:
            raise MediaError(str(failure))
        still, style, seconds = shot
        return self.makers.motion.clip(still, style, max(3.0, seconds), clip)

    def _stills(self, product: Product, wanted: int, needed: int = 1) -> list[Path]:
        """Up to `wanted` photos; the first `needed` must arrive, the rest are a bonus."""
        if not product.images:
            raise StudioError(f"{product.url} has no product photos to work from")
        folder = self.root / ".cache" / product.slug
        stills = []
        for index, url in enumerate(product.images[: max(wanted, 1)]):
            target = folder / f"{index}.jpg"
            if not target.exists():
                try:
                    self.fetcher.download(url, target)
                except WebError:
                    if index < needed:
                        raise
                    log.info("photo %s of %s could not be fetched; left out", index, product.slug)
                    continue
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
            link=product.url,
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

