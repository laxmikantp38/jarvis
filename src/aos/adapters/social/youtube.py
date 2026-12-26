"""YouTube uploads through the Data API v3: Shorts and regular videos, one path for both.

A video goes up with a resumable upload (one session, one PUT). Its title, description,
tags, category, privacy, optional schedule (private only), "not made for kids" and the
synthetic-media label come from the post's YouTube details; a vertical video of three minutes
or less is a Short and its title carries #Shorts. A thumbnail is set afterwards with
`thumbnails.set`; that needs a verified channel, so its failure is reported as a note and the
upload still counts.

The access token is refreshed on demand and again on a 401, and kept in memory only. When
Google answers the refresh with invalid_grant (revoked, or expired after 7 days while the
Google app is in Testing) `on_revoked` is told, so the account is marked unhealthy and he is
alerted. `verify` reads the video back with `videos.list?id=`; `find` looks through the
channel's recent uploads for a publish whose outcome was lost.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from aos.adapters.media import ffmpeg_tools
from aos.adapters.social.transport import (
    UPLOAD_TIMEOUT_SECONDS,
    GraphError,
    Reply,
    https_request,
    send,
)
from aos.adapters.social.youtube_oauth import GoogleOAuth, RevokedGrant
from aos.domain.marketing.youtube import (
    HOWTO_AND_STYLE,
    PRIVATE,
    YouTubeDetails,
    details_of,
    is_short,
    shorts_title,
)
from aos.ports.comment import Commented
from aos.ports.media import Insight, MediaError, Post, Published

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
)
THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
VIDEOS_URL = f"{API}/videos"
COMMENTS_URL = f"{API}/commentThreads?part=snippet"
FORBIDDEN = 403
WATCH = "https://www.youtube.com/watch?v="
UNAUTHORISED = 401
_EXPIRY_MARGIN_SECONDS = 60
_SIZE = re.compile(r"Video:.*?(\d{2,5})x(\d{2,5})")
FIND_SCAN = 15

Probe = Callable[[Path], tuple[int, int, float]]
"""A video's (width, height, seconds)."""

__all__ = ["HOWTO_AND_STYLE", "YouTubeChannel", "YouTubeShorts", "shorts_title"]


def probe_video(path: Path) -> tuple[int, int, float]:
    found = _SIZE.search(ffmpeg_tools.banner(path))
    if not found:
        msg = f"cannot tell the size of {path.name}"
        raise MediaError(msg)
    return int(found.group(1)), int(found.group(2)), ffmpeg_tools.duration(path)


