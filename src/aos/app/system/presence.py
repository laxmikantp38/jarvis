"""Whether the owner is at this PC, from the computer's last keyboard or mouse input.

Used only to show him in the office: at his desk while he is active, on a coffee break after a
few idle minutes, away after longer. Nothing is recorded; the reading is taken when asked.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from aos.platforms import part

DESK_SECONDS = 120.0
BREAK_SECONDS = 900.0


@dataclass(frozen=True, slots=True)
class Presence:
    state: str
    """desk, break, away, or unknown when the system cannot say."""
    idle_seconds: float | None

    def as_json(self) -> dict[str, object]:
        return {"state": self.state, "idle_seconds": self.idle_seconds}


def idle_seconds() -> float | None:
    """Seconds since the last input on this computer, or None when it cannot say."""
    idle: float | None = part("machine").idle_seconds()
    return idle


def presence(read: Callable[[], float | None] = idle_seconds) -> Presence:
    idle = read()
    if idle is None:
        return Presence("unknown", None)
    if idle < DESK_SECONDS:
        return Presence("desk", round(idle, 1))
    if idle < BREAK_SECONDS:
        return Presence("break", round(idle, 1))
    return Presence("away", round(idle, 1))
