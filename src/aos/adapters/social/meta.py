"""A Facebook Page and its linked Instagram account, through the Graph API.

One `MetaGraph` holds the Page token and does the HTTP; `FacebookPage` and
`Instagram` are the two `SocialPublisher`s on top of it. Every publish returns
a `Published` - a failure carries Meta's own error sentence and never raises,
so one network refusing a post cannot stop the others from getting it.

Instagram will not take an uploaded image file, only a public URL. Rather than
needing a separate host, the image is first uploaded to the Page as an
unpublished photo and Facebook's own CDN URL for it is handed to Instagram.
Reels go up through the resumable (rupload) flow, which takes the raw bytes.

Flows checked against (Graph API v26.0, November 2026):
https://developers.facebook.com/docs/instagram-platform/content-publishing/
https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media
https://developers.facebook.com/docs/instagram-platform/reference/instagram-media/insights
"""

from __future__ import annotations

import logging
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from aos.adapters.social import multipart
from aos.adapters.social.transport import UPLOAD_TIMEOUT_SECONDS, https_request, send
from aos.ports.media import Insight, MediaError, Published

log = logging.getLogger(__name__)

DEFAULT_VERSION = "v26.0"
GRAPH_HOST = "https://graph.facebook.com"
VIDEO_HOST = "https://graph-video.facebook.com"
RUPLOAD_HOST = "https://rupload.facebook.com/ig-api-upload"
IMAGE_WAIT_SECONDS = 120
REEL_WAIT_SECONDS = 600
IG_METRICS = ("reach", "likes", "comments", "shares", "saved", "views")


class MetaGraph:
    """Authenticated Graph API calls for one Page (and its Instagram account)."""

    def __init__(
        self, page_id: str, page_token: str, ig_user_id: str = "", version: str = DEFAULT_VERSION
    ) -> None:
        self.page_id = page_id
        self.ig_user_id = ig_user_id
        self.version = version
        self._token = page_token
        self.sleep: Callable[[float], None] = time.sleep

    def get(self, node: str, params: dict[str, str]) -> dict[str, object]:
        query = urllib.parse.urlencode({**params, "access_token": self._token})
        request = https_request(f"{self._base()}/{node}?{query}", method="GET")
        return _checked(send(request).json(), node)

    def post(self, node: str, params: dict[str, str]) -> dict[str, object]:
        body = urllib.parse.urlencode({**params, "access_token": self._token}).encode("utf-8")
        request = https_request(f"{self._base()}/{node}", data=body, method="POST")
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        return _checked(send(request).json(), node)

    def delete(self, node: str) -> None:
        query = urllib.parse.urlencode({"access_token": self._token})
        request = https_request(f"{self._base()}/{node}?{query}", method="DELETE")
        send(request)

    def post_file(
        self, node: str, fields: dict[str, str], path: Path, host: str = GRAPH_HOST
    ) -> dict[str, object]:
        """A multipart POST with the file in the `source` field, as /photos and /videos want."""
        body, content_type = multipart.encode(
            {**fields, "access_token": self._token}, "source", path
        )
        request = https_request(f"{self._base(host)}/{node}", data=body, method="POST")
        request.add_header("Content-Type", content_type)
        return _checked(send(request, UPLOAD_TIMEOUT_SECONDS).json(), node)

    def upload_reel(self, container_id: str, path: Path, uri: str = "") -> None:
        """Push the raw video bytes to the container's rupload address."""
        data = path.read_bytes()
        target = (
            uri
            if uri.startswith(RUPLOAD_HOST)
            else (f"{RUPLOAD_HOST}/{self.version}/{container_id}")
        )
        request = https_request(target, data=data, method="POST")
        request.add_header("Authorization", f"OAuth {self._token}")
        request.add_header("offset", "0")
        request.add_header("file_size", str(len(data)))
        reply = send(request, UPLOAD_TIMEOUT_SECONDS).json()
        if reply.get("success") is False:
            raise MediaError(f"Instagram refused the upload: {reply.get('message', reply)}")

    def wait_ready(self, container_id: str, limit_seconds: float, every: float) -> None:
        """Poll an Instagram container until it can be published."""
        deadline = time.monotonic() + limit_seconds
        while True:
            state = self.get(container_id, {"fields": "status_code,status"})
            code = str(state.get("status_code", ""))
            if code in {"FINISHED", "PUBLISHED"}:
                return
            if code in {"ERROR", "EXPIRED"}:
                raise MediaError(f"Instagram could not process it: {state.get('status', code)}")
            if time.monotonic() >= deadline:
                raise MediaError(f"Instagram still processing after {limit_seconds:.0f}s")
            self.sleep(every)

    def _base(self, host: str = GRAPH_HOST) -> str:
        return f"{host}/{self.version}"