@dataclass
class YouTubeChannel:
    """The `PostPublisher` for one brand's YouTube channel."""

    client_id: str
    client_secret: str
    refresh_token: str
    category_id: str = HOWTO_AND_STYLE
    on_revoked: Callable[[str], None] | None = None
    probe: Probe = probe_video
    formats: frozenset[str] = frozenset({"video", "reel"})
    _access: str = field(default="", init=False, repr=False)
    _expires_at: float = field(default=0.0, init=False, repr=False)

    @property
    def platform(self) -> str:
        return "youtube"

    # --- publishing ------------------------------------------------------------------------

    def publish(self, post: Post) -> Published:
        if not post.files:
            return Published(False, self.platform, error="YouTube needs a video file")
        path = post.files[0]
        details = self._details(post, path)
        if details.publish_at and details.privacy != PRIVATE:
            return Published(False, self.platform, error="a scheduled upload must be private")
        try:
            session = self._open_session(path, details)
        except (MediaError, OSError) as failure:
            log.warning("youtube upload session failed: %s", failure)
            return Published(False, self.platform, error=str(failure))
        try:
            video_id = self._upload(session, path)
        except GraphError as failure:
            log.warning("youtube upload failed: %s", failure)
            return Published(False, self.platform, error=str(failure), uncertain=failure.network)
        except (MediaError, OSError) as failure:
            return Published(False, self.platform, error=str(failure))
        note = self._thumbnail(video_id, details.thumbnail)
        return Published(True, self.platform, video_id, f"{WATCH}{video_id}", error=note)

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published:
        return self.publish(Post("video", (path,), caption, title))

    def publish_image(self, path: Path, caption: str) -> Published:
        return Published(False, self.platform, error="YouTube does not take still images")

    def comment(self, post_id: str, text: str) -> Commented:
        """commentThreads.insert on the video. It needs the youtube.force-ssl scope, which the
        upload login does not carry: a refusal is "do it by hand", never a failed job. The API
        has no way to pin a comment."""
        body = json.dumps({"snippet": {"videoId": post_id, "topLevelComment": {
            "snippet": {"textOriginal": text}}}}).encode()

        def build(auth: dict[str, str]) -> urllib.request.Request:
            headers = {**auth, "Content-Type": "application/json"}
            return https_request(COMMENTS_URL, data=body, headers=headers, method="POST")

        try:
            made = self._call(build).json()
        except GraphError as failure:
            by_hand = failure.status in {UNAUTHORISED, FORBIDDEN}
            note = (" (the connected login lacks the youtube.force-ssl scope)"
                    if by_hand else "")
            return Commented(False, error=f"{failure}{note}", manual=by_hand,
                             uncertain=failure.network)
        except (MediaError, RevokedGrant, OSError) as failure:
            return Commented(False, error=str(failure))
        found = str(made.get("id") or "")
        return Commented(True, found) if found else Commented(
            False, error="YouTube gave no comment id", uncertain=True)

    def verify(self, post_id: str) -> Published:
        """videos.list?id=: the video is on the channel, or it is not (uncertain if unreadable)."""
        query = urllib.parse.urlencode({"part": "status", "id": post_id})
        try:
            items = self._get(f"{VIDEOS_URL}?{query}").json().get("items")
        except MediaError as failure:
            return Published(False, self.platform, post_id, error=str(failure), uncertain=True)
        if isinstance(items, list) and items:
            return Published(True, self.platform, post_id, f"{WATCH}{post_id}")
        return Published(False, self.platform, post_id, error="the video is not on the channel")

    def find(self, caption: str, since: datetime) -> Published | None:
        """A recent upload whose description starts like this caption, made since then."""
        wanted = " ".join(caption.split())[:200]
        try:
            uploads = self._uploads_playlist()
            query = urllib.parse.urlencode(
                {"part": "snippet", "playlistId": uploads, "maxResults": FIND_SCAN}
            )
            items = self._get(f"{API}/playlistItems?{query}").json().get("items")
        except MediaError as failure:
            log.info("youtube find failed: %s", failure)
            return None
        for item in items if isinstance(items, list) else []:
            snippet = item.get("snippet", {}) if isinstance(item, dict) else {}
            said = " ".join(str(snippet.get("description", "")).split())[:200]
            when = _moment(snippet.get("publishedAt"))
            video = snippet.get("resourceId", {}).get("videoId", "")
            if video and said and said == wanted and (when is None or when >= since):
                return Published(True, self.platform, str(video), f"{WATCH}{video}")
        return None

    def insights(self, post_id: str) -> Insight:
        query = urllib.parse.urlencode({"part": "statistics", "id": post_id})
        try:
            items = self._get(f"{VIDEOS_URL}?{query}").json().get("items")
        except MediaError as failure:
            log.info("youtube statistics for %s: %s", post_id, failure)
            return Insight(self.platform, post_id, {})
        first = items[0] if isinstance(items, list) and items else {}
        stats = first.get("statistics", {}) if isinstance(first, dict) else {}
        counts = {
            name.removesuffix("Count"): int(value)
            for name, value in (stats.items() if isinstance(stats, dict) else ())
            if str(value).isdigit()
        }
        return Insight(self.platform, post_id, counts)

    # --- the upload ------------------------------------------------------------------------

    def _details(self, post: Post, path: Path) -> YouTubeDetails:
        if post.options:
            details = YouTubeDetails.from_options(post.options)
        else:
            details = details_of(post.title, post.caption, (), {"category": self.category_id})
        try:
            width, height, seconds = self.probe(path)
            short = is_short(width, height, seconds)
        except (MediaError, OSError):
            short = post.format == "reel"  # a reel is made vertical and short
        return details.as_short() if short else details

    def _open_session(self, path: Path, details: YouTubeDetails) -> str:
        mime = mimetypes.guess_type(path.name)[0] or "video/mp4"
        size = str(path.stat().st_size)
        body = json.dumps(details.body()).encode("utf-8")

        def build(auth: dict[str, str]) -> urllib.request.Request:
            headers = {
                **auth,
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Length": size,
                "X-Upload-Content-Type": mime,
            }
            return https_request(UPLOAD_URL, data=body, headers=headers, method="POST")

        location = self._call(build).headers.get("location", "")
        if not location:
            msg = "YouTube did not open an upload session"
            raise MediaError(msg)
        return location

    def _upload(self, session: str, path: Path) -> str:
        data = path.read_bytes()
        headers = {
            **self._auth(),
            "Content-Type": mimetypes.guess_type(path.name)[0] or "video/mp4",
            "Content-Length": str(len(data)),
        }
        request = https_request(session, data=data, headers=headers, method="PUT")
        video_id = send(request, UPLOAD_TIMEOUT_SECONDS).json().get("id")
        if not video_id:
            msg = "YouTube accepted the upload but returned no video id"
            raise MediaError(msg)
        return str(video_id)

    def _thumbnail(self, video_id: str, thumbnail: str) -> str:
        """Set the thumbnail; a failure is the note returned, never a failed upload."""
        if not thumbnail:
            return ""
        path = Path(thumbnail)
        if not path.is_file():
            return f"thumbnail not set: {path.name} is missing"
        data = path.read_bytes()
        query = urllib.parse.urlencode({"videoId": video_id})
        mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"

        def build(auth: dict[str, str]) -> urllib.request.Request:
            headers = {**auth, "Content-Type": mime, "Content-Length": str(len(data))}
            url = f"{THUMBNAIL_URL}?{query}"
            return https_request(url, data=data, headers=headers, method="POST")

        try:
            self._call(build)
        except MediaError as failure:
            log.info("youtube thumbnail for %s not set: %s", video_id, failure)
            return f"thumbnail not set (it needs a verified channel): {failure}"
        return ""

    def _uploads_playlist(self) -> str:
        query = urllib.parse.urlencode({"part": "contentDetails", "mine": "true"})
        items = self._get(f"{API}/channels?{query}").json().get("items")
        first = items[0] if isinstance(items, list) and items else {}
        details = first.get("contentDetails", {}) if isinstance(first, dict) else {}
        uploads = details.get("relatedPlaylists", {}).get("uploads", "")
        if not uploads:
            msg = "the channel's uploads could not be read"
            raise MediaError(msg)
        return str(uploads)

    # --- tokens ----------------------------------------------------------------------------

    def _get(self, url: str) -> Reply:
        return self._call(lambda auth: https_request(url, headers=auth))

    def _call(self, build: Callable[[dict[str, str]], urllib.request.Request]) -> Reply:
        """One API call; a 401 refreshes the access token and tries once more."""
        try:
            return send(build(self._auth()))
        except GraphError as failure:
            if failure.status != UNAUTHORISED:
                raise
        self._access, self._expires_at = "", 0.0
        return send(build(self._auth()))

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._access_token()}"}

    def _access_token(self) -> str:
        if self._access and time.time() < self._expires_at:
            return self._access
        try:
            grant = GoogleOAuth(self.client_id, self.client_secret).refresh(self.refresh_token)
        except RevokedGrant as revoked:
            if self.on_revoked is not None:
                self.on_revoked(str(revoked))
            raise
        self._access = grant.access_token
        self._expires_at = time.time() + grant.expires_in - _EXPIRY_MARGIN_SECONDS
        return self._access


YouTubeShorts = YouTubeChannel
"""The earlier name: Shorts are one kind of upload on the same channel."""


def _moment(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
    except ValueError:
        return None
