"""Emergency stop, from a talk or from do not disturb: silence, then the system switched off."""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING

from aos.voice_app import activity as mark
from aos.voice_app import computer_tools
from aos.voice_app.look import State
from aos.voice_app.tools import ServiceDown

if TYPE_CHECKING:
    from aos.voice_app.engine import Parts

COMPUTER_STOP_S = 2.0
"""The longest an emergency stop waits on the computer tools before switching off."""


async def switch_off(parts: Parts) -> None:
    """The voice is silenced, music and a browser call are stopped, the whole system goes off."""
    parts.audio.clear()
    parts.activity.note(mark.EXIT, "Emergency stop")
    with contextlib.suppress(Exception):  # never waited for long, never in the way of "off"
        await asyncio.wait_for(computer_tools.stop(parts.tools.api), COMPUTER_STOP_S)
    try:
        await asyncio.to_thread(parts.tools.api.power_off)
    except (ServiceDown, OSError, ValueError) as failure:
        parts.activity.note(mark.WARN, f"Could not switch off: {failure}")
        return
    parts.view.power("off")
    parts.view.show(State.OFF)
