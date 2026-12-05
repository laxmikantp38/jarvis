"""Wiring for reminders that are heard: voice notes on the bot, calls from the assistant's account.

Voice notes use the same speech as everything else (ElevenLabs in the speaker's own voice from
`[voice.members]`, Magpie behind it). Calls are built only when `[telegram_caller] enabled`
and its keychain credentials exist; that is checked at every call, so a login done while the
service runs counts from the next reminder.
"""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from aos.adapters.channel.telegram_caller import caller_from
from aos.adapters.notification.voice_delivery import CallDesk, CallRules, VoiceCourier
from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.app.events.bus import EventBus, announcer
from aos.common.timeutil import utc_now
from aos.entrypoints.service.media_wiring import Media
from aos.ports.caller import Caller


class Spoken(TypedDict):
    voice: VoiceCourier | None
    calls: CallDesk | None


def spoken_delivery(settings: Settings, media: Media | None, bus: EventBus) -> Spoken:
    """The notifier's voice courier and call desk; both None where nothing can speak."""
    if media is None or not settings.is_live:
        return Spoken(voice=None, calls=None)
    members = settings.voice.members
    voice = media.voice

    def speak(words: str, speaker: str) -> Path:
        return voice.voice_note(words, members.get(speaker, ""))

    announce = announcer(bus)
    courier = VoiceCourier(speak, announce, enabled=settings.telegram.voice_messages)
    cfg = settings.telegram_caller
    store = KeyringSecretStore()

    def caller() -> Caller | None:
        return caller_from(store, cfg.call_target, enabled=cfg.enabled)

    rules = CallRules(
        ring_seconds=cfg.ring_seconds,
        retry_after_min=cfg.retry_after_min,
        max_per_hour=cfg.max_per_hour,
        max_per_day=cfg.max_per_day,
    )
    calls = CallDesk(caller, courier, utc_now, rules, announce=announce)
    return Spoken(voice=courier, calls=calls)
