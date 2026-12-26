"""Hearing that the computer is shutting down: it arrives as SIGTERM, already handled."""

from __future__ import annotations

import threading


def watch(stop: threading.Event, clean: threading.Event, wait_s: float) -> None:
    del stop, clean, wait_s
