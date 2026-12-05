"""YouTube Shorts through the Data API v3, with an offline refresh token.

A Short is an ordinary upload that is vertical and under three minutes; the
"#Shorts" tag in the title is a hint YouTube still honours, so it is added when
missing. The upload is resumable (one session, one PUT) because a reel is too
large for a single multipart request to be comfortable.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

from aos.adapters.social.transport import UPLOAD_TIMEOUT_SECONDS, https_request, send
from aos.ports.media import Insight, MediaError, Published

log = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - an endpoint, not a secret
UPLOAD_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
)
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
HOWTO_AND_STYLE = "26"
TITLE_LIMIT = 100
DESCRIPTION_LIMIT = 5000
SHORTS_TAG = "#Shorts"
_EXPIRY_MARGIN_SECONDS = 60


@dataclass
class YouTubeShorts:
    """The `SocialPublisher` for a YouTube channel's Shorts."""

    client_id: str
    client_secret: str
    refresh_token: str
    category_id: str = HOWTO_AND_STYLE
    _access: str = field(default="", init=False, repr=False)
    _expires_at: float = field(default=0.0, init=False, repr=False)

    @property
    def platform(self) -> str:
        return "youtube"

    def publish_image(self, path: Path, caption: str) -> Published:
        return Published(False, self.platform, error="YouTube does not take still images")

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published:
        try:
            session = self._open_session(path, shorts_title(title or caption), caption)
            video_id = self._upload(session, path)
        except MediaError as failure:
            log.warning("youtube upload failed: %s", failure)
            return Published(False, self.platform, error=str(failure))
        except OSError as failure:
            return Published(False, self.platform, error=f"could not read the file: {failure}")
        return Published(
            True, self.platform, video_id, f"https://www.youtube.com/shorts/{video_id}"
        )

    def insights(self, post_id: str) -> Insight:
        query = urllib.parse.urlencode({"part": "statistics", "id": post_id})
        try:
            request = https_request(f"{VIDEOS_URL}?{query}", headers=self._auth())
            items = send(request).json().get("items")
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

    def _open_session(self, path: Path, title: str, caption: str) -> str:
        mime = mimetypes.guess_type(path.name)[0] or "video/mp4"
        metadata = {
            "snippet": {
                "title": title,
                "description": _clean(caption)[:DESCRIPTION_LIMIT],
                "categoryId": self.category_id,
            },
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
        }
        headers = {
            **self._auth(),
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(path.stat().st_size),
            "X-Upload-Content-Type": mime,
        }
        body = json.dumps(metadata).encode("utf-8")
        reply = send(https_request(UPLOAD_URL, data=body, headers=headers, method="POST"))
        location = reply.headers.get("location", "")
        if not location:
            raise MediaError("YouTube did not open an upload session")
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
            raise MediaError("YouTube accepted the upload but returned no video id")
        return str(video_id)

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._access_token()}"}

    def _access_token(self) -> str:
        if self._access and time.time() < self._expires_at:
            return self._access
        form = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        request = https_request(TOKEN_URL, data=form, method="POST")
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        reply = send(request).json()
        token = reply.get("access_token")
        if not isinstance(token, str) or not token:
            raise MediaError("Google did not return an access token; re-authorise the channel")
        lifetime = reply.get("expires_in", 3600)
        seconds = float(lifetime) if isinstance(lifetime, int | float) else 3600.0
        self._access = token
        self._expires_at = time.time() + seconds - _EXPIRY_MARGIN_SECONDS
        return token


def shorts_title(text: str) -> str:
    """A title within YouTube's 100 characters that ends in #Shorts."""
    line = _clean((text.strip().splitlines() or [""])[0]) or "New from the shop"
    if SHORTS_TAG.lower() in line.lower():
        return line[:TITLE_LIMIT]
    room = TITLE_LIMIT - len(SHORTS_TAG) - 1
    return f"{line[:room].rstrip()} {SHORTS_TAG}"


def _clean(text: str) -> str:
    # YouTube rejects angle brackets in titles and descriptions outright.
    return text.replace("<", "").replace(">", "")
