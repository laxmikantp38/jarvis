"""Telling the owner when the service starts, comes back after a crash, and stops.

A crash cannot report itself, so it is found by the next start: a run marker file is written
when the service starts and removed only by a clean stop. If it is still there at the next
start, the last run ended without a clean stop, and the heartbeat says roughly when.
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from aos.domain.scheduling.trigger import NotificationClass
from aos.ports.notification import NotificationRequest, Notifier

log = logging.getLogger(__name__)

STOP_MESSAGE_WAIT = 2.0
"""Seconds a goodbye may take; past that the service goes down without it."""


class RunMarker:
    def __init__(self, path: Path, now: Callable[[], datetime]) -> None:
        self._path = path
        self._now = now

    def unclean_since(self) -> datetime | None:
        """When the last run began, if it never stopped cleanly; None after a clean stop."""
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return self._now()  # a marker we cannot read is still a marker: it was not removed
        started = raw.get("started") if isinstance(raw, dict) else None
        with contextlib.suppress(TypeError, ValueError):
            return datetime.fromisoformat(str(started))
        return self._now()

    def mark_running(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps({"started": self._now().isoformat()}), encoding="utf-8"
            )
        except OSError:
            log.warning("could not write the run marker %s", self._path, exc_info=True)

    def mark_clean(self) -> None:
        with contextlib.suppress(OSError):
            self._path.unlink()


class Lifecycle:
    def __init__(  # noqa: PLR0913 - the things it says and where, all injected
        self,
        *,
        marker: RunMarker,
        notifier: Notifier,
        announce: Callable[[str, dict[str, object]], None],
        name: str,
        version: str,
        zone: ZoneInfo,
        now: Callable[[], datetime],
        last_beat: Callable[[], datetime | None],
        resumed: Callable[[], int],
        closed: Callable[[], tuple[int, int]] = lambda: (0, 0),
        started_data: dict[str, object] | None = None,
        boot_time: Callable[[], datetime | None] = lambda: None,
    ) -> None:
        self._marker = marker
        self._notifier = notifier
        self._announce = announce
        self._name = name
        self._version = version
        self._zone = zone
        self._now = now
        self._last_beat = last_beat
        self._resumed = resumed
        self._closed = closed
        self._started_data = started_data or {}
        self._boot_time = boot_time

    def on_start(self, *, send: bool = True) -> str:
        """Say it started; say so too if the last run was cut short. Returns that text.

        `send` False (a standby computer): the app still hears it, the phone does not."""
        stopped = self._marker.unclean_since()
        beat = self._last_beat()
        # The newest sign of life is when it really stopped; the marker only says when it began.
        if stopped is not None and beat is not None and beat > stopped:
            stopped = beat
        self._marker.mark_running()
        started = f"{self._name} started (v{self._version})"
        closing = self._closing_note()
        alone = stopped is None and not closing  # else the one message below says it all
        self._say("started", started, "system.started", send=send and alone)
        if stopped is None:
            if closing:
                self._say("recovered", closing, "system.health_changed", send=send)
            return closing
        count = self._resumed()
        when = stopped.astimezone(self._zone).strftime("%a %d %b, %H:%M")
        some = f"{count} job{'s' if count != 1 else ''} continued."
        jobs = some if count else "No jobs to continue."
        booted = self._boot_time()
        if booted is not None and booted > stopped:
            # The computer itself was off since then (a shutdown that could not say goodbye).
            said = f"I am on again. The computer was off since {when}. {jobs}"
        else:
            said = f"I am on again. I stopped unexpectedly at {when}. {jobs}"
        said = f"{said} {closing}" if closing else said
        self._say("recovered", said, "system.health_changed", send=send)
        return said

    def _closing_note(self) -> str:
        """One line about jobs a restart closed instead of re-running; empty when none."""
        waiting, stale = self._closed()
        parts: list[str] = []
        if waiting:
            parts.append(
                f"{waiting} job{'s were' if waiting != 1 else ' was'} waiting for your OK "
                "when I restarted; I closed them. Ask again if you still need them."
            )
        if stale:
            parts.append(
                f"{stale} old job{'s were' if stale != 1 else ' was'} cut short by the "
                "restart and too old to retry; I closed them."
            )
        return " ".join(parts)

    def on_clean_stop(self, *, send: bool = True) -> None:
        """Say goodbye only if it can be sent within two seconds, then remove the marker."""
        if not send:
            self._marker.mark_clean()
            return
        worker = threading.Thread(target=self._say_stopped, name="stopped-message", daemon=True)
        worker.start()
        worker.join(STOP_MESSAGE_WAIT)
        if worker.is_alive():
            log.info("the stop message could not be sent in time; going down without it")
        self._marker.mark_clean()

    def _say_stopped(self) -> None:
        self._say("stopped", f"{self._name} stopped.", None)

    def _say(self, kind: str, text: str, event: str | None, *, send: bool = True) -> None:
        """To the phone through the notifier and policy, and into the app as an event."""
        now = self._now()
        try:
            if send:
                self._notifier.submit(
                    NotificationRequest(
                        dedupe_key=f"lifecycle:{kind}:{now.isoformat()}",
                        title="",
                        body=text,
                        notification_class=NotificationClass.IMPORTANT,
                        due_at=now,
                    )
                )
        except Exception:
            log.warning("could not send the %s message", kind, exc_info=True)
        if event is not None:
            extra = self._started_data if kind == "started" else {}
            self._announce(event, {**extra, "kind": kind, "message": text})
