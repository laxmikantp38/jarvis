"""Wiring for "call me": one call now through the notifier's call desk, the switch still in charge.

The request is critical because he asked for it, so quiet hours and modes do not hold it back;
the global switch does, and the call desk's limits do. A call the desk will not place becomes a
voice note there, and the sentence returned says so.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.app.notification.call_owner_tool import TITLE, Ring
from aos.domain.scheduling.trigger import Delivery, NotificationClass
from aos.ports.caller import CallResult
from aos.ports.notification import NotificationRequest


def owner_ring(notifier: ChannelNotifier, now: Callable[[], datetime]) -> Ring:
    def ring(words: str, speaker: str) -> tuple[bool, str]:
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
        refusal = notifier.call_refusal()
        if not notifier.call_now(request, words, _settled):
            voice = replace(
                request, dedupe_key=f"{request.dedupe_key}:voice", deliver=Delivery.VOICE
            )
            notifier.send_now(voice)
            return True, "Calls are not set up here, so a voice note went instead."
        if refusal:
            return True, f"Not ringing ({refusal}), so a voice note is on its way instead."
        return True, "Ringing him now on Telegram."

    return ring


def _settled(result: CallResult | None) -> None:
    """The call desk logs every outcome itself (`notify.call`); nothing more to do here."""
