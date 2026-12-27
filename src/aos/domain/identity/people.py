"""Who has enrolled: their name, role, recorded consent and templates. Pure data and checks.

A profile exists only because the person enrolled themselves. The role is a label for the
speaker note; nothing here, or anywhere it is used, grants a permission.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any

VOICE, FACE = "voice", "face"
KINDS = (VOICE, FACE)
NAME_LIMIT = 60
NOTE_LIMIT = 200

CONSENT_VERSION = "2026-12-27"
"""Changes whenever the wording below does; each profile records the wording it agreed to."""
CONSENT_TEXT = (
    "I agree that this computer keeps a mathematical template of my {what} so the assistant can "
    "recognise me. The recording itself is not kept. The template is encrypted, stays on this "
    "computer, and is used only to say who is speaking: it never approves anything. I can have "
    "it deleted at any time in Settings, and it is then removed at once."
)
STATEMENT = "Recognition is a convenience. It never approves anything."
NO_LIVENESS = "Face recognition cannot tell a person from a photo of them."

_NAME = re.compile(r"[^\W\d_]([^\W\d_]|[ .'\-\u200c\u200d]|[\u0300-\u036f\u0900-\u0dff])*")
"""Letters, spaces and simple marks only: the name goes into a note the member reads."""


class IdentityRefused(ValueError):
    """The request cannot be done; the message is safe to show and names no one."""


class Role(StrEnum):
    OWNER = "owner"
    FAMILY = "family"
    TEAM = "team"
    GUEST = "guest"


@dataclass(frozen=True, slots=True)
class Consent:
    given_by: str
    at: datetime
    version: str
    voice: bool
    face: bool

    def covers(self, kind: str) -> bool:
        return self.voice if kind == VOICE else self.face


@dataclass(frozen=True, slots=True)
class Template:
    """One modality's mean embedding. Never shown, logged or returned by the API."""

    vector: tuple[float, ...] = field(repr=False)
    spread: float
    """How close the samples were to their mean (cosine), the lowest one."""
    samples: int
    model: str
    """Which model made it; another model's embeddings cannot be compared with it."""


@dataclass(frozen=True, slots=True)
class Profile:
    id: str
    name: str
    role: Role
    consent: Consent
    enrolled_at: datetime
    voice: Template | None = field(default=None, repr=False)
    face: Template | None = field(default=None, repr=False)
    note: str = ""
    """The owner's own words about this person; information only."""

    def template(self, kind: str) -> Template | None:
        return self.voice if kind == VOICE else self.face

    def without(self, kind: str) -> Profile | None:
        """The profile once consent for `kind` is withdrawn; None when nothing is left."""
        if kind == VOICE:
            kept = replace(self, voice=None, consent=replace(self.consent, voice=False))
        else:
            kept = replace(self, face=None, consent=replace(self.consent, face=False))
        return kept if kept.voice or kept.face else None


@dataclass(frozen=True, slots=True)
class Deletion:
    """All that stays of a deleted profile or template: when, and what kind. Never who."""

    at: datetime
    what: str


@dataclass(frozen=True, slots=True)
class People:
    """Everything in the store."""

    profiles: tuple[Profile, ...] = ()
    deletions: tuple[Deletion, ...] = ()
    revision: int = 0

    def find(self, profile_id: str) -> Profile:
        for profile in self.profiles:
            if profile.id == profile_id:
                return profile
        raise IdentityRefused("There is no such profile.")

    def owner(self) -> Profile | None:
        return next((p for p in self.profiles if p.role is Role.OWNER), None)

    def put(self, profile: Profile) -> People:
        kept = tuple(p for p in self.profiles if p.id != profile.id)
        return replace(self, profiles=(*kept, profile))

    def drop(self, profile_id: str, at: datetime) -> People:
        self.find(profile_id)
        kept = tuple(p for p in self.profiles if p.id != profile_id)
        return replace(
            self, profiles=kept, deletions=(*self.deletions, Deletion(at, "profile"))
        )


def clean_name(value: str) -> str:
    name = " ".join(value.split())
    if not name or len(name) > NAME_LIMIT or not _NAME.fullmatch(name):
        raise IdentityRefused(f"Give a name in letters, up to {NAME_LIMIT} characters.")
    return name


def clean_note(value: str) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in value).split())[:NOTE_LIMIT]


def role_of(value: str) -> Role:
    try:
        return Role(value)
    except ValueError as unknown:
        raise IdentityRefused("Choose a role: owner, family, team or guest.") from unknown


def consent_from(asked: dict[str, Any], name: str, at: datetime) -> Consent:
    """The consent as recorded: given by the person being enrolled, for the current wording."""
    given_by = clean_name(str(asked.get("given_by") or ""))
    if given_by.casefold() != name.casefold():
        raise IdentityRefused("The person being enrolled must give the consent themselves.")
    if asked.get("version") != CONSENT_VERSION:
        raise IdentityRefused("The consent wording has changed. Read it again and agree to it.")
    voice, face = asked.get("voice") is True, asked.get("face") is True
    if not (voice or face):
        raise IdentityRefused("Nothing is enrolled without consent for voice or face.")
    return Consent(given_by, at, CONSENT_VERSION, voice, face)
