"""Bringing an already-rendered video into the studio as a draft asset."""

from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from aos.app.marketing.errors import StudioError
from aos.domain.marketing.asset import Asset, AssetKind

if TYPE_CHECKING:
    from aos.app.marketing.studio import Studio

__all__ = ["ExternalVideo", "import_video"]


@dataclass(frozen=True)
class ExternalVideo:
    """An already-rendered video brought into the studio (e.g. a Chiku bridge job).

    The caller supplies a deterministic asset id so a restart or a repeated tick finds
    the same asset instead of importing a second copy. The package fields are the exact
    words that will be QA-checked, shown on the approval card and published.
    """

    asset_id: str
    brand: str
    product_url: str
    product_title: str
    title: str
    caption: str
    ig_caption: str
    fb_caption: str
    link: str
    hashtags: tuple[str, ...] = ()
    platforms: tuple[str, ...] = ()
    youtube: dict[str, str] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
    made_by: str = "external"
    provider: str = "external"
    generator: str = "external-ai"
    followups: dict[str, str] = field(default_factory=dict)


def import_video(studio: Studio, source: Path, spec: ExternalVideo) -> Asset:
        """Copy an external MP4 into the media root and keep it as a draft asset.

        Idempotent by asset id: an existing asset is returned untouched, so an approval
        already given for it can never be silently re-pointed at different words or media.
        A different file under the same id is refused for the same reason.
        """
        studio.brand(spec.brand)
        if not source.is_file() or source.stat().st_size == 0:
            raise StudioError(f"external video {source} is missing or empty")
        existing = studio.assets.get(spec.asset_id)
        relative = Path(spec.brand) / "chiku" / f"{spec.asset_id}.mp4"
        target = studio.root / relative
        if existing is not None:
            kept = studio.root / existing.path
            if kept.is_file() and sha256(kept) != sha256(source):
                raise StudioError(
                    f"{spec.asset_id} was already imported from a different video; "
                    "send a new job id for changed media"
                )
            return existing
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and sha256(target) != sha256(source):
            raise StudioError(
                f"{spec.asset_id} was already imported from a different video; "
                "send a new job id for changed media"
            )
        if not target.is_file():
            staging = target.with_suffix(".mp4.part")
            shutil.copyfile(source, staging)
            staging.replace(target)
        asset = Asset(
            id=spec.asset_id,
            brand=spec.brand,
            kind=AssetKind.VIDEO,
            path=relative.as_posix(),
            created_at=studio.now(),
            product_url=spec.product_url,
            product_title=spec.product_title,
            caption=spec.caption,
            title=spec.title,
            made_by=spec.made_by,
            provider=spec.provider,
            generator=spec.generator,
            notes=spec.notes,
            ig_caption=spec.ig_caption,
            fb_caption=spec.fb_caption,
            hashtags=spec.hashtags,
            cta="Shop now",
            link=spec.link,
            platforms=spec.platforms,
            format="reel",
            youtube=dict(spec.youtube),
            followups=dict(spec.followups),
        )
        studio.assets.save(asset)
        return asset


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
