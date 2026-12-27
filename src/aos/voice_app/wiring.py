"""Putting the real parts together: keys, mic, speaker, transcriber, live connector, tools.

Imported by the service only when the voice is enabled, so a service with the voice off
never loads the audio or Gemini libraries.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings, VoiceAppSettings
from aos.app.identity.talk import TalkIdentity
from aos.app.team.companion import Companion
from aos.common.paths import state_dir
from aos.domain.team.members import roster_of
from aos.ports.audio import AudioPort
from aos.voice_app import activity as mark
from aos.voice_app.activity import Activity
from aos.voice_app.audio import AudioUnavailable, Microphone, Speaker
from aos.voice_app.call_engine import CallEngine, CallHooks, NoGate, Silent
from aos.voice_app.choices import FILE as CHOICES_FILE
from aos.voice_app.choices import VoiceChoices
from aos.voice_app.detector import Detector, build_detector
from aos.voice_app.echo import EchoStage
from aos.voice_app.engine import Engine, Parts
from aos.voice_app.eyes import Eyes
from aos.voice_app.keywords import Name, names_of, sensitivity_of
from aos.voice_app.live import GeminiConnector
from aos.voice_app.local_wake import LocalGate
from aos.voice_app.look import State, loudness
from aos.voice_app.manner import Greeter, speaker_moved
from aos.voice_app.memory import VoiceMemory
from aos.voice_app.mic_watch import FALLBACK, LOST, OK, SILENT, MicStatus, MicSupervisor
from aos.voice_app.samples import SamplesLocked, WakeSamples, with_samples
from aos.voice_app.tools import ServiceApi, Tools
from aos.voice_app.transcribe import GroqTranscriber, NoTranscriber, whisper_language
from aos.voice_app.view import StateView
from aos.voice_app.wake import CHIEF, Person

log = logging.getLogger(__name__)

METER_FOR_S = 2.0
"""The mic level is measured this long after the mic test last asked."""
MEMORY_FILE = "voice_memory.json"
GEMINI_KEY = "gemini_api_key"
GROQ_KEY = "groq_api_key"
NO_GROQ = (
    'No Groq key: "I\'m back" after do not disturb and the typed-out fallback are '
    "unavailable (run.py --set-secret groq_api_key)"
)
TALK_KEYS = ("barge_in", "follow_up_s", "wake_sound", "follow_up_sound", "quiet_hours")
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
        shown = status.state in (LOST, FALLBACK) or status.problem == SILENT
        self.view.notice("mic", status.problem if shown else "")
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
            "learned": self.learned(),
            "last_wake": {"at": last[0].isoformat(), "name": last[1]} if last else None,
            **self.talking(),
        }

    def learned(self) -> list[str]:
        """The words kept as the owner's own recordings."""
        if self.settings is None:
            return []
        try:
            return list(WakeSamples.of(self.settings.environment).read())
        except SamplesLocked:
            return []

    def forget_samples(self, name: str) -> bool:
        """Delete his recordings of a word, and stop using them at once."""
        if self.settings is None:
            return False
        try:
            gone = WakeSamples.of(self.settings.environment).forget(name)
        except SamplesLocked as failure:
            log.warning("%s", failure)
            return False
        gate = self.engine.parts.local if self.engine else None
        if gone and gate is not None:
            gate.rebuild()
        return gone

    def talking(self) -> dict[str, Any]:
        """The talk settings in use, and what the echo canceller and the Groq key allow."""
        if self.settings is None:
            return {}
        voice = self.settings.voice_app
        parts = self.engine.parts if self.engine else None
        echo: EchoStage | None = getattr(parts, "echo", None)
        missing = getattr(getattr(parts, "transcriber", None), "missing", False)
        return {
            "talk": {
                **{key: getattr(voice, key) for key in TALK_KEYS},
                "follow_up_s": voice.follow_up_window_s,
            },
            "echo": {
                "available": bool(echo and echo.available),
                "problem": echo.problem if echo else "",
            },
            "resume": NO_GROQ if missing else "",
        }

    def pick_talk(self, picks: dict[str, Any]) -> bool:
        """Kept, and used from the next talk; False when a value is not allowed."""
        if self.settings is None or not apply_talk(self.settings.voice_app, picks):
            return False
        self.choices.set_talk(picks)
        return True

    def say_something(self) -> bool:
        """The settings page's test line: she speaks, in her own words; False when she cannot."""
        engine = self.engine
        if engine is None or engine.muted or engine.quiet is not None or engine.talking:
            return False
        engine.greet("he pressed the test button to hear you")
        return True

    def talk(self, member: str = "") -> str:
        """The app window's Talk button: a conversation now, on the service's own microphone.

        Empty when it opens; otherwise why it does not."""
        engine = self.engine
        if engine is None or engine.loop is None:
            return "The voice is not ready yet."
        if engine.muted:
            return "The microphone is muted. Unmute it first."
        if engine.quiet is not None:
            return "Do not disturb is on. End it first."
        if engine.talking:
            return "A talk is already open."
        if not self.view.snapshot()["mic_ok"]:
            return "There is no sound from the microphone."
        if member and member not in {p.key for p in self.people}:
            return "There is nobody by that name on the team."
        self.view.show(State.WAKE, engine.display(member or engine.who or CHIEF))
        engine.talk(member or None)
        return ""

    def mic_level(self) -> dict[str, Any]:
        """The mic test: how loud it is now, 0..1. Nothing is recorded."""
        engine = self.engine
        if engine is None or self.mic is None or engine.muted:
            return {"listening": False, "level": 0.0}
        engine.meter_until = time.monotonic() + METER_FOR_S
        return {"listening": True, "level": round(loudness(engine.meter_level), 2)}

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

    def open_camera(self) -> None:
        """With the voice, muted or not; nothing when he turned it off."""
        if self.engine is not None and self.engine.parts.eyes is not None:
            self.engine.parts.eyes.start()

    def camera(self) -> dict[str, Any]:
        eyes = self.engine.parts.eyes if self.engine else None
        return eyes.state() if eyes else {}

    def picture(self, watched: bool = False) -> bytes:
        """What the camera sees now, as a JPEG; empty when it shows nothing."""
        eyes = self.engine.parts.eyes if self.engine else None
        return (eyes.picture(watched) if eyes else None) or b""

    def set_camera(self, on: bool) -> bool:
        """The camera icon: closed at once when off, and remembered."""
        eyes = self.engine.parts.eyes if self.engine else None
        if eyes is None:
            return False
        eyes.set(on)
        self.choices.set_camera(on)
        return True

    def close(self) -> None:
        if self.engine is not None and self.engine.parts.eyes is not None:
            self.engine.parts.eyes.close()
        if self.mic is not None:
            self.mic.close()
        if self.engine is not None:
            self.engine.stop()
        self.speaker.close()


