"""The global pause switch, kept in a small file so it survives a restart.

A file rather than a database row: the switch must be readable before anything else is up,
and it needs no schema change. Read once at start and held in memory; every change is
written through to the file at once, so a crash right after a pause still finds it paused.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PauseState:
    paused: bool = False
    pause_alarms: bool = False
    """When set, alarms are held back too; otherwise they still fire during a pause."""
    since: datetime | None = None
    """When the switch went off: the start of the window the report on turning on covers."""
    skipped: tuple[tuple[str, str], ...] = ()
    """The scheduled firings that came due while off, as (trigger key, name), for that report."""

    @property
    def skipped_names(self) -> tuple[str, ...]:
        return tuple(name for _key, name in self.skipped)


class SystemState:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._state = self._load()

    @property
    def state(self) -> PauseState:
        return self._state

    @property
    def paused(self) -> bool:
        return self._state.paused

    def may_fire(self, *, alarm: bool) -> bool:
        """Whether a scheduled firing may go out: all when running, only alarms in a pause."""
        state = self._state
        if not state.paused:
            return True
        return alarm and not state.pause_alarms

    def note_skipped(self, key: str, name: str) -> None:
        """A scheduled firing held back by the switch; kept once, for the report on turning on."""
        with self._lock:
            state = self._state
            if not state.paused or any(seen == key for seen, _name in state.skipped):
                return
            self._state = PauseState(
                paused=True,
                pause_alarms=state.pause_alarms,
                since=state.since,
                skipped=(*state.skipped, (key, name)),
            )
            self._save(self._state)

    def pause(self, now: datetime, *, pause_alarms: bool = False) -> PauseState:
        with self._lock:
            held = self._state.paused
            since = self._state.since if held and self._state.since else now
            # A pause already holding alarms keeps holding them unless it is resumed.
            both = pause_alarms or (held and self._state.pause_alarms)
            skipped = self._state.skipped if held else ()
            self._state = PauseState(paused=True, pause_alarms=both, since=since, skipped=skipped)
            self._save(self._state)
            return self._state

    def resume(self) -> PauseState:
        """Back to running. Returns the state it was in, so the caller knows since when."""
        with self._lock:
            before = self._state
            self._state = PauseState()
            self._save(self._state)
            return before

    # --- the file ------------------------------------------------------------

    def _load(self) -> PauseState:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            since = raw.get("since")
            return PauseState(
                paused=bool(raw.get("paused")),
                pause_alarms=bool(raw.get("pause_alarms")),
                since=datetime.fromisoformat(since) if since else None,
                skipped=tuple((str(key), str(name)) for key, name in raw.get("skipped") or ()),
            )
        except FileNotFoundError:
            return PauseState()
        except (OSError, ValueError, TypeError, AttributeError):
            log.warning("could not read %s; starting unpaused", self._path, exc_info=True)
            return PauseState()

    def _save(self, state: PauseState) -> None:
        body = {
            "paused": state.paused,
            "pause_alarms": state.pause_alarms,
            "since": state.since.isoformat() if state.since else None,
            "skipped": [list(pair) for pair in state.skipped],
        }
        temporary = self._path.with_name(self._path.name + ".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with temporary.open("w", encoding="utf-8") as handle:
                handle.write(json.dumps(body))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self._path)
        except OSError:
            # Still paused in memory for this run; say so loudly, a restart would lose it.
            log.error("could not save the pause state to %s", self._path, exc_info=True)
            with contextlib.suppress(OSError):
                temporary.unlink()
