"""The exact post an approval covers, so a changed post cannot go out on an old yes.

PRD 13.1: an approval is for one media version, caption, hashtags, platform, destination account
and time; a changed version needs a new one. The snapshot pins all of them. The executor folds
its digest into the approval's fingerprint, puts `describe` on the card, and, when the post at
publish time is not the approved one, names what changed with `diff`.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aos.app.marketing.package import version_of
from aos.app.marketing.studio import Studio, StudioError
from aos.domain.execution.approval import Outcome, Request
from aos.domain.execution.brief import CHECK_PREFIX, EXTRA_MARK, POST_MARK
from aos.domain.marketing.asset import Asset, AssetKind
from aos.ports.execution import ApprovalRepository

TOOL = "marketing.publish"
FIELDS = (
    "asset",
    "media",
    "platforms",
    "accounts",
    "caption",
    "title",
    "hashtags",
    "scheduled_for",
    "ig_caption",
    "fb_caption",
    "cta",
    "link",
    "format",
    "campaign",
    "proposed_time",
    "version",
)
"""What the approval pins, in the order a change is named."""
FOLLOWUPS = "followups"
"""Pinned too, but only for a post that has them, so every other approval keeps its digest."""
CAPTION_SHOWN = 300
MISSING = "missing"
_HASHTAG = re.compile(r"#\w+")
_LABELS = {
    "asset": "the asset",
    "platforms": "the platforms",
    "accounts": "the destination accounts",
    "caption": "the caption",
    "title": "the title",
    "hashtags": "the hashtags",
    "scheduled_for": "the scheduled time",
    "ig_caption": "the Instagram caption",
    "fb_caption": "the Facebook caption",
    "cta": "the call to action",
    "link": "the link",
    "format": "the format",
    "campaign": "the campaign",
    "proposed_time": "the proposed time",
    "version": "the content",
    FOLLOWUPS: "the first comment or story",
}
_RECENT = 200


def platforms_of(text: str) -> list[str]:
    """The platforms a publish call names, the way the publish tool reads them."""
    return [p.strip().lower() for p in text.split(",") if p.strip()]


def hashtags(caption: str) -> list[str]:
    """Each hashtag in the caption once, in the order written."""
    return list(dict.fromkeys(_HASHTAG.findall(caption)))


def snapshot(  # noqa: PLR0913 - the post's facts; the version is keyword-only
    asset: Asset,
    file_path: Path,
    platforms: Sequence[str],
    accounts: Mapping[str, str],
    scheduled_for: str = "",
    *,
    version: str = "",
) -> dict[str, str]:
    """Everything about one post that an approval stands for. Empty `scheduled_for` means now.

    `version` is the content version over the whole package and its media: any edit moves it.
    """
    chosen = sorted(dict.fromkeys(p.strip().lower() for p in platforms if p.strip()))
    tags = asset.hashtags or tuple(hashtags(asset.caption))
    found = {
        "asset": asset.id,
        "kind": asset.kind.value,
        "media_name": file_path.name,
        "media": _file_hash(file_path),
        "platforms": ",".join(chosen),
        "accounts": ",".join(f"{p}={accounts.get(p, '')}" for p in chosen),
        "caption": asset.caption,
        "title": asset.title,
        "hashtags": " ".join(tags),
        "scheduled_for": scheduled_for.strip(),
        "ig_caption": asset.ig_caption,
        "fb_caption": asset.fb_caption,
        "cta": asset.cta,
        "link": asset.link,
        "format": asset.post_format,
        "campaign": asset.campaign,
        "proposed_time": asset.proposed_time,
        "version": version,
    }
    if asset.followups:
        found[FOLLOWUPS] = _packed(asset)
    return found


def digests(snap: Mapping[str, str]) -> dict[str, str]:
    """A short digest per pinned field, so a later post can say which one moved."""
    named = (*FIELDS, FOLLOWUPS) if snap.get(FOLLOWUPS) else FIELDS
    return {f: hashlib.sha256(snap.get(f, "").encode()).hexdigest()[:10] for f in named}


def _packed(asset: Asset) -> str:
    return json.dumps(asset.followups, sort_keys=True, ensure_ascii=False)


def approved_followups(request: Request, asset: Asset) -> dict[str, str]:
    """The comments and story words he approved with this post; empty when the approval does not
    cover the ones the asset holds now (or predates them), so nothing unapproved is posted."""
    then = (recorded(request.consequences) or {}).get(FOLLOWUPS)
    if not asset.followups or then != digests({FOLLOWUPS: _packed(asset)})[FOLLOWUPS]:
        return {}
    return dict(asset.followups)


def describe(snap: Mapping[str, str]) -> str:
    """The post as he will see it on the card, then the digest line used to name a change."""
    platforms = snap.get("platforms", "").split(",") if snap.get("platforms") else []
    accounts = dict(
        pair.split("=", 1) for pair in snap.get("accounts", "").split(",") if "=" in pair
    )
    caption = " ".join(snap.get("caption", "").split())
    if len(caption) > CAPTION_SHOWN:
        caption = caption[: CAPTION_SHOWN - 3] + "..."
    media = snap.get("media", MISSING)
    lines = [
        f"  media: {snap.get('media_name', '')} ({snap.get('kind', '')}, "
        + ("file missing)" if media == MISSING else f"sha256 {media[:12]})"),
        f"  platform: {', '.join(platforms) or 'none'}",
        "  account: "
        + ("; ".join(f"{p} {accounts.get(p) or 'not registered'}" for p in platforms) or "none"),
        f"  caption: {caption or '(none)'}",
        f"  hashtags: {snap.get('hashtags') or 'none'}",
    ]
    for name, label in (("ig_caption", "instagram"), ("fb_caption", "facebook")):
        own = " ".join(snap.get(name, "").split())
        if own:
            lines.append(f"  {label} caption: {own[: CAPTION_SHOWN - 3]}")
    for name, words in json.loads(snap.get(FOLLOWUPS) or "{}").items():
        label = name.replace("_", " ") if name.startswith("story_") else f"first comment on {name}"
        lines.append(f"  {label}: {' '.join(words.split())}")
    if snap.get("link"):
        lines.append(f"  link: {snap['link']}")
    if snap.get("version"):
        lines.append(f"  version: {snap['version'][:8]}")
    if snap.get("title"):
        lines.append(f"  title: {' '.join(snap['title'].split())}")
    lines.append(f"  scheduled: {snap.get('scheduled_for') or 'now'}")
    lines.append(CHECK_PREFIX + " ".join(f"{k}={v}" for k, v in digests(snap).items()))
    return POST_MARK + "\n".join(lines)


def recorded(text: str) -> dict[str, str] | None:
    """The per-field digests an approval was given for, read back from its consequences."""
    if POST_MARK not in text:
        return None
    for line in text.split(POST_MARK, 1)[1].splitlines():
        if line.startswith(CHECK_PREFIX):
            pairs = line[len(CHECK_PREFIX) :].split()
            return dict(pair.split("=", 1) for pair in pairs if "=" in pair)
    return None


def diff(approved: str, current: Mapping[str, str]) -> str | None:
    """Why the post now is not the approved one ("the caption changed after approval"), or None.

    `approved` is the approval's consequences text, which carries the digests it was given for.
    """
    then = recorded(approved)
    if then is None:
        return "the approval was given without the post's details"
    now = digests(current)
    changed = [f for f in (*FIELDS, FOLLOWUPS) if then.get(f) != now.get(f)]
    if len(changed) > 1 and "version" in changed:  # the version moves with any other field
        changed.remove("version")
    if not changed:
        return None
    names = [_label(f, current) for f in changed]
    said = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"{said} changed after approval"


@dataclass(frozen=True)
class PostSnapshots:
    """The executor's view of a publish call: the exact post it would send right now."""

    studio: Studio

    def take(self, inputs: Mapping[str, str]) -> dict[str, str]:
        asset = self.studio.assets.get(inputs.get("asset_id", "").strip())
        if asset is None:
            raise StudioError(f"there is no asset {inputs.get('asset_id', '')!r}")
        platforms = platforms_of(inputs.get("platforms", "")) or self.studio.platforms_for(
            asset.brand
        )
        guard = self.studio.guard
        accounts = {p: guard.account(asset.brand, p) if guard else "" for p in platforms}
        return snapshot(
            asset,
            self.studio.file_of(asset),
            platforms,
            accounts,
            inputs.get("scheduled_for", ""),
            version=version_of(self.studio.root, asset),
        )

    def describe(self, snap: Mapping[str, str]) -> str:
        return describe(snap)

    def diff(self, approved: str, snap: Mapping[str, str]) -> str | None:
        return diff(approved, snap)


def open_publish_approvals(
    approvals: ApprovalRepository, now: Callable[[], datetime]
) -> Callable[[str], list[str]]:
    """asset id -> the ids of its publish approvals still pending, or granted and unspent."""

    def open_for(asset_id: str) -> list[str]:
        moment = now()
        return [
            r.id
            for r in approvals.recent(_RECENT)
            if r.tool == TOOL
            and r.target.split(EXTRA_MARK)[0].strip() == asset_id.strip()
            and r.status(moment) in (Outcome.PENDING, Outcome.GRANTED)
        ]

    return open_for


def _label(field: str, snap: Mapping[str, str]) -> str:
    if field == "media":
        return "the video file" if snap.get("kind") == AssetKind.VIDEO.value else "the image file"
    return _LABELS[field]


def _file_hash(path: Path) -> str:
    if not path.is_file():
        return MISSING
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
