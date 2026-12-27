"""The words that are acted on here, at once: "stop" alone, and "emergency stop".

Only a turn that is nothing but the word counts (the wake name and a filler such as "please"
aside): "stop the music" is for the model. Compared like the resume phrases, so Devanagari
and the usual spellings match.
"""

from __future__ import annotations

import re

from aos.voice_app.romanize import romanize
from aos.voice_app.standby import _words
from aos.voice_app.wake import aliases_for, sounds, tokens

STOP = "stop"
EMERGENCY = "emergency"

_STOP = (
    "stop", "stop it", "stop now", "enough", "quiet",
    "ruko", "ruk", "ruk jao", "ruk ja", "rukiye",
    "bas", "bas karo", "chup", "chup karo",
    "स्टॉप", "रुकिए",
)  # fmt: skip
_EMERGENCY = ("emergency stop", "इमरजेंसी स्टॉप", "एमरजेंसी स्टॉप", "इमर्जेंसी स्टॉप")
_FILLERS = (
    "hey", "ok", "okay", "please", "sir", "boss", "handsome", "arre", "are", "abhi", "no", "nahi",
)  # fmt: skip

_STOPS = frozenset(tuple(_words(p)) for p in _STOP)
_EMERGENCIES = frozenset(tuple(_words(p)) for p in _EMERGENCY)
_SKIPPED = frozenset(w for f in _FILLERS for w in _words(f))


def _without_name(text: str, name: str, extra: tuple[str, ...]) -> str:
    target = "".join(t.word for t in tokens(name))
    if not target:
        return text
    aliases = aliases_for(target) | {romanize(re.sub(r"\s+", "", a.lower())) for a in extra}
    said = [t.word for t in tokens(text)]
    return " ".join(w for w in said if not sounds(romanize(w), target, aliases))


def kind(text: str, name: str, extra: tuple[str, ...] = ()) -> str:
    """STOP or EMERGENCY when the turn is only that, else ""."""
    words = [w for w in _words(_without_name(text, name, extra)) if w not in _SKIPPED]
    said = [w for i, w in enumerate(words) if i == 0 or w != words[i - 1]]  # "stop stop"
    if tuple(said) in _EMERGENCIES or tuple(words) in _EMERGENCIES:
        return EMERGENCY
    return STOP if tuple(said) in _STOPS else ""
