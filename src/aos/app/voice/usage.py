"""Characters spoken per engine, so the owner can see how much of a paid voice is being used."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

KEEP_DAYS = 31


class UsageCounter:
    def __init__(self, file: Path, today: Callable[[], str]) -> None:
        self._file = file
        self._today = today
        self._lock = threading.Lock()

    @staticmethod
    def day_of(moment: datetime) -> str:
        return moment.date().isoformat()

    def add(self, engine: str, characters: int) -> None:
        with self._lock:
            body = self._read()
            row: dict[str, Any] = body.setdefault(engine, {"total": 0, "calls": 0, "days": {}})
            row["total"] += characters
            row["calls"] += 1
            days: dict[str, int] = row["days"]
            days[self._today()] = days.get(self._today(), 0) + characters
            for old in sorted(days)[:-KEEP_DAYS]:
                del days[old]
            try:
                self._file.parent.mkdir(parents=True, exist_ok=True)
                self._file.write_text(json.dumps(body), "utf-8")
            except OSError:
                log.warning("could not keep the voice usage on disk", exc_info=True)

    def snapshot(self) -> dict[str, dict[str, Any]]:
        """engine -> {today, total, calls} of characters."""
        with self._lock:
            body = self._read()
        day = self._today()
        return {
            engine: {"today": row["days"].get(day, 0), "total": row["total"], "calls": row["calls"]}
            for engine, row in body.items()
        }

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            body = json.loads(self._file.read_text("utf-8"))
            return body if isinstance(body, dict) else {}
        except (OSError, ValueError):
            return {}
