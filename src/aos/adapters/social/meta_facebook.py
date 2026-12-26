"""The Facebook Page itself: photos, albums, videos, reels, text/link posts and stories.

Every call that makes something public is sent with `final=True`, so it is never repeated
after a timeout (see meta_graph). A post is reported with the id the platform gave it; the
publishing service then fetches it back with `verify` before calling it published.

Flows (Graph API v26.0):
https://developers.facebook.com/docs/pages-api/posts
https://developers.facebook.com/docs/video-api/guides/reels-publishing
https://developers.facebook.com/docs/page-stories-api
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from aos.adapters.social.meta_common import (
    as_int,
    attempt,
    checked_back,
    comment_on,
    first_line,
    is_video,
    match,
    node_id,
    one_file,
    unsupported,
)
from aos.adapters.social.meta_graph import VIDEO_HOST, MetaGraph
from aos.ports.comment import Commented
from aos.ports.media import Insight, MediaError, Post, Published

log = logging.getLogger(__name__)

VIDEO_RUPLOAD = "https://rupload.facebook.com/video-upload"
ALBUM_MAX = 10
RECENT = "25"
REEL_READY_SECONDS = 120.0  # Facebook processes a new reel this long, at most, before it reads back
REEL_POLL_SECONDS = 10.0


class FacebookPage:
    """Posts to the Facebook Page itself."""

    formats = frozenset({"image", "carousel", "video", "reel", "text", "story"})

    def __init__(self, graph: MetaGraph) -> None:
        self._graph = graph

    @property
    def platform(self) -> str:
        return "facebook"

    def publish_image(self, path: Path, caption: str) -> Published:
        return self.publish(Post("image", (path,), caption))

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published:
        return self.publish(Post("video", (path,), caption, title))

    def publish(self, post: Post) -> Published:
        sender = {
            "image": self._photo,
            "carousel": self._album,
            "video": self._video,
            "reel": self._reel,
            "text": self._text,
            "story": self._story,
        }.get(post.format)
        if sender is None:
            return unsupported(self.platform, post)
        return attempt(self.platform, lambda: sender(post))

    def comment(self, post_id: str, text: str) -> Commented:
        """A comment on the post or video. The API cannot pin it: that stays his, in the app."""
        return comment_on(self._graph, post_id, text)

    def verify(self, post_id: str) -> Published:
        found = checked_back(
            self.platform, post_id, lambda: self._graph.get(post_id, {"fields": "id,permalink_url"})
        )
        if found.ok or not found.uncertain:
            return found
        # Some nodes (stories) have no permalink_url; asking for it alone is the error.
        return checked_back(
            self.platform, post_id, lambda: self._graph.get(post_id, {"fields": "id"})
        )

    def find(self, caption: str, since: datetime) -> Published | None:
        page = self._graph.page_id
        posts = self._graph.get(
            f"{page}/published_posts",
            {"fields": "id,message,permalink_url,created_time", "limit": RECENT},
        )
        found = match(self.platform, posts.get("data"), caption, since, "message")
        if found is not None:
            return found
        videos = self._graph.get(
            f"{page}/videos",
            {"fields": "id,description,permalink_url,created_time", "limit": RECENT},
        )
        return match(self.platform, videos.get("data"), caption, since, "description")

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
            return Insight(self.platform, post_id, _counts(data))
        return Insight(self.platform, post_id, {})

    # --- formats -----------------------------------------------------------

    def _photo(self, post: Post) -> Published:
        path = one_file(post).files[0]
        data = self._graph.post_file(
            f"{self._graph.page_id}/photos", {"message": post.caption}, path, final=True
        )
        post_id = str(data.get("post_id") or node_id(data))
        return self._made(post_id, f"https://www.facebook.com/{post_id}")

    def _album(self, post: Post) -> Published:
        if not 2 <= len(post.files) <= ALBUM_MAX:  # noqa: PLR2004 - Meta's carousel range
            raise MediaError("a carousel needs 2 to 10 images")
        photos = [self._unpublished_photo(path) for path in post.files]
        params = {"message": post.caption}
        for index, photo in enumerate(photos):
            params[f"attached_media[{index}]"] = json.dumps({"media_fbid": photo})
        post_id = node_id(self._graph.post(f"{self._graph.page_id}/feed", params, final=True))
        return self._made(post_id, f"https://www.facebook.com/{post_id}")

    def _video(self, post: Post) -> Published:
        path = one_file(post).files[0]
        fields = {"description": post.caption, "title": post.title or first_line(post.caption)}
        data = self._graph.post_file(
            f"{self._graph.page_id}/videos", fields, path, host=VIDEO_HOST, final=True
        )
        video_id = node_id(data)
        return self._made(
            video_id, f"https://www.facebook.com/{self._graph.page_id}/videos/{video_id}"
        )

    def _reel(self, post: Post) -> Published:
        node = f"{self._graph.page_id}/video_reels"
        video_id = self._upload_video(node, one_file(post).files[0])
        params = {
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": post.caption,
        }
        self._finished(self._graph.post(node, params, final=True))
        self._readable(video_id)
        return self._made(video_id, f"https://www.facebook.com/reel/{video_id}")

    def _readable(self, video_id: str) -> None:
        """Wait while Facebook processes a new reel: until then it says the id does not exist."""
        graph = self._graph
        deadline = graph.clock() + REEL_READY_SECONDS
        while True:
            try:
                graph.get(video_id, {"fields": "id"})
            except MediaError:
                if graph.clock() >= deadline:
                    return  # the read-back will say so; reconcile settles it later
                graph.sleep(REEL_POLL_SECONDS)
            else:
                return

    def _text(self, post: Post) -> Published:
        params = {"message": post.caption}
        if post.link:
            params["link"] = post.link
        post_id = node_id(self._graph.post(f"{self._graph.page_id}/feed", params, final=True))
        return self._made(post_id, f"https://www.facebook.com/{post_id}")

    def _story(self, post: Post) -> Published:
        """A Page story; `post.link` stays on our record only, the API has no link sticker."""
        page = self._graph.page_id
        if is_video(one_file(post)):
            node = f"{page}/video_stories"
            video_id = self._upload_video(node, post.files[0])
            done = self._graph.post(
                node, {"upload_phase": "finish", "video_id": video_id}, final=True
            )
            self._finished(done)
            return self._made(str(done.get("post_id") or video_id), "")
        photo = self._unpublished_photo(post.files[0])
        done = self._graph.post(f"{page}/photo_stories", {"photo_id": photo}, final=True)
        self._finished(done)
        return self._made(str(done.get("post_id") or photo), "")

    # --- steps -------------------------------------------------------------

    def _unpublished_photo(self, path: Path) -> str:
        return node_id(
            self._graph.post_file(f"{self._graph.page_id}/photos", {"published": "false"}, path)
        )

    def _upload_video(self, node: str, path: Path) -> str:
        """start, then the bytes; the caller sends `finish`, the call that makes it public."""
        started = self._graph.post(node, {"upload_phase": "start"})
        video_id = str(started.get("video_id") or "")
        if not video_id:
            raise MediaError(f"Facebook did not open an upload: {started}")
        url = str(started.get("upload_url") or f"{VIDEO_RUPLOAD}/{self._graph.version}/{video_id}")
        self._graph.upload_bytes(url, path)
        return video_id

    def _finished(self, data: dict[str, object]) -> None:
        if data.get("success") is False:
            raise MediaError(f"Facebook did not finish the post: {data}")

    def _made(self, post_id: str, url: str) -> Published:
        return Published(True, self.platform, post_id, url)


def _counts(data: dict[str, object]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in ("reactions", "comments"):
        edge = data.get(name)
        summary = edge.get("summary") if isinstance(edge, dict) else None
        value = as_int(summary.get("total_count")) if isinstance(summary, dict) else None
        if value is not None:
            counts[name] = value
    shares = data.get("shares")
    if isinstance(shares, dict) and (value := as_int(shares.get("count"))) is not None:
        counts["shares"] = value
    return counts
