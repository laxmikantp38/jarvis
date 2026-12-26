"""The post card's buttons, as real actions: `post <approval id> <verb>` and `slot <asset> <verb>`.

A tap sends the same words he could type, and each verb does one coded thing:
- both | ig | fb: approve with exactly those platforms (never more than the card offered);
- yt | all: YouTube alone, or every platform the card offered (a card with YouTube on it);
- sticker: a story, approved for Instagram; the report repeats the link for the sticker;
- schedule: offers times; `at <yyyymmddhhmm>` approves for that time;
- reject: refused, and the asset is marked rejected so it can never publish;
- edit | regen: the approval is refused and the work goes back to the manager;
- retry: sends again only the platforms of this approval that failed.
`slot` acts on a scheduled post: now, pick, cancel, or at <time>.
`video <approval id> approve|free|cancel` answers a Higgsfield cost card, and
"higgsfield topped up" turns paid video back on after the credit ran out (paid_video.py).

Only he can reach here: the Telegram channel admits his chat and his own user id only.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from aos.app.execution.executor import Executor
from aos.app.intake.execution_commands import CHANNELS
from aos.app.intake.slash import POST_COMMAND, send_changes
from aos.app.marketing.destinations import OWNER, as_owner
from aos.app.marketing.granted_publish import carry_out, matching_inputs
from aos.app.marketing.package import version_of
from aos.app.marketing.post_card import (
    TOOL,
    Rows,
    approved_platforms,
    asset_of,
    schedule_rows,
)
from aos.app.marketing.post_report import report_text, retry_rows
from aos.app.marketing.post_schedule import SLOT, ScheduledPosts
from aos.app.marketing.qa import ContentQa
from aos.app.marketing.studio import Studio
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import ApprovalError, Channel, Outcome, Request
from aos.domain.marketing.asset import FACEBOOK, INSTAGRAM
from aos.domain.marketing.publication import SETTLED, PublicationStatus

CHOICES = {"both": (INSTAGRAM, FACEBOOK), "ig": (INSTAGRAM,), "fb": (FACEBOOK,)}
CHOICES["sticker"] = (INSTAGRAM,)
CHOICES["yt"] = ("youtube",)
CHOICES["all"] = ()  # every platform the card offered, never more
REGENERATE = (
    "Regenerate the creative: make a new image for the same product (poster style unless "
    "told otherwise), keep the captions, then ask for a new approval."
)
_VERSION = re.compile(r"version: ([0-9a-f]{8})")
GHUMR_CALLBACK = re.compile(r"ghumr:([A-Za-z0-9][A-Za-z0-9_-]{2,80}):(approve|reject)", re.IGNORECASE)
"""The bridge kit's own button format. It maps onto the same guarded approve/reject path."""

Send = Callable[[str, Rows], None]
Changes = Callable[[str, str], str]
"""(approval id, what to change) -> the reply: refused, and sent back to the manager."""
AskChanges = Callable[[str], str]
"""approval id -> "What should change?"; his next line then goes to the manager."""


def is_post_command(text: str) -> bool:
    """A post card's button, or the bridge kit's own `ghumr:<job>:approve|reject`."""
    return (POST_COMMAND.fullmatch(text.strip()) or GHUMR_CALLBACK.fullmatch(text.strip())) is not None


