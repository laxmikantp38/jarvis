"""Keeps the reel count honest: one draft per product, and a daily ceiling on remakes.

An employee that dislikes its own reel will remake it, check it, and remake it again; on
2026-12-10 that left 20-35 near-identical drafts per product. So each new free reel replaces
the product's older drafts, and a product gets at most RENDERS_PER_DAY free renders a day.
The count lives in a small JSON file next to the media, so a restart does not reset it.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

RENDERS_PER_DAY = 3
WINDOW = timedelta(hours=24)


class RenderLimit:
    def __init__(self, path: Path) -> None:
        self._path = path

    def check(self, brand: str, product_url: str, now: datetime) -> None:
        """Raises ValueError when the product already had its renders in the last day."""
        if len(self._recent(brand, product_url, now)) >= RENDERS_PER_DAY:
            msg = (
                f"{RENDERS_PER_DAY} reels were already made for this product in the last 24 hours; "
                "use the latest one (marketing.assets) or ask the owner before making another"
            )
            raise ValueError(msg)

    def count(self, brand: str, product_url: str, now: datetime) -> None:
        stamps = self._load()
        key = f"{brand}|{product_url}"
        kept = [s for s in stamps.get(key, []) if _within(s, now)]
        stamps = {k: v for k, v in stamps.items() if any(_within(s, now) for s in v)}
        stamps[key] = [*kept, now.isoformat()]
        self._save(stamps)

    def _recent(self, brand: str, product_url: str, now: datetime) -> list[str]:
        return [s for s in self._load().get(f"{brand}|{product_url}", []) if _within(s, now)]

    def _load(self) -> dict[str, list[str]]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            log.warning("render counts at %s are unreadable; starting afresh", self._path)
            return {}
        return {k: [str(s) for s in v] for k, v in raw.items() if isinstance(v, list)}

    def _save(self, stamps: dict[str, list[str]]) -> None:
        partial = self._path.with_suffix(".part")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            partial.write_text(json.dumps(stamps, indent=1), encoding="utf-8")
            os.replace(partial, self._path)
        except OSError:
            log.exception("could not save render counts to %s", self._path)


def _within(stamp: str, now: datetime) -> bool:
    try:
        moment = datetime.fromisoformat(stamp)
    except ValueError:
        return False
    if (moment.tzinfo is None) != (now.tzinfo is None):
        return False
    return now - moment < WINDOW