def apply_talk(voice: VoiceAppSettings, picks: dict[str, Any]) -> bool:
    """The interface's picks over the settings; all or nothing."""
    if not picks or not set(picks) <= set(TALK_KEYS):
        return False
    try:
        checked = VoiceAppSettings.model_validate(picks)
    except ValueError:
        return False
    for key in picks:
        setattr(voice, key, getattr(checked, key))
    if "follow_up_s" in picks:
        voice.model_fields_set.discard("idle_close_s")  # his pick wins over the old name
    return True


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


def detector_for(settings: Settings, names: list[Name], choices: VoiceChoices) -> Detector:
    levels = sensitivities(settings, names, choices)
    store = WakeSamples.of(settings.environment)
    return with_samples(build_detector(names, levels), store, levels)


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
        lambda: detector_for(settings, names, choices),
        speaker,
        tail_s=voice.echo_tail_s,
        threshold=voice.vad_threshold,
        debug=voice.debug_audio,
    )


def heard_by(engine: Engine) -> Callable[[bytes], None]:
    """The mic's sound goes to the engine, or only to an enrolment phrase while one is read."""

    def on_chunk(chunk: bytes) -> None:
        identity = engine.parts.identity
        if identity is None or not identity.takes(chunk):
            engine.feed(chunk)

    return on_chunk


