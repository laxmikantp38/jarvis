"""A Facebook Page and its linked Instagram account, through the Graph API.

`MetaGraph` (meta_graph.py) holds the Page token and does the HTTP with the retry rules;
`FacebookPage` (meta_facebook.py) and `Instagram` (here) are the publishers on top of it.
Every publish returns a `Published` - a failure carries Meta's own error sentence and
never raises, so one network refusing a post cannot stop the others from getting it.

Instagram will not take an uploaded image file, only a public URL. Rather than
needing a separate host, the image is first uploaded to the Page as an
unpublished photo and Facebook's own CDN URL for it is handed to Instagram.
Reels and video stories go up through the resumable (rupload) flow, which takes the raw
bytes. Only `media_publish` makes anything public, so it is the one `final` call.

Flows checked against (Graph API v26.0, November 2026):
https://developers.facebook.com/docs/instagram-platform/content-publishing/
https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media
https://developers.facebook.com/docs/instagram-platform/reference/instagram-media/insights
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from aos.adapters.social.meta_common import (
    as_int,
    attempt,
    checked_back,
    comment_on,
    is_video,
    largest_source,
    match,
    node_id,
    one_file,
    unsupported,
)
from aos.adapters.social.meta_facebook import FacebookPage
from aos.adapters.social.meta_graph import DEFAULT_VERSION, MetaGraph
from aos.ports.comment import Commented
from aos.ports.media import Insight, MediaError, Post, Published

__all__ = ["DEFAULT_VERSION", "FacebookPage", "Instagram", "MetaGraph"]

log = logging.getLogger(__name__)

RUPLOAD_HOST = "https://rupload.facebook.com/ig-api-upload"
IMAGE_WAIT_SECONDS = 120
REEL_WAIT_SECONDS = 600
IG_METRICS = ("reach", "likes", "comments", "shares", "saved", "views")
CAROUSEL_MAX = 10


class Instagram:
    """Posts, carousels, reels and stories on the Instagram account linked to the Page."""

    formats = frozenset({"image", "carousel", "reel", "video", "story"})

    def __init__(self, graph: MetaGraph) -> None:
        self._graph = graph

    @property
    def platform(self) -> str:
        return "instagram"

    def publish_image(self, path: Path, caption: str) -> Published:
        return self.publish(Post("image", (path,), caption))

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published:
        """A reel. Instagram has no title; `title` is accepted for the port and ignored."""
        return self.publish(Post("reel", (path,), caption, title))

    def publish(self, post: Post) -> Published:
        sender = {
            "image": self._image,
            "carousel": self._carousel,
            "reel": self._reel,
            "video": self._reel,
            "story": self._story,
        }.get(post.format)
        if sender is None:
            return unsupported(self.platform, post)
        return attempt(self.platform, lambda: sender(post))

    def verify(self, post_id: str) -> Published:
        return checked_back(
            self.platform,
            post_id,
            lambda: self._graph.get(post_id, {"fields": "id,permalink,timestamp"}),
        )

    def comment(self, post_id: str, text: str) -> Commented:
        """A comment on the media. The API cannot pin it: that stays his, in the app."""
        return comment_on(self._graph, post_id, text)

    def find(self, caption: str, since: datetime) -> Published | None:
        """Feed posts only: a story has no caption to recognise it by."""
        listed = self._graph.get(
            f"{self._ig()}/media", {"fields": "id,caption,permalink,timestamp", "limit": "25"}
        )
        return match(self.platform, listed.get("data"), caption, since, "caption")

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

    # --- formats -----------------------------------------------------------

    def _image(self, post: Post) -> Published:
        ig_user = self._ig()  # before staging, so a missing id leaves no clutter
        photo_id, image_url = self._stage_on_page(one_file(post).files[0])
        try:
            container = node_id(
                self._graph.post(
                    f"{ig_user}/media", {"image_url": image_url, "caption": post.caption}
                )
            )
            self._graph.wait_ready(container, IMAGE_WAIT_SECONDS, every=3)
            return self._publish(container)
        finally:
            self._unstage(photo_id)

    def _carousel(self, post: Post) -> Published:
        if not 2 <= len(post.files) <= CAROUSEL_MAX:  # noqa: PLR2004 - Meta's carousel range
            raise MediaError("a carousel needs 2 to 10 images")
        ig_user = self._ig()
        staged: list[str] = []
        try:
            children = []
            for path in post.files:
                photo_id, image_url = self._stage_on_page(path)
                staged.append(photo_id)
                child = node_id(
                    self._graph.post(
                        f"{ig_user}/media", {"image_url": image_url, "is_carousel_item": "true"}
                    )
                )
                self._graph.wait_ready(child, IMAGE_WAIT_SECONDS, every=3)
                children.append(child)
            params = {
                "media_type": "CAROUSEL",
                "children": ",".join(children),
                "caption": post.caption,
            }
            parent = node_id(self._graph.post(f"{ig_user}/media", params))
            self._graph.wait_ready(parent, IMAGE_WAIT_SECONDS, every=3)
            return self._publish(parent)
        finally:
            for photo_id in staged:
                self._unstage(photo_id)

    def _reel(self, post: Post) -> Published:
        params = {
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": post.caption,
            "share_to_feed": "true",
        }
        return self._resumable(params, one_file(post).files[0])

    def _story(self, post: Post) -> Published:
        """1080x1920. `post.link` is kept on our record only: the API has no link sticker."""
        path = one_file(post).files[0]
        if is_video(post):
            return self._resumable({"media_type": "STORIES", "upload_type": "resumable"}, path)
        photo_id, image_url = self._stage_on_page(path)
        try:
            container = node_id(
                self._graph.post(
                    f"{self._ig()}/media", {"media_type": "STORIES", "image_url": image_url}
                )
            )
            self._graph.wait_ready(container, IMAGE_WAIT_SECONDS, every=3)
            return self._publish(container)
        finally:
            self._unstage(photo_id)

    # --- steps -------------------------------------------------------------

    def _resumable(self, params: dict[str, str], path: Path) -> Published:
        created = self._graph.post(f"{self._ig()}/media", params)
        container = node_id(created)
        uri = str(created.get("uri", ""))
        target = (
            uri
            if uri.startswith(RUPLOAD_HOST)
            else f"{RUPLOAD_HOST}/{self._graph.version}/{container}"
        )
        reply = self._graph.upload_bytes(target, path)
        if reply.get("success") is False:
            raise MediaError(f"Instagram refused the upload: {reply.get('message', reply)}")
        self._graph.wait_ready(container, REEL_WAIT_SECONDS, every=10)
        return self._publish(container)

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
        photo_id = node_id(photo)
        images = self._graph.get(photo_id, {"fields": "images"}).get("images")
        best = largest_source(images)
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
        """The one call that makes it public. The link is filled in by `verify`."""
        params = {"creation_id": container}
        media_id = node_id(self._graph.post(f"{self._ig()}/media_publish", params, final=True))
        return Published(True, self.platform, media_id, "")

    def _ig(self) -> str:
        if not self._graph.ig_user_id:
            raise MediaError("no Instagram account id is configured for this Page")
        return self._graph.ig_user_id


def _metric_value(row: dict[str, object]) -> int | None:
    values = row.get("values")
    if isinstance(values, list) and values and isinstance(values[0], dict):
        return as_int(values[0].get("value"))
    total = row.get("total_value")
    if isinstance(total, dict):
        return as_int(total.get("value"))
    return None
