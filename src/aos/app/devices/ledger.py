"""Which work this computer has already begun, kept on disk so a restart never does it twice.

The id is written down before anything runs. Work found begun but not finished at a start is
reported as unverified: nobody knows how far it got, so it is never tried again.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aos.app.computer.result import UNVERIFIED
from aos.app.devices.book import write_whole
from aos.app.devices.work import MAX_EXPIRY_S, Answer, Work

log = logging.getLogger(__name__)

FILE = "devices-done.json"
KEEP_S = 86_400.0
KEEP = 200
INTERRUPTED = Answer(UNVERIFIED, "it stopped before it could say whether that was done")


class Ledger:
    def __init__(self, path: Path, now: Callable[[], float]) -> None:
        self._path, self._now = path, now
        self._lock = threading.Lock()
        self._rows: dict[str, dict[str, Any]] = {}
        self._floor = 0.0
        """Work issued before this is refused: set when the file was lost or damaged."""
        self._load()

    def begin(self, work: Work, hub: str) -> bool:
        """True once per id, and only when that has reached the disk."""
        with self._lock:
            if work.id in self._rows or work.issued < self._floor:
                return False
            self._prune()
            self._rows[work.id] = {
                "at": self._now(),
                "hub": hub,
                "tool": work.tool,
                "answer": None,
                "told": False,
            }
            try:
                self._save()
            except OSError:
                log.warning("could not note work %s, so it is not run", work.id, exc_info=True)
                return False
            return True

    def finish(self, ident: str, answer: Answer) -> None:
        self._change(ident, answer=answer.as_json())

    def told(self, ident: str) -> None:
        self._change(ident, told=True)

    def untold(self, hub: str) -> list[tuple[str, Answer]]:
        """Results `hub` has not been given yet."""
        with self._lock:
            return [
                (ident, Answer(**row["answer"]))
                for ident, row in self._rows.items()
                if row["hub"] == hub and not row["told"] and row["answer"]
            ]

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = list(self._rows.values())[-limit:][::-1]
        return [
            {"at": r["at"], "hub": r["hub"], "tool": r["tool"], **(r["answer"] or {})} for r in rows
        ]

    def _change(self, ident: str, **values: Any) -> None:
        with self._lock:
            row = self._rows.get(ident)
            if row is None:
                return
            row.update(values)
            try:
                self._save()
            except OSError:  # it stays "begun" on disk, which a restart reports as unverified
                log.warning("could not note the result of work %s", ident, exc_info=True)

    def _prune(self) -> None:
        old = self._now() - KEEP_S
        kept = [(i, r) for i, r in self._rows.items() if r["at"] >= old][-KEEP:]
        dropped = [r["at"] for i, r in self._rows.items() if i not in dict(kept)]
        if dropped:  # an id no longer remembered must also be too old to be accepted
            self._floor = max(self._floor, min(max(dropped), self._now() - MAX_EXPIRY_S))
        self._rows = dict(kept)

    def _save(self) -> None:
        write_whole(self._path, json.dumps(self._rows))

    def _load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            for ident, row in raw.items():
                answer = row["answer"] or INTERRUPTED.as_json()
                self._rows[ident] = {
                    "at": float(row["at"]),
                    "hub": str(row["hub"]),
                    "tool": str(row["tool"]),
                    "answer": Answer(**answer).as_json(),
                    "told": row["told"] is True,
                }
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            log.warning("could not read %s; older work is refused", self._path, exc_info=True)
            self._rows, self._floor = {}, self._now()
