"""Putting the real parts together: keys, mic, speaker, transcriber, live connector, tools.

Imported by the service only when the voice is enabled, so a service with the voice off
never loads the audio or Gemini libraries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.common.paths import state_dir
from aos.domain.team.members import roster_of
from aos.ports.audio import AudioPort
from aos.voice_app import activity as mark
from aos.voice_app.activity import Activity
from aos.voice_app.audio import AudioUnavailable, Microphone, Speaker
from aos.voice_app.call_engine import CallEngine, CallHooks, NoGate, Silent
from aos.voice_app.choices import FILE as CHOICES_FILE
from aos.voice_app.choices import VoiceChoices
from aos.voice_app.detector import build_detector
from aos.voice_app.engine import Engine, Parts
from aos.voice_app.keywords import Name, names_of, sensitivity_of
from aos.voice_app.live import GeminiConnector
from aos.voice_app.local_wake import LocalGate
from aos.voice_app.look import State
from aos.voice_app.memory import VoiceMemory
from aos.voice_app.mic_watch import FALLBACK, LOST, OK, MicStatus, MicSupervisor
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
    mic: MicSupervisor | None = field(default=None)
    choices: VoiceChoices = field(default_factory=VoiceChoices)
    settings: Settings | None = None

    def mic_changed(self, status: MicStatus) -> None:
        """The mic was lost, fell back or came back: say so by the icon."""
        if status.problem:
            self.activity.note(mark.WARN, status.problem)
        self.view.notice("mic", status.problem if status.state in (LOST, FALLBACK) else "")
        if status.state in (OK, FALLBACK):
            self.view.mic(True)
            if self.view.state is State.ERROR and self.engine is not None:
                self.view.show(State.DND if self.engine.quiet else State.LISTENING)
        else:
            self.view.mic(False)

    # ------------------------------------------------------------------ Settings > Voice

    def setup(self, rescan: bool = False) -> dict[str, Any]:
        """Devices, the wake engine and its names, for the interface."""
        if self.settings is None:
            return {}
        voice = self.settings.voice_app
        gate = self.engine.parts.local if self.engine else None
        mic = self.mic
        status = mic.status if mic else MicStatus()
        listed = list(gate.names.values()) if gate else []
        levels = sensitivities(self.settings, listed, self.choices)
        names = [
            {
                "name": n.name,
                "say": n.phrases[0],
                "member": n.member,
                "sensitivity": levels[n.name],
            }
            for n in listed
        ]
        last = gate.last_wake if gate else None
        state = "cloud" if voice.wake_engine == "cloud" else "off"
        if gate is not None and gate.detector is not None:
            state = "ready"
        return {
            "devices": mic.devices(rescan) if mic else [],
            "input_device": self.choices.input_device(voice.input_device),
            "mic": {"state": status.state, "device": status.device, "problem": status.problem},
            "engine": voice.wake_engine,
            "wake": state,
            "problem": gate.problem if gate else "",
            "names": names,
            "last_wake": {"at": last[0].isoformat(), "name": last[1]} if last else None,
        }

    def pick_device(self, name: str) -> None:
        self.choices.set_input_device(name)
        if self.mic is not None:
            self.mic.reopen()

    def pick_sensitivity(self, name: str, value: float) -> bool:
        gate = self.engine.parts.local if self.engine else None
        if gate is None or name not in gate.names:
            return False
        self.choices.set_sensitivity(name, value)
        gate.rebuild()
        self.view.notice("wake", wake_notice(gate))
        return True

    def open_mic(self) -> bool:
        if self.engine is None or self.mic is None:
            return False
        try:
            self.mic.open()
        except AudioUnavailable as failure:
            self.activity.note(mark.WARN, str(failure))
            self.view.mic(False)
            self.view.fail(str(failure))  # the watcher keeps trying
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


def wake_notice(gate: LocalGate) -> str:
    return f"Wake word off: {gate.problem}" if gate.problem else ""


def names_for(settings: Settings, people: list[Person]) -> list[Name]:
    voice = settings.voice_app
    extra = tuple(voice.wake_extra_aliases)
    return names_of(settings.agent_name, people, voice.wake_names, extra)


def choices_of(settings: Settings) -> VoiceChoices:
    return VoiceChoices(state_dir(settings.environment) / CHOICES_FILE)


def sensitivities(settings: Settings, names: list[Name], choices: VoiceChoices) -> dict[str, float]:
    """Each name's sensitivity: the settings, and the interface's picks over them."""
    voice = settings.voice_app
    picked = choices.sensitivity()
    return {
        n.name: sensitivity_of(n.name, voice.wake_sensitivity, voice.name_sensitivity, picked)
        for n in names
    }


def gate_of(
    settings: Settings, people: list[Person], choices: VoiceChoices, speaker: AudioPort
) -> LocalGate | None:
    """The local detector's gate, loaded only for `wake_engine = "local"`."""
    voice = settings.voice_app
    if voice.wake_engine != "local":
        return None
    names = names_for(settings, people)
    return LocalGate(
        names,
        lambda: build_detector(names, sensitivities(settings, names, choices)),
        speaker,
        tail_s=voice.echo_tail_s,
        threshold=voice.vad_threshold,
        debug=voice.debug_audio,
    )


def wake_prompt(name: str, people: list[Person], wake_names: dict[str, str]) -> str:
    """Whisper's vocabulary hint: the wake names with "hey", the team, the brands, Hinglish."""
    first_names = ", ".join(p.name.split()[0] for p in people[1:])
    direct = "".join(f" Hey {w}." for w in wake_names)
    return f"Hey {name}. {name} team {first_names}.{direct} GHUMR, Bazaar. {HINGLISH}"


def build(settings: Settings, activity: Activity, view: StateView) -> App:
    """The voice's parts; without both keys there is no engine and the view shows why."""
    people, briefs = people_of(settings)
    speaker = Speaker()
    app = App(activity=activity, view=view, speaker=speaker, people=people, settings=settings)
    app.choices = choices_of(settings)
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
        local=gate_of(settings, people, app.choices, speaker),
    )
    app.engine = Engine(parts)
    app.mic = MicSupervisor(
        Microphone(app.engine.feed),
        chosen=lambda: app.choices.input_device(settings.voice_app.input_device),
        changed=app.mic_changed,
        idle=lambda: not (speaker.is_open or speaker.playing),
    )
    if parts.local is not None:
        view.notice("wake", wake_notice(parts.local))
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
