"""Where the owner's ratings of replies are kept."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from aos.domain.team.feedback import Feedback


class FeedbackRepository(Protocol):
    def add(self, feedback: Feedback) -> Feedback:
        """Store one rating and return it with its id."""
        ...

    def get(self, feedback_id: int) -> Feedback | None: ...

    def find(self, *, job_id: str = "", message_id: int | None = None) -> Feedback | None:
        """The newest rating of this reply: the same stored message, or the same job."""
        ...

    def update(self, feedback: Feedback) -> Feedback:
        """Replace the rating, reason and time of the row with this id."""
        ...

    def since(self, start: datetime) -> list[Feedback]:
        """Every rating made at or after `start`, newest first."""
        ...
