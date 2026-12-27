"""A Chiku job.json, read and checked: what to post, where, with which words and which music.

Nothing here touches a file except the muted reel's size. A job that must not go on is a
`JobError` (failed) or a `BlockedError` (valid, but a precondition is unmet, such as licensed
Instagram audio); both end in result.json and nothing is imported, approved or published.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from aos.app.marketing.chiku.card import music_notes, product_note
from aos.app.marketing.chiku.claims import forbidden_claim
from aos.app.marketing.studio import ExternalVideo

BRAND = "ghumr"
SITE_HOSTS = {"ghumr.in", "www.ghumr.in"}
PLATFORMS = ("instagram", "facebook", "youtube")
STORY_PLATFORMS = ("instagram", "facebook")
JOB_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,80}$")
MAX_REEL_BYTES = 49 * 1024 * 1024
"""Telegram shows a video up to 50 MB; the exact reel must fit on the card."""
LICENSED = {"licensed_instagram_audio", "licensed", "instagram_audio", "audio_id"}
RANDOM_MODES = {"local_mp3_random", "local_random", "random_local_mp3", "random"}
EXACT_MODES = {"local_mp3", "local", "mp3"}
_URL = re.compile(r"https?://[^\s)>\]]+")
_HASHTAG = re.compile(r"#\w+")
YOUTUBE_KEYS = ("title", "tags", "category")
"""What a job may choose for YouTube. Never a thumbnail (a path on this computer)."""
_LADDER = ("XXS", "XS", "S", "M", "L", "XL", "XXL", "3XL", "4XL", "5XL")


class JobError(ValueError):
    """A job that must not be imported, with the reason for result.json."""


class BlockedError(JobError):
    """Valid job, unmet precondition: blocked, not failed. Nothing is imported or published."""


@dataclass
class Music:
    mode: str  # "local_mp3" (exact) or "local_mp3_random" (Chiku suggests, we pick)
    track: str  # exact filename or stem; empty for random
    title: str
    artist: str
    start_seconds: float
    volume: float
    type: str = ""
    mood: str = ""
    category: str = ""
    keywords: tuple[str, ...] = ()
    chosen_track: str = ""
    """Path relative to the music folder, set when resolved or picked."""
    reason: str = ""
    candidates: int = 0
    matched: int = 0

    @property
    def random(self) -> bool:
        return self.mode == "local_mp3_random"

    def suggestion(self) -> str:
        return " / ".join(x for x in (self.type, self.mood, self.category) if x)

    def name(self) -> str:
        """The song as the owner reads it: the title, else the file's own name."""
        picked = Path(self.chosen_track).stem if self.chosen_track else ""
        return self.title or picked or "a random local track"

    def label(self) -> str:
        who = f" by {self.artist}" if self.artist else ""
        return f"{self.name()}{who}"


@dataclass(frozen=True)
class Spec:
    job_id: str
    targets: tuple[str, ...]
    product_url: str
    name: str
    price: int
    sizes: str
    ig_caption: str
    fb_caption: str
    link: str
    hashtags: tuple[str, ...]
    youtube: dict[str, str]
    first_comment: str
    music: Music | None = None

    def external(self, asset_id: str) -> ExternalVideo:
        notes = [
            f"Chiku bridge job {self.job_id}; AI interpretation - approve the exact reel.",
            product_note(self.name, self.price, self.sizes),
        ]
        if self.music is not None:
            notes.extend(music_notes(self.music.label(), self.music.reason))
        return ExternalVideo(
            asset_id=asset_id, brand=BRAND, product_url=self.product_url,
            product_title=self.name, title=self.name[:100],
            caption=self.ig_caption, ig_caption=self.ig_caption,
            fb_caption=self.fb_caption, link=self.link, hashtags=self.hashtags,
            platforms=tuple(p for p in self.targets if p in {"instagram", "facebook"}),
            youtube=self.youtube, notes=tuple(notes),
            made_by="chiku", provider="chiku-bridge", generator="chiku-ai",
        )