@dataclass
class PostCommands:
    executor: Executor
    studio: Studio
    qa: ContentQa
    schedule: ScheduledPosts
    send: Send
    now: Callable[[], datetime]
    decided: Callable[[str, bool], bool] = lambda _id, _granted: False
    """Hands the decision to the job parked on it; False when no job holds it."""
    videos: Callable[[str, str], str] | None = None
    """(words, channel) -> the reply, for a paid-video cost card's buttons."""
    chiku_approval: Callable[[str], str] | None = None
    """job id -> the approval id of that Chiku job's current card, empty when none."""

    def ghumr_button(self, raw: str, channel: str) -> str:
        """`ghumr:<job_id>:approve|reject`: the same decision as the card's own buttons."""
        found = GHUMR_CALLBACK.fullmatch(raw.strip())
        approval_id = self.chiku_approval(found[1]) if found and self.chiku_approval else ""
        if found is None or not approval_id:
            return "There is no Chiku job waiting for that."
        if found[2].lower() == "reject":
            return self.reject(approval_id, channel)
        return self.approve(approval_id, (), channel)

    def handle(self, raw: str, channel: str, ask: AskChanges, changes: Changes) -> str:
        if raw.strip().lower().startswith(("video", "higgsfield")):
            return self.videos(raw, channel) if self.videos else "Paid video is not set up."
        kind, reference, verb, rest = _parts(raw)
        if kind == SLOT:
            return self._slot(reference, verb, rest)
        if verb == "edit":
            return ask(reference)
        if verb == "regen":
            return changes(reference, REGENERATE)
        if verb in CHOICES:
            return self.approve(reference, CHOICES[verb], channel)
        if verb == "at":
            when = _when(rest, self.schedule.zone)
            if when is None:
                return "Say a time like: post <id> at 202612091900."
            return self.approve(reference, (), channel, when)
        if verb == "schedule":
            return self._offer_times(reference)
        if verb == "reject":
            return self.reject(reference, channel)
        if verb == "retry":
            return self.retry(reference)
        return f"I do not know '{verb}' for a post. Use the card's buttons."

    # --- the decisions -------------------------------------------------------------------

    def approve(
        self,
        reference: str,
        platforms: tuple[str, ...],
        channel: str,
        when: datetime | None = None,
    ) -> str:
        request, problem = self._post_request(reference)
        if request is None:
            return problem
        offered = approved_platforms(request)
        chosen = platforms or offered
        extra = [p for p in chosen if p not in offered]
        if extra:
            return f"This card was not for {', '.join(extra)}; nothing was approved."
        stale = self._stale(request)
        if stale:
            self._refuse(reference, channel)
            return stale
        chosen = self._still_missing(asset_of(request), chosen)
        if not chosen:
            return "Already live everywhere it was approved for; nothing more to send."
        picked: tuple[tuple[str, str], ...] = (("platforms", ",".join(chosen)),)
        if when is not None:
            picked += (("scheduled_for", when.isoformat()),)
        try:
            self.executor.decide(reference, granted=True, via=_via(channel), chosen=picked)
        except ApprovalError as refusal:
            return str(refusal)
        named = " and ".join(p.capitalize() for p in chosen)
        later = f" for {when.astimezone(self.schedule.zone):%a %d %b %H:%M}" if when else ""
        if not self.decided(reference, True):  # no job holds it (a restart): publish from here
            self._run(request)
        return f"Approved for {named}{later}. The report follows."

    def _still_missing(self, asset_id: str, platforms: tuple[str, ...]) -> tuple[str, ...]:
        """The platforms of this approval the current version is not already on: the button
        sends only there, so a post live on Instagram is never posted to it twice."""
        asset = self.studio.assets.get(asset_id)
        if asset is None:
            return platforms
        version = version_of(self.studio.root, asset)
        live = {
            p.platform
            for p in self.studio.publishing.for_asset(asset_id)
            if p.status in SETTLED
            and p.content_version == version
            and p.mode == self.studio.publish_mode(asset.brand)
        }
        return tuple(p for p in platforms if p not in live)

    def reject(self, reference: str, channel: str) -> str:
        request = self.executor.approvals.get(reference)
        if request is None or request.tool != TOOL:
            return f"There is no post approval {reference}."
        self._refuse(reference, channel)
        if self.studio.assets.get(asset_of(request)) is not None:
            self.studio.reject(asset_of(request))
        self.decided(reference, False)
        return "Rejected. That post will never be published."

    def retry(self, reference: str) -> str:
        request = self.executor.approvals.get(reference)
        if request is None or request.tool != TOOL or request.outcome is not Outcome.USED:
            return "Only a post that was approved and sent can be retried."
        asset = self.studio.assets.get(asset_of(request))
        if asset is None:
            return "That post is gone."
        version = version_of(self.studio.root, asset)
        failed = [
            p.platform
            for p in self.studio.publishing.for_asset(asset.id)
            if p.approval_id == reference
            and p.status is PublicationStatus.FAILED
            and p.content_version == version
            and not p.error.startswith("cancelled")
        ]
        if not failed:
            return "Nothing failed for that post, so there is nothing to retry."
        by = request.decided_by.value if request.decided_by else ""
        with as_owner():  # his tap: the failed platforms only, the guard still runs
            results = self.studio.publishing.publish(
                asset.id, failed, reference, approved_by=by, member=OWNER
            )
        again = retry_rows(reference) if not all(r.ok for r in results) else ()
        self.send(report_text([r.line() for r in results]), again)
        return f"Retried {', '.join(failed)} only."

    # --- helpers -------------------------------------------------------------------------

    def _slot(self, asset_id: str, verb: str, rest: str) -> str:
        if verb == "now":
            return self.schedule.publish_now(asset_id)
        if verb == "cancel":
            return self.schedule.cancel(asset_id)
        if verb == "pick":
            rows = self.schedule.pick(asset_id)
            self.send(f"When should {asset_id} go out? Or reply: slot {asset_id} at <time>", rows)
            return "Pick a time above."
        if verb == "at":
            when = _when(rest, self.schedule.zone)
            return self.schedule.move(asset_id, when) if when else "Say: slot <id> at 202612101900"
        return "Use: slot <id> now, pick, cancel or at <time>."

    def _offer_times(self, reference: str) -> str:
        rows = schedule_rows(reference, self.now(), self.schedule.zone)
        self.send(f"When should it go out? Or reply: post {reference} at 202612101900", rows)
        return "Pick a time above."

    def _post_request(self, reference: str) -> tuple[Request | None, str]:
        request = self.executor.approvals.get(reference)
        if request is None or request.tool != TOOL:
            return None, f"There is no post approval {reference}."
        status = request.status(self.now())
        if status is not Outcome.PENDING:
            return None, f"Approval {reference} is {status.value}; it cannot be used now."
        return request, ""

    def _stale(self, request: Request) -> str:
        """Why the card no longer shows the post as it is now, or empty when it still does."""
        asset = self.studio.assets.get(asset_of(request))
        if asset is None:
            return "That post is gone."
        result = self.qa.current(asset)
        current = version_of(self.studio.root, asset)
        shown = _VERSION.search(request.consequences)
        if shown and not current.startswith(shown.group(1)):
            return (
                "The post changed after this card was sent, so this approval is void. "
                "A fresh card comes once QA has checked the new version."
            )
        if result is None or not result.passed:
            return "This version has not passed QA, so it cannot be approved."
        return ""

    def _refuse(self, reference: str, channel: str) -> None:
        with contextlib.suppress(ApprovalError):  # decided or expired: it can never run
            self.executor.decide(reference, granted=False, via=_via(channel))

    def _run(self, request: Request) -> None:
        """No job holds the approval (a restart): publish from here, as his own tap.

        The call must be the one he approved, so the inputs are found among the ways the
        manager could have written them; none fitting means nothing is sent.
        """
        inputs = matching_inputs(self.executor, self.studio, request)
        if inputs is None:
            self.send("Approved, but the post could not be matched to it; nothing was sent.", ())
            return
        done = carry_out(self.executor, request, inputs)
        if isinstance(done, Action) and done.result is Result.REFUSED:
            self.send(f"Not published: {done.error}", ())


