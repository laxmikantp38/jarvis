"""One conversation's turn so far, and the reasons a connection is left early."""

from __future__ import annotations

from dataclasses import dataclass, field

from aos.voice_app.wake import Wake


class Reconnect(Exception):
    """The server asked us to move (go-away) or the watchdog found a dead session."""


class Quiet(Exception):
    """The server asked us to move while the owner had gone quiet: close, do not reconnect."""


class Switch(Exception):
    """The owner said another member's wake name mid-conversation."""

    def __init__(self, wake: Wake) -> None:
        super().__init__(wake.member)
        self.wake = wake


@dataclass
class Turn:
    """What has been heard and said in the turn so far, shown when it completes."""

    heard: list[str] = field(default_factory=list)
    said: list[str] = field(default_factory=list)
    woke: bool = False
    """The owner's words this turn started with a wake name (handled once per turn)."""
    started: float | None = None
    """When words were first heard this turn."""
