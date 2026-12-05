"""Where the owner's conversation with each member is kept."""

from __future__ import annotations

from typing import Protocol

from aos.domain.team.conversation import Message, Summary


class ConversationRepository(Protocol):
    def add(self, message: Message) -> Message:
        """Store one message and return it with its id."""
        ...

    def active(self, member: str, limit: int) -> list[Message]:
        """The newest `limit` messages of the current thread, oldest first."""
        ...

    def page(self, member: str, before: int | None, limit: int) -> tuple[list[Message], bool]:
        """`limit` messages oldest first, and whether older ones exist.

        Without `before` only the current (not archived) thread; with it, every older
        message, archived or not.
        """
        ...

    def last(self, member: str) -> Message | None: ...

    def for_job(self, job_id: str) -> Message | None:
        """The owner's message that started this job, if the job came from a conversation."""
        ...

    def top_id(self, member: str) -> int: ...

    def archive(self, member: str) -> int:
        """Mark the whole current thread archived; nothing is deleted. Returns how many."""
        ...

    def between(self, member: str, after: int, limit: int) -> list[Message]:
        """Current-thread messages with an id above `after`, oldest first."""
        ...

    def summary(self, member: str) -> Summary: ...

    def set_summary(self, summary: Summary) -> None: ...