class FacebookPage:
    """Posts to the Facebook Page itself."""

    def __init__(self, graph: MetaGraph) -> None:
        self._graph = graph

    @property
    def platform(self) -> str:
        return "facebook"

    def publish_image(self, path: Path, caption: str) -> Published:
        def go() -> Published:
            data = self._graph.post_file(
                f"{self._graph.page_id}/photos", {"message": caption}, path
            )
            post_id = str(data.get("post_id") or _id(data))
            return Published(True, self.platform, post_id, f"https://www.facebook.com/{post_id}")

        return _attempt(self.platform, go)

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published:
        def go() -> Published:
            fields = {"description": caption, "title": title or _first_line(caption)}
            data = self._graph.post_file(
                f"{self._graph.page_id}/videos", fields, path, host=VIDEO_HOST
            )
            video_id = _id(data)
            url = f"https://www.facebook.com/{self._graph.page_id}/videos/{video_id}"
            return Published(True, self.platform, video_id, url)

        return _attempt(self.platform, go)

    def insights(self, post_id: str) -> Insight:
        """Reactions, comments and shares - the counts every post exposes.

        Page reach and impression metrics were withdrawn in v25/v26, so the
        engagement summaries are the honest measure left. A video node has no
        `shares` field, hence the narrower retry.
        """
        summary = "reactions.summary(total_count).limit(0),comments.summary(total_count).limit(0)"
        for fields in (f"{summary},shares", summary):
            try:
                data = self._graph.get(post_id, {"fields": fields})
            except MediaError as failure:
                log.debug("facebook insights for %s: %s", post_id, failure)
                continue
            return Insight(self.platform, post_id, _facebook_counts(data))
        return Insight(self.platform, post_id, {})


