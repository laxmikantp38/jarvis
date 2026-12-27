"""Chiku bridge inbox: external reel jobs become studio assets, nothing more.

The bridge kit owns the transport and writes, per job:

    inbox/<job_id>/job.json        what to post, where, with which words and music
    inbox/<job_id>/reel-muted.mp4  the exact video, never touched here
    inbox/<job_id>/reel-final.mp4  written here: the reel with the chosen song mixed in
    inbox/<job_id>/result.json     written here: what happened
    chiku-state/<job_id>.json      this service's own record (files.py); job.json is only a request

A ready job is checked, given its music, imported as a studio asset and put through the normal
road: QA gate -> ONE Telegram approval card (`post <approval id> <verb>`) -> the owner's tap ->
the guarded, idempotent publish -> first comment and stories. This module never publishes and
never builds its own approval buttons. No network listener: it only reads a folder.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from aos.app.execution.executor import Executor
from aos.app.marketing.chiku import reshuffle as _reshuffle
from aos.app.marketing.chiku.approval import Asking, Notify, Refused
from aos.app.marketing.chiku.briefs import BriefDesk
from aos.app.marketing.chiku.files import (
    Job,
    approval_id_of,
    load_job,
    set_status,
    state_of,
)
from aos.app.marketing.chiku.followups import FollowUps
from aos.app.marketing.chiku.jobspec import (
    BRAND,
    JOB_ID,
    BlockedError,
    JobError,
    Spec,
    exact_song,
    validate,
)
from aos.app.marketing.chiku.media import ReelMaker, adopt
from aos.app.marketing.chiku.results import (
    AI_DISCLOSURE,
    PIN_MANUAL,
    music_summary,
    platform_rows,
    write_result,
)
from aos.app.marketing.chiku.screen import CheckUnavailable, check_no_price
from aos.app.marketing.chiku.trust import MISMATCH, adopt_old, belongs
from aos.app.marketing.studio import Studio
from aos.domain.execution.approval import Outcome, Request
from aos.domain.marketing.asset import Asset, AssetStatus
from aos.ports.media import Vision

log = logging.getLogger(__name__)

EVERY = timedelta(seconds=10)
TERMINAL = {"blocked", "rejected", "expired", "changes_requested", "published", "failed",
            "test_approved"}
WORKING = {"ready", "processing", "imported", "awaiting_approval", "approved", "publishing",
           "scheduled", "partial", "failed"}
SKIPPED_IN_TEST = {"status": "skipped_test_mode", "reason": "test mode: nothing is sent"}


@dataclass
class ChikuInbox:
    inbox: Path
    studio: Studio
    executor: Executor
    notify: Notify
    now: Callable[[], datetime]
    approval_required: bool = True
    """False when marketing.auto_publish is on: a card would expire at once, so jobs are
    blocked rather than waved through without the owner's tap."""
    reels: ReelMaker = field(default_factory=ReelMaker)
    followups: FollowUps | None = None
    briefs: BriefDesk | None = None
    """Kabir's briefs: a briefed reel waits here until he has reviewed it."""
    vision: Vision | None = None
    """Checks the reel shows no price; None blocks every job (the rule cannot be checked)."""
    check_screen: bool = False
    """On in the service (post_wiring); tests that do not exercise it leave it off."""
    _last: datetime | None = field(default=None, init=False)
    lock: threading.RLock = field(default_factory=threading.RLock, init=False)

    def __post_init__(self) -> None:
        self.asking = Asking(self.studio, self.executor, self.notify, self.now)

    def tick(self, now: datetime) -> list[str]:
        """From the scheduler loop, at most every EVERY; the job ids touched."""
        if self._last is not None and now - self._last < EVERY:
            return []
        self._last = now
        try:
            return self.run_once()
        except Exception:  # retried next tick, never stops the loop
            log.exception("chiku inbox tick failed")
            return []

    def run_once(self) -> list[str]:
        if not self.inbox.is_dir():
            return []
        touched: list[str] = []
        with self.lock:
            if self.briefs is not None:
                try:
                    touched += self.briefs.sweep()
                except Exception:  # briefs never stop the inbox
                    log.exception("chiku briefs sweep failed")
            for folder in sorted(p for p in self.inbox.iterdir() if p.is_dir()):
                try:
                    if self._folder(folder):
                        touched.append(folder.name)
                except Exception:  # one bad job must not starve the rest
                    log.exception("chiku job %s failed", folder.name)
        return touched

    def reshuffle(self, job_id: str) -> _reshuffle.Reshuffled:
        """New music for a job still awaiting approval: see reshuffle.py."""
        return _reshuffle.reshuffle(self, job_id)

    def approval_for(self, job_id: str) -> str:
        """The approval id of a job's current card, or empty (the kit's callback maps on it)."""
        return approval_id_of(self.inbox / job_id) if _safe(job_id) else ""

    def load(self, folder: Path) -> Job | None:
        """The job with this service's own state, an older job's adopted first; None: leave it."""
        job = load_job(folder)
        if job is None or not adopt_old(folder, job, self.studio, self.executor.approvals):
            return None
        return job

    # --- one job ---------------------------------------------------------------------------

    def _folder(self, folder: Path) -> bool:
        job = self.load(folder)
        if job is None or job.get("type") == "connection_test":
            return False  # half-written, not a job, a test message, or not readable now
        status = str(job.get("status", ""))
        state = state_of(job)
        held = self.briefs is not None and self.briefs.hold(folder.name)
        if held and not state.get("approval_id"):
            return False  # Kabir has not reviewed this reel yet
        if status == "awaiting_video" or status not in WORKING | TERMINAL:
            return False
        if status in TERMINAL and not (status == "failed" and state.get("approval_id")):
            return False  # a failed publish may still be retried from Telegram
        if state.get("approval_id") and state.get("asset_id"):
            return self._known(folder, job)
        try:
            spec = validate(folder, job)
            self._precheck(job, spec, folder)
        except CheckUnavailable:
            return False  # the vision model was unreachable: try again on the next tick
        except BlockedError as refusal:
            return self.finish(folder, job, "blocked", str(refusal))
        except JobError as refusal:
            return self.finish(folder, job, "failed", str(refusal))
        set_status(folder, job, "processing")
        version = int(state.get("version") or 1)
        try:
            media = self.reels.final_for(folder, job, spec, version=version)
            asset, request = self.asking.ensure(folder, job, spec, media, version)
        except BlockedError as refusal:
            return self.finish(folder, job, "blocked", str(refusal))
        except Refused as refusal:
            return self.finish(folder, job, "blocked", refusal.reason, asset_id=refusal.asset_id)
        return self.reconcile(folder, job, spec, asset, request)

    def _precheck(self, job: Job, spec: Spec, folder: Path) -> None:
        if not self.approval_required:
            raise BlockedError(
                "marketing.auto_publish is on, so a Telegram approval card would expire "
                "immediately; Chiku jobs require the owner's tap. Turn auto_publish off.")
        if spec.music is None:
            exact = exact_song(job)
            if exact is not None:
                title, artist = exact
                raise BlockedError(
                    f"licensed Instagram audio required ({title!r} by {artist}), but there is "
                    "no Instagram Audio API search/attach here yet. Not posted muted and no "
                    "substitute music used. Send the job with music.mode=local_mp3_random "
                    "(Chiku suggests type/mood, a track is picked from [studio] music_folder), "
                    "music.mode=local_mp3 with an exact filename, or upload in the Instagram "
                    "app with the song attached.")
        missing = [p for p in spec.targets if p not in self.studio.platforms_for(BRAND)]
        if missing:
            raise BlockedError(
                f"no connected {', '.join(missing)} publisher for {BRAND} (check brand ids, "
                "token and publish_mode); nothing was offered for approval")
        if self.check_screen:
            check_no_price(self.vision, folder, job)

    def _known(self, folder: Path, job: Job) -> bool:
        """A job already imported and asked: only its approval's outcome moves it on."""
        state = state_of(job)
        asset = self.studio.assets.get(str(state["asset_id"]))
        request = self.executor.approvals.get(str(state["approval_id"]))
        if asset is None or request is None:
            return False
        if not belongs(request, folder.name, asset.id):
            return self.finish(folder, job, "blocked", MISMATCH)
        try:
            spec = validate(folder, job, need_video=False)
        except JobError as refusal:
            return self.finish(folder, job, "failed", str(refusal))
        if spec.music is not None and isinstance(state.get("music"), dict):
            adopt(spec.music, state["music"])
        before = state.get("card")
        self.asking.card(folder, job, spec, request, int(state.get("version") or 1))
        changed = state_of(job).get("card") != before  # a crash between ask and card: sent now
        return self.reconcile(folder, job, spec, asset, request) or changed

    # --- reconciliation --------------------------------------------------------------------

    def reconcile(self, folder: Path, job: Job, spec: Spec, asset: Asset,
                   request: Request) -> bool:
        asset = self.studio.assets.get(asset.id) or asset
        outcome = request.status(self.now())
        mode = "live" if self.studio.publish_mode(BRAND) == "live" else "test"
        targets = spec.targets
        published = {p: asset.published[p] for p in targets if asset.published.get(p)}
        errors = {p: asset.errors[p] for p in targets if asset.errors.get(p)}
        status, error = _status(asset, outcome, mode, published, errors, targets)
        changed = False
        if mode == "live" and published and status in {"published", "partial"}:
            changed |= self._follow(folder, job, spec, asset, request, published)
        state = state_of(job)
        follow = state.get("followups") if isinstance(state.get("followups"), dict) else {}
        if mode == "test" and status == "test_approved":
            follow = {p: {"comment": dict(SKIPPED_IN_TEST), "story": dict(SKIPPED_IN_TEST)}
                      for p in targets}
        rows = platform_rows(targets, published, follow, mode == "live")
        result: dict[str, Any] = {
            "status": status,
            "job_id": spec.job_id,
            "mode": mode,
            "version": int(state.get("version") or 1),
            "approval": "telegram_inline_button",
            "approval_id": request.id,
            "asset_id": asset.id,
            "music": music_summary(state.get("music")),
            "targets": list(targets),
            "platforms": rows,
            "urls": _urls(published) if mode == "live" else {},
            "errors": errors,
            "ai_disclosure": AI_DISCLOSURE,
        }
        if any("pin_comment" in row for row in rows.values()):
            result["pin_comment"] = PIN_MANUAL  # never "pinned": the APIs cannot pin
        for platform, url in result["urls"].items():
            result[f"{platform}_url"] = url
        if error:
            result["error"] = error
        changed |= write_result(folder, result, self.now())
        before = job.get("status")
        set_status(folder, job, status)
        return changed or before != status

    def _follow(  # noqa: PLR0913, PLR0917 - one job's facts
        self, folder: Path, job: Job, spec: Spec, asset: Asset,
                request: Request, published: dict[str, str]) -> bool:
        if self.followups is None:
            return False
        try:
            return self.followups.run(folder, job, spec, asset, request, published)
        except Exception:  # never hides a publish that worked
            log.exception("chiku follow-ups for %s failed", spec.job_id)
            return False

    def finish(self, folder: Path, job: Job, status: str, error: str, *,
             asset_id: str = "") -> bool:
        """The job stops here: blocked or failed, with the reason in result.json."""
        state = state_of(job)
        result: dict[str, Any] = {
            "status": status,
            "job_id": str(job.get("job_id") or folder.name),
            "mode": "live" if self.studio.publish_mode(BRAND) == "live" else "test",
            "approval": "telegram_inline_button",
            "music": music_summary(state.get("music")),
            "error": error,
            "errors": {"job": error},
        }
        if asset_id or state.get("asset_id"):
            result["asset_id"] = asset_id or state.get("asset_id")
        write_result(folder, result, self.now())
        set_status(folder, job, status)
        return True


