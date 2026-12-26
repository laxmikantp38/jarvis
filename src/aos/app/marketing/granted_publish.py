"""A granted publish approval is carried out, even when nobody is left to carry it.

When the owner taps Approve, the job that asked is resumed and publishes. If that job is gone
(it ended, ran out of steps, or the service restarted) the tap itself publishes. Neither covers a
job that was resumed and then ended without calling `marketing.publish` again: the approval stays
granted and the post stays a draft. This sweep, run from the existing scheduler tick, finds those
and runs exactly the approved publish, once:

- only a `marketing.publish` approval that is granted and unspent, decided within the last day;
- never while a job is still parked on it (the job gets the first go; a few minutes of grace);
- the call must be the one approved: its inputs are matched against the approval's fingerprint, so
  a post that changed since, or a call that cannot be matched, sends nothing;
- the approval's own platforms and scheduled time apply (the executor puts them over the inputs);
  a scheduled time more than two hours past is not sent late, he is told instead;
- each approval is handled once (remembered in a small file), and a post already live is never
  sent again (the publishing entry point's idempotency key).
"""

from __future__ import annotations

import itertools
import json
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from aos.app.execution.executor import Executor
from aos.app.marketing.destinations import as_owner
from aos.app.marketing.post_card import TOOL, Rows, approved_platforms, asset_of
from aos.app.marketing.post_schedule import LATE_LIMIT
from aos.app.marketing.studio import Studio
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import Outcome, Request
from aos.domain.execution.permission import POST_EXPIRY

log = logging.getLogger(__name__)

GRACE = timedelta(minutes=3)
EVERY = timedelta(seconds=60)
LOOK_BACK = 200
KEEP = 400

Send = Callable[[str, Rows], None]


def scheduled_of(request: Request) -> str:
    """The time a card was approved for, as the snapshot recorded it; empty means now."""
    for line in request.consequences.splitlines():
        stripped = line.strip()
        if stripped.startswith("scheduled:"):
            said = stripped.removeprefix("scheduled:").strip()
            return "" if said in {"", "now"} else said
    return ""


def matching_inputs(executor: Executor, studio: Studio, request: Request) -> dict[str, str] | None:
    """The call that was approved, found among the ways it could have been written; or None.

    Platforms in any order (or left out), the card's scheduled time, and the workspace a manager
    may have named. A fingerprint that none of them fits means the post is not the approved one.
    """
    asset_id = asset_of(request)
    offered = approved_platforms(request)
    orders = [",".join(p) for p in itertools.permutations(offered)] + [""]
    when = scheduled_of(request)
    asset = studio.assets.get(asset_id)
    guard = studio.guard
    owner = guard.owner_of(asset.brand) if guard is not None and asset is not None else None
    spaces = list(dict.fromkeys(["", asset.brand if asset else "", owner.key if owner else ""]))
    for space in spaces:
        for order in orders:
            inputs = {"asset_id": asset_id}
            if order:
                inputs["platforms"] = order
            if when:
                inputs["scheduled_for"] = when
            if space:
                inputs["workspace"] = space
            if executor.covers(request, inputs):
                return inputs
    return None


def carry_out(executor: Executor, request: Request, inputs: dict[str, str]) -> object:
    """Run the approved publish as the owner's own tap (the guard still runs)."""
    with as_owner():
        return executor.run(TOOL, inputs, target=request.target, approval_id=request.id)


class GrantedPublishes:
    def __init__(  # noqa: PLR0913 - the sweep's collaborators
        self,
        executor: Executor,
        studio: Studio,
        send: Send,
        now: Callable[[], datetime],
        *,
        held: Callable[[str], bool] = lambda _id: False,
        state: Path | None = None,
        grace: timedelta = GRACE,
    ) -> None:
        self._executor = executor
        self._studio = studio
        self._send = send
        self._now = now
        self._held = held
        self._state = state
        self._grace = grace
        self._seen: dict[str, None] | None = None
        self._last: datetime | None = None

    def tick(self, now: datetime) -> list[str]:
        """At most once a minute, from the scheduler loop; the approvals carried out."""
        if self._last is not None and now - self._last < EVERY:
            return []
        self._last = now
        try:
            return self.run(now)
        except Exception:  # retried next minute, never stops the loop
            log.exception("granted publish sweep failed")
            return []

    def run(self, now: datetime) -> list[str]:
        done: list[str] = []
        for request in self._executor.approvals.recent(LOOK_BACK):
            if not self._eligible(request, now):
                continue
            self._remember(request.id)  # first: whatever happens, this one is not tried again
            if self._carry(request, now):
                done.append(request.id)
        return done

    def _eligible(self, request: Request, now: datetime) -> bool:
        if request.tool != TOOL or request.outcome is not Outcome.GRANTED:
            return False
        decided = request.decided_at
        if decided is None or now - decided < self._grace or now - decided > POST_EXPIRY:
            return False
        return request.id not in self._handled() and not self._held(request.id)

    def _carry(self, request: Request, now: datetime) -> bool:
        asset = self._studio.assets.get(asset_of(request))
        if asset is None:
            return False
        when = dict(request.chosen).get("scheduled_for", "")
        if when and now - _moment(when, now) > LATE_LIMIT:
            self._send(
                f"The post '{asset.product_title or asset.title}' ({asset.id}) was approved for "
                f"{when[:16].replace('T', ' ')} but did not go out and is now more than 2 hours "
                "late, so it was held back. It needs a new approval.",
                (),
            )
            return False
        inputs = matching_inputs(self._executor, self._studio, request)
        if inputs is None:
            self._send(
                "Approved, but the post could not be matched to it (it changed, or was asked "
                f"for differently); nothing was sent. Approval {request.id}.",
                (),
            )
            return False
        done = carry_out(self._executor, request, inputs)
        if isinstance(done, Action) and done.result is Result.REFUSED:
            self._send(f"Not published: {done.error}", ())
            return False
        log.info("carried out the granted publish approval %s", request.id)
        return True

    # --- what was handled ------------------------------------------------------------------

    def _handled(self) -> dict[str, None]:
        if self._seen is None:
            try:
                raw = json.loads(self._state.read_text(encoding="utf-8")) if self._state else []
                self._seen = dict.fromkeys(str(i) for i in raw)
            except (OSError, ValueError):
                self._seen = {}
        return self._seen

    def _remember(self, approval_id: str) -> None:
        seen = self._handled()
        seen[approval_id] = None
        if self._state is None:
            return
        try:
            self._state.parent.mkdir(parents=True, exist_ok=True)
            kept = list(seen)[-KEEP:]
            self._state.write_text(json.dumps(kept), encoding="utf-8")
        except OSError:
            log.warning("could not save the granted publish sweep state", exc_info=True)


def _moment(text: str, fallback: datetime) -> datetime:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return fallback
    return moment if moment.tzinfo else moment.replace(tzinfo=fallback.tzinfo)
