"""Each brand's YouTube connection: which channel it is, and whether it still works.

Kept beside the Meta health file, in its own small state file, with no secrets: the channel id
and title, when it was connected and last checked, the scopes Google granted, and the problem
if there is one. Checked in the daily run (refresh works, the channel reads, both scopes are
there) and marked unhealthy at once when an upload's token refresh answers invalid_grant. He is
told on Telegram once per problem per day, with how to reconnect.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

REVOKED = "revoked"
UNHEALTHY = "unhealthy"


@dataclass(frozen=True, slots=True)
class Checked:
    """One check's answer, as the adapter found it. Never a token."""

    ok: bool
    channel_id: str = ""
    channel_title: str = ""
    scopes: tuple[str, ...] = ()
    revoked: bool = False
    problem: str = ""


class YouTubeHealth:
    def __init__(
        self,
        state_file: Path,
        notify: Callable[[str], None],
        now: Callable[[], datetime],
        check: Callable[[str], Checked | None] | None = None,
        reconnect: Callable[[str], str] = lambda brand: "",
    ) -> None:
        """`check(brand)` is None when the brand has no stored token (nothing to check);
        `reconnect(brand)` says where to press Reconnect."""
        self._file = state_file
        self._notify = notify
        self._now = now
        self._check = check
        self._reconnect = reconnect
        self._lock = threading.Lock()

    # --- connecting ------------------------------------------------------------------------

    def connected(self, brand: str, channel_id: str, title: str, scopes: tuple[str, ...]) -> None:
        now = self._now().isoformat()
        entry = {
            "brand": brand,
            "channel_id": channel_id,
            "channel_title": title,
            "connected_at": now,
            "checked_at": now,
            "healthy": True,
            "problem": "",
            "scopes": list(scopes),
        }
        with self._lock:
            state = self._read()
            state.setdefault("channels", {})[brand] = entry
            alerted = state.setdefault("alerted", {})
            for key in [k for k in alerted if k.startswith(f"{brand}:")]:
                del alerted[key]
            self._write(state)

    def disconnected(self, brand: str) -> None:
        with self._lock:
            state = self._read()
            state.setdefault("channels", {}).pop(brand, None)
            self._write(state)

    def get(self, brand: str) -> dict[str, Any] | None:
        found = self._read().get("channels", {}).get(brand)
        return dict(found) if isinstance(found, dict) else None

    def all(self) -> dict[str, dict[str, Any]]:
        channels = self._read().get("channels", {})
        return {k: dict(v) for k, v in channels.items() if isinstance(v, dict)}

    # --- health ----------------------------------------------------------------------------

    def revoked(self, brand: str, message: str) -> None:
        """Google answered invalid_grant for this brand: unhealthy now, and he is told."""
        log.warning("YouTube token for %s was refused (invalid_grant)", brand)
        self._mark(brand, healthy=False, problem=message[:300])
        self._alert(brand, REVOKED, message)

    def run(self) -> list[dict[str, Any]]:
        """The daily check of every connected brand. Never raises."""
        if self._check is None:
            return []
        found: list[dict[str, Any]] = []
        for brand in sorted(self.all()):
            try:
                result = self._check(brand)
            except Exception as failure:  # one channel failing never stops the others
                log.warning("YouTube health check of %s failed", brand, exc_info=True)
                result = Checked(False, problem=f"check failed: {type(failure).__name__}")
            if result is None:
                result = Checked(False, problem="no refresh token is stored")
            self._mark(
                brand,
                healthy=result.ok,
                problem=result.problem,
                channel=(result.channel_id, result.channel_title),
                scopes=result.scopes,
            )
            if result.revoked:
                self._alert(brand, REVOKED, result.problem)
            elif not result.ok:
                self._alert(brand, UNHEALTHY, result.problem)
            entry = self.get(brand)
            if entry is not None:
                found.append(entry)
        return found

    def report(self) -> str:
        held = self.all()
        if not held:
            return "No YouTube channel is connected."
        lines = []
        for brand, entry in sorted(held.items()):
            state = "ok" if entry.get("healthy") else f"NOT ok: {entry.get('problem', '')}"
            lines.append(
                f"YouTube {brand}: {entry.get('channel_title', '-')} "
                f"({entry.get('channel_id', '-')}), {state}"
            )
        return "\n".join(lines)

    # --- state -----------------------------------------------------------------------------

    def _mark(
        self,
        brand: str,
        *,
        healthy: bool,
        problem: str,
        channel: tuple[str, str] = ("", ""),
        scopes: tuple[str, ...] = (),
    ) -> None:
        with self._lock:
            state = self._read()
            entry = state.setdefault("channels", {}).setdefault(brand, {"brand": brand})
            entry.update(
                {"healthy": healthy, "problem": problem, "checked_at": self._now().isoformat()}
            )
            if channel[0]:
                entry.update({"channel_id": channel[0], "channel_title": channel[1]})
            if scopes:
                entry["scopes"] = list(scopes)
            self._write(state)

    def _alert(self, brand: str, code: str, problem: str) -> None:
        day = self._now().date().isoformat()
        with self._lock:
            state = self._read()
            sent = state.setdefault("alerted", {})
            if sent.get(f"{brand}:{code}") == day:
                return
            sent[f"{brand}:{code}"] = day
            self._write(state)
        why = (
            "Google refused the stored token: access was revoked, or it expired after 7 days "
            "because the Google app is still in Testing."
            if code == REVOKED
            else problem
        )
        where = self._reconnect(brand)
        try:
            self._notify(
                f"YouTube for {brand} needs attention: {why}\n"
                f"Uploads to it will fail until it is reconnected. {where}".strip()
            )
        except Exception:
            log.warning("could not send the YouTube health alert", exc_info=True)

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, state: dict[str, Any]) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        temp.replace(self._file)
