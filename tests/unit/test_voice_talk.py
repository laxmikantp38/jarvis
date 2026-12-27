"""Natural conversation: follow-ups, being talked over, stop words, switching, quiet hours."""

from __future__ import annotations

import asyncio
import math
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from aos.adapters.system.settings import Settings, VoiceAppSettings
from aos.voice_app import conversation as conversation_module
from aos.voice_app import stopwords, tool_calls, wiring
from aos.voice_app.activity import Activity
from aos.voice_app.echo import Cleaned, Heard
from aos.voice_app.live import AudioOut, HeardText, Interrupted, SaidText, ToolCall, TurnComplete
from aos.voice_app.look import State, phase_of
from aos.voice_app.memory import RecapSources, VoiceMemory, recap
from aos.voice_app.persona import TOOLS, VOICE_STYLE
from aos.voice_app.quiet_hours import is_quiet
from aos.voice_app.standby import Quiet
from aos.voice_app.transcribe import NoTranscriber
from aos.voice_app.view import StateView
from aos.voice_app.wake import BLOCK_SAMPLES, Wake
from tests.unit.test_voice_engine import (
    NAME,
    FakeApi,
    FakeSpeaker,
    make,
    running,
    until,
)


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conversation_module, "FIRST_BACKOFF_S", 0.01)
    monkeypatch.setattr(tool_calls, "SLOW_S", 0.2)


class PowerApi(FakeApi):
    def __init__(self) -> None:
        super().__init__()
        self.offs = 0

    def power_off(self) -> None:
        self.offs += 1
        self.power_state = "off"


class LoudSpeaker(FakeSpeaker):
    """Plays until it is cleared."""

    def __init__(self) -> None:
        super().__init__()
        self.busy = False
        self.clears = 0

    def play(self, pcm: bytes) -> None:
        super().play(pcm)
        self.busy = True

    def clear(self) -> None:
        self.clears += 1
        self.busy = False

    @property
    def playing(self) -> bool:
        return self.busy


class FakeEcho:
    available = True

    def start(self, _latency: float) -> None:
        return

    def stop(self) -> None:
        return


def mic(level: float, *, speech: bool) -> Cleaned:
    chunk = Cleaned(b"\x10\x00" * BLOCK_SAMPLES)
    chunk.frames = (Heard(level, 0.9 if speech else 0.05, speech, False),) * 6
    return chunk


# ---------------------------------------------------------------- the follow-up time


def test_the_follow_up_time_and_the_older_setting() -> None:
    assert VoiceAppSettings().follow_up_window_s == 15
    assert VoiceAppSettings(follow_up_s=20).follow_up_window_s == 20
    assert VoiceAppSettings(idle_close_s=40).follow_up_window_s == 40
    with pytest.raises(ValueError, match="follow_up_s"):
        VoiceAppSettings(follow_up_s=2)


def test_the_follow_up_time_is_extended_while_something_is_going_on() -> None:
    engine, *_ = make(idle_close_s=15.0)
    talk = conversation_module.Conversation(engine, Wake("chief", ""))
    talk.last_activity -= 20
    assert talk._idle()
    talk.speaking = True
    assert not talk._idle()
    talk.speaking = False
    talk.heard_at = time.monotonic()  # he is saying something
    assert not talk._idle()
    talk.heard_at -= 3
    assert talk._idle()
    talk.tools.tasks.add(object())  # type: ignore[arg-type]
    assert not talk._idle()


@pytest.mark.parametrize("sound", [True, False])
def test_a_soft_sound_ends_the_follow_up_time(sound: bool) -> None:
    engine, _connector, _api, _view, speaker = make(follow_up_sound=sound)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: any("Idle" in line for line in engine.parts.activity.lines()))

    asyncio.run(running(engine, script))
    assert len(speaker.played) == (2 if sound else 1)  # the reply, then the sound


