"""Storage for which employees the owner has switched on or off."""

from __future__ import annotations

from typing import Protocol

from aos.domain.team.workforce import MemberState


class MemberStateRepository(Protocol):
    def all(self) -> list[MemberState]: ...

    def save(self, state: MemberState) -> None:
        """Add it, or replace the row of the same member."""
        ...