class Instagram:
    """Posts and reels on the Instagram professional account linked to the Page."""

    def __init__(self, graph: MetaGraph) -> None:
        self._graph = graph

    @property
    def platform(self) -> str:
        return "instagram"

    def publish_image(self, path: Path, caption: str) -> Published:
        def go() -> Published:
            ig_user = self._ig()  # before staging, so a missing id leaves no clutter
            photo_id, image_url = self._stage_on_page(path)
            try:
                container = _id(
                    self._graph.post(
                        f"{ig_user}/media", {"image_url": image_url, "caption": caption}
                    )
                )
                self._graph.wait_ready(container, IMAGE_WAIT_SECONDS, every=3)
                return self._publish(container)
            finally:
                self._unstage(photo_id)

        return _attempt(self.platform, go)

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published:
        """A reel. Instagram has no title; `title` is accepted for the port and ignored."""

        def go() -> Published:
            params = {
                "media_type": "REELS",
                "upload_type": "resumable",
                "caption": caption,
                "share_to_feed": "true",
            }
            created = self._graph.post(f"{self._ig()}/media", params)
            container = _id(created)
            self._graph.upload_reel(container, path, str(created.get("uri", "")))
            self._graph.wait_ready(container, REEL_WAIT_SECONDS, every=10)
            return self._publish(container)

        return _attempt(self.platform, go)

    def insights(self, post_id: str) -> Insight:
        """Every metric Instagram will give for this media; unknown ones are skipped.

        Asked together first; if Instagram rejects the set (a metric not valid
        for this media type), each is asked alone so one bad name costs only itself.
        """
        try:
            return Insight(self.platform, post_id, self._metrics(post_id, IG_METRICS))
        except MediaError as failure:
            log.debug("instagram insights batch for %s: %s", post_id, failure)
        counts: dict[str, int] = {}
        for metric in IG_METRICS:
            try:
                counts.update(self._metrics(post_id, (metric,)))
            except MediaError:
                continue
        return Insight(self.platform, post_id, counts)

    def _metrics(self, media_id: str, metrics: tuple[str, ...]) -> dict[str, int]:
        data = self._graph.get(f"{media_id}/insights", {"metric": ",".join(metrics)})
        rows = data.get("data")
        counts: dict[str, int] = {}
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict):
                value = _metric_value(row)
                if value is not None:
                    counts[str(row.get("name", ""))] = value
        return counts

    def _stage_on_page(self, path: Path) -> tuple[str, str]:
        """Upload the image to the Page unpublished; return its id and largest CDN URL."""
        photo = self._graph.post_file(f"{self._graph.page_id}/photos", {"published": "false"}, path)
        photo_id = _id(photo)
        images = self._graph.get(photo_id, {"fields": "images"}).get("images")
        best = _largest_source(images)
        if not best:
            raise MediaError("Facebook did not return a public URL for the staged image")
        return photo_id, best

    def _unstage(self, photo_id: str) -> None:
        # Instagram has fetched its own copy by now; the staging photo is clutter.
        try:
            self._graph.delete(photo_id)
        except MediaError as failure:
            log.info("left staging photo %s on the Page: %s", photo_id, failure)

    def _publish(self, container: str) -> Published:
        media_id = _id(self._graph.post(f"{self._ig()}/media_publish", {"creation_id": container}))
        try:
            permalink = str(self._graph.get(media_id, {"fields": "permalink"}).get("permalink", ""))
        except MediaError:
            permalink = ""  # published is published; the link is a nicety
        return Published(True, self.platform, media_id, permalink)

    def _ig(self) -> str:
        if not self._graph.ig_user_id:
            raise MediaError("no Instagram account id is configured for this Page")
        return self._graph.ig_user_id


def _attempt(platform: str, action: Callable[[], Published]) -> Published:
    try:
        return action()
    except MediaError as failure:
        log.warning("%s publish failed: %s", platform, failure)
        return Published(False, platform, error=str(failure))
    except OSError as failure:
        return Published(False, platform, error=f"could not read the file: {failure}")


def _checked(data: dict[str, object], node: str) -> dict[str, object]:
    # Graph occasionally answers 200 with an error body; treat it as the failure it is.
    error = data.get("error")
    if isinstance(error, dict):
        raise MediaError(str(error.get("error_user_msg") or error.get("message") or error))
    if error:
        raise MediaError(f"Graph error on {node.split('?', maxsplit=1)[0]}: {error}")
    return data


def _id(data: dict[str, object]) -> str:
    value = data.get("id")
    if not value:
        raise MediaError(f"Graph reply had no id: {data}")
    return str(value)


def _largest_source(images: object) -> str:
    best, best_area = "", -1
    for image in images if isinstance(images, list) else []:
        if not isinstance(image, dict):
            continue
        area = int(image.get("width", 0)) * int(image.get("height", 0))
        source = str(image.get("source", ""))
        if source.startswith("https://") and area > best_area:
            best, best_area = source, area
    return best


def _metric_value(row: dict[str, object]) -> int | None:
    values = row.get("values")
    if isinstance(values, list) and values and isinstance(values[0], dict):
        return _as_int(values[0].get("value"))
    total = row.get("total_value")
    if isinstance(total, dict):
        return _as_int(total.get("value"))
    return None


def _facebook_counts(data: dict[str, object]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in ("reactions", "comments"):
        edge = data.get(name)
        summary = edge.get("summary") if isinstance(edge, dict) else None
        value = _as_int(summary.get("total_count")) if isinstance(summary, dict) else None
        if value is not None:
            counts[name] = value
    shares = data.get("shares")
    if isinstance(shares, dict) and (value := _as_int(shares.get("count"))) is not None:
        counts["shares"] = value
    return counts


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return int(value)
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _first_line(text: str, limit: int = 100) -> str:
    return (text.strip().splitlines() or [""])[0][:limit]
