"""Whether Higgsfield may be offered: connected, out of credit, or not set up.

Kept in a small JSON file beside the Meta and YouTube health files, with no secrets: whether
the credit ran out, when, and a short fingerprint of the key it ran out on. Once out of credit
no cost card is sent and every video is the free edit, until he says "Higgsfield topped up"
or a different key is stored (which is how he reconnects it).
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

CONNECTED, OUT_OF_CREDIT, NOT_SET_UP = "connected", "out_of_credit", "not_set_up"
SET_UP = (
    "python run.py --set-secret higgsfield_key_id, then "
    "python run.py --set-secret higgsfield_key_secret"
)


class HiggsfieldHealth:
    def __init__(self, state_file: Path, now: Callable[[], datetime]) -> None:
        self._file = state_file
        self._now = now
        self._lock = threading.Lock()

    def status(self, available: bool, key_hint: str) -> str:
        """connected, out_of_credit or not_set_up, for the stored key."""
        if not available:
            return NOT_SET_UP
        return OUT_OF_CREDIT if self.blocked(key_hint) else CONNECTED

    def blocked(self, key_hint: str) -> bool:
        """Out of credit on this very key; a different key starts afresh."""
        state = self._read()
        return bool(state.get("out_of_credit")) and state.get("key_hint", "") == key_hint

    def out_of_credit(self, key_hint: str, message: str = "") -> None:
        log.warning("Higgsfield credit is used up; free edits until it is topped up")
        self._write(
            {
                "out_of_credit": True,
                "since": self._now().isoformat(),
                "key_hint": key_hint,
                "problem": message[:200],
            }
        )

    def topped_up(self) -> None:
        self._write({"out_of_credit": False, "since": self._now().isoformat(), "key_hint": ""})

    def get(self) -> dict[str, Any]:
        return self._read()

    def _read(self) -> dict[str, Any]:
        try:
            body = json.loads(self._file.read_text("utf-8")) if self._file.is_file() else {}
        except (OSError, ValueError):
            return {}
        return body if isinstance(body, dict) else {}

    def _write(self, body: dict[str, Any]) -> None:
        with self._lock:
            try:
                self._file.parent.mkdir(parents=True, exist_ok=True)
                self._file.write_text(json.dumps(body), "utf-8")
            except OSError:
                log.warning("could not keep the Higgsfield health file", exc_info=True)
