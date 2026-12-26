"""The studio's one error type, in its own module so the studio and the publishing service
can both raise it without importing each other."""

from __future__ import annotations


class StudioError(RuntimeError):
    """Said to the agent as the reason a step failed."""
