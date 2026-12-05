"""Composition for the AI media features, all of them NVIDIA over the one key.

Speech, vision, video and the capability report share a single `nvidia_api_key`,
read per call so a key stored this morning works without a restart. There is no
other media provider: a missing key makes each feature say so, never fall over.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from aos.adapters.media.audio import FfmpegAudio
from aos.adapters.media.elevenlabs_tts import ElevenLabsSpeech, ElevenPick
from aos.adapters.media.ffmpeg_video import TemplateVideo
from aos.adapters.media.nvidia_cosmos import CosmosVideo
from aos.adapters.media.nvidia_probes import NvidiaProbes
from aos.adapters.media.nvidia_speech import NvidiaSpeech, VoicePick
from aos.adapters.media.nvidia_vision import NvidiaVision
from aos.adapters.media.riva_backend import RivaBackend
from aos.adapters.media.speech_chain import FallbackSpeech
from aos.adapters.system.settings import Settings
from aos.app.ai.capabilities import Capabilities
from aos.app.voice.profile import Profile, ProfileStore
from aos.app.voice.service import VoiceService
from aos.app.voice.usage import UsageCounter
from aos.common import paths


@dataclass(frozen=True)
class Media:
    speech: NvidiaSpeech
    spoken: FallbackSpeech
    """Every spoken word goes through this: ElevenLabs first, Magpie behind it."""
    vision: NvidiaVision
    cosmos: CosmosVideo
    template: TemplateVideo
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
    capabilities = Capabilities(probes, now, state / "capabilities.json")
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
    return Media(
        speech=speech,
        spoken=spoken,
        vision=NvidiaVision(key),
        cosmos=CosmosVideo(key, capabilities.ai_video_works),
        template=TemplateVideo(spoken, lambda: music_folder(settings)),
        voice=voice,
        capabilities=capabilities,
    )
