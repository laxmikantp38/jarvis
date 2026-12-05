"""Photographs of the team, so the office shows people rather than icons.

No model paints them any more: the owner puts a portrait per member and mood into
the people folder, named `<member>-<mood>.png` (for example `chief-idle.png`), and
the office shows whatever is there. A member with no photo keeps the initials badge.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

MOODS = ("idle", "working", "thinking", "waiting", "blocked")
MEMBERS = ("owner", "chief", "assistant", "manager", "producer", "engineer", "qa")


@dataclass
class Casting:
    folder: Path

    def photos(self) -> dict[str, list[str]]:
        """Which members have which moods photographed."""
        return {
            key: [m for m in MOODS if (self.folder / f"{key}-{m}.png").is_file()] for key in MEMBERS
        }
