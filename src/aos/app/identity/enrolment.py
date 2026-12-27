"""Enrolling one person, step by step, only ever because they asked to.

A session starts with a name, a role and the person's own consent, and takes phrases only from
the service's microphone while they are being read. There is no way in for a file, an older
recording or anything heard in the background, and a finished profile is never updated by itself.
Only embeddings are held between phrases; a session left alone is dropped.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from aos.app.identity.diarise import group, windows_of
from aos.app.identity.engine import IdentityEngine
from aos.app.identity.speech import find_speech, problem_with
from aos.domain.identity.decision import cosine
from aos.domain.identity.people import (
    FACE,
    VOICE,
    Consent,
    IdentityRefused,
    People,
    Profile,
    Role,
    Template,
    clean_name,
    consent_from,
    role_of,
)
from aos.ports.identity import Microphone, ModelMissing

Vector = tuple[float, ...]
MIN_PHRASES = 5
MIN_TOTAL_S = 20.0
MAX_PHRASES = 20
FACE_SAMPLES = 3
SAME_PERSON = 0.50
"""How alike every phrase must be to the ones before it."""
TWO_VOICES = 0.35
"""Windows of one phrase less alike than this are two people."""
IDLE_S = 600.0
NO_SESSION = "Start the enrolment first."

PHRASES = (
    "The harvest was large and the travelers were nervous about the long road home.",
    "Please remind me tomorrow morning to check the new orders and call the supplier.",
    "Yesterday we walked along the river and watched the boats come in before sunset.",
    "I would like a short summary of the week, and then we can plan the next one.",
    "My favourite tea is strong with ginger, and I drink it while reading the news.",
    "Kal subah mujhe yaad dilana ki dukaan jaane se pehle saare naye order dekhne hain.",
    "The market was busy, so we bought mangoes, rice and two baskets of flowers.",
)


@dataclass
class Session:
    name: str
    role: Role
    consent: Consent
    voices: list[Vector] = field(default_factory=list, repr=False)
    faces: list[Vector] = field(default_factory=list, repr=False)
    seconds: float = 0.0


def mean_of(vectors: list[Vector]) -> Vector:
    """The mean of the normalised embeddings, normalised."""
    units = []
    for vector in vectors:
        size = _size(vector)
        units.append([x / size for x in vector])
    total = [sum(column) for column in zip(*units, strict=True)]
    size = _size(tuple(total))
    return tuple(x / size for x in total)


def _size(vector: Vector) -> float:
    size = sum(x * x for x in vector) ** 0.5
    if not size > 0:
        raise IdentityRefused("The recording could not be used. Try again.")
    return float(size)


def template_of(vectors: list[Vector], model: str) -> Template:
    mean = mean_of(vectors)
    return Template(mean, round(min(cosine(v, mean) for v in vectors), 3), len(vectors), model)


class Enrolment:
    def __init__(
        self,
        engine: IdentityEngine,
        microphone: Microphone,
        face_ready: Callable[[], bool] = lambda: False,
    ) -> None:
        self.engine = engine
        self.microphone = microphone
        self.face_ready = face_ready
        self._session: Session | None = None
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None

    # ------------------------------------------------------------------ the steps

    def begin(self, name: str, role: str, consent: dict[str, Any]) -> None:
        """Nothing is recorded yet: this checks the consent and gets the model ready."""
        person, part = clean_name(name), role_of(role)
        agreed = consent_from(consent, person, self.engine.now())
        if agreed.face and not self.face_ready():
            raise IdentityRefused("Face recognition is not available on this computer.")
        self._free()
        self._one_owner(self.engine.people(), part)
        self._install(agreed)  # may download for a while, so nothing is held meanwhile
        with self._lock:
            self._free()
            self._session = Session(person, part, agreed)
            self._keep_alive()

    def _free(self) -> None:
        if self._session is not None:
            raise IdentityRefused("An enrolment is already open. Finish or cancel it first.")

    def _install(self, consent: Consent) -> None:
        try:
            if consent.voice:
                self.engine.voice.install()
            if consent.face:
                self.engine.face.install()
        except ModelMissing as missing:
            raise IdentityRefused(str(missing)) from missing

    def phrase(self) -> None:
        """Record one phrase now and keep its embedding, if it is good enough."""
        session = self._open()
        if not session.consent.voice:
            raise IdentityRefused("There is no consent for the voice.")
        if len(session.voices) >= MAX_PHRASES:
            raise IdentityRefused("That is enough speech. Finish the enrolment.")
        blocked = self.microphone.problem()
        if blocked:
            raise IdentityRefused(blocked)
        self._keep_alive()
        pcm = self.microphone.record()
        speech = find_speech(pcm)
        if self._session is not session:
            raise IdentityRefused("The enrolment was cancelled.")
        problem = problem_with(speech) if pcm else "No sound arrived from the microphone."
        if problem:
            raise IdentityRefused(problem)
        try:
            vector = self.engine.voice.embed(speech.pcm)
            self._one_speaker(pcm)
        except ModelMissing as missing:
            raise IdentityRefused(str(missing)) from missing
        with self._lock:
            if self._session is not session:
                raise IdentityRefused("The enrolment was cancelled.")
            if session.voices and cosine(vector, mean_of(session.voices)) < SAME_PERSON:
                raise IdentityRefused(
                    "That did not sound like the earlier phrases. Only the person enrolling "
                    "should speak; if it keeps happening, cancel and start again."
                )
            session.voices.append(vector)
            session.seconds += speech.seconds

    def _one_speaker(self, pcm: bytes) -> None:
        windows = [self.engine.voice.embed(w) for w in windows_of(pcm)]
        if len(set(group(windows, TWO_VOICES))) > 1:
            raise IdentityRefused("More than one person was heard. Try again in a quiet room.")

    def look(self) -> None:
        """One face sample from the camera, held in memory only."""
        session = self._open()
        if not session.consent.face or not self.face_ready():
            raise IdentityRefused("Face recognition is not available on this computer.")
        self._keep_alive()
        frame = self.engine.camera.frame()
        try:
            found = self.engine.face.embed(frame) if frame is not None else []
        except ModelMissing as missing:
            raise IdentityRefused(str(missing)) from missing
        if len(found) != 1:
            raise IdentityRefused("Exactly one face must be in view.")
        with self._lock:
            if self._session is not session:
                raise IdentityRefused("The enrolment was cancelled.")
            if session.faces and cosine(found[0], mean_of(session.faces)) < SAME_PERSON:
                raise IdentityRefused("That did not look like the earlier pictures.")
            session.faces.append(found[0])

    def finish(self) -> None:
        with self._lock:
            session = self._open()
            if session.consent.voice and not self._enough_voice(session):
                raise IdentityRefused("Read more phrases first.")
            if session.consent.face and len(session.faces) < FACE_SAMPLES:
                raise IdentityRefused("Take more face pictures first.")
            self.engine.add(self._profile(session, self.engine.now()), self._checks(session))
            self._forget()

    def _profile(self, session: Session, at: datetime) -> Profile:
        voices, faces = session.voices, session.faces
        return Profile(
            id=uuid.uuid4().hex,
            name=session.name,
            role=session.role,
            consent=session.consent,
            enrolled_at=at,
            voice=template_of(voices, self.engine.voice.model) if voices else None,
            face=template_of(faces, self.engine.face.model) if faces else None,
        )

    def _checks(self, session: Session) -> Callable[[People], None]:
        """Against the store as it is when saving: one owner, and nobody who is already in it."""
        made = {
            VOICE: (session.voices, self.engine.voice.model, self.engine.voice_rule),
            FACE: (session.faces, self.engine.face.model, self.engine.face_rule),
        }

        def check(people: People) -> None:
            self._one_owner(people, session.role)
            for kind, (vectors, model, rule) in made.items():
                if not vectors:
                    continue
                mean = mean_of(vectors)
                for other in people.profiles:
                    known = other.template(kind)
                    if known and known.model == model and cosine(mean, known.vector) >= rule.accept:
                        raise IdentityRefused(
                            f"This {kind} is too close to a profile that already exists. "
                            "Delete that one first if it is the same person."
                        )

        return check

    def cancel(self) -> None:
        self.microphone.stop()
        with self._lock:
            self._forget()

    # ------------------------------------------------------------------ inside

    @staticmethod
    def _one_owner(people: People, role: Role) -> None:
        if role is Role.OWNER and people.owner() is not None:
            raise IdentityRefused("There is already an owner profile. Delete it first.")

    @staticmethod
    def _enough_voice(session: Session) -> bool:
        return len(session.voices) >= MIN_PHRASES and session.seconds >= MIN_TOTAL_S

    def _open(self) -> Session:
        with self._lock:
            if self._session is None:
                raise IdentityRefused(NO_SESSION)
            return self._session

    def _keep_alive(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(IDLE_S, self.cancel)
            self._timer.daemon = True
            self._timer.start()

    def _forget(self) -> None:
        self._session = None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self.engine.release()

    def state(self) -> dict[str, Any] | None:
        """For the interface: how far it is. Never the samples."""
        with self._lock:
            session = self._session
            if session is None:
                return None
            done = len(session.voices)
            voice_ok = not session.consent.voice or self._enough_voice(session)
            face_ok = not session.consent.face or len(session.faces) >= FACE_SAMPLES
            return {
                "name": session.name,
                "role": session.role.value,
                "voice": session.consent.voice,
                "face": session.consent.face,
                "phrases": done,
                "phrases_needed": MIN_PHRASES,
                "seconds": round(session.seconds, 1),
                "seconds_needed": MIN_TOTAL_S,
                "faces": len(session.faces),
                "faces_needed": FACE_SAMPLES if session.consent.face else 0,
                "say": PHRASES[done % len(PHRASES)],
                "ready": voice_ok and face_ok,
            }
