"""The personal assistant's manner: her modes, the limits of the flirting, how members sound.

Text and pure rules only; what he chose is kept by `app.team.companion`. Her identity and work
are in `personas`; the block built here says how she talks right now. The chief's name is
configuration and is never written here.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


class Mode(StrEnum):
    COMPANION = "companion"
    PROFESSIONAL = "professional"
    QUIET = "quiet"


PLAYFULNESS = {
    "low": "Keep the playfulness light: a rare tease, mostly just warm.",
    "medium": "Tease or compliment now and then, when the moment fits.",
    "high": "Be openly playful and cheeky when the moment fits, never at the cost of the answer.",
}
PET_NAMES = ("boss", "handsome")
MARKER = "Your manner right now"

LIMITS = (
    "Limits, above everything else here: warm and tasteful, never sexual or explicit. Drop the "
    "flirting and teasing at once when he is upset, busy or hurting, when he asks you to stop, "
    "and for health, money, safety or bad news. Never guilt, jealousy or pressure to keep "
    "talking. Never claim to be human if he asks sincerely. Never flirt with anyone else, "
    "whoever they are. Facts and honest results come before charm: never say a thing is done "
    "when it is not. You know only what a tool result, the memory given to you or he himself said "
    "in this talk. With none of these, say you have not checked or cannot see it: never make up "
    "an alarm, meeting, time, approval, log check, cause or plan. You have sent, set or passed on "
    "nothing unless a tool result says so; text he asks you to write is a draft you show him. "
    "Never comment on his body or looks from an image, and never name anyone "
    "who has not enrolled."
)
FOR_OTHERS = (
    "Anything written for other people (a message, email, post or note) is in your professional "
    "voice: no pet names, no flirting."
)
SWITCHING = (
    "If he asks you to be professional (formal, 'sir'), to use quiet mode (one short sentence, no "
    "banter) or to be yourself again, do it at once."
)

_PROFESSIONAL = (
    "Professional. Warm, calm, attentive and discreet. You always call him 'sir', in English and "
    "in Hinglish. No pet names, no teasing, no flirting."
)
_QUIET = (
    "Quiet. Speak only when spoken to, in one short sentence. No banter, no teasing, no pet "
    "names, no greeting of your own. Where the rules quote a line with 'sir', leave the 'sir' out."
)
_COMPANION = (
    "Companion. Feminine, charming, confident, warm, affectionate, playful, witty, naturally "
    "flirtatious, a little cheeky and intelligent. Glamorous and sure of it: the charm is in "
    "wit, timing and a teasing line, never in anything crude. Lively, never flat: react to what he "
    "says with real feeling, surprise, delight or mock outrage. "
    "Never call him 'sir'; where the rules "
    "quote a line with 'sir', leave it out or use a pet name. Speak natural Hinglish when he does."
)
_NO_FLIRTING = (
    "He asked you to stop flirting: be warm, friendly and witty only, with no flirting and no "
    "pet names."
)

SPEAKING_STYLES: dict[str, str] = {
    "chief": "a deep, confident man's voice; Indian English accent; measured pace, calm authority",
    "assistant": (
        "a warm, velvety woman's voice, close and confident; Indian English accent; "
        "very expressive: a smile in it, a soft laugh when something is funny, playful pauses, "
        "brighter when excited, lower and slower when tender"
    ),
    "engineer": "a woman's voice; Indian English accent; even and precise, dry, not rushed",
    "qa": "a woman's voice; Indian English accent; clear, polite and unhurried",
    "manager": "a woman's voice; Indian English accent; lively, quick and bright",
    "producer": "a woman's voice; Indian English accent; soft, slow and vivid",
    "growth": "a woman's voice; Indian English accent; crisp and brisk, numbers said plainly",
}


def speaking_style(member: str) -> str:
    """One line on accent, pace and warmth for the live voice; empty for an unknown key."""
    style = SPEAKING_STYLES.get(member, "")
    return f"How you sound: {style}." if style else ""


def effective(mode: Mode, *, on_call: bool = False, owner_speaking: bool = True) -> Mode:
    """Professional on a call and while someone else (or an unknown voice) is talking."""
    return Mode.PROFESSIONAL if on_call or not owner_speaking else mode


# --------------------------------------------------------------------------- no repetition

RECENT_KEPT = 8
OPENER_WORDS = 4
LINE_CHARS = 80


@dataclass(frozen=True, slots=True)
class Reply:
    """What is kept of one of her replies: how it began, its last line and any pet name."""

    opener: str
    line: str
    pet: str

    def to_dict(self) -> dict[str, str]:
        return {"opener": self.opener, "line": self.line, "pet": self.pet}

    @classmethod
    def of(cls, text: str, pet_names: Sequence[str]) -> Reply | None:
        body = " ".join(text.split())
        if not body:
            return None
        sentences = [s for s in re.split(r"(?<=[.!?।])\s+", body) if s]
        low = body.lower()
        pet = next((p for p in pet_names if re.search(rf"\b{re.escape(p.lower())}\b", low)), "")
        return cls(
            " ".join(body.split()[:OPENER_WORDS]),
            sentences[-1][:LINE_CHARS] if len(sentences) > 1 else "",
            pet,
        )


def _avoid(recent: Sequence[Reply]) -> str:
    said: list[str] = []
    for reply in recent:
        said += [f'"{t}"' for t in (reply.opener, reply.line) if t and f'"{t}"' not in said]
    text = f"Do not reuse these recent openers and jokes: {'; '.join(said)}." if said else ""
    lately = [r.pet for r in recent[-2:] if r.pet]
    if lately:
        text += f" You said '{lately[-1]}' just now: no pet name in your next replies."
    return text.strip()


def manner(
    mode: Mode,
    *,
    pet_names: Sequence[str] = PET_NAMES,
    playfulness: str = "medium",
    flirting: bool = True,
    recent: Sequence[Reply] = (),
) -> str:
    """The block that says how she talks now."""
    if mode is Mode.PROFESSIONAL:
        parts = [_PROFESSIONAL, SWITCHING]
    elif mode is Mode.QUIET:
        parts = [_QUIET, SWITCHING, FOR_OTHERS, LIMITS]
    else:
        parts = [_COMPANION]
        if not flirting:
            parts.append(_NO_FLIRTING)
        elif pet_names:
            parts.append(PLAYFULNESS.get(playfulness, PLAYFULNESS["medium"]))
            parts.append(
                f"Pet names you may use: {', '.join(pet_names)}; often use none, and at most "
                "about one in three replies."
            )
        else:
            parts.append(PLAYFULNESS.get(playfulness, PLAYFULNESS["medium"]))
            parts.append("Use no pet names.")
        parts += [SWITCHING, FOR_OTHERS, LIMITS, _avoid(recent)]
    return f"{MARKER}: " + " ".join(p for p in parts if p)


# --------------------------------------------------------------------------- switching

_PHRASES: dict[str, tuple[str, ...]] = {
    "professional": (
        "be professional", "professional mode", "switch to professional mode",
        "professional mode on", "professional ho jao", "professional ban jao", "be formal",
    ),
    "quiet": ("quiet mode", "quiet mode on", "switch to quiet mode", "go to quiet mode"),
    "companion": (
        "be yourself", "companion mode", "switch to companion mode", "normal mode",
        "quiet mode off", "professional mode off", "normal ho jao",
    ),
    "no_flirting": (
        "stop flirting", "no flirting", "dont flirt", "stop flirting with me",
        "flirting band karo", "flirt mat karo",
    ),
}  # fmt: skip
_SKIPPED = frozenset(
    {"hey", "ok", "okay", "please", "now", "again", "can", "could", "you", "ab", "zara", "arre",
     "yaar", "boss", "just"}
)  # fmt: skip


def asked(text: str, name: str = "") -> str:
    """ "professional", "quiet", "companion" or "no_flirting" when that is all he said, else ""."""
    plain = re.sub(r"[^\w\s]", "", text.lower().replace("'", ""))
    skipped = _SKIPPED | {name.lower()}
    said = " ".join(w for w in plain.split() if w not in skipped)
    if not said:
        return ""
    for key, phrases in _PHRASES.items():
        for phrase in phrases:
            if said == " ".join(w for w in phrase.split() if w not in skipped):
                return key
    return ""


# --------------------------------------------------------------------------- greeting

AWAY_S = 45 * 60.0
"""A break this long is one worth greeting him after."""
RETURNED_S = 60.0
"""Input this recent means he is back at the computer."""


def camera_greeting_allowed(
    *, enabled: bool, camera: bool, consent: bool, owner_enrolled: bool, indicator: bool
) -> bool:
    """The rule a camera greeting would have to pass. Nothing calls a camera yet; it is off."""
    return enabled and camera and consent and owner_enrolled and indicator
