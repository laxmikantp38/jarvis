"""Do not disturb: the voice stands by, silent, until the owner says he is back.

The live tool `stand_by` starts it ("I'm going on a call", "chup raho"). While it lasts the wake
gate opens nothing on the plain wake word, a team wake or a double clap. It ends only when an
utterance has both the wake name and a resume phrase ("<name>, I'm back", "call khatam"), when
the owner clicks the header mic icon, when the minutes he gave run out, or with a Telegram
live call. The state is kept in the voice's memory file, so a restart keeps it.

Phrases are compared as plain Latin words: Devanagari is romanized first and spellings folded
(w/v, doubled letters), so "वापस आ गया", "wapas aa gaya" and "vapas a gaya" are the same.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from aos.common.timeutil import utc_now
from aos.voice_app.romanize import romanize
from aos.voice_app.wake import aliases_for, sounds, tokens

STAND_BY = "stand_by"
MAX_MINUTES = 4 * 60.0
DEFAULT_MINUTES = 120.0
"""With no length given it still ends by itself: a forgotten stand-by must not leave him unheard."""

RESUME_PHRASES = (
    "i am back", "im back", "i m back",
    "call over", "call is over", "call ended", "call is ended", "call has ended",
    "call done", "call is done", "call finished", "call is finished", "call has finished",
    "call khatam",
    "meeting over", "meeting is over", "meeting ended", "meeting is ended", "meeting done",
    "meeting finished", "meeting khatam",
    "you can talk", "you can speak", "ab bolo", "ab bol sakte",
    "vapas a gaya", "vapas a gayi", "vapas agaya", "vapas agayi",
)  # fmt: skip
"""Matched as whole words in a row, anywhere in the utterance, after `_fold`."""

ALIASES = {
    "kol": "cal", "kal": "cal", "kaal": "cal",
    "khatm": "khatam", "khtam": "khatam", "khatma": "khatam", "khattam": "khatam",
    "ai": "i", "em": "am", "baik": "back", "bek": "back", "bak": "back",
    "ovar": "over", "dan": "done", "tok": "talk", "yu": "you", "kain": "can", "ken": "can",
    "gai": "gayi", "gye": "gaye", "mitting": "miting",
}  # fmt: skip
"""Romanized Hindi spellings of the same words (कॉल -> kol, बैक -> baik)."""


def _fold(word: str) -> str:
    plain = re.sub(r"[\W_\d]", "", romanize(word).lower()).replace("w", "v")
    plain = plain.replace("ee", "i").replace("oo", "u")
    plain = re.sub(r"(.)\1+", r"\1", plain)  # aa -> a, ll -> l
    return ALIASES.get(plain, plain)


def _words(text: str) -> list[str]:
    return [w for w in (_fold(t.word) for t in tokens(text)) if w]


_PHRASES = tuple(tuple(_words(p)) for p in RESUME_PHRASES)


def _has_phrase(words: list[str]) -> bool:
    for phrase in _PHRASES:
        size = len(phrase)
        if any(tuple(words[i : i + size]) == phrase for i in range(len(words) - size + 1)):
            return True
    return False


def _has_name(text: str, name: str, extra: tuple[str, ...]) -> bool:
    """The wake name anywhere in the utterance, with the wake gate's own sound-alikes."""
    parts = [t.word for t in tokens(name)]
    target = "".join(parts)
    if not target:
        return False
    aliases = aliases_for(target) | {romanize(re.sub(r"\s+", "", a.lower())) for a in extra}
    heard = [romanize(t.word) for t in tokens(text)]
    for start in range(len(heard)):
        for count in range(1, len(parts) + 2):
            if start + count > len(heard):
                break
            if sounds("".join(heard[start : start + count]), target, aliases):
                return True
    return False


def resumes(heard: str, name: str, extra: tuple[str, ...] = ()) -> bool:
    """True when one utterance has both the wake name and a resume phrase."""
    return _has_name(heard, name, extra) and _has_phrase(_words(heard))


def minutes_of(value: Any) -> float | None:
    """The tool's `minutes` as a number in range, or None (until he says he is back)."""
    try:
        minutes = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(minutes) or minutes <= 0:
        return None
    return min(minutes, MAX_MINUTES)


@dataclass(frozen=True, slots=True)
class Quiet:
    since: datetime
    until: datetime | None
    """When it ends by itself; None means only a resume ends it."""
    why: str

    def expired(self, now: datetime | None = None) -> bool:
        return self.until is not None and (now or utc_now()) >= self.until

    @classmethod
    def starting(cls, minutes: float | None, why: str) -> Quiet:
        now = utc_now()
        return cls(now, now + timedelta(minutes=minutes or DEFAULT_MINUTES), why)

    def to_dict(self) -> dict[str, str]:
        until = self.until.isoformat() if self.until else ""
        return {"since": self.since.isoformat(), "until": until, "why": self.why}

    @classmethod
    def from_dict(cls, data: Any) -> Quiet | None:
        if not isinstance(data, dict) or not data.get("since"):
            return None
        try:
            since = datetime.fromisoformat(str(data["since"]))
            until = datetime.fromisoformat(str(data["until"])) if data.get("until") else None
        except ValueError:
            return None
        return cls(since, until, str(data.get("why", "")))

    def describe(self) -> str:
        if self.until is None:
            return self.why or "until he is back"
        left = max(0, round((self.until - utc_now()).total_seconds() / 60))
        return f"{self.why + ', ' if self.why else ''}{left} min left"
