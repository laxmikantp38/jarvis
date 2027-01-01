"""The team's own round: scheduled posts, the morning run, automations, reports, the inbox.

It has a loop of its own, apart from the alarms, reminders and heartbeat, so nothing the team
does can hold those up. While the owner is talking no round starts, and one that is under way
waits between two pieces (`workhold`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from functools import partial
from typing import TYPE_CHECKING

from aos.common.workhold import HOLD

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

WHO = "scheduled work"


def team_round(runtime: Runtime, now: datetime, *, active: bool) -> None:
    """On standby nothing fires or goes out; switched off, only what holds its own fires looks."""
    if not active or HOLD.shut:
        return
    paused = runtime.system.state.state.paused
    with HOLD.working(WHO):
        for what, piece in _pieces(runtime, now, paused=paused):
            HOLD.rest()
            try:
                piece()
            except Exception:  # one failed piece never stops the others or the loop
                log.exception("%s failed", what)


def _pieces(
    runtime: Runtime, now: datetime, *, paused: bool
) -> list[tuple[str, Callable[[], object]]]:
    pieces: list[tuple[str, Callable[[], object]]] = []
    if not paused:
        pieces.append(("the footage watch", lambda: runtime.footage_watch.run_if_due(now)))
    pieces.append(("marketing autopilot", lambda: runtime.autopilot.run_if_due(now)))
    lead = getattr(runtime, "lead", None)
    if lead is not None and not paused:  # the day's reels: a cheap check, a job only if short
        pieces.append(("reels catch-up", lambda: lead.catchup.run_if_due(now)))
    posts = getattr(runtime, "posts", None)
    if posts is not None and not paused:
        pieces.append(("scheduled posts", lambda: posts.schedule.tick(now)))
        # an approval he granted whose job is gone is still carried out
        pieces.append(("granted publish sweep", lambda: posts.sweep.tick(now)))
        chiku = getattr(posts, "chiku", None)
        if chiku is not None:  # Chiku bridge jobs -> studio assets -> approval card
            pieces.append(("the reel inbox", lambda: chiku.tick(now)))
    automations = getattr(runtime, "automations", None)
    if automations is not None:  # holds its own fires while switched off
        pieces.append(("automations", lambda: automations.tick(now)))
    growth = getattr(runtime, "growth", None)
    if growth is not None:  # Zara's morning and Monday reports; a cheap check
        pieces.append(("growth reports", lambda: growth.run_if_due(now)))
    for shop in getattr(growth, "shops", ()):  # a small request every five minutes, paused or not
        pieces.append((f"the watch on {shop.host}", partial(shop.run_if_due, now)))
    learning = getattr(growth, "learning", None)
    if learning is not None and not paused:  # free time: one short study, when nobody has work
        pieces.append(("learning", lambda: learning.run_if_due(now)))
    return pieces
