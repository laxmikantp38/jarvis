"""What the identity engine needs from outside: a private store, the two models, a camera."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from aos.domain.identity.people import People

Frame = Any
"""One camera image (a numpy BGR array). In memory only."""


class StoreLocked(RuntimeError):
    """The profiles exist but cannot be opened; the message is safe to show."""


class ModelMissing(RuntimeError):
    """The model is not on this computer, or cannot load; the message is safe to show."""


class IdentityStore(Protocol):
    def exists(self) -> bool:
        """Whether there is a store at all, without opening it."""
        ...

    def read(self) -> People:
        """The people in it (none when there is no store). StoreLocked when it will not open."""
        ...

    def change(self, edit: Callable[[People], People], *, erase: bool = False) -> People:
        """One read, edit and atomic write. `erase` makes every older copy unreadable too."""
        ...

    def start_over(self, people: People) -> None:
        """Remove the store and its key, opened or not, and begin again with `people`."""
        ...


class Embedder(Protocol):
    model: str
    """Which model; stored with each template."""

    def installed(self) -> bool: ...

    def install(self) -> None:
        """Download the pinned model when missing (at enrolment only). ModelMissing on failure."""
        ...

    def release(self) -> None:
        """Free the model's memory; the next use loads it again."""
        ...


class VoiceEmbedder(Embedder, Protocol):
    def embed(self, pcm: bytes) -> tuple[float, ...]:
        """The embedding of 16 kHz mono 16-bit speech."""
        ...


class FaceEmbedder(Embedder, Protocol):
    def embed(self, frame: Frame) -> list[tuple[float, ...]]:
        """One embedding per face in the image."""
        ...


class Camera(Protocol):
    on: bool
    """True while the camera is open: the interface shows it."""

    def available(self) -> bool: ...

    def frame(self) -> Frame | None:
        """One image, or None. The camera is closed again afterwards."""
        ...


class Microphone(Protocol):
    recording: bool

    def problem(self) -> str:
        """Why nothing can be recorded now, or ""."""
        ...

    def record(self) -> bytes:
        """One phrase from the service's own microphone, heard by nothing else."""
        ...

    def stop(self) -> None: ...
