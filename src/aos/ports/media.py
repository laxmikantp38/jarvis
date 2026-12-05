"""Making and publishing marketing media, behind narrow ports.

Every provider - a hosted image model, a video model, the local renderer, a
social network - sits behind one of these, so the agents ask for "an image"
or "a reel on Instagram" and the composition root decides who does it. A
missing credential means a provider is simply not in the chain, never a crash.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


class MediaError(RuntimeError):
    """The provider was asked and could not deliver. Says what failed."""


class SpeechUnavailable(MediaError):
    """A speech engine refused in a way that will not mend by itself soon (key, quota)."""

    def __init__(self, message: str, *, lasting: bool = False) -> None:
        super().__init__(message)
        self.lasting = lasting
        """True for a refused key or an exhausted quota: skip this engine for a while."""


@dataclass(frozen=True, slots=True)
class BrandKit:
    """What a renderer needs to make something look like the brand."""

    key: str
    name: str
    site: str
    primary: str
    """Hex colour for headlines and accents, e.g. '#851e20'."""
    secondary: str
    background: str
    ink: str
    logo: Path | None = None
    end_card: Path | None = None
    tagline: str = ""


@dataclass(frozen=True, slots=True)
class Product:
    url: str
    title: str
    description: str = ""
    price: str = ""
    images: tuple[str, ...] = ()
    """Public https URLs, best first."""
    category: str = ""

    @property
    def slug(self) -> str:
        return self.url.rstrip("/").rsplit("/", 1)[-1]


@dataclass(frozen=True, slots=True)
class PostDesign:
    """The words and look of one static post. The agent writes these."""

    headline: str
    subline: str = ""
    cta: str = ""
    badge: str = ""
    """A short corner label such as 'NEW' or 'FESTIVE EDIT'. Optional."""
    layout: str = "portrait"
    """portrait 1080x1350, square 1080x1080, story 1080x1920."""
    style: str = "editorial"
    """editorial | bold | minimal - the renderer interprets it."""


@dataclass(frozen=True, slots=True)
class Scene:
    """One beat of a short video."""

    caption: str
    seconds: float = 3.0
    image: Path | None = None
    """A local still for this beat; the renderer picks one when absent."""
    prompt: str = ""
    """For a generative video model: what moves and how the camera behaves."""


@dataclass(frozen=True, slots=True)
class VideoBrief:
    title: str
    scenes: tuple[Scene, ...]
    aspect: str = "9:16"
    voiceover: str = ""
    """Spoken script, if a voice provider is available. Empty means silent."""
    end_card_text: str = ""


@dataclass(frozen=True, slots=True)
class Rendered:
    path: Path
    provider: str
    mime: str
    notes: tuple[str, ...] = ()
    """Anything the caller should know - a fallback taken, a step skipped."""
    generator: str = ""
    """How a video was made: 'template' (edited stills) or 'nvidia-cosmos' (AI footage)."""


class ImageMaker(Protocol):
    @property
    def name(self) -> str: ...

    def make_post(
        self, product: Product, design: PostDesign, kit: BrandKit, out: Path
    ) -> Rendered: ...


class VideoGenerator(Protocol):
    """AI footage, one clip per call; the caller joins them."""

    @property
    def name(self) -> str: ...

    @property
    def generator(self) -> str:
        """The label an asset made by this provider carries."""
        ...

    @property
    def available(self) -> bool:
        """False until a live check has shown the provider will answer."""
        ...

    def animate(self, image: str, prompt: str, out: Path, seconds: int = 5) -> Rendered:
        """`image` is a public https URL or a local path of the starting still."""
        ...


class VideoEditor(Protocol):
    """Local finishing: stills or clips into a branded vertical video."""

    @property
    def name(self) -> str: ...

    def slideshow(self, brief: VideoBrief, kit: BrandKit, out: Path) -> Rendered: ...

    def finish(
        self, clips: tuple[Path, ...], brief: VideoBrief, kit: BrandKit, out: Path
    ) -> Rendered:
        """Join clips, burn captions, add logo and end card, optional voiceover."""
        ...


class Speech(Protocol):
    """Text to a WAV file, for voiceovers and spoken replies."""

    @property
    def name(self) -> str: ...

    def speak(self, text: str, out: Path, voice: str = "") -> Path: ...

    def voices(self) -> list[VoiceInfo]:
        """The voices the provider offers, Hindi and English."""
        ...


class SpeechEngines(Protocol):
    """What the Voice panel needs to know about the engines behind `Speech`."""

    def primary_voices(self) -> list[VoiceInfo]:
        """The primary engine's voices (empty when it has none or cannot list them)."""
        ...

    def status(self) -> dict[str, object]:
        """Which engines are in use, whether the primary is paused, and characters spoken."""
        ...


class Transcriber(Protocol):
    """A 16 kHz mono WAV to words. `language` is hi-IN, en-US or empty for unknown."""

    def transcribe(self, audio: Path, language: str = "") -> str: ...


class Vision(Protocol):
    """Understands pictures and, through sampled frames, video."""

    def describe(self, images: tuple[Path, ...], question: str) -> str: ...

    def describe_video(self, video: Path, question: str) -> str: ...


class AudioTools(Protocol):
    """Format conversions the voice features need; ffmpeg in practice."""

    def to_speech_wav(self, source: Path, out: Path) -> Path:
        """Any audio the browser or Telegram sends, as 16 kHz mono 16-bit WAV."""
        ...

    def to_voice_note(self, source: Path, out: Path) -> Path:
        """A WAV as OGG/Opus, the format Telegram plays as a voice message."""
        ...


@dataclass(frozen=True, slots=True)
class VoiceInfo:
    name: str
    """The server's full voice name, e.g. 'Magpie-Multilingual.HI-IN.Aria'."""
    language: str
    """hi-IN or en-US."""
    label: str
    """A readable form: 'Aria' or 'Mia (Calm)'."""


@dataclass(frozen=True, slots=True)
class ProbeOutcome:
    """What a cheap live check found. `why` never carries a key."""

    ok: bool
    why: str


@dataclass(frozen=True, slots=True)
class Published:
    ok: bool
    platform: str
    post_id: str = ""
    url: str = ""
    error: str = ""


@dataclass(frozen=True, slots=True)
class Insight:
    platform: str
    post_id: str
    metrics: dict[str, int] = field(default_factory=dict)


class SocialPublisher(Protocol):
    @property
    def platform(self) -> str:
        """'instagram', 'facebook' or 'youtube'."""
        ...

    def publish_image(self, path: Path, caption: str) -> Published: ...

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published: ...

    def insights(self, post_id: str) -> Insight: ...
