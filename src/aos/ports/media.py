"""Making and publishing marketing media, behind narrow ports.

Every provider - a hosted image model, a video model, the local renderer, a
social network - sits behind one of these, so the agents ask for "an image"
or "a reel on Instagram" and the composition root decides who does it. A
missing credential means a provider is simply not in the chain, never a crash.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol, runtime_checkable


class MediaError(RuntimeError):
    """The provider was asked and could not deliver. Says what failed."""


class SpeechUnavailable(MediaError):
    """A speech engine refused in a way that will not mend by itself soon (key, quota)."""

    def __init__(self, message: str, *, lasting: bool = False) -> None:
        super().__init__(message)
        self.lasting = lasting
        """True for a refused key or an exhausted quota: skip this engine for a while."""


class OutOfCredit(MediaError):
    """A paid provider said the balance is empty. Never retried; the free edit is made instead."""


class ClipRefused(MediaError):
    """A paid provider ended one clip without a video (failed, nsfw, cancelled); nothing billed."""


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
    accent: str = ""
    """Optional hex for festive detail - the gold of a poster's rules and dark-tone type."""


@dataclass(frozen=True, slots=True)
class Product:
    url: str
    title: str
    description: str = ""
    price: str = ""
    images: tuple[str, ...] = ()
    """Public https URLs, best first."""
    category: str = ""
    category_url: str = ""
    """The store's own page for the product's category, from its breadcrumb; empty if none."""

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
    """editorial | bold | minimal | poster - the renderer interprets it."""
    tone: str = ""
    """light | dark, for the looks that have both (poster). Empty means light."""
    points: tuple[str, ...] = ()
    """Up to three short value points a poster shows in a row, e.g. 'Curated Ethnic Wear'."""


@dataclass(frozen=True, slots=True)
class Scene:
    """One beat of a short video."""

    caption: str
    seconds: float = 3.0
    image: Path | None = None
    """A local still for this beat; the renderer picks one when absent."""
    prompt: str = ""
    """For a generative video model: what moves and how the camera behaves."""
    headline: str = ""
    """Poster-style line (1-3 words) for the motion edit; the caption stands in when empty."""
    tagline: str = ""
    """A short line (up to 6 words) under the headline."""


@dataclass(frozen=True, slots=True)
class VideoBrief:
    title: str
    scenes: tuple[Scene, ...]
    aspect: str = "9:16"
    voiceover: str = ""
    """Spoken script, if a voice provider is available. Empty means silent."""
    end_card_text: str = ""
    style: str = ""
    """lookbook or flatlay; empty means chosen from the product."""
    voice: str = ""
    """The voice the voiceover is spoken in; empty means the saved default."""
    music: str = ""
    """A track name from the music folder, 'none' for no music, empty for a random one."""
    headlines: tuple[PosterLine, ...] = ()
    """Poster-style words per beat for the motion edit (a scene's own headline works too)."""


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


class PaidVideoGenerator(VideoGenerator, Protocol):
    """AI footage that costs money: priced first, generated only after his approval."""

    @property
    def key_hint(self) -> str:
        """Which key is stored, as a short fingerprint that reveals nothing; empty when none."""
        ...

    def prompts(self, style: str) -> tuple[tuple[str, int], ...]:
        """(prompt, seconds) for each clip of a lookbook or a flat-lay, in order."""
        ...

    def estimate(self, image: str, prompt: str, seconds: int) -> float:
        """What one clip would cost, in US dollars."""
        ...


@dataclass(frozen=True, slots=True)
class PosterLine:
    """The words of one poster-style beat: a big headline and a small tagline under it."""

    headline: str
    tagline: str = ""


@dataclass(frozen=True, slots=True)
class MotionBrief:
    """What the motion edit needs beyond the photos: the style, a few words, the closing line."""

    style: str
    """lookbook (a model in the garment) or flatlay (the item on a styled surface)."""
    captions: tuple[str, ...] = ()
    """Plain lines for a few beats; each is shown as a headline when `headlines` is empty."""
    end_card_text: str = ""
    voiceover: str = ""
    voice: str = ""
    """The voice the voiceover is spoken in; empty means the saved default."""
    music: str = ""
    """A track name from the music folder, 'none' for no music, empty for a random one."""
    headlines: tuple[PosterLine, ...] = ()
    """Poster-style words per beat, in order; they win over `captions`."""


class MotionEditor(Protocol):
    """Moving edits of the product's own photos: crops, camera moves, cuts. No AI."""

    def edit(
        self, stills: tuple[Path, ...], brief: MotionBrief, kit: BrandKit, out: Path
    ) -> Rendered: ...

    def clip(self, still: Path, style: str, seconds: float, out: Path) -> Path:
        """One silent moving shot of one photo, standing in for a clip that could not be made."""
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
    uncertain: bool = False
    """Failed in a way that may still have posted (a timeout on the publishing call)."""
    test: bool = False
    """Made by a test publisher: nothing was sent anywhere."""


FORMATS = ("image", "carousel", "reel", "video", "text", "story")


@dataclass(frozen=True, slots=True)
class Post:
    """One post as a platform is asked to make it.

    `format` is one of FORMATS. A carousel has 2-10 image files; a text post may have none.
    `link` goes on a Facebook text post; a story keeps it for the record only, since the API
    cannot add a link sticker.
    """

    format: str
    files: tuple[Path, ...]
    caption: str
    title: str = ""
    link: str = ""
    options: tuple[tuple[str, str], ...] = ()
    """Platform-specific choices as text pairs (YouTube: privacy, category, tags...)."""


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


@runtime_checkable
class PostPublisher(Protocol):
    """A publisher that takes every format and can check a post against the platform."""

    @property
    def platform(self) -> str: ...

    @property
    def formats(self) -> frozenset[str]:
        """Which of FORMATS this platform can post."""
        ...

    def publish(self, post: Post) -> Published: ...

    def verify(self, post_id: str) -> Published:
        """The post fetched back: ok with its link, or not found (uncertain when unreadable)."""
        ...

    def find(self, caption: str, since: datetime) -> Published | None:
        """A post with this caption made since then, for a publish whose outcome was lost."""
        ...
