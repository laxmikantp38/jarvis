"""A job folder's files, and who may write what.

`inbox/<job_id>/job.json` comes from outside: the bridge writes whatever the other assistant
posted, so nothing in it is ever proof of an approval. What this service knows about a job (its
status, the job as it was taken in, the asset, the approval, the card, the comments already
posted) lives in `chiku-state/<job_id>.json` beside the inbox, a folder the bridge neither writes
nor serves. job.json gets the status back only so that the other side can read it.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

STATE_FOLDER = "chiku-state"
OLD_STATE = "studio"
"""The job.json key that once held this service's state. Anyone can post it: always ignored."""


class Job(dict[str, Any]):
    """What was asked for (the mapping itself) and, apart from it, what this service recorded."""

    def __init__(self, asked: dict[str, Any], state: dict[str, Any] | None = None) -> None:
        super().__init__(asked)
        self.pop(OLD_STATE, None)
        self.state: dict[str, Any] = state or {}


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


def state_path(folder: Path) -> Path:
    return folder.parent.parent / STATE_FOLDER / f"{folder.name}.json"


def load_job(folder: Path) -> Job | None:
    """The job as this service took it in, or as posted when it has not been taken in yet.

    Once there is a state file, later changes to job.json change nothing. A state file that
    cannot be read stops the job (None): guessing could post something twice.
    """
    path = state_path(folder)
    if path.exists():
        held = read_json(path)
        if held is None or not isinstance(held.get("job"), dict):
            log.error("chiku job %s: its state file cannot be read; left alone", folder.name)
            return None
        state = held.get("state")
        return Job(held["job"], state if isinstance(state, dict) else {})
    posted = read_json(folder / "job.json")
    return Job(posted) if posted is not None else None


def state_of(job: dict[str, Any]) -> dict[str, Any]:
    """This service's own record of the job; always empty for a mapping read from outside."""
    return job.state if isinstance(job, Job) else {}


def approval_id_of(folder: Path) -> str:
    """The job's approval: our own record, or result.json (also only ours) before there is one."""
    job = load_job(folder)
    if job is None:
        return ""
    ours = state_of(job) if state_path(folder).exists() else read_json(folder / "result.json")
    return str((ours or {}).get("approval_id") or "")


def save_state(folder: Path, job: Job, state: dict[str, Any]) -> None:
    job.state = state
    path = state_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, {"job": dict(job), "state": state})


def set_status(folder: Path, job: Job, status: str) -> None:
    """Recorded here first, then copied to job.json for the other side to read."""
    if job.get("status") != status or not state_path(folder).exists():
        job["status"] = status
        save_state(folder, job, job.state)
        write_json(folder / "job.json", dict(job))
