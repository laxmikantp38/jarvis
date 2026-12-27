"""`[voice_app]`: the service's own voice. Re-exported by `settings`."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from aos.domain.notification.policy import TimeWindow


class VoiceAppSettings(BaseModel):
    """The service's own voice: wake word, live conversation, voices (the header mic mutes it)."""

    enabled: bool = True
    """Start listening with the service. Off: the voice modules are never even imported."""
    start_muted: bool = False
    """Start with the mic closed; the header mic icon unmutes it."""
    wake_engine: Literal["local", "cloud"] = "local"
    """local: the detector on this computer hears the names, nothing is sent before a wake.
    cloud: the older loudness gate that transcribes speech online. Local never falls back."""
    wake_sound: bool = True
    """A short sound the moment a name is heard (local detector)."""
    wake_sensitivity: float = Field(default=0.5, ge=0.0, le=1.0)
    """How eager the local detector is: 0 strict, 1 eager."""
    name_sensitivity: dict[str, float] = Field(default_factory=dict)
    """The same for one name (name -> 0..1); the interface's picks win over both."""
    input_device: str = ""
    """The microphone's device name; empty is the system default."""
    camera: bool = True
    """The camera is on, so the personal assistant can see him in a talk; his icon wins."""
    live_model: str = "models/gemini-3.1-flash-live-preview"
    """Needs the `models/` prefix and the v1beta API, or the server answers 404."""
    follow_up_s: float = Field(default=15.0, ge=5.0, le=60.0)
    """After a reply he can go on without the name for this long, then the wake word is needed."""
    follow_up_sound: bool = True
    """A short soft sound when the follow-up time is over."""
    idle_close_s: float = Field(default=30.0, ge=5.0, le=600.0)
    """The older name of the same wait: honoured over `follow_up_s` only when written in config."""
    quiet_hours: str = ""
    """e.g. "23:00-07:00": the wake word still works, nothing is said unasked, at lower volume."""
    interrupt_level: float = Field(default=700.0, ge=100.0, le=20000.0)
    """Echo-cancelled mic loudness that counts as him speaking over the voice."""
    vad_threshold: float = Field(default=500.0, ge=50.0, le=20000.0)
    """Mic loudness (16-bit RMS) that counts as speech for the wake gate."""
    barge_threshold: float = Field(default=2500.0, ge=100.0, le=30000.0)
    """Loudness that counts as the owner really speaking over the echo tail (or the voice)."""
    echo_tail_s: float = Field(default=0.25, ge=0.0, le=2.0)
    """Kept after playback on top of the measured output latency before the mic is sent again."""
    barge_in: bool | Literal["auto"] = "auto"
    """Whether speaking over the voice interrupts it. auto: only with echo cancellation.
    false: never (the mute button and Esc interrupt)."""
    proactive_audio: bool = False
    """Let the live model ignore speech that is not addressed to it, where the API offers it.
    Off by default: it can make the model ignore the owner. Sent only when true."""
    language: Literal["auto", "en", "hi"] = "auto"
    """The language the wake check asks Whisper for: auto and en ask for English, hi for Hindi."""
    voices: dict[str, str] = Field(
        default_factory=lambda: {
            "chief": "Charon",
            "assistant": "Despina",
            "engineer": "Zephyr",
            "qa": "Kore",
            "manager": "Aoede",
            "producer": "Leda",
            "growth": "Callirrhoe",
        }
    )
    """A prebuilt live voice per member key; keys not on today's team are accepted."""
    wake_extra_aliases: list[str] = Field(default_factory=list)
    """Other spellings the transcript may give the wake word."""
    wake_names: dict[str, str] = Field(default_factory=lambda: {"mona": "assistant"})
    """Direct wake names, name -> member key: saying one talks straight to that member.
    A member key not on the team yet is ignored, with a log line."""
    clap_wake: bool = True
    """A double clap calls the assistant, like saying its name alone (local maths, no model)."""
    clap_threshold: float = Field(default=6000.0, ge=500.0, le=32767.0)
    """The peak (16-bit) a clap must reach; it must also stand 4x above the room's noise floor."""
    clap_window_s: tuple[float, float] = (0.2, 0.8)
    """The gap between the two claps, in seconds, onset to onset."""
    api_base: str = "http://127.0.0.1:8420"
    debug_audio: bool = False
    """Log what each wake check heard, for tuning. Audio itself is never written to disk."""

    @field_validator("quiet_hours")
    @classmethod
    def _quiet_window(cls, value: str) -> str:
        if value.strip():
            TimeWindow.parse(value)
        return value.strip()

    @property
    def follow_up_window_s(self) -> float:
        return self.idle_close_s if "idle_close_s" in self.model_fields_set else self.follow_up_s

    @field_validator("clap_window_s")
    @classmethod
    def _ordered_window(cls, value: tuple[float, float]) -> tuple[float, float]:
        low, high = value
        if not 0.05 <= low < high <= 3.0:  # noqa: PLR2004 - sensible clap gaps
            msg = "clap_window_s must be [shortest, longest] seconds, e.g. [0.2, 0.8]"
            raise ValueError(msg)
        return value
