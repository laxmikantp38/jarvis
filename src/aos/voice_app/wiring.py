"""Putting the real parts together: keys, mic, speaker, transcriber, live connector, tools.

Imported by the service only when the voice is enabled, so a service with the voice off
never loads the audio or Gemini libraries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.common.paths import state_dir
from aos.domain.team.members import roster_of
from aos.ports.audio import AudioPort
from aos.voice_app import activity as mark
from aos.voice_app.activity import Activity
from aos.voice_app.audio import AudioUnavailable, Microphone, Speaker
from aos.voice_app.call_engine import CallEngine, CallHooks, NoGate, Silent
from aos.voice_app.engine import Engine, Parts
from aos.voice_app.live import GeminiConnector
from aos.voice_app.memory import VoiceMemory
from aos.voice_app.tools import ServiceApi, Tools
from aos.voice_app.transcribe import GroqTranscriber, whisper_language
from aos.voice_app.view import StateView
from aos.voice_app.wake import Person

log = logging.getLogger(__name__)

MEMORY_FILE = "voice_memory.json"
GEMINI_KEY = "gemini_api_key"
GROQ_KEY = "groq_api_key"
HINGLISH = "Haan, nahi, kya, kaise, karo, batao, bolo, theek hai, acha, yaar."
"""Common Hinglish words, so Whisper keeps them as heard instead of guessing a language."""


@dataclass
class App:
    activity: Activity
    view: StateView
    speaker: Speaker
    people: list[Person]
    engine: Engine | None = None
    mic: Microphone | None = field(default=None)

    def open_mic(self) -> bool:
        if self.engine is None or self.mic is None:
            return False
        try:
            self.mic.open()
        except AudioUnavailable as failure:
            self.activity.note(mark.WARN, str(failure))
            self.view.mic(False)
            self.view.fail(str(failure))
            return False
        self.view.mic(True)
        self.activity.note(mark.MIC, "Mic stream open")
        return True

    def set_muted(self, muted: bool) -> None:
        """Muted means the mic stream is closed, not just ignored."""
        if self.engine is None:
            return
        if muted:
            if self.mic is not None:
                self.mic.close()
            self.view.mic(False)
            self.engine.mute(True)
        else:
            self.engine.mute(False)
            self.open_mic()

    def close(self) -> None:
        if self.mic is not None:
            self.mic.close()
        if self.engine is not None:
            self.engine.stop()
        self.speaker.close()


def people_of(settings: Settings) -> tuple[list[Person], dict[str, str]]:
    """Who can be named after the wake word, and each one's persona text (the fallback)."""
    team = roster_of(settings)
    return [Person(m.key, m.name, m.title) for m in team], {m.key: m.brief for m in team}


def memory_of(settings: Settings) -> VoiceMemory:
    """The voice's turns and follow-ups, shared by the desktop voice and the phone calls."""
    return VoiceMemory.at(state_dir(settings.environment) / MEMORY_FILE)


def wake_prompt(name: str, people: list[Person], wake_names: dict[str, str]) -> str:
    """Whisper's vocabulary hint: the wake names with "hey", the team, the brands, Hinglish."""
    first_names = ", ".join(p.name.split()[0] for p in people[1:])
    direct = "".join(f" Hey {w}." for w in wake_names)
    return f"Hey {name}. {name} team {first_names}.{direct} GHUMR, Bazaar. {HINGLISH}"


def build(settings: Settings, activity: Activity, view: StateView) -> App:
    """The voice's parts; without both keys there is no engine and the view shows why."""
    people, briefs = people_of(settings)
    speaker = Speaker()
    app = App(activity=activity, view=view, speaker=speaker, people=people)
    secrets = KeyringSecretStore()
    gemini, groq = secrets.get(GEMINI_KEY), secrets.get(GROQ_KEY)
    missing = [n for n, v in ((GEMINI_KEY, gemini), (GROQ_KEY, groq)) if not v]
    if missing or not gemini or not groq:
        for name in missing:
            activity.note(mark.WARN, f"Missing key {name}: python run.py --set-secret {name}")
        view.fail(f"Missing key {', '.join(missing)}")
        return app
    name = settings.agent_name
    parts = Parts(
        settings=settings.voice_app,
        name=name,
        owner=settings.owner_name,
        people=people,
        transcriber=GroqTranscriber(
            groq,
            prompt=wake_prompt(name, people, settings.voice_app.wake_names),
            language=whisper_language(settings.voice_app.language),
        ),
        connector=GeminiConnector(gemini),
        tools=Tools(ServiceApi(settings.voice_app.api_base)),
        audio=speaker,
        activity=activity,
        view=view,
        personas=lambda key: briefs.get(key, ""),
        zone=settings.timezone,
        memory=memory_of(settings),
    )
    app.engine = Engine(parts)
    app.mic = Microphone(app.engine.feed)
    view.follow_level(lambda: speaker.level)
    return app


def build_call(  # noqa: PLR0913 - one call's facts
    settings: Settings,
    gemini: str,
    audio: AudioPort,
    hooks: CallHooks,
    *,
    member: str = "",
    opening: str = "",
    limit_s: float = 0.0,
) -> CallEngine:
    """The conversation for one answered Telegram call, around the call's own audio.

    With a `member` the call is theirs (their persona, voice and tools) and opens with exactly
    `opening`; without one it is the CEO's, as ever."""
    people, briefs = people_of(settings)
    parts = Parts(
        settings=settings.voice_app,
        name=settings.agent_name,
        owner=settings.owner_name,
        people=people,
        transcriber=NoGate(),
        connector=GeminiConnector(gemini),
        tools=Tools(ServiceApi(settings.voice_app.api_base)),
        audio=audio,
        activity=Activity(console=False),
        view=Silent(),
        personas=lambda key: briefs.get(key, ""),
        zone=settings.timezone,
        memory=memory_of(settings),
    )
    extra = {"limit_s": limit_s} if limit_s else {}
    return CallEngine(parts, hooks, member=member, opening=opening, **extra)
