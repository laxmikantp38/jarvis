"""From a final reel to ONE approval card: studio import, the approval request, the card.

Everything here is idempotent. The studio asset id is derived from the job id (and the reel's
version), the approval id is written into the job's state as soon as it exists, and the card is
claimed there BEFORE it is sent: a restart or a retry finds the claim and sends nothing, so one
version of one reel is never shown twice. Only a reshuffle (a new version) earns a new card.

The first comments and the story's words are fixed here, on the asset, before he is asked: they
are part of the version he approves, and followups.py posts that stored copy and nothing else.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from aos.app.execution.executor import Executor
from aos.app.marketing.chiku.card import format_inr
from aos.app.marketing.chiku.comments import comment_for
from aos.app.marketing.chiku.files import Job, save_state, state_of
from aos.app.marketing.chiku.jobspec import STORY_PLATFORMS, Spec, asset_id_for
from aos.app.marketing.chiku.trust import asked_for, belongs, settled
from aos.app.marketing.destinations import TOOL
from aos.app.marketing.studio import Studio, StudioError
from aos.domain.execution.approval import ApprovalError, Outcome, Request
from aos.domain.marketing.asset import Asset

Notify = Callable[[str, tuple[str, ...], tuple[str, ...]], None]
"""(text, approval ids, files) -> the native card on the owner's phone."""


def followup_words(spec: Spec) -> dict[str, str]:
    """What goes public after the reel: a comment per platform, and the story's words."""
    made = {p: comment_for(spec, p) for p in spec.targets}
    words = {p: comment.text for p, comment in made.items() if not comment.blocked}
    if any(p in spec.targets for p in STORY_PLATFORMS):
        words |= {"story_name": spec.name, "story_price": format_inr(spec.price),
                  "story_sizes": spec.sizes}
    return words


class Refused(Exception):
    def __init__(self, reason: str, asset_id: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.asset_id = asset_id


@dataclass
class Asking:
    studio: Studio
    executor: Executor
    notify: Notify
    now: Callable[[], datetime]

    def ensure(
        self, folder: Path, job: Job, spec: Spec, media: Path, version: int
    ) -> tuple[Asset, Request]:
        """The studio asset, its approval request and (once) its card; `Refused` if QA says no."""
        state = state_of(job)
        asset_id = asset_id_for(spec.job_id, version)
        wanted = replace(spec.external(asset_id), followups=followup_words(spec))
        try:
            asset = self.studio.import_external_video(media, wanted)
        except StudioError as refusal:
            raise Refused(str(refusal)) from refusal
        approval_id = str(state.get("approval_id") or "")
        request = self.executor.approvals.get(approval_id) if approval_id else None
        if request is None or not belongs(request, spec.job_id, asset.id):
            request = self._existing(spec.job_id, asset.id)
        if request is None:
            request = self._ask(folder, job, spec, asset)
        state = {**state_of(job), "asset_id": asset.id, "approval_id": request.id,
                 "targets": list(spec.targets), "version": version}
        state.setdefault("imported_at", self.now().isoformat())
        if not state.get("followups"):  # live already, yet nothing recorded: never start over
            state["followups"] = settled({}, asset.published)
        if state_of(job) != state:
            save_state(folder, job, state)
        self.card(folder, job, spec, request, version)
        return asset, request

    def _ask(self, folder: Path, job: Job, spec: Spec, asset: Asset) -> Request:
        # One line: the lines under it are read back as the exact post, so none can be forged.
        music = f" Music: {' '.join(spec.music.label().split())}." if spec.music else ""
        try:
            return self.executor.request(
                TOOL,
                {"asset_id": asset.id, "platforms": ",".join(spec.targets)},
                target=asset.id,
                consequences=(asked_for(spec.job_id) + "publish this exact reel to "
                              f"{', '.join(spec.targets)} for GHUMR.{music}"),
            )
        except ApprovalError as refusal:  # the QA gate: silent, price, link, claims...
            save_state(folder, job, {**state_of(job), "asset_id": asset.id})
            raise Refused(f"QA refused approval: {refusal}", asset.id) from refusal

    def _existing(self, job_id: str, asset_id: str) -> Request | None:
        """Crash recovery: an approval asked for this asset but never written back."""
        for request in self.executor.approvals.recent(200):
            if belongs(request, job_id, asset_id) and request.status(
                    self.now()) in {Outcome.PENDING, Outcome.GRANTED, Outcome.USED}:
                return request
        return None

    def card(self, folder: Path, job: Job, spec: Spec, request: Request,
              version: int) -> None:
        """Claim, then send. A claimed card is never sent again, even if the send was lost."""
        state = state_of(job)
        claim = state.get("card")
        if isinstance(claim, dict) and claim.get("approval_id") == request.id:
            return
        if request.status(self.now()) is not Outcome.PENDING:
            return
        save_state(folder, job, {**state, "card": {
            "version": version, "approval_id": request.id,
            "claimed_at": self.now().isoformat()}})
        song = f" Music: {spec.music.label()}." if spec.music else ""
        self.notify(f"GHUMR reel from Chiku ({spec.job_id}) is ready for your approval.{song}",
                    (request.id,), ())
