"""Composition for the AI media features: NVIDIA over the one key, and paid Higgsfield video.

Speech, vision, video and the capability report share a single `nvidia_api_key`,
read per call so a key stored this morning works without a restart. Higgsfield is the one
paid provider; it is only ever used after he approves a cost on Telegram, and only while its
two keys (`higgsfield_key_id`, `higgsfield_key_secret`) are in the keychain. A missing key
makes each feature say so, never fall over.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aos.adapters.media.audio import FfmpegAudio
from aos.adapters.media.elevenlabs_tts import ElevenLabsSpeech, ElevenPick
from aos.adapters.media.ffmpeg_video import TemplateVideo
from aos.adapters.media.gemini_vision import LITE, FallbackVision, GeminiVision
from aos.adapters.media.higgsfield import HiggsfieldVideo
from aos.adapters.media.motion_edit import MotionEdit
from aos.adapters.media.nvidia_cosmos import CosmosVideo
from aos.adapters.media.nvidia_probes import NvidiaProbes
from aos.adapters.media.nvidia_speech import NvidiaSpeech, VoicePick
from aos.adapters.media.nvidia_vision import NvidiaVision
from aos.adapters.media.riva_backend import RivaBackend
from aos.adapters.media.speech_chain import FallbackSpeech
from aos.adapters.system.settings import Settings
from aos.app.ai.capabilities import Capabilities, Row, Status
from aos.app.marketing.higgsfield_health import (
    NOT_SET_UP,
    OUT_OF_CREDIT,
    SET_UP,
    HiggsfieldHealth,
)
from aos.app.voice.profile import Profile, ProfileStore
from aos.app.voice.service import VoiceService
from aos.app.voice.usage import UsageCounter
from aos.common import paths
from aos.entrypoints.service.keychain import secret


@dataclass(frozen=True)
class Media:
    speech: NvidiaSpeech
    spoken: FallbackSpeech
    """Every spoken word goes through this: ElevenLabs first, Magpie behind it."""
    vision: FallbackVision
    """NVIDIA first, Gemini behind it: photos, reels and the Chiku price check all use it."""
    cosmos: CosmosVideo
    template: TemplateVideo
    motion: MotionEdit
    """The free motion edit of the product's own photos: the default video."""
    higgsfield: HiggsfieldVideo
    higgsfield_health: HiggsfieldHealth
    voice: VoiceService
    capabilities: Capabilities


def music_folder(settings: Settings) -> Path | None:
    raw = settings.studio.music_folder.strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else paths.project_root() / path


def build_media(
    settings: Settings,
    key: Callable[[], str],
    eleven_key: Callable[[], str],
    now: Callable[[], datetime],
) -> Media:
    """Everything media-shaped, built once. `key` returns the NVIDIA key, or empty."""
    environment = settings.environment
    state = paths.state_dir(environment)
    store = ProfileStore(
        Profile(
            hindi=settings.voice.hindi_voice,
            english=settings.voice.english_voice,
            rate=settings.voice.rate,
            spoken_replies=settings.voice.spoken_replies,
            eleven_english=settings.voice.elevenlabs_english,
            eleven_hindi=settings.voice.elevenlabs_hindi,
            pronounce=settings.voice.pronounce,
        ),
        state / "voice.json",
    )

    def pick() -> VoicePick:
        saved = store.get()
        return VoicePick(saved.hindi, saved.english, saved.rate)

    def eleven_pick() -> ElevenPick:
        saved = store.get()
        return ElevenPick(
            saved.eleven_english or settings.voice.elevenlabs_english,
            saved.eleven_hindi or settings.voice.elevenlabs_hindi,
            settings.voice.elevenlabs_model,
            saved.rate,
        )

    backend = RivaBackend(key)
    speech = NvidiaSpeech(backend, pick, cache_file=state / "voices.json")
    eleven = ElevenLabsSpeech(eleven_key, eleven_pick, state / "eleven-voices.json")
    usage = UsageCounter(state / "voice-usage.json", lambda: now().date().isoformat())
    spoken = FallbackSpeech(eleven, speech, lambda: store.get().pronounce, usage.add)
    probes = NvidiaProbes(
        key, backend, whisper_down=speech.whisper_down, eleven=eleven.probe, paused=spoken.paused
    )
    higgsfield = HiggsfieldVideo(
        lambda: (secret("higgsfield_key_id"), secret("higgsfield_key_secret"))
    )
    health = HiggsfieldHealth(state / "higgsfield-health.json", now)
    capabilities = Capabilities(
        probes,
        now,
        state / "capabilities.json",
        extra=lambda: [higgsfield_row(higgsfield, health, now())],
    )
    voice = VoiceService(
        speech=spoken,
        transcriber=speech,
        audio=FfmpegAudio(),
        profiles=store,
        folder=paths.data_dir(environment) / "media" / "voice",
        keep_days=settings.voice.keep_days,
        engines=spoken,
        usage=usage,
    )
    voice.prune()

    def gemini_key() -> str:
        return secret("gemini_api_key")

    vision = FallbackVision(
        NvidiaVision(key), GeminiVision(gemini_key), GeminiVision(gemini_key, LITE)
    )
    return Media(
        speech=speech,
        spoken=spoken,
        vision=vision,
        cosmos=CosmosVideo(key, capabilities.ai_video_works),
        template=TemplateVideo(spoken, lambda: music_folder(settings)),
        motion=MotionEdit(vision, spoken, lambda: music_folder(settings)),
        higgsfield=higgsfield,
        higgsfield_health=health,
        voice=voice,
        capabilities=capabilities,
    )


def higgsfield_row(paid: HiggsfieldVideo, health: HiggsfieldHealth, at: datetime) -> Row:
    """The AI page's line for Higgsfield: connected, out of credit, or not set up."""
    state = health.status(paid.available, paid.key_hint)
    why = {
        NOT_SET_UP: f"not set up: {SET_UP}",
        OUT_OF_CREDIT: "out of credit: free edits until he says 'Higgsfield topped up'",
    }.get(state, "connected: each video's cost is shown on Telegram and needs his Approve")
    status = Status.WORKS if state not in {NOT_SET_UP, OUT_OF_CREDIT} else Status.UNAVAILABLE
    model = "Seedance 2.5 image-to-video (paid)"
    return Row("higgsfield", "Paid AI video", status, "Higgsfield", model, at, why)
