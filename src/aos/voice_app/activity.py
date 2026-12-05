"""A plain, human-readable activity log: one short tagged line per step.

Each line goes to the console (when there is one), to the log file of the app's logger and
to anyone listening, which keeps the newest 200. Every line is
masked for registered secrets before it goes anywhere.
"""

from __future__ import annotations

import logging
import sys
import threading
from collections import deque
from collections.abc import Callable

from aos.common.logging_setup import redact

log = logging.getLogger("aos.voice_app")

TAG = "[VOICE]"
KEEP = 200

CONNECTING = "🔌"
CONNECTED = "✅"
MIC = "🎤"
SPEAKER = "🔊"
WAKE = "👂"
CLAP = "👏"
CALL = "📞"
RESULT = "📥"
RECONNECT = "🔄"
IDLE = "💤"
MUTED = "🔇"
EXIT = "⏻"
WARN = "⚠️"
TALK = "💬"
POWER = "🔌"
VOICE = "🗣️"

Listener = Callable[[str], None]


class Activity:
    def __init__(self, console: bool = True) -> None:
        self._console = console
        self._lines: deque[str] = deque(maxlen=KEEP)
        self._listeners: list[Listener] = []
        self._lock = threading.Lock()

    def note(self, mark: str, text: str) -> str:
        line = redact(f"{TAG} {mark} {text}")
        with self._lock:
            self._lines.append(line)
            listeners = list(self._listeners)
        log.info("%s", line)
        if self._console:
            _print(line)
        for listener in listeners:
            listener(line)
        return line

    def lines(self) -> list[str]:
        with self._lock:
            return list(self._lines)

    def listen(self, listener: Listener) -> None:
        with self._lock:
            self._listeners.append(listener)


def _print(line: str) -> None:
    """Console output that never fails: no console at all, or one that cannot show emoji."""
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(line + "\n")
        stream.flush()
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "ascii"
        stream.write(line.encode(encoding, "replace").decode(encoding) + "\n")
    except (OSError, ValueError):
        return


def short(text: str, limit: int = 80) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"