def _parts(raw: str) -> tuple[str, str, str, str]:
    words = raw.strip().split(maxsplit=3)
    kind, reference = words[0].lower(), words[1].lower()
    verb = words[2].lower() if len(words) > 2 else ""  # noqa: PLR2004 - kind, id, verb
    rest = words[3] if len(words) > 3 else ""  # noqa: PLR2004
    return kind, reference, verb, rest


def _when(text: str, zone: object) -> datetime | None:
    digits = "".join(ch for ch in text if ch.isdigit())
    try:
        moment = datetime.strptime(digits[:12], "%Y%m%d%H%M")
    except ValueError:
        return None
    return moment.replace(tzinfo=zone)  # type: ignore[arg-type]


def _via(channel: str) -> Channel:
    return CHANNELS.get(channel, Channel.TELEGRAM)


def answer(intake: Any, raw: str, channel: str) -> str:
    """The router's entry: a post or slot command, with its edit and regenerate paths wired to
    the router's own request-for-changes flow (the approval refused, the manager told)."""
    posts: PostCommands | None = getattr(intake, "posts", None)
    if posts is None:
        return "Post approvals are not set up."
    if GHUMR_CALLBACK.fullmatch(raw.strip()):
        return posts.ghumr_button(raw, channel)
    return posts.handle(
        raw,
        channel,
        lambda ref: intake._ask_for_changes(f"changes {ref}", channel),
        lambda ref, note: send_changes(intake.execution, intake.team, ref, note, channel),
    )
