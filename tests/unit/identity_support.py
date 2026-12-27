"""Fakes for the identity tests: an in-memory credential store, embedders and a microphone."""

from __future__ import annotations

import math
import random
from array import array
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aos.adapters.identity.store import EncryptedStore
from aos.app.identity.engine import IdentityEngine
from aos.app.identity.enrolment import MIN_PHRASES, Enrolment
from aos.domain.identity.people import CONSENT_VERSION, Consent, Profile, Role, Template

NOW = datetime(2026, 12, 27, 9, 0, tzinfo=UTC)
RATE = 16_000
ASHA, RAVI, STRANGER = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)


class MemorySecrets:
    def __init__(self) -> None:
        self.kept: dict[str, str] = {}
        self.history: list[str] = []
        self.fail_after: int | None = None

    def get(self, name: str) -> str | None:
        return self.kept.get(name)

    def set(self, name: str, value: str) -> None:
        if self.fail_after is not None:
            if self.fail_after == 0:
                raise OSError("the credential store is not available")
            self.fail_after -= 1
        self.kept[name] = value
        self.history.append(value)

    def delete(self, name: str) -> None:
        self.kept.pop(name, None)


def speech(seconds: float, loud: int = 4000, seed: int = 1) -> bytes:
    """Noise in bursts, loud and quiet like syllables; not a real voice."""
    dice = random.Random(seed)  # noqa: S311
    samples = array("h")
    for i in range(int(seconds * RATE)):
        swell = 0.25 + 0.75 * abs(math.sin(i / RATE * math.pi * 3))
        level = int(dice.gauss(0, 0.33) * loud * swell)
        samples.append(max(-32768, min(32767, level)))  # as a real microphone clips
    return samples.tobytes()


def silence(seconds: float) -> bytes:
    return bytes(int(seconds * RATE) * 2)


class FakeVoice:
    """Says whichever voice it is told to hear."""

    model = "fake-voice"

    def __init__(self, vector: Sequence[float] = ASHA) -> None:
        self.vector = tuple(vector)
        self.script: list[Sequence[float]] = []
        self.calls = 0
        self.installs = 0
        self.before: Callable[[], None] = lambda: None

    def installed(self) -> bool:
        return True

    def install(self) -> None:
        self.installs += 1

    def release(self) -> None: ...

    def embed(self, pcm: bytes) -> tuple[float, ...]:
        assert pcm
        self.calls += 1
        self.before()
        return tuple(self.script.pop(0)) if self.script else self.vector


class FakeFace(FakeVoice):
    model = "fake-face"

    def embed(self, frame: Any) -> list[tuple[float, ...]]:  # type: ignore[override]
        self.calls += 1
        return [tuple(v) for v in frame]


class FakeCamera:
    def __init__(self, frame: Any = None) -> None:
        self.on = False
        self.picture = frame

    def available(self) -> bool:
        return self.picture is not None

    def frame(self) -> Any:
        return self.picture


class FakeMicrophone:
    def __init__(self) -> None:
        self.recording = False
        self.blocked = ""
        self.takes: list[bytes] = []
        self.stopped = 0

    def problem(self) -> str:
        return self.blocked

    def record(self) -> bytes:
        return self.takes.pop(0) if self.takes else speech(5)

    def stop(self) -> None:
        self.stopped += 1


def store_in(folder: Path, keys: MemorySecrets | None = None, env: str = "dev") -> EncryptedStore:
    return EncryptedStore(folder / "identity", env, keys or MemorySecrets())


def engine_in(folder: Path, keys: MemorySecrets | None = None) -> IdentityEngine:
    return IdentityEngine(
        store=store_in(folder, keys),
        voice=FakeVoice(),
        face=FakeFace(),  # type: ignore[arg-type]
        camera=FakeCamera(),
        now=lambda: NOW,
    )


def consent(name: str, **changes: Any) -> dict[str, Any]:
    asked = {"given_by": name, "version": CONSENT_VERSION, "voice": True, "face": False}
    return asked | changes


def person(
    name: str = "Asha",
    vector: Sequence[float] = ASHA,
    role: Role = Role.OWNER,
    face: Sequence[float] | None = None,
) -> Profile:
    return Profile(
        id=name.lower(),
        name=name,
        role=role,
        consent=Consent(name, NOW, CONSENT_VERSION, True, face is not None),
        enrolled_at=NOW,
        voice=Template(tuple(vector), 0.9, 5, FakeVoice.model),
        face=Template(tuple(face), 0.9, 3, FakeFace.model) if face else None,
    )


def enrol(session: Enrolment, name: str = "Asha", role: str = "owner") -> None:
    session.begin(name, role, consent(name))
    for _ in range(MIN_PHRASES):
        session.phrase()
    session.finish()
