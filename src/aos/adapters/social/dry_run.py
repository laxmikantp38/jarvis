"""A publisher that sends nothing: it records what would have been posted.

Used in test mode (the default for every brand) and by the tests, so the whole publishing
flow - approval, idempotency, verify, records - runs without any real account being
touched. Its ids start with TEST and its links are `test://`, so a test result can never
be mistaken for a live post.

`fail_with` makes it refuse every post with that reason, for trying a partial failure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from aos.ports.comment import Commented
from aos.ports.media import FORMATS, Insight, Post, Published

TEST_SCHEME = "test://"


@dataclass
class DryRunPublisher:
    platform: str
    sent: list[tuple[str, str, str]] = field(default_factory=list)
    """(kind, file name, caption) of each post that would have gone out."""
    comments: list[tuple[str, str]] = field(default_factory=list)
    """(post id, text) of each comment that would have gone out."""
    fail_with: str = ""
    is_test: bool = True
    """Read by the publishing service: test mode will only ever call a publisher with this."""
    formats: frozenset[str] = frozenset(FORMATS)

    def publish_image(self, path: Path, caption: str) -> Published:
        return self.publish(Post("image", (path,), caption))

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published:
        return self.publish(Post("video", (path,), caption, title))

    def publish(self, post: Post) -> Published:
        if self.fail_with:
            return Published(False, self.platform, error=self.fail_with, test=True)
        name = post.files[0].name if post.files else ""
        self.sent.append((post.format, name, post.caption))
        post_id = f"TEST-{len(self.sent)}"
        return Published(True, self.platform, post_id, self._url(post_id), test=True)

    def comment(self, post_id: str, text: str) -> Commented:
        self.comments.append((post_id, text))
        return Commented(True, f"TEST-COMMENT-{len(self.comments)}")

    def verify(self, post_id: str) -> Published:
        made = post_id.startswith("TEST-") and post_id[5:].isdigit()
        if made and int(post_id[5:]) <= len(self.sent):
            return Published(True, self.platform, post_id, self._url(post_id), test=True)
        return Published(False, self.platform, post_id, error="no such test post", test=True)

    def find(self, caption: str, since: datetime) -> Published | None:
        for index, (_, _, said) in enumerate(self.sent, start=1):
            if " ".join(said.split()) == " ".join(caption.split()):
                post_id = f"TEST-{index}"
                return Published(True, self.platform, post_id, self._url(post_id), test=True)
        return None

    def insights(self, post_id: str) -> Insight:
        return Insight(self.platform, post_id)

    def _url(self, post_id: str) -> str:
        return f"{TEST_SCHEME}{self.platform}/{post_id}"
