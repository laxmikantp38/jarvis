"""Reshuffle: another song for a reel that is still waiting for the owner's tap.

A new pick (never one already tried for this job), a new `reel-final.mp4`, a new studio asset and
a new approval card; the old approval is refused and its asset rejected, so the old card can no
longer do anything. Nothing is published, ever: the new card needs his tap like the first one.
Allowed only while the job is awaiting approval; an approved, rejected or published job is final.
"""

from __future__ import annotations

import contextlib
import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aos.app.marketing.chiku.approval import Refused
from aos.app.marketing.chiku.files import save_state, sha256, state_of
from aos.app.marketing.chiku.jobspec import JOB_ID, BlockedError, JobError, validate
from aos.domain.execution.approval import ApprovalError, Channel, Outcome

if TYPE_CHECKING:
    from aos.app.marketing.chiku.inbox import ChikuInbox


@dataclass(frozen=True)
class Reshuffled:
    ok: bool
    message: str
    chosen: str = ""
    reason: str = ""
    approval_id: str = ""


def reshuffle(inbox: ChikuInbox, job_id: str) -> Reshuffled:
    if not JOB_ID.fullmatch(job_id):
        return Reshuffled(False, "that is not a job id")
    folder = inbox.inbox / job_id
    with inbox.lock:
        job = inbox.load(folder)
        if job is None:
            return Reshuffled(False, f"there is no job {job_id}")
        state = state_of(job)
        request = inbox.executor.approvals.get(str(state.get("approval_id") or ""))
        if (job.get("status") != "awaiting_approval" or request is None
                or request.status(inbox.now()) is not Outcome.PENDING):
            return Reshuffled(False, "music can only be reshuffled while the job is awaiting "
                              f"approval (it is {job.get('status')}); nothing was changed")
        try:
            spec = validate(folder, job)
        except JobError as refusal:
            return Reshuffled(False, str(refusal))
        music = spec.music
        if music is None or not music.random:
            return Reshuffled(False, "this job has no random music to reshuffle "
                              "(it names an exact track, or none)")
        version = int(state.get("version") or 1) + 1
        previous = state.get("music") if isinstance(state.get("music"), dict) else {}
        shown = previous.get("source_sha256")
        if shown and shown != sha256(folder / "reel-muted.mp4"):
            return Reshuffled(False, "the video changed after the card was sent; it needs a new "
                              "job id. Nothing was changed")
        tried = {str(p) for p in state.get("picks") or []}
        tried.add(str(previous.get("track_path") or ""))
        backup = copy.deepcopy(state)
        try:
            inbox.reels.final_for(folder, job, spec, version=version,
                                  exclude=frozenset(tried), fresh=True)
        except (BlockedError, JobError) as refusal:
            save_state(folder, job, backup)  # the old plan still describes the old final
            return Reshuffled(False, f"{refusal}; nothing was changed")
        fresh = state_of(job)
        picks = [*[str(p) for p in state.get("picks") or []], str(previous.get("track_path") or "")]
        # The new version is written before anything is asked, so a crash resumes into it.
        save_state(folder, job, {**fresh, "version": version, "picks": picks,
                                 "asset_id": "", "approval_id": "", "card": None,
                                 "superseded": [*state.get("superseded", []), request.id]})
        with contextlib.suppress(ApprovalError):  # decided or expired meanwhile: it is void anyway
            inbox.executor.decide(request.id, granted=False, via=Channel.LOCAL_UI)
        if inbox.studio.assets.get(str(state.get("asset_id") or "")) is not None:
            inbox.studio.reject(str(state["asset_id"]))
        spec = validate(folder, job)
        media = inbox.reels.final_for(folder, job, spec, version=version)
        try:
            asset, ask = inbox.asking.ensure(folder, job, spec, media, version)
        except Refused as refusal:
            inbox.finish(folder, job, "blocked", refusal.reason, asset_id=refusal.asset_id)
            return Reshuffled(False, refusal.reason)
        inbox.reconcile(folder, job, spec, asset, ask)
        return Reshuffled(True, f"new music {music.chosen_track}; a new approval card was sent",
                          music.chosen_track, music.reason, ask.id)