def test_the_states_the_app_is_told() -> None:
    assert phase_of(State.LISTENING) == "idle"
    assert phase_of(State.LISTENING, "Zoya") == "listening"
    assert phase_of(State.LISTENING, "Zoya", "follow_up") == "follow_up"
    assert phase_of(State.WAKE) == "activated"
    assert phase_of(State.THINKING) == "processing"
    assert phase_of(State.THINKING, "Zoya", "executing") == "executing"
    assert phase_of(State.SPEAKING) == "responding"
    assert phase_of(State.DND) == "sleeping"
    seen: list[dict[str, Any]] = []
    view = StateView(seen.append, NAME)
    view.show(State.LISTENING, "Zoya")
    view.hint("follow_up")
    view.show(State.SPEAKING, "Zoya")
    assert [(s["state"], s["phase"]) for s in seen] == [
        ("listening", "listening"),
        ("listening", "follow_up"),
        ("speaking", "responding"),
    ]


# ---------------------------------------------------------------- being talked over


@pytest.mark.parametrize(
    ("setting", "cancels", "barge", "loudness_gate"),
    [
        ("auto", True, True, False),
        ("auto", False, False, False),
        (True, True, True, False),
        (True, False, False, True),
        (False, True, False, False),
    ],
)
def test_interruption_follows_the_setting_and_the_canceller(
    setting: Any, cancels: bool, barge: bool, loudness_gate: bool
) -> None:
    engine, *_ = make(barge_in=setting)
    engine.parts.echo = FakeEcho() if cancels else None  # type: ignore[assignment]
    talk = conversation_module.Conversation(engine, Wake("chief", ""))
    assert (talk.barge, talk.gate.barge_in) == (barge, loudness_gate)


def test_his_speech_stops_the_voice_and_the_late_audio_is_dropped() -> None:
    engine, connector, _api, _view, _speaker = make(idle_close_s=5.0)
    speaker = LoudSpeaker()
    engine.parts.audio = speaker
    engine.parts.echo = FakeEcho()  # type: ignore[assignment]

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions) and bool(speaker.played))
        session = connector.sessions[0]
        session.push(AudioOut(b"\x02\x00"))  # a reply still being made
        await until(lambda: len(speaker.played) == 2)
        quiet = mic(100, speech=False)
        for _ in range(8):  # the voice's own echo and a cough: nothing sent, not stopped
            engine.feed(quiet)
        engine.feed(mic(4000, speech=False))
        await asyncio.sleep(0.2)
        assert speaker.busy
        assert session.audio == []
        for _ in range(3):
            engine.feed(mic(2000, speech=True))
        await until(lambda: not speaker.busy and len(session.audio) >= 10)  # from the start
        session.push(AudioOut(b"\x03\x00"))
        await asyncio.sleep(0.1)
        assert len(speaker.played) == 2  # late audio of the cut reply
        session.push(Interrupted())
        session.push(AudioOut(b"\x04\x00"))
        await until(lambda: speaker.played[-1] == b"\x04\x00")

    asyncio.run(running(engine, script))


# ---------------------------------------------------------------- stop words


@pytest.mark.parametrize(
    ("said", "kind"),
    [
        ("Stop.", "stop"),
        ("ruko", "stop"),
        ("रुको", "stop"),
        ("bas", "stop"),
        ("चुप", "stop"),
        ("stop stop", "stop"),
        (f"Hey {NAME}, stop please", "stop"),
        ("Emergency stop!", "emergency"),
        (f"{NAME}, emergency stop", "emergency"),
        ("stop the music", ""),
        ("don't stop", ""),
        ("bas itna hi kaam tha", ""),
        ("chup raho", ""),
        ("emergency stop button kaise lagate hain", ""),
        ("yes", ""),
    ],
)
def test_only_the_word_alone_is_a_stop(said: str, kind: str) -> None:
    assert stopwords.kind(said, NAME) == kind


def test_stop_silences_the_voice_and_keeps_the_talk_open() -> None:
    engine, connector, _api, _view, speaker = make(idle_close_s=5.0)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(speaker.played))
        session = connector.sessions[0]
        session.push(HeardText("stop"))
        session.push(AudioOut(b"\x02\x00"))
        session.push(SaidText("Okay."))
        session.push(ToolCall("1", "stand_by", {}))  # "chup" is not do not disturb
        session.push(TurnComplete())
        await asyncio.sleep(0.2)
        assert len(speaker.played) == 1
        assert engine.quiet is None
        session.push(HeardText("continue"))
        session.push(AudioOut(b"\x03\x00"))
        await until(lambda: len(speaker.played) == 2)
        assert len(connector.sessions) == 1

    asyncio.run(running(engine, script))


