"""Putting the real parts together: keys, mic, speaker, transcriber, live connector, tools.

Imported by the service only when the voice is enabled, so a service with the voice off
never loads the audio or Gemini libraries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.domain.team.members import roster
from aos.voice_app import activity as mark
from aos.voice_app.activity import Activity
from aos.voice_app.audio import AudioUnavailable, Microphone, Speaker, play_wav
from aos.voice_app.engine import Engine, Parts
from aos.voice_app.live import GeminiConnector
from aos.voice_app.tools import ServiceApi, Tools
from aos.voice_app.transcribe import GroqTranscriber, whisper_language
from aos.voice_app.view import StateView
from aos.voice_app.wake import Person

log = logging.getLogger(__name__)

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
    team = roster(settings.agent_name)
    return [Person(m.key, m.name, m.title) for m in team], {m.key: m.brief for m in team}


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
        speaker=speaker,
        activity=activity,
        view=view,
        play_wav=play_wav,
        personas=lambda key: briefs.get(key, ""),
    )
    app.engine = Engine(parts)
    app.mic = Microphone(app.engine.feed)
    view.follow_level(lambda: speaker.level)
    return app
