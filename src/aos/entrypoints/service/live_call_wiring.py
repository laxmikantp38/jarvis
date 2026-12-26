"""Wiring for live calls: "call me" becomes a voice conversation on the call itself.

Checked at every call: without the live voice's key (Gemini) there is no live call, and the call
says its message instead. When he answers, the PC voice pauses ("On a call") so two voices never
answer at once, and resumes when the call ends. A call whose live line was lost leaves him a
text. The voice modules are imported only when a call is answered.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime
from typing import Any

from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.adapters.system.settings import Settings
from aos.domain.scheduling.trigger import NotificationClass
from aos.entrypoints.service.call_wiring import LiveStarts
from aos.entrypoints.service.voice_wiring import VoiceLive
from aos.ports.audio import AudioPort
from aos.ports.caller import LiveTalk, StartTalk
from aos.ports.notification import NotificationRequest

log = logging.getLogger(__name__)

GEMINI_KEY = "gemini_api_key"
LOST_TEXT = (
    "Sorry sir, I lost my connection on the call. Tell me here what you need and I'll take it "
    "from there."
)

Announce = Callable[[str, dict[str, Any]], None]
Key = Callable[[], str | None]


def _keychain_key() -> str | None:
    from aos.adapters.system.keyring_secrets import KeyringSecretStore  # noqa: PLC0415

    return KeyringSecretStore().get(GEMINI_KEY)


def live_calls(  # noqa: PLR0913 - what one live call touches
    settings: Settings,
    voice: VoiceLive,
    notifier: ChannelNotifier,
    announce: Announce,
    now: Callable[[], datetime],
    *,
    key: Key = _keychain_key,
) -> LiveStarts:
    def began() -> None:
        voice.hold_for_call()
        announce(
            "notify.call",
            {"title": "Live call answered: talking", "outcome": "talking", "mode": "live"},
        )

    def ended(why: str) -> None:
        voice.release_after_call()
        if why.startswith("connection lost"):
            threading.Thread(target=_text, name="live-call-text", daemon=True).start()

    def _text() -> None:
        moment = now()
        try:
            notifier.send_now(
                NotificationRequest(
                    dedupe_key=f"live-call-lost:{moment.isoformat()}",
                    title="Call dropped",
                    body=LOST_TEXT,
                    notification_class=NotificationClass.IMPORTANT,
                    due_at=moment,
                )
            )
        except Exception:  # the call already ended; a failed text is logged, not raised
            log.warning("could not send the dropped-call text", exc_info=True)

    def ready(member: str = "", opening: str = "", limit_s: float = 0.0) -> StartTalk | None:
        """The conversation for a call now: the Chief of Staff's by default, or `member`'s own, opening
        with exactly `opening` and ending after `limit_s` seconds."""
        gemini = key()
        if not gemini:
            return None

        def start(audio: AudioPort) -> LiveTalk:
            from aos.voice_app.call_engine import CallHooks  # noqa: PLC0415 - only on a call
            from aos.voice_app.wiring import build_call  # noqa: PLC0415

            return build_call(
                settings, gemini, audio, CallHooks(began=began, ended=ended),
                member=member, opening=opening, limit_s=limit_s,
            )

        return start

    return ready
