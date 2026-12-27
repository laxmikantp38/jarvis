"""The one place that answers "who is speaking?", for every member.

It knows only people who enrolled themselves and says `unknown` for everybody else. Its answer
is a note, never a permission: nothing that approves, allows or powers anything imports it.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime

from aos.app.identity.diarise import turns_in
from aos.app.identity.speech import MIN_SPEECH_S, find_speech
from aos.domain.identity.decision import (
    FACE_RULE,
    VOICE_RULE,
    Evidence,
    Identity,
    Rule,
    Status,
    combine,
    judge,
    mentioned_in,
)
from aos.domain.identity.people import (
    FACE,
    KINDS,
    VOICE,
    Deletion,
    IdentityRefused,
    People,
    Profile,
    clean_name,
    clean_note,
)
from aos.ports.identity import (
    Camera,
    FaceEmbedder,
    Frame,
    IdentityStore,
    ModelMissing,
    VoiceEmbedder,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Spoken:
    """One turn of a talk and who it sounded like."""

    speaker: int
    seconds: float
    who: Identity


@dataclass
class IdentityEngine:
    store: IdentityStore
    voice: VoiceEmbedder
    face: FaceEmbedder
    camera: Camera
    now: Callable[[], datetime]
    voice_rule: Rule = VOICE_RULE
    face_rule: Rule = FACE_RULE
    changed: Callable[[], None] = field(default=lambda: None, repr=False)
    """Told of each change to who is known, for the process the talk runs in."""
    epoch: int = 0
    """Counts changes to who is known, so an answer from before a deletion is dropped."""
    last_seen: dict[str, datetime] = field(default_factory=dict, repr=False)
    """When each profile was last recognised: in memory only, since the service started."""
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    # ------------------------------------------------------------------ asking

    def identify(
        self, pcm: bytes, *, text: str = "", names: Iterable[str] = (), frame: Frame | None = None
    ) -> Identity:
        """Who this sounds like. `text` is what was said, for who it is about (kept apart)."""
        voice, voice_vector = self._voice(pcm)
        faces, face_vectors = self._faces(frame)
        # The profiles are read after the slow part, so someone deleted meanwhile is not named.
        people = self.store.read()
        found = []
        if voice_vector is not None:
            voice = judge(
                VOICE, voice_vector, self.voice.model, people.profiles, self.voice_rule
            )
        found.append(voice)
        if faces is not None:
            if len(face_vectors) == 1:
                faces = judge(
                    FACE, face_vectors[0], self.face.model, people.profiles, self.face_rule
                )
            found.append(faces)
        about = mentioned_in(text, [*(p.name for p in people.profiles), *names]) if text else ()
        answer = combine(found, about, self.now())
        if answer.status is Status.RECOGNISED and answer.at is not None:
            self.last_seen[answer.profile_id] = answer.at
        return answer

    def _voice(self, pcm: bytes) -> tuple[Evidence, tuple[float, ...] | None]:
        speech = find_speech(pcm)
        if speech.seconds < MIN_SPEECH_S:
            return Evidence(VOICE, Status.NOT_ENOUGH), None
        try:
            return Evidence(VOICE, Status.UNKNOWN), self.voice.embed(speech.pcm)
        except ModelMissing:
            return Evidence(VOICE, Status.UNAVAILABLE), None

    def _faces(self, frame: Frame | None) -> tuple[Evidence | None, list[tuple[float, ...]]]:
        """No image: no evidence. No face: nothing to say. Several faces: not one person."""
        if frame is None:
            return None, []
        try:
            vectors = self.face.embed(frame)
        except ModelMissing:
            return Evidence(FACE, Status.UNAVAILABLE), []
        return Evidence(FACE, Status.UNCERTAIN if vectors else Status.UNAVAILABLE), vectors

    def who_spoke(self, pcm: bytes) -> list[Spoken]:
        """Who spoke when in this recording. For a talk already open, never a background one."""
        return [
            Spoken(turn.speaker, turn.seconds, self.identify(turn.pcm))
            for turn in turns_in(pcm, self.voice.embed)
        ]

    # ------------------------------------------------------------------ the people

    def people(self) -> People:
        return self.store.read()

    def knows_owner(self) -> bool:
        """Whether an unknown voice says anything about the owner: only once his is enrolled."""
        owner = self.store.read().owner()
        voice = owner.voice if owner else None
        return voice is not None and voice.model == self.voice.model

    def add(self, profile: Profile, check: Callable[[People], None]) -> None:
        """Keep a finished enrolment; `check` sees the store as it is at that moment."""

        def edit(people: People) -> People:
            check(people)
            return people.put(profile)

        with self._lock:
            self.store.change(edit)
            self._moved()
        log.info("a profile was enrolled")

    def rename(self, profile_id: str, name: str) -> None:
        self._edit(profile_id, lambda p: replace(p, name=clean_name(name)))

    def set_note(self, profile_id: str, note: str) -> None:
        self._edit(profile_id, lambda p: replace(p, note=clean_note(note)))

    def _edit(self, profile_id: str, edit: Callable[[Profile], Profile]) -> None:
        with self._lock:
            self.store.change(lambda people: people.put(edit(people.find(profile_id))))
            self._moved()

    # ------------------------------------------------------------------ forgetting

    def delete(self, profile_id: str) -> None:
        """The templates go at once, from the store and from every older copy of it."""
        self._erase(lambda people: people.drop(profile_id, self.now()))
        self.last_seen.pop(profile_id, None)
        log.info("a profile was deleted")

    def withdraw(self, profile_id: str, kind: str) -> None:
        """Consent withdrawn for voice or face: that template goes, and the profile with the
        last one."""
        if kind not in KINDS:
            raise IdentityRefused("Withdraw consent for voice or for face.")

        def edit(people: People) -> People:
            profile = people.find(profile_id)
            if not profile.consent.covers(kind):
                raise IdentityRefused(f"There is no {kind} consent to withdraw.")
            kept = profile.without(kind)
            if kept is None:
                return people.drop(profile_id, self.now())
            note = Deletion(self.now(), kind)
            return replace(people.put(kept), deletions=(*people.deletions, note))

        self._erase(edit)
        self.last_seen.pop(profile_id, None)
        log.info("a consent was withdrawn and its template deleted")

    def delete_all(self) -> None:
        """Everything goes, also when the store is locked: its key and file are removed."""
        with self._lock:
            self._moved()
            self.store.start_over(People(deletions=(Deletion(self.now(), "everyone"),)))
            self.last_seen.clear()
        log.info("all profiles were deleted")

    def _erase(self, edit: Callable[[People], People]) -> None:
        with self._lock:
            self._moved()  # first, so an answer being worked out now is already out of date
            self.store.change(edit, erase=True)
            self._moved()

    def _moved(self) -> None:
        self.epoch += 1
        self.changed()

    def release(self) -> None:
        """Free both models."""
        self.voice.release()
        self.face.release()
