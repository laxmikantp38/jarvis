"""A decision spoken on a call, held to the same standard as one typed on Telegram.

Kabir rings the owner about his plan or idea and they talk it through. What he decides on the
call reaches the approval only through here:

- refuse: the approval is refused and the job goes back to Kabir, who makes a different plan;
- changes: the same, with the owner's note, so the plan is revised;
- approve: counts only once it was read back and he said "confirm" - two steps, the second
  accepted only for the same approval and decision, a few seconds after the first and within two
  minutes. Anything else (a question, an unclear answer) is never an approval.

Only Kabir's own plan and idea approvals can be decided here. Nothing outward happens as a result:
each post still needs its own publish approval. The note is trimmed and stripped of anything that
looks like a secret before it is kept.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any

from aos.app.growth.brevity import compact
from aos.domain.execution.approval import ApprovalError, Channel, Outcome, Request
from aos.domain.execution.brief import POST_MARK
from aos.domain.execution.permission import IDEA_TOOL, PLAN_TOOL

MIN_CONFIRM = timedelta(seconds=5)
CONFIRM_WITHIN = timedelta(minutes=2)
NOTE_MAX = 300
APPROVE, REFUSE, CHANGES = "approve", "refuse", "changes"
_SECRET = re.compile(
    r"(?i)(?:key|token|password|secret|passcode)\S*\s*[:=]?\s*\S+|\b[A-Za-z0-9_\-]{24,}\b"
)


def redact(note: str) -> str:
    """The note as kept: one trimmed line, anything key- or token-like removed."""
    return compact(_SECRET.sub("[removed]", note), NOTE_MAX).replace("\n", " ")


class SpokenDecisions:
    def __init__(  # noqa: PLR0913 - the collaborators, all callables so it stays testable
        self,
        pending: Callable[[], Iterable[Request]],
        decide: Callable[[str, bool], object],
        resume: Callable[[str, bool], object],
        change: Callable[[str, str], object],
        now: Callable[[], datetime],
        tools: frozenset[str] = frozenset({PLAN_TOOL, IDEA_TOOL}),
    ) -> None:
        self._pending = pending
        self._decide = decide
        self._resume = resume
        self._change = change
        self._now = now
        self._tools = tools
        self._staged: tuple[str, datetime] | None = None

    def decide(self, decision: str, note: str = "", *, confirmed: bool = False) -> dict[str, Any]:
        said = decision.strip().lower()
        request = self._waiting()
        if request is None:
            return {"ok": False, "message": "nothing of yours is waiting on him"}
        if said == APPROVE:
            return self._approve(request, confirmed)
        self._staged = None
        if said == REFUSE:
            return self._refuse(request, note)
        if said == CHANGES:
            return self._changes(request, note)
        return {"ok": False, "message": "the decision is approve, refuse or changes"}

    # --- approve: read back, then confirm ----------------------------------------------------

    def _approve(self, request: Request, confirmed: bool) -> dict[str, Any]:
        now = self._now()
        if not confirmed:
            self._staged = (request.id, now)
            return {
                "ok": True,
                "readback": f"Approve {_what(request)}?",
                "next": "read this to him; only if he then says confirm, call again with "
                "confirmed true. Nothing is approved yet.",
            }
        staged, self._staged = self._staged, None
        if staged is None or staged[0] != request.id:
            return {"ok": False, "message": "read it back to him first; nothing was approved"}
        age = now - staged[1]
        if age < MIN_CONFIRM or age > CONFIRM_WITHIN:
            return {"ok": False, "message": "ask him to confirm after the read-back, then call again"}
        try:
            self._decide(request.id, True)
        except ApprovalError as refusal:
            return {"ok": False, "message": str(refusal)}
        self._resume(request.id, True)
        return {"ok": True, "message": "approved; carry on with it"}

    # --- refuse and changes: back to Kabir to make a different one ---------------------------

    def _refuse(self, request: Request, note: str) -> dict[str, Any]:
        try:
            self._decide(request.id, False)
        except ApprovalError as refusal:
            return {"ok": False, "message": str(refusal)}
        kept = redact(note)
        if kept:  # his reason travels with the refusal so the next one is different
            self._change(request.id, f"He refused it on the call: {kept}")
        else:
            self._resume(request.id, False)
        return {"ok": True, "message": "refused; make a different one, do not stop"}

    def _changes(self, request: Request, note: str) -> dict[str, Any]:
        kept = redact(note)
        if not kept:
            return {"ok": False, "message": "ask him what he wants changed"}
        try:
            self._decide(request.id, False)
        except ApprovalError as refusal:
            return {"ok": False, "message": str(refusal)}
        self._change(request.id, kept)
        return {"ok": True, "message": "sent back with his changes; revise and send again"}

    def _waiting(self) -> Request | None:
        now = self._now()
        open_ = [
            r
            for r in self._pending()
            if r.tool in self._tools and r.status(now) is Outcome.PENDING
        ]
        return max(open_, key=lambda r: r.requested_at, default=None)


def _what(request: Request) -> str:
    text = request.consequences.split(POST_MARK, 1)[1] if POST_MARK in request.consequences else ""
    kind = "today's plan" if request.tool == PLAN_TOOL else "this idea"
    return f"{kind}: {compact(text.replace(chr(10), '; '), 160)}"
