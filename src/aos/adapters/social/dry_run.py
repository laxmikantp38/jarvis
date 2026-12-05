"""A publisher that sends nothing: it records what would have been posted.

Used by tests and by any dry run, so no real account is ever touched by checking the
publishing path.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from aos.ports.media import Insight, Published


@dataclass
class DryRunPublisher:
    platform: str
    sent: list[tuple[str, str, str]] = field(default_factory=list)
    """(kind, file name, caption) of each post that would have gone out."""

    def publish_image(self, path: Path, caption: str) -> Published:
        return self._record("image", path, caption)

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published:
        return self._record("video", path, caption)

    def insights(self, post_id: str) -> Insight:
        return Insight(self.platform, post_id)

    def _record(self, kind: str, path: Path, caption: str) -> Published:
        self.sent.append((kind, path.name, caption))
        post_id = f"dry-{len(self.sent)}"
        return Published(
            ok=True,
            platform=self.platform,
            post_id=post_id,
            url=f"dry-run://{self.platform}/{post_id}",
        )