def sizes_text(raw: object) -> str:
    """["XS", ..., "XXL"] -> "XS-XXL" (a plain range when the sizes are consecutive)."""
    if isinstance(raw, str):
        return " ".join(raw.split()).replace("-", "\u2013")
    if not isinstance(raw, list):
        return ""
    sizes = [str(s).strip().upper() for s in raw if str(s).strip()]
    positions = [_LADDER.index(s) for s in sizes if s in _LADDER]
    consecutive = bool(positions) and len(positions) == len(sizes) and positions == list(
        range(positions[0], positions[0] + len(positions)))
    if len(sizes) > 2 and consecutive:  # noqa: PLR2004
        return f"{sizes[0]}\u2013{sizes[-1]}"
    return ", ".join(sizes)


def asset_id_for(job_id: str, version: int = 1) -> str:
    """Version 1 keeps the first id format; a reshuffle makes `-v2`, `-v3`, ..."""
    base = "chiku-" + hashlib.sha256(job_id.encode()).hexdigest()[:12]
    return base if version <= 1 else f"{base}-v{version}"


def validate(folder: Path, job: dict[str, Any], *, need_video: bool = True) -> Spec:  # noqa: PLR0912 - one list of checks
    job_id = str(job.get("job_id", ""))
    if not JOB_ID.fullmatch(job_id) or folder.name != job_id:
        raise JobError("job_id is missing, unsafe, or does not match its folder name")
    brand = str(job.get("brand", BRAND)).strip().lower()
    if brand != BRAND:
        raise JobError(f"brand {brand!r} is not {BRAND!r}; Chiku jobs are GHUMR only")
    targets = targets_of(job)
    product = job.get("product") if isinstance(job.get("product"), dict) else {}
    product_url = str(product.get("url", "")).strip()
    if urlparse(product_url).hostname not in SITE_HOSTS:
        raise JobError("product.url must be a ghumr.in product page")
    try:
        price = round(float(str(product.get("price_inr", "")).replace(",", "")))
    except ValueError:
        price = 0
    if price <= 0:
        raise JobError("product.price_inr is required (a positive amount in rupees)")
    name = " ".join(str(product.get("name", "")).split()) or "GHUMR product"
    ig_caption = str(job.get("caption_instagram", "")).strip()
    fb_caption = str(job.get("caption_facebook", "")).strip() or ig_caption
    if "instagram" in targets and not ig_caption:
        raise JobError("caption_instagram is required for an Instagram target")
    if "facebook" in targets and not fb_caption:
        raise JobError("caption_facebook is required for a Facebook target")
    first_comment = str(job.get("first_comment", "") or "").strip()
    youtube = _youtube(job, name) if "youtube" in targets else {}
    for words in (ig_caption, fb_caption, first_comment, *youtube.values()):
        what = forbidden_claim(words)
        if what:
            raise JobError(f"the words claim {what}, which GHUMR does not offer")
    video = folder / "reel-muted.mp4"
    if need_video and (not video.is_file() or video.stat().st_size == 0):
        raise JobError("reel-muted.mp4 is missing or empty")
    if need_video and video.stat().st_size > MAX_REEL_BYTES:
        raise JobError("reel is over 49 MB, so Telegram could not show the exact reel "
                       "on the approval card")
    hashtags = tuple(dict.fromkeys(
        t[1:] for t in _HASHTAG.findall(f"{ig_caption}\n{fb_caption}")))
    song = job.get("song") if isinstance(job.get("song"), dict) else {}
    return Spec(job_id, targets, product_url, name, price, sizes_text(product.get("sizes")),
                ig_caption, fb_caption, fb_link(fb_caption) or product_url, hashtags,
                youtube, first_comment, music_of(job, song))


def _youtube(job: dict[str, Any], name: str) -> dict[str, str]:
    raw = job.get("youtube")
    given = raw if isinstance(raw, dict) else {}
    found = {k: str(given[k]).strip() for k in YOUTUBE_KEYS if str(given.get(k) or "").strip()}
    found.setdefault("title", f"{name} | GHUMR"[:100])
    found["synthetic"] = "yes"  # an AI reel: YouTube's altered-content label is always on
    return found


