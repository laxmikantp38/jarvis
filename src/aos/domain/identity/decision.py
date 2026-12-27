"""Who the evidence points to, or that it points to nobody. Pure rules.

Below the threshold, or too close to a second profile, no name is given. Voice and face stay
two separate pieces of evidence; when they disagree the answer is `uncertain` and both are kept.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal

from aos.domain.identity.people import FACE, VOICE, Profile


class Status(StrEnum):
    RECOGNISED = "recognised"
    UNCERTAIN = "uncertain"
    UNKNOWN = "unknown"
    NOT_ENOUGH = "not_enough_speech"
    UNAVAILABLE = "not_available"


@dataclass(frozen=True, slots=True)
class Rule:
    accept: float
    """The cosine score a match must reach."""
    near: float
    """From here up to `accept` it is `uncertain`; below it, `unknown`."""
    margin: float
    """How far the next profile must be behind."""
    strong: float
    """From here the confidence word is "high"."""


VOICE_RULE = Rule(accept=0.60, near=0.45, margin=0.10, strong=0.72)
FACE_RULE = Rule(accept=0.70, near=0.45, margin=0.10, strong=0.80)


@dataclass(frozen=True, slots=True)
class Evidence:
    """What one modality said by itself."""

    kind: str
    status: Status
    profile_id: str = ""
    name: str = ""
    role: str = ""
    confidence: str = ""
    score: float = 0.0


@dataclass(frozen=True, slots=True)
class Identity:
    """The answer to "who is speaking?". It is information and authorises nothing."""

    status: Status
    evidence: tuple[Evidence, ...] = ()
    profile_id: str = ""
    name: str = ""
    role: str = ""
    confidence: str = ""
    mentioned: tuple[str, ...] = ()
    """People the words are about ("Call Sarthak"): never the speaker."""
    at: datetime | None = None

    @property
    def authorises(self) -> Literal[False]:
        """Always False: no approval, permission or power decision may rest on this."""
        return False


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    size = math.sqrt(math.sumprod(a, a) * math.sumprod(b, b))
    score = math.sumprod(a, b) / size if size else 0.0
    return score if math.isfinite(score) else 0.0


def judge(
    kind: str, vector: Sequence[float], model: str, profiles: Iterable[Profile], rule: Rule
) -> Evidence:
    """The one profile this clearly is, or no name at all."""
    scored = [
        (cosine(vector, found.vector), profile)
        for profile in profiles
        if (found := profile.template(kind)) is not None
        and found.model == model
        and profile.consent.covers(kind)
    ]
    if not scored:
        return Evidence(kind, Status.UNKNOWN)
    scored.sort(key=lambda pair: pair[0], reverse=True)
    best, profile = scored[0]
    second = scored[1][0] if len(scored) > 1 else -1.0
    score = round(best, 3)
    if best < rule.near:
        return Evidence(kind, Status.UNKNOWN, score=score)
    if best < rule.accept or best - second < rule.margin:
        return Evidence(kind, Status.UNCERTAIN, score=score)
    confidence = "high" if best >= rule.strong else "medium"
    return Evidence(
        kind, Status.RECOGNISED, profile.id, profile.name, profile.role.value, confidence, score
    )


def combine(
    evidence: Sequence[Evidence], mentioned: tuple[str, ...] = (), at: datetime | None = None
) -> Identity:
    """One answer from the pieces of evidence, which are all kept in it as they were.

    The voice says who speaks; a face only says who is in view, so it can contradict the voice
    but never names a speaker by itself.
    """
    kept = tuple(evidence)
    voice = next((e for e in kept if e.kind == VOICE), None)
    face = next((e for e in kept if e.kind == FACE), None)
    silent = (Status.UNAVAILABLE, Status.NOT_ENOUGH)
    status = voice.status if voice else Status.UNCERTAIN if face else Status.UNAVAILABLE
    if voice and face and face.status not in silent and voice.status not in silent:
        same = voice.status == face.status and voice.profile_id == face.profile_id
        status = status if same else Status.UNCERTAIN
    if voice is None or status is not Status.RECOGNISED:
        return Identity(status, kept, mentioned=mentioned, at=at)
    return Identity(
        status, kept, voice.profile_id, voice.name, voice.role, voice.confidence, mentioned, at
    )


def mentioned_in(text: str, names: Iterable[str]) -> tuple[str, ...]:
    """The known names (whole, or the first name) that the words mention, in spoken order."""
    found: list[tuple[int, str]] = []
    for name in dict.fromkeys(n for n in names if n.strip()):
        for form in (name, name.split()[0]):
            match = re.search(rf"(?<!\w){re.escape(form)}(?!\w)", text, re.IGNORECASE)
            if match:
                found.append((match.start(), name))
                break
    return tuple(name for _place, name in sorted(found))
