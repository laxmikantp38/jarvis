"""The read model behind the dashboard: every Chiku job, one job in full, and the music view.

Pure reads of the inbox folder (job.json, result.json), this service's own job state, the stored
assets and the approval store; it never writes and
holds no state, so the screen can refresh as often as it likes. Job ids are checked against a strict
pattern before any path is built.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from aos.app.marketing.chiku.comments import comment_for
from aos.app.marketing.chiku.files import approval_id_of, load_job, read_json, state_of
from aos.app.marketing.chiku.jobspec import JobError, validate
from aos.app.marketing.chiku.tracks import groups, scan
from aos.app.marketing.chiku.words import after_the_post, captions
from aos.domain.execution.approval import Request
from aos.domain.marketing.asset import Asset

VIEW_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
_SECRET = re.compile(r"token|secret|password|authorization|api[_-]?key|credential", re.IGNORECASE)
PLATFORMS = ("instagram", "facebook", "youtube")


def scrubbed(value: Any) -> Any:
    """job.json without anything that looks like a secret (none is expected; belt and braces)."""
    if isinstance(value, dict):
        return {k: scrubbed(v) for k, v in value.items() if not _SECRET.search(str(k))}
    if isinstance(value, list):
        return [scrubbed(v) for v in value]
    return value


class JobViews:
    def __init__(  # noqa: PLR0913, PLR0917 - the screen's collaborators
        self, inbox: Path | None, music_folder: Path | None,
        approval: Callable[[str], Request | None], now: Callable[[], datetime],
        mode: Callable[[], str], briefs: Any = None,
        asset: Callable[[str], Asset | None] = lambda _id: None,
    ) -> None:
        self._inbox = inbox
        self._music = music_folder
        self._approval = approval
        self._now = now
        self._mode = mode
        self._briefs = briefs
        self._asset = asset

    # --- the list --------------------------------------------------------------------------

    def jobs(self) -> list[dict[str, Any]]:
        if self._inbox is None or not self._inbox.is_dir():
            return []
        found = [row for folder in self._inbox.iterdir()
                 if folder.is_dir() and VIEW_ID.fullmatch(folder.name)
                 and (row := self._summary(folder)) is not None]
        return sorted(found, key=lambda r: str(r["created_at"]), reverse=True)

    def _summary(self, folder: Path) -> dict[str, Any] | None:
        job = load_job(folder)
        if job is None:
            return None
        result = read_json(folder / "result.json") or {}
        state = state_of(job)
        product = job.get("product") if isinstance(job.get("product"), dict) else {}
        plan = state.get("music") if isinstance(state.get("music"), dict) else {}
        urls = result.get("urls") if isinstance(result.get("urls"), dict) else {}
        approval_id = approval_id_of(folder)
        request = self._approval(approval_id)
        return {
            "job_id": str(job.get("job_id") or folder.name),
            "product": {"name": product.get("name", ""), "price_inr": product.get("price_inr"),
                        "sizes": product.get("sizes", ""), "url": product.get("url", "")},
            "status": str(job.get("status") or result.get("status") or ""),
            "platforms": _platforms(job),
            "created_at": str(result.get("created_at") or self._created(folder)),
            "approval": {"id": request.id if request else approval_id,
                         "state": request.status(self._now()).value if request else "none"},
            "urls": {p: str(urls.get(p, "")) for p in PLATFORMS},
            "error": str(result.get("error") or ""),
            "music": {"chosen": str(plan.get("track_path") or plan.get("track") or ""),
                      "reason": str(plan.get("reason") or plan.get("selection_reason") or "")},
            "mode": str(result.get("mode") or self._mode()),
            "pin_comment": str(result.get("pin_comment") or ""),
            "brief": self._brief(folder.name),
        }

    def _brief(self, job_id: str) -> dict[str, Any] | None:
        return self._briefs.info(job_id) if self._briefs is not None else None

    def briefs(self) -> list[dict[str, Any]]:
        """Briefs still waiting for Chiku or expired, which have no job row yet."""
        if self._briefs is None:
            return []
        shown = {j["job_id"] for j in self.jobs()}
        return [{"job_id": r["job_id"], "brief_id": r["brief_id"], "revision": r["revision"],
                 "status": r["status"], "product": r["product"]["name"],
                 "feedback": str(r.get("kabir_feedback") or r.get("feedback") or ""),
                 "created_at": r.get("created_at", "")}
                for r in self._briefs.listing() if r["job_id"] not in shown]

    @staticmethod
    def _created(folder: Path) -> str:
        try:
            stamp = (folder / "job.json").stat().st_mtime
        except OSError:
            return ""
        return datetime.fromtimestamp(stamp).astimezone().isoformat()

    # --- one job ---------------------------------------------------------------------------

    def job(self, job_id: str) -> dict[str, Any] | None:
        folder = self._folder(job_id)
        summary = self._summary(folder) if folder else None
        if folder is None or summary is None:
            return None
        job: dict[str, Any] = load_job(folder) or {}
        result = read_json(folder / "result.json") or {}
        return {
            **summary,
            "caption_instagram": str(job.get("caption_instagram") or ""),
            "caption_facebook": str(job.get("caption_facebook") or ""),
            "first_comment": self._first_comment(folder, job, result),
            "goes_public": self._goes_public(job, result),
            "final_video": f"/api/chiku/jobs/{job_id}/video",
            "result": scrubbed(result) if result else None,
            "job": scrubbed(job),
        }

    def _goes_public(self, job: dict[str, Any], result: dict[str, Any]) -> list[dict[str, str]]:
        """Every word the approval covers, in full, from the stored copy that is posted."""
        asset = self._asset(str(state_of(job).get("asset_id") or result.get("asset_id") or ""))
        if asset is None:
            return []
        platforms = tuple(_platforms(job))
        words = (*captions(asset, platforms), *after_the_post(asset, platforms))
        return [{"label": label, "text": text} for label, text in words]

    def video(self, job_id: str) -> Path | None:
        folder = self._folder(job_id)
        if folder is None:
            return None
        for name in ("reel-final.mp4", "reel-muted.mp4"):
            if (folder / name).is_file():
                return folder / name
        return None

    def _folder(self, job_id: str) -> Path | None:
        """The job's folder, only for a safe id that names a real folder inside the inbox."""
        if self._inbox is None or not VIEW_ID.fullmatch(job_id) or job_id in {".", ".."}:
            return None
        folder = self._inbox / job_id
        root = self._inbox.resolve()
        if not folder.is_dir() or not folder.resolve().is_relative_to(root):
            return None
        return folder

    @staticmethod
    def _first_comment(folder: Path, job: dict[str, Any], result: dict[str, Any]) -> str:
        """The comment as posted, else the one Chiku sent, else what would be posted."""
        platforms = result.get("platforms") if isinstance(result.get("platforms"), dict) else {}
        for row in platforms.values():
            comment = row.get("comment") if isinstance(row, dict) else None
            if isinstance(comment, dict) and comment.get("comment_text"):
                return str(comment["comment_text"])
        if str(job.get("first_comment") or "").strip():
            return str(job["first_comment"]).strip()
        try:
            return comment_for(validate(folder, job, need_video=False), "instagram").text
        except JobError:
            return ""

    # --- the music section -----------------------------------------------------------------

    def music(self) -> dict[str, Any]:
        folder = str(self._music) if self._music else ""
        try:
            total = len(scan(self._music))
            grouped = [{"name": name, "count": len(tracks), "tracks": tracks}
                       for name, tracks in groups(self._music)]
        except JobError:  # no folder set, or it is not there: an honest empty section
            total, grouped = 0, []
        return {"folder": folder, "total": total, "groups": grouped,
                "jobs": [self._music_row(j) for j in self.jobs() if j["music"]["chosen"]
                         or self._suggested(j["job_id"])["type"]]}

    def _music_row(self, summary: dict[str, Any]) -> dict[str, Any]:
        return {"job_id": summary["job_id"], "suggested": self._suggested(summary["job_id"]),
                "chosen": summary["music"]["chosen"], "why": summary["music"]["reason"]}

    def _suggested(self, job_id: str) -> dict[str, Any]:
        folder = self._folder(job_id)
        job: dict[str, Any] = (load_job(folder) if folder else None) or {}
        raw = job.get("music") if isinstance(job.get("music"), dict) else {}
        keywords = raw.get("keywords")
        return {"type": str(raw.get("type") or ""), "mood": str(raw.get("mood") or ""),
                "keywords": [str(k) for k in keywords] if isinstance(keywords, list) else []}


def _platforms(job: dict[str, Any]) -> list[str]:
    raw = job.get("targets")
    found: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        platform = str(item).split(":", 1)[0].strip().lower()
        if platform in PLATFORMS and platform not in found:
            found.append(platform)
    return found