def test_emergency_stop_cancels_the_tool_and_switches_off() -> None:
    class SlowJob(PowerApi):
        def job(self, job_id: str) -> dict[str, Any]:
            time.sleep(1.5)  # still working when he says it
            return super().job(job_id)

    api = SlowJob()
    engine, connector, _api, view, _speaker = make(api=api, idle_close_s=5.0)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        session = connector.sessions[0]
        session.push(ToolCall("1", "ask_team", {"member": "producer", "request": "a reel"}))
        session.push(HeardText("emergency"))
        session.push(HeardText(" stop"))
        session.push(TurnComplete())
        await until(lambda: api.offs == 1 and (State.OFF, "") in view.states)
        await asyncio.sleep(0.1)
        assert session.results == []  # the tool was cancelled

    asyncio.run(running(engine, script))


def test_a_sentence_that_starts_like_an_emergency_stop_switches_nothing_off() -> None:
    api = PowerApi()
    engine, connector, _api, _view, _speaker = make(api=api, idle_close_s=5.0)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        session = connector.sessions[0]
        session.push(HeardText("emergency stop"))
        session.push(HeardText(" button kaise lagate hain"))
        await asyncio.sleep(1.0)
        assert api.offs == 0

    asyncio.run(running(engine, script))


def test_an_emergency_stop_said_with_the_wake_word_opens_no_talk() -> None:
    api = PowerApi()
    engine, connector, _api, _view, _speaker = make(api=api)

    async def script() -> None:
        engine._post(Wake("chief", "emergency stop"))
        await until(lambda: api.offs == 1)

    asyncio.run(running(engine, script))
    assert connector.setups == []


def test_a_spoken_yes_grants_nothing() -> None:
    api = PowerApi()
    engine, connector, _api, _view, _speaker = make(api=api, idle_close_s=5.0)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        session = connector.sessions[0]
        session.push(HeardText("yes, approve it"))
        session.push(ToolCall("1", "plan_decision", {"decision": "approve", "confirmed": True}))
        await until(lambda: bool(session.results))
        assert session.results[0][1]["status"] == "failed"

    asyncio.run(running(engine, script))
    assert api.commands == []
    assert not any("approve" in t["name"] and t["name"] != "approvals_waiting" for t in TOOLS)
    assert "A spoken yes is never an approval" in VOICE_STYLE


# ---------------------------------------------------------------- switching and memory


def test_a_switch_by_name_tells_the_new_member_the_last_turns() -> None:
    engine, connector, _api, _view, _speaker = make(idle_close_s=5.0)
    engine.parts.memory.keep_handle("desk:assistant", "an old session")

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        first = connector.sessions[0]
        first.push(HeardText("the ruby reel is late"))
        first.push(SaidText("Zoya has it."))
        first.push(TurnComplete())
        first.push(HeardText("Hey Mona,"))
        await until(lambda: len(connector.sessions) == 2)

    asyncio.run(running(engine, script))
    told = connector.setups[1].instruction
    assert "just switched to you" in told and "the ruby reel is late" in told
    assert connector.setups[1].handle == ""


def test_the_last_action_is_kept_for_follow_ups(tmp_path: Any) -> None:
    memory = VoiceMemory(tmp_path / "m.json")
    memory.acted("ask_team", "producer a reel", "done")
    again = VoiceMemory(tmp_path / "m.json")
    sources = RecapSources(again, FakeApi(), ZoneInfo("UTC"), "Owner", {})
    assert "last_action: tool=ask_team, target=producer a reel, status=done" in recap(sources)


# ---------------------------------------------------------------- quiet hours


def test_quiet_hours_wrap_midnight_and_are_off_when_empty() -> None:
    zone = ZoneInfo("Asia/Kolkata")
    late, noon = datetime(2026, 1, 1, 23, 30, tzinfo=zone), datetime(2026, 1, 1, 12, tzinfo=zone)
    assert is_quiet("23:00-07:00", "Asia/Kolkata", late)
    assert not is_quiet("23:00-07:00", "Asia/Kolkata", noon)
    assert not is_quiet("", "Asia/Kolkata", late)
    with pytest.raises(ValueError, match="window"):
        VoiceAppSettings(quiet_hours="night")


