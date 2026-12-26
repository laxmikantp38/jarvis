"""A platform that can take a comment on a post it published (the first comment under a reel)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class Commented:
    ok: bool
    comment_id: str = ""
    error: str = ""
    manual: bool = False
    """True when the API cannot do it (missing scope, no endpoint): he does it by hand."""
    uncertain: bool = False
    """The call may have arrived (no answer came back): it is never sent again."""


@runtime_checkable
class Commenter(Protocol):
    def comment(self, post_id: str, text: str) -> Commented: ...
