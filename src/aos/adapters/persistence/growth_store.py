"""The `GrowthStore` port over plain files under data/<env>/growth/<workspace>/.

reports/<kind>-latest.json  the newest daily and weekly report (older ones: reports/<kind>-<date>.json)
recommendations.json        every recommendation with its status
ledger.jsonl                the budget ledger, appended to, never rewritten
runs.json                   the day each scheduled report last ran, so a restart never doubles it
A small file set rather than tables: a few records a day, read by one page.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from aos.domain.growth.budget import Entry
from aos.domain.growth.recommendation import Recommendation

KEEP_REPORTS = 60


class FileGrowthStore:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._lock = threading.RLock()

    def save_report(self, kind: str, report: dict[str, Any]) -> str:
        folder = self._root / "reports"
        day = str(report.get("generated_at", ""))[:10] or "undated"
        with self._lock:
            folder.mkdir(parents=True, exist_ok=True)
            for name in (f"{kind}-{day}.json", f"{kind}-latest.json"):
                self._write(folder / name, report)
            old = sorted(p for p in folder.glob(f"{kind}-2*.json"))[:-KEEP_REPORTS]
            for path in old:
                path.unlink(missing_ok=True)
        return str(folder / f"{kind}-{day}.json")

    def latest_report(self, kind: str) -> dict[str, Any] | None:
        return self._read(self._root / "reports" / f"{kind}-latest.json", None)

    def daily_revenue(self, days: int) -> list[dict[str, str]]:
        found = {}
        for path in sorted((self._root / "reports").glob("daily-2*.json"))[-days:]:
            report = self._read(path, {})
            shown = report.get("metrics", {}).get("revenue")
            if report.get("available", True) and shown:
                found[str(report["period"]["to"])] = str(shown)
        return [{"day": day, "revenue": shown} for day, shown in sorted(found.items())]

    def recommendations(self) -> list[Recommendation]:
        found: list[Recommendation] = []
        for raw in self._read(self._root / "recommendations.json", []):
            try:
                found.append(Recommendation.from_dict(raw))
            except (KeyError, ValueError, TypeError):
                continue
        return found

    def save_recommendations(self, items: list[Recommendation]) -> None:
        with self._lock:
            self._root.mkdir(parents=True, exist_ok=True)
            self._write(self._root / "recommendations.json", [i.to_dict() for i in items])

    def entries(self) -> list[Entry]:
        path = self._root / "ledger.jsonl"
        if not path.is_file():
            return []
        found: list[Entry] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                found.append(Entry.from_dict(json.loads(line)))
            except (KeyError, ValueError, TypeError):
                continue
        return found

    def append_entry(self, entry: Entry) -> None:
        with self._lock:
            self._root.mkdir(parents=True, exist_ok=True)
            with (self._root / "ledger.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps(entry.to_dict(), separators=(",", ":")) + "\n")

    def last_run(self, kind: str) -> str:
        return str(self._read(self._root / "runs.json", {}).get(kind, ""))

    def mark_run(self, kind: str, day: str) -> None:
        with self._lock:
            runs = self._read(self._root / "runs.json", {})
            runs[kind] = day
            self._root.mkdir(parents=True, exist_ok=True)
            self._write(self._root / "runs.json", runs)

    @staticmethod
    def _read(path: Path, default: Any) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    @staticmethod
    def _write(path: Path, data: Any) -> None:
        partial = path.with_name(path.name + ".part")
        partial.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
        partial.replace(path)
