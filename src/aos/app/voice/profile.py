"""Which voice speaks each language, kept between runs.

`[voice]` in config.toml gives the starting point; what the owner picks in the
AI Control Center is saved beside the other runtime state and wins from then on.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from aos.domain.voice import pronounce as names

log = logging.getLogger(__name__)

MIN_RATE, MAX_RATE = 0.7, 1.3
VOICE_PREFIX = "Magpie-Multilingual."
MAX_NAME = 80
MAX_ELEVEN_ID = 40


class ProfileError(ValueError):
    """A voice choice that cannot be accepted. Says what is wrong."""


@dataclass(frozen=True, slots=True)
class Profile:
    hindi: str
    english: str
    rate: float = 1.0
    spoken_replies: bool = False
    eleven_english: str = ""
    """ElevenLabs voice id for English (the primary engine); empty uses the engine's default."""
    eleven_hindi: str = ""
    pronounce: dict[str, dict[str, str]] = field(default_factory=names.seeded)


def checked(profile: Profile) -> Profile:
    for label, voice in (("Hindi", profile.hindi), ("English", profile.english)):
        if not voice.startswith(VOICE_PREFIX) or len(voice) > MAX_NAME:
            msg = f"{voice!r} is not a {label} voice name"
            raise ProfileError(msg)
    for voice in (profile.eleven_english, profile.eleven_hindi):
        if voice and not (voice.isalnum() and len(voice) <= MAX_ELEVEN_ID):
            msg = f"{voice!r} is not an ElevenLabs voice id"
            raise ProfileError(msg)
    try:
        table = names.check(profile.pronounce)
    except ValueError as bad:
        raise ProfileError(str(bad)) from None
    profile = replace(profile, pronounce=table)
    if not MIN_RATE <= profile.rate <= MAX_RATE:
        msg = f"the speaking rate must be between {MIN_RATE} and {MAX_RATE}"
        raise ProfileError(msg)
    return profile


class ProfileStore:
    def __init__(self, defaults: Profile, file: Path) -> None:
        self._defaults = defaults
        self._file = file
        self._lock = threading.Lock()

    def get(self) -> Profile:
        with self._lock:
            try:
                saved = json.loads(self._file.read_text("utf-8"))
                return checked(replace(self._defaults, **_known(saved)))
            except (OSError, ValueError, TypeError):
                return self._defaults

    def save(self, profile: Profile) -> Profile:
        profile = checked(profile)
        with self._lock:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(json.dumps(asdict(profile)), "utf-8")
        return profile


def _known(saved: object) -> dict[str, Any]:
    fields = tuple(Profile.__dataclass_fields__)
    return {k: v for k, v in saved.items() if k in fields} if isinstance(saved, dict) else {}
