"""Hearing that Windows is closing the console, logging off or shutting down."""

from __future__ import annotations

import ctypes
import logging
import threading
from typing import Any

log = logging.getLogger(__name__)
_kept: list[Any] = []
"""The handler Windows holds: a collected callback would crash the process."""


def watch(stop: threading.Event, clean: threading.Event, wait_s: float) -> None:
    """Treat closing the console, logging off and shutting down as a clean stop.

    Windows sends these to a console process as control events, not as signals, and kills
    it a few seconds later. The handler asks the main thread to stop and waits for the stop
    to finish, so an ordinary shutdown of the PC is not reported as a crash next morning.
    """
    close, logoff, shutdown = 2, 5, 6

    @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)  # type: ignore[attr-defined,untyped-decorator,unused-ignore]
    def handler(event: int) -> int:
        if event not in {close, logoff, shutdown}:
            return 0  # ctrl-c and ctrl-break stay with Python's own handling
        log.info("windows control event %s, shutting down", event)
        stop.set()
        clean.wait(wait_s)
        return 1

    try:
        ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, True)  # type: ignore[attr-defined,unused-ignore]
        _kept.append(handler)
    except Exception:
        log.warning("could not watch for windows shutdown events", exc_info=True)
