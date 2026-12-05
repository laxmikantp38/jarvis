"""Whether the owner is at this PC, from Windows' last keyboard or mouse input.

Used only to show him in the office: at his desk while he is active, on a coffee break after a
few idle minutes, away after longer. Nothing is recorded; the reading is taken when asked.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from dataclasses import dataclass

DESK_SECONDS = 120.0
BREAK_SECONDS = 900.0


@dataclass(frozen=True, slots=True)
class Presence:
    state: str
    """desk, break, away, or unknown when the system cannot say."""
    idle_seconds: float | None

    def as_json(self) -> dict[str, object]:
        return {"state": self.state, "idle_seconds": self.idle_seconds}


def windows_idle_seconds() -> float | None:
    """Seconds since the last input in this Windows session, or None off Windows or on failure."""
    if sys.platform != "win32":
        return None

    class _LastInput(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = _LastInput()
    info.cbSize = ctypes.sizeof(_LastInput)
    windll = getattr(ctypes, "windll", None)
    if windll is None or not windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    now = int(windll.kernel32.GetTickCount()) & 0xFFFFFFFF
    last = int(info.dwTime)
    return float((now - last) & 0xFFFFFFFF) / 1000.0


def presence(read: Callable[[], float | None] = windows_idle_seconds) -> Presence:
    idle = read()
    if idle is None:
        return Presence("unknown", None)
    if idle < DESK_SECONDS:
        return Presence("desk", round(idle, 1))
    if idle < BREAK_SECONDS:
        return Presence("break", round(idle, 1))
    return Presence("away", round(idle, 1))