def test_in_quiet_hours_held_news_waits_and_the_voice_is_softer() -> None:
    engine, *_ = make(quiet_hours="00:00-23:59")
    engine.parts.audio.volume = 1.0  # type: ignore[attr-defined]
    engine.set_volume()
    assert engine.parts.audio.volume < 1  # type: ignore[attr-defined]
    engine.hold("news", "j1")
    assert engine._after_quiet("") is None
    assert engine.held
    assert engine._after_quiet("I'm back") is not None


# ---------------------------------------------------------------- no Groq key


def test_without_a_groq_key_the_name_said_twice_still_ends_do_not_disturb() -> None:
    engine, *_ = make()
    engine.parts.transcriber = NoTranscriber()
    engine.quiet = Quiet.starting(None, "call")

    async def twice() -> None:
        assert await engine.resume_of(b"") == ""
        assert await engine.resume_of(b"") == NAME

    asyncio.run(twice())
    assert engine.quiet is None


@pytest.mark.parametrize(("engine_kind", "starts"), [("local", True), ("cloud", False)])
def test_only_the_cloud_wake_needs_a_groq_key(
    engine_kind: str, starts: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    class Secrets:
        def get(self, name: str) -> str | None:
            return "k" if name == wiring.GEMINI_KEY else None

    monkeypatch.setattr(wiring, "KeyringSecretStore", Secrets)
    monkeypatch.setattr(wiring, "state_dir", lambda _env: tmp_path)
    monkeypatch.setattr(wiring, "gate_of", lambda *_a: None)
    settings = Settings(voice_app=VoiceAppSettings(wake_engine=engine_kind))
    seen: list[dict[str, Any]] = []
    view = StateView(seen.append, NAME)
    app = wiring.build(settings, Activity(console=False), view)
    try:
        assert (app.engine is not None) is starts
        if starts:
            assert "No Groq key" in view.snapshot()["text"]
            assert app.talking()["resume"]
    finally:
        view.close()


def test_talk_picks_are_checked_and_win_over_the_older_setting() -> None:
    voice = VoiceAppSettings(idle_close_s=30)
    assert not wiring.apply_talk(voice, {"follow_up_s": 500})
    assert not wiring.apply_talk(voice, {"live_model": "x"})
    assert wiring.apply_talk(voice, {"follow_up_s": 20, "barge_in": False})
    assert voice.follow_up_window_s == 20 and voice.barge_in is False


def test_the_mic_test_measures_only_while_asked() -> None:
    engine, *_ = make()
    tone = bytes(int(8000 * math.sin(i / 3)).to_bytes(2, "little", signed=True)[j]
                 for i in range(512) for j in range(2))  # fmt: skip
    engine.feed(tone)
    assert engine.meter_level == 0
    engine.meter_until = time.monotonic() + 1
    engine.feed(tone)
    assert engine.meter_level > 1000


@pytest.mark.parametrize(
    ("heard", "offs"),
    [
        (f"{NAME}, emergency stop", 1),
        ("emergency stop", 0),  # in the cloud gate the name must be in the words
        (f"{NAME}, emergency stop button kaise lagate hain", 0),
    ],
)
def test_emergency_stop_works_during_do_not_disturb(heard: str, offs: int) -> None:
    async def scenario() -> None:
        api = PowerApi()
        engine, connector, _api, view, _speaker = make(heard=heard, api=api)
        engine.quiet = Quiet.starting(30, "a call")
        engine.hold("news")
        assert await engine.resume_of(b"") == ""
        assert api.offs == offs and engine.quiet is not None and not connector.setups
        assert bool(engine.held) is not bool(offs)
        assert (State.OFF in [s for s, _ in view.states]) is bool(offs)

    asyncio.run(scenario())


def test_the_local_detector_has_already_heard_the_name_for_an_emergency_stop() -> None:
    async def scenario() -> None:
        api = PowerApi()
        engine, *_rest = make(heard="emergency stop", api=api, wake_engine="local")
        engine.quiet = Quiet.starting(30, "a call")
        await engine.resume_of(b"")
        assert api.offs == 1

        engine, *_rest = make(heard="emergency stop", api=api, wake_engine="local")
        engine.parts.transcriber = NoTranscriber()  # no key: the words cannot be known
        await engine.resume_of(b"")
        assert api.offs == 1

    asyncio.run(scenario())
