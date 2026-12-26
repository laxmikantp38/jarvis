"""From a final reel to ONE approval card: studio import, the approval request, the card.

Everything here is idempotent. The studio asset id is derived from the job id (and the reel's
version), the approval id is written into job.json as soon as it exists, and the card is claimed
in job.json BEFORE it is sent: a restart or a retry finds the claim and sends nothing, so one
version of one reel is never shown twice. Only a reshuffle (a new version) earns a new card.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from aos.app.execution.executor import Executor
from aos.app.marketing.chiku.files import save_state, state_of
from aos.app.marketing.chiku.jobspec import Spec, asset_id_for
from aos.app.marketing.destinations import TOOL
from aos.app.marketing.studio import Studio, StudioError
from aos.domain.execution.approval import ApprovalError, Outcome, Request
from aos.domain.marketing.asset import Asset

Notify = Callable[[str, tuple[str, ...], tuple[str, ...]], None]
"""(text, approval ids, files) -> the native card on the owner's phone."""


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
        self, folder: Path, job: dict[str, Any], spec: Spec, media: Path, version: int
    ) -> tuple[Asset, Request]:
        """The studio asset, its approval request and (once) its card; `Refused` if QA says no."""
        state = state_of(job)
        asset_id = str(state.get("asset_id") or asset_id_for(spec.job_id, version))
        try:
            asset = self.studio.import_external_video(media, spec.external(asset_id))
        except StudioError as refusal:
            raise Refused(str(refusal)) from refusal
        approval_id = str(state.get("approval_id") or "")
        request = self.executor.approvals.get(approval_id) if approval_id else None
        if request is None:
            request = self._existing(asset.id)
        if request is None:
            request = self._ask(folder, job, spec, asset)
        state = {**state_of(job), "asset_id": asset.id, "approval_id": request.id,
                 "targets": list(spec.targets), "version": version}
        state.setdefault("imported_at", self.now().isoformat())
        if state_of(job) != state:
            save_state(folder, job, state)
        self.card(folder, job, spec, request, version)
        return asset, request

    def _ask(self, folder: Path, job: dict[str, Any], spec: Spec, asset: Asset) -> Request:
        music = f" Music: {spec.music.label()}." if spec.music else ""
        try:
            return self.executor.request(
                TOOL,
                {"asset_id": asset.id, "platforms": ",".join(spec.targets)},
                target=asset.id,
                consequences=(f"Chiku bridge job {spec.job_id}: publish this exact reel to "
                              f"{', '.join(spec.targets)} for GHUMR.{music}"),
            )
        except ApprovalError as refusal:  # the QA gate: silent, price, link, claims...
            save_state(folder, job, {**state_of(job), "asset_id": asset.id})
            raise Refused(f"QA refused approval: {refusal}", asset.id) from refusal

    def _existing(self, asset_id: str) -> Request | None:
        """Crash recovery: an approval asked for this asset but never written back."""
        for request in self.executor.approvals.recent(200):
            if request.tool == TOOL and request.target == asset_id and request.status(
                    self.now()) in {Outcome.PENDING, Outcome.GRANTED, Outcome.USED}:
                return request
        return None

    def card(self, folder: Path, job: dict[str, Any], spec: Spec, request: Request,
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
