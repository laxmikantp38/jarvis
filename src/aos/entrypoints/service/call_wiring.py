"""Wiring for "call me": one call now through the notifier's call desk, the switch still in charge.

The request is critical because he asked for it, so quiet hours and modes do not hold it back;
the global switch does, and the call desk's limits do. A call the desk will not place becomes a
voice note there, and the sentence returned says so.

Asked without a fixed message, the call is live (`live_call_wiring`): he talks and the voice
acts on the call. Without the live voice's key it falls back to saying the words.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime

from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.app.notification.call_owner_tool import TITLE, Ring
from aos.domain.scheduling.trigger import Delivery, NotificationClass
from aos.app.growth.brevity import one_line
from aos.app.growth.plan import plan_text
from aos.domain.execution.approval import Request
from aos.domain.execution.permission import PLAN_TOOL
from aos.ports.caller import CallResult, StartTalk
from aos.ports.notification import NotificationRequest

LiveStarts = Callable[..., StartTalk | None]
"""The conversation builder for a live call now (optionally as a member: member, opening,
limit in seconds); None when a live call is not possible."""

RINGING = "Ringing him now on Telegram."
RINGING_LIVE = "Ringing him now on Telegram for a live talk: he gives his instructions on the call."
NO_LIVE = "Ringing him now on Telegram with the message (a live talk needs the Gemini key)."
ON_A_CALL = "Not calling: he is on a call with you right now."


def owner_ring(
    notifier: ChannelNotifier, now: Callable[[], datetime], talks: LiveStarts | None = None
) -> Ring:
    def ring(words: str, speaker: str, live: bool = False) -> tuple[bool, str]:
        moment = now()
        request = NotificationRequest(
            dedupe_key=f"call-owner:{moment.isoformat()}",
            title=TITLE,
            body=words,
            notification_class=NotificationClass.CRITICAL,
            due_at=moment,
            deliver=Delivery.CALL,
            speaker=speaker,
        )
        blocked = notifier.blocked_now(request)
        if blocked:
            return False, f"Not calling: {blocked}."
        start = talks() if live and talks is not None else None
        if start is not None and notifier.on_a_call():
            return False, ON_A_CALL
        refusal = notifier.call_refusal()
        if start is not None:
            placed = notifier.talk_now(request, words, start, _settled)
        else:
            placed = notifier.call_now(request, words, _settled)
        if not placed:
            voice = replace(
                request, dedupe_key=f"{request.dedupe_key}:voice", deliver=Delivery.VOICE
            )
            notifier.send_now(voice)
            return True, "Calls are not set up here, so a voice note went instead."
        if refusal:
            return True, f"Not ringing ({refusal}), so a voice note is on its way instead."
        if start is not None:
            return True, RINGING_LIVE
        return True, NO_LIVE if live else RINGING

    return ring


def _settled(result: CallResult | None) -> None:
    """The call desk logs every outcome itself (`notify.call`); nothing more to do here."""


def opening_for(name: str, request: Request | None) -> str:
    """The one short sentence a member opens their call with: who, and what it is about."""
    if request is None:
        return f"{name} here. I have something waiting for your approval."
    if request.tool == PLAN_TOOL:
        return f"{name} here. Today's plan: {one_line(plan_text(request), 140)}"
    from aos.app.growth.ideas import title_of  # noqa: PLC0415

    return f"{name} here. An idea for you: {one_line(title_of(request), 100)}"


def member_talk(
    notifier: ChannelNotifier,
    starts: LiveStarts,
    approval_of: Callable[[str], Request | None],
    name_of: Callable[[str], str],
    *,
    enabled: bool = True,
    limit_s: float = 180.0,
) -> Callable[
    [str, NotificationRequest, str, Sequence[str], Callable[[CallResult | None], None]], bool
]:
    """A call about one member's own item is that member's: their voice, their opening line, a
    live discussion capped at `limit_s`. Without the live voice it reads the words in their
    voice instead. The notifier's own rules (switch, quiet hours, call limits) apply as ever."""

    def talk_as(
        member: str,
        request: NotificationRequest,
        words: str,
        approvals: Sequence[str],
        on_result: Callable[[CallResult | None], None],
    ) -> bool:
        asked = approval_of(approvals[0]) if approvals else None
        start = starts(member, opening_for(name_of(member), asked), limit_s) if enabled else None
        if start is None or notifier.on_a_call():
            return notifier.call_now(request, words, on_result)
        return notifier.talk_now(request, words, start, on_result)

    return talk_as
