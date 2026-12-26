"""Small file helpers for a job folder: JSON read, atomic JSON write, a file's digest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

STUDIO = "studio"
"""The key in job.json under which this service keeps its own state for the job."""


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_json(path: Path, data: dict[str, Any]) -> None:
    """Whole file or nothing: written beside it, then moved into place."""
    staging = path.with_suffix(path.suffix + ".part")
    staging.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    staging.replace(path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def state_of(job: dict[str, Any]) -> dict[str, Any]:
    """This service's mapping inside job.json (asset, approval, music plan, follow-ups)."""
    found = job.get(STUDIO)
    return found if isinstance(found, dict) else {}


def save_state(folder: Path, job: dict[str, Any], state: dict[str, Any]) -> None:
    job[STUDIO] = state
    write_json(folder / "job.json", job)


def set_status(folder: Path, job: dict[str, Any], status: str) -> None:
    if job.get("status") != status:
        job["status"] = status
        write_json(folder / "job.json", job)
