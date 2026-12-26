"""YouTube's share of the studio: the `marketing.youtube` tool and the post an asset makes there.

The tool sets an asset's YouTube choices (title, privacy, category, tags, schedule, thumbnail,
the AI-made label). They are part of the content version, so a change voids an earlier
approval exactly as a caption change does. Kept out of the catalogue, which is at its size cap.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from aos.app.marketing.package import version_of
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec
from aos.domain.marketing.asset import AI_MADE, Asset, AssetKind
from aos.domain.marketing.youtube import FIELDS, YouTubeDetails, changes_of, details_of
from aos.ports.media import Post

YOUTUBE = "youtube"
TOOL = "marketing.youtube"
YOUTUBE_APPROVERS = ("telegram", "local-ui")
"""Approval sources that count for YouTube: Telegram and the same-origin local screen."""

SPECS = (
    ToolSpec(
        TOOL,
        "set how a video goes up on YouTube: title, privacy, category, tags, schedule, "
        "thumbnail and the AI-made label",
        "edits a local draft",
        Level.SAFE,
        inputs=("asset_id",),
        optional=FIELDS,
        reads_untrusted_content=False,
        guidance=(
            "title up to 100 characters (#Shorts is added for a vertical video of 3 minutes or "
            "less); privacy private|unlisted|public (default public); category 26 Howto & "
            "Style (default) or 22 People & Blogs; tags comma-separated, 500 characters in "
            "all (default: the package hashtags); publish_at an ISO time, private only (YouTube "
            "makes it public then); thumbnail an image path under the media folder; synthetic "
            "yes|no (default yes for AI footage). The description is the caption. An empty "
            "value clears a choice. Each change is a new version that needs a new approval."
        ),
    ),
)


def details_for(asset: Asset) -> YouTubeDetails:
    return details_of(
        asset.title,
        asset.text_for(YOUTUBE),
        asset.hashtags,
        asset.youtube,
        ai_made=asset.generator in AI_MADE,
    )


def youtube_post(asset: Asset, files: tuple[Path, ...], root: Path) -> Post:
    """The upload an asset makes: its video and its YouTube details, thumbnail made absolute."""
    details = details_for(asset)
    thumbnail = str(root / details.thumbnail) if details.thumbnail else ""
    details = YouTubeDetails(
        details.title,
        details.description,
        details.tags,
        details.category,
        details.privacy,
        details.publish_at,
        details.synthetic,
        thumbnail,
    )
    fmt = "reel" if asset.post_format == "reel" else "video"
    return Post(fmt, files[:1], details.description, details.title, asset.link, details.options())


def refusal(asset: Asset, approved_by: str) -> str:
    """Why this asset may not go to YouTube now, or empty. Approval is his tap on Telegram or on
    the local screen (already behind the same-origin guard); no other source counts."""
    if asset.kind is not AssetKind.VIDEO:
        return "YouTube takes videos only"
    if approved_by not in YOUTUBE_APPROVERS:
        return (
            "YouTube uploads need his approval on Telegram or on the local screen; "
            "none was given for this post"
        )
    return ""


Out = Callable[..., dict[str, str]]
OpenApprovals = Callable[[str], list[str]]


def set_details(
    studio: object,
    inputs: dict[str, str],
    out: Out,
    open_approvals: OpenApprovals | None,
    now: datetime,
) -> dict[str, str]:
    """The tool: check and store the choices; a changed version says which approval lapses."""
    assets = studio.assets  # type: ignore[attr-defined]
    root: Path = studio.root  # type: ignore[attr-defined]
    asset = assets.get(inputs["asset_id"].strip())
    if asset is None:
        msg = f"there is no asset {inputs['asset_id']!r}"
        raise ValueError(msg)
    if asset.kind is not AssetKind.VIDEO:
        msg = "YouTube takes videos only; this asset is an image"
        raise ValueError(msg)
    thumb = inputs.get("thumbnail", "").strip()
    if thumb and not (root / thumb).is_file():
        msg = f"no thumbnail at {thumb} under the media folder"
        raise ValueError(msg)
    before = version_of(root, asset)
    asset = asset.with_package(youtube=changes_of(inputs, asset.youtube, now))
    assets.save(asset)
    made = out(studio, asset)
    made["youtube"] = details_for(asset).describe()
    made["version"] = version = version_of(root, asset)
    stale = open_approvals(asset.id) if open_approvals and version != before else []
    if stale:
        made["note"] = (
            f"publish approval {', '.join(stale)} was for the earlier version and will be "
            "refused; ask for a new approval"
        )
    return made


# --- the approval card's share ------------------------------------------------------------

_BUTTONS = (("instagram", "Instagram only", "ig"), ("facebook", "Facebook only", "fb"))


def youtube_rows(asset: Asset) -> tuple[tuple[str, str], ...]:
    """The upload's details as (label, value) rows for the approval card."""
    details = details_for(asset)
    thumb = details.thumbnail or "YouTube picks a frame"
    labels = "Not made for kids" + (" · labelled AI-made" if details.synthetic else "")
    return (
        ("Title", f"{details.title} (#Shorts added for a vertical video up to 3 min)"),
        ("Description", details.description),
        ("Tags", ", ".join(details.tags) or "-"),
        ("Privacy", details.describe()),
        ("Thumbnail", thumb),
        ("Audience", labels),
    )


def thumbnail_of(asset: Asset, root: Path) -> tuple[Path, ...]:
    chosen = asset.youtube.get("thumbnail", "").strip()
    return (root / chosen,) if chosen else ()


def approve_row(tap: str, platforms: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """The approve buttons of a card that offers YouTube: all, then each platform alone."""
    several = len(platforms) > 1
    row: tuple[tuple[str, str], ...] = (("Approve all", f"{tap} all"),) if several else ()
    row += tuple((label, f"{tap} {verb}") for name, label, verb in _BUTTONS if name in platforms)
    return (*row, ("YouTube only" if several else "Approve YouTube", f"{tap} yt"))