def wake_prompt(name: str, people: list[Person], wake_names: dict[str, str]) -> str:
    """Whisper's vocabulary hint: the wake names with "hey", the team, the brands, Hinglish."""
    first_names = ", ".join(p.name.split()[0] for p in people[1:])
    direct = "".join(f" Hey {w}." for w in wake_names)
    return f"Hey {name}. {name} team {first_names}.{direct} GHUMR, Bazaar. {HINGLISH}"


def build(
    settings: Settings, activity: Activity, view: StateView, identity: TalkIdentity | None = None
) -> App:
    """The voice's parts; without both keys there is no engine and the view shows why."""
    people, briefs = people_of(settings)
    speaker = Speaker()
    app = App(activity=activity, view=view, speaker=speaker, people=people, settings=settings)
    app.choices = choices_of(settings)
    secrets = KeyringSecretStore()
    gemini, groq = secrets.get(GEMINI_KEY), secrets.get(GROQ_KEY)
    apply_talk(settings.voice_app, app.choices.talk())
    cloud = settings.voice_app.wake_engine == "cloud"  # the cloud gate transcribes every wake
    needed = [(GEMINI_KEY, gemini), *([(GROQ_KEY, groq)] if cloud else [])]
    missing = [n for n, v in needed if not v]
    if missing or not gemini:
        for name in missing:
            activity.note(mark.WARN, f"Missing key {name}: python run.py --set-secret {name}")
        view.fail(f"Missing key {', '.join(missing)}")
        return app
    name = settings.agent_name
    echo = EchoStage()
    speaker.tap = echo.played
    parts = Parts(
        settings=settings.voice_app,
        name=name,
        owner=settings.owner_name,
        people=people,
        transcriber=GroqTranscriber(
            groq,
            prompt=wake_prompt(name, people, settings.voice_app.wake_names),
            language=whisper_language(settings.voice_app.language),
        )
        if groq
        else NoTranscriber(),
        connector=GeminiConnector(gemini),
        tools=Tools(ServiceApi(settings.voice_app.api_base)),
        audio=speaker,
        activity=activity,
        view=view,
        personas=lambda key: briefs.get(key, ""),
        zone=settings.timezone,
        memory=memory_of(settings),
        local=gate_of(settings, people, app.choices, speaker),
        echo=echo,
        companion=Companion.of(settings.environment),
        speaker_is_owner=identity.may_be_owner if identity else lambda: True,
        identity=identity,
        eyes=Eyes(app.choices.camera(settings.voice_app.camera), settings.identity.camera),
    )
    engine = app.engine = Engine(parts)
    if identity is not None:
        identity.moved = lambda: speaker_moved(engine)
    app.engine.greeter = Greeter(app.engine)
    microphone = Microphone(heard_by(app.engine))
    microphone.through = echo.capture
    echo.mic_latency_s = lambda: microphone.latency_s
    app.mic = MicSupervisor(
        microphone,
        chosen=lambda: app.choices.input_device(settings.voice_app.input_device),
        changed=app.mic_changed,
        idle=lambda: not (speaker.is_open or speaker.playing),
    )
    if parts.local is not None:
        view.notice("wake", wake_notice(parts.local))
    echo.on_fail = lambda problem: view.notice("echo", problem)
    if not echo.available:
        view.notice("echo", echo.problem)
    if not groq:
        view.notice("resume", NO_GROQ)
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
    `opening`; without one it is the Chief of Staff's, as ever."""
    people, briefs = people_of(settings)
    # His picks, made in the talking process.
    apply_talk(settings.voice_app, choices_of(settings).talk())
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
        companion=Companion.of(settings.environment),
    )
    extra = {"limit_s": limit_s} if limit_s else {}
    return CallEngine(parts, hooks, member=member, opening=opening, **extra)