def _status(  # noqa: PLR0913, PLR0917 - the facts that decide a job's status
    asset: Asset, outcome: Outcome, mode: str, published: dict[str, str],
            errors: dict[str, str], targets: tuple[str, ...]) -> tuple[str, str]:
    if asset.status is AssetStatus.REJECTED or outcome is Outcome.REFUSED:
        if asset.status is AssetStatus.REJECTED:
            return "rejected", ""
        return "changes_requested", (
            "the owner asked for an edit/regeneration on the card; send a new job id "
            "with the revised reel")
    if outcome is Outcome.EXPIRED:
        return "expired", "the approval card expired unanswered; send a new job id"
    if mode == "test" and outcome in {Outcome.GRANTED, Outcome.USED}:
        return "test_approved", ""  # the whole flow ran; nothing public was sent
    problems = "; ".join(f"{p}: {e}" for p, e in errors.items())
    if len(published) == len(targets):
        return "published", ""
    if published and (errors or outcome is Outcome.USED):
        return "partial", problems
    if outcome is Outcome.USED and errors:
        return "failed", problems
    if outcome is Outcome.GRANTED:
        return "approved", ""
    if outcome is Outcome.USED:
        return "publishing", ""
    return "awaiting_approval", ""


def _urls(published: dict[str, str]) -> dict[str, str]:
    return {p: v.partition("|")[0] for p, v in published.items()}


def _safe(job_id: str) -> bool:
    return JOB_ID.fullmatch(job_id) is not None