def targets_of(job: dict[str, Any]) -> tuple[str, ...]:
    raw = job.get("targets")
    if not isinstance(raw, list) or not raw:
        raise JobError("targets must name at least one of instagram/facebook/youtube")
    found: list[str] = []
    for item in raw:
        platform = str(item).split(":", 1)[0].strip().lower()
        if platform not in PLATFORMS:
            raise JobError(f"unknown target {item!r}")
        if platform not in found:
            found.append(platform)
    return tuple(found)


def music_of(job: dict[str, Any], song: dict[str, Any]) -> Music | None:
    """The explicit local-music choice, or None (licensed mode blocks elsewhere).

    Random: mode `local_mp3_random` (or `local_mp3` with track random/empty): Chiku suggests
    type/mood/category/keywords, we pick. Exact: mode `local_mp3` with a named track.
    """
    raw = job.get("music") if isinstance(job.get("music"), dict) else {}
    mode = str(raw.get("mode", "")).strip().lower()
    track = str(raw.get("track") or raw.get("file") or raw.get("filename")
                or job.get("music_track") or "").strip()
    if mode in LICENSED:
        return None  # exact_song blocks it; never silently swap to a local file
    if mode not in RANDOM_MODES | EXACT_MODES | {""}:
        raise JobError(f"unknown music.mode {mode!r}; use local_mp3_random, "
                       "local_mp3 or licensed_instagram_audio")
    wants_random = mode in RANDOM_MODES or (
        mode in EXACT_MODES and track.lower() in {"random", "*", ""})
    if not wants_random and not track:
        return None
    start = number(raw.get("start_seconds", 0), "music.start_seconds", 0.0, 3600.0)
    volume = number(raw.get("volume", 1.0), "music.volume", 0.05, 2.0)
    suggested = (
        str(raw.get("type") or job.get("music_type") or "").strip(),
        str(raw.get("mood") or job.get("music_mood") or "").strip(),
        str(raw.get("category") or job.get("music_category") or "").strip(),
        keywords_of(raw.get("keywords") or job.get("music_keywords")),
    )
    title = str(raw.get("title") or song.get("title") or "").strip()
    artist = str(raw.get("artist") or song.get("artist") or "").strip()
    if wants_random:
        return Music("local_mp3_random", "", str(raw.get("title") or "").strip(),
                     artist, start, volume, *suggested)
    if "/" in track or "\\" in track or track in {".", ".."} or "\x00" in track:
        raise BlockedError(f"music track {track!r} must be a plain filename or stem "
                           "inside [studio] music_folder, not a path")
    return Music("local_mp3", track, title or Path(track).stem, artist, start, volume, *suggested)


def keywords_of(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        parts = re.split(r"[,;]", value)
    elif isinstance(value, list):
        parts = [str(v) for v in value]
    else:
        parts = []
    return tuple(dict.fromkeys(p.strip() for p in parts if p.strip()))[:12]


def number(value: Any, name: str, low: float, high: float) -> float:
    try:
        found = float(value)
    except (TypeError, ValueError) as failure:
        raise JobError(f"{name} must be a number") from failure
    if not low <= found <= high:
        raise JobError(f"{name} must be between {low} and {high}")
    return found


def exact_song(job: dict[str, Any]) -> tuple[str, str] | None:
    """(title, artist) when the job demands an exact licensed Instagram song."""
    raw = job.get("music") if isinstance(job.get("music"), dict) else {}
    if str(raw.get("mode", "")).strip().lower() in LICENSED:
        title = str(raw.get("title") or "").strip() or "licensed Instagram audio"
        return title, str(raw.get("artist", "")).strip() or "unknown artist"
    song = job.get("song")
    if not isinstance(song, dict) or not str(song.get("title", "")).strip():
        return None
    rule = f"{song.get('rule', '')} {song.get('mode', '')}".lower()
    required = bool(song.get("required")) or any(
        word in rule for word in ("exact", "licensed", "audio_id", "instagram"))
    if not required:
        return None
    return str(song["title"]).strip(), str(song.get("artist", "")).strip() or "unknown artist"


def fb_link(caption: str) -> str:
    """The ghumr.in link already in the Facebook caption (keeps its UTM tags, and stops a
    second, plain link being appended under it)."""
    for url in _URL.findall(caption):
        if urlparse(url.rstrip(".,")).hostname in SITE_HOSTS:
            return url.rstrip(".,")
    return ""
