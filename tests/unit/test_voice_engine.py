"""The voice app's state machine with fake audio, a fake live session and a fake service."""

from __future__ import annotations

import asyncio
import contextlib
import math
import time
from array import array
from collections.abc import AsyncIterator, Callable
from types import SimpleNamespace
from typing import Any

import pytest

from aos.adapters.system.settings import VoiceAppSettings
from aos.domain.team.members import roster
from aos.voice_app import audio, tool_calls
from aos.voice_app import conversation as conversation_module
from aos.voice_app.activity import Activity
from aos.voice_app.audio import EchoGate
from aos.voice_app.engine import Engine, Parts
from aos.voice_app.live import (
    AudioOut,
    Event,
    GoAway,
    HeardText,
    Resumable,
    SaidText,
    Setup,
    ToolCall,
    TurnComplete,
)
from aos.voice_app.look import State
from aos.voice_app.persona import greeting_turn
from aos.voice_app.tools import Clock, ServiceDown, Tools
from aos.voice_app.wake import BLOCK_SAMPLES, SAMPLE_RATE, Person, Wake

NAME = "Marvis"
PEOPLE = [Person(m.key, m.name, m.title) for m in roster(NAME)]


def tone(seconds: float, amplitude: int) -> bytes:
    count = int(SAMPLE_RATE * seconds)
    wave = (int(amplitude * math.sin(2 * math.pi * 220 * i / SAMPLE_RATE)) for i in range(count))
    return array("h", wave).tobytes()


UTTERANCE = tone(0.3, 30) + tone(1.0, 8000) + tone(0.9, 30)


class FakeSpeaker:
    def __init__(self) -> None:
        self.level = 0.0
        self.latency_s = 0.05
        self.played: list[bytes] = []
        self.opened = self.closed = 0

    def open(self) -> None:
        self.opened += 1

    def close(self) -> None:
        self.closed += 1

    def play(self, pcm: bytes) -> None:
        self.played.append(pcm)

    def clear(self) -> None:
        return

    @property
    def playing(self) -> bool:
        return False

    def since_end_s(self) -> float:
        return 1e9


class FakeView:
    def __init__(self) -> None:
        self.states: list[tuple[State, str]] = []
        self.lines: list[tuple[str, str]] = []
        self.powers: list[str] = []

    def show(self, state: State, member: str = "") -> None:
        self.states.append((state, member))

    def transcript(self, who: str, text: str) -> None:
        self.lines.append((who, text))

    def power(self, state: str) -> None:
        self.powers.append(state)


class FakeApi:
    def __init__(self, power: str = "on", up: bool = True) -> None:
        self.power_state, self.up = power, up
        self.commands: list[str] = []
        self.spoken: list[tuple[str, str]] = []
        self.job_states = ["completed"]

    def _check(self) -> None:
        if not self.up:
            raise ServiceDown("the service is not running")

    def power(self) -> str:
        self._check()
        return self.power_state

    def member(self, key: str) -> dict[str, Any]:
        self._check()
        return {"brief": f"PERSONA OF {key}", "title": "UGC Creator"}

    def command(self, text: str) -> dict[str, Any]:
        self._check()
        self.commands.append(text)
        return {"ok": True, "lines": ["On it"], "job": "j1"}

    def job(self, _job_id: str) -> dict[str, Any]:
        state = self.job_states.pop(0) if len(self.job_states) > 1 else self.job_states[0]
        return {"status": state, "result": "r"}

    def reply_to(self, _member: str, _job_id: str) -> str:
        return "Working on the ruby jhumki reel, 2 of 3 scenes done."

    def team(self) -> list[dict[str, Any]]:
        self._check()
        return [{"key": "producer", "name": "Zoya Mirza", "state": "working", "doing": "reel"}]

    def approvals(self) -> list[dict[str, Any]]:
        return []

    def member_voices(self) -> dict[str, str]:
        return {"producer": "eleven-zoya"}

    def speak(self, text: str, voice: str = "") -> bytes:
        self.spoken.append((text, voice))
        return b"RIFF"


class FakeSession:
    def __init__(self, reply: Callable[[str], list[Event]]) -> None:
        self.reply = reply
        self.texts: list[str] = []
        self.audio: list[bytes] = []
        self.results: list[tuple[ToolCall, dict[str, Any]]] = []
        self.inbox: asyncio.Queue[Event | BaseException] = asyncio.Queue()

    async def send_audio(self, pcm: bytes) -> None:
        self.audio.append(pcm)

    async def send_text(self, text: str) -> None:
        self.texts.append(text)
        for event in self.reply(text):
            self.inbox.put_nowait(event)

    async def send_tool_result(self, call: ToolCall, result: dict[str, Any]) -> None:
        self.results.append((call, result))
        for event in (SaidText("Here it is."), TurnComplete()):
            self.inbox.put_nowait(event)

    def push(self, item: Event | BaseException) -> None:
        self.inbox.put_nowait(item)

    async def events(self) -> AsyncIterator[Event]:
        while True:
            item = await self.inbox.get()
            if isinstance(item, BaseException):
                raise item
            yield item


def spoken_reply(_text: str) -> list[Event]:
    return [AudioOut(b"\x01\x00" * 480), SaidText("On it."), TurnComplete()]


class FakeConnector:
    def __init__(self, reply: Callable[[str], list[Event]] = spoken_reply, fail: int = 0) -> None:
        self.reply, self.fail = reply, fail
        self.setups: list[Setup] = []
        self.sessions: list[FakeSession] = []

    @contextlib.asynccontextmanager
    async def connect(self, setup: Setup) -> AsyncIterator[FakeSession]:
        self.setups.append(setup)
        if self.fail > 0:
            self.fail -= 1
            raise ConnectionError("1006")
        session = FakeSession(self.reply)
        self.sessions.append(session)
        yield session


class FakeTranscriber:
    def __init__(self, heard: str) -> None:
        self.heard = heard
        self.calls = 0

    def transcribe(self, _pcm: bytes) -> str:
        self.calls += 1
        return self.heard


def make(
    heard: str = f"{NAME} team Zoya, what are you working on?",
    api: FakeApi | None = None,
    connector: FakeConnector | None = None,
    **overrides: Any,
) -> tuple[Engine, FakeConnector, FakeApi, FakeView, FakeSpeaker]:
    settings = VoiceAppSettings.model_construct(
        **{**VoiceAppSettings().model_dump(), "idle_close_s": 0.4, **overrides}
    )
    api = api or FakeApi()
    connector = connector or FakeConnector()
    view, speaker = FakeView(), FakeSpeaker()
    clock = Clock(sleep=lambda _s: None)
    parts = Parts(
        settings=settings,
        name=NAME,
        owner="Owner",
        people=PEOPLE,
        transcriber=FakeTranscriber(heard),
        connector=connector,
        tools=Tools(api, clock),  # type: ignore[arg-type]
        speaker=speaker,
        activity=Activity(console=False),
        view=view,
        play_wav=lambda _data: None,
        personas=lambda key: f"LOCAL PERSONA OF {key}",
    )
    return Engine(parts), connector, api, view, speaker


async def until(check: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not check():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("timed out waiting")
        await asyncio.sleep(0.02)


def feed(engine: Engine, audio: bytes) -> None:
    step = BLOCK_SAMPLES * 2
    for i in range(0, len(audio), step):
        engine.feed(audio[i : i + step])


async def running(engine: Engine, script: Callable[[], Any]) -> None:
    task = asyncio.create_task(engine.main())
    await until(lambda: engine.queue is not None)
    try:
        await script()
    finally:
        engine.stop()
        await asyncio.wait_for(task, 5)


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conversation_module, "FIRST_BACKOFF_S", 0.01)
    monkeypatch.setattr(tool_calls, "SLOW_S", 0.2)


def test_team_wake_opens_a_live_session_as_that_member() -> None:
    engine, connector, _api, view, speaker = make()

    async def script() -> None:
        feed(engine, UTTERANCE)
        await until(lambda: bool(connector.sessions and connector.sessions[0].texts))
        await until(lambda: (State.LISTENING, "") in view.states[1:])  # idle closed it

    asyncio.run(running(engine, script))
    setup = connector.setups[0]
    assert setup.voice == "Leda"
    assert "PERSONA OF producer" in setup.instruction
    assert "Lead with the answer" in setup.instruction
    assert setup.model == "models/gemini-3.1-flash-live-preview"
    assert connector.sessions[0].texts[0] == "what are you working on?"
    assert speaker.played
    assert speaker.opened == speaker.closed == 1  # the speaker only lives in a conversation
    assert (State.WAKE, "Zoya") in view.states
    assert (State.SPEAKING, "Zoya") in view.states
    assert ("Zoya", "On it.") in view.lines
    lines = engine.parts.activity.lines()
    assert any("Wake word: Zoya" in line for line in lines)
    assert any("Idle — back to wake word" in line for line in lines)


def test_follow_ups_need_no_wake_word() -> None:
    engine, connector, _api, _view, _speaker = make()

    async def script() -> None:
        feed(engine, UTTERANCE)
        await until(lambda: bool(connector.sessions))
        feed(engine, tone(0.3, 8000))
        await until(lambda: len(connector.sessions[0].audio) >= 4)

    asyncio.run(running(engine, script))
    assert engine.parts.transcriber.calls == 1  # type: ignore[attr-defined]


def test_room_talk_without_the_wake_word_opens_nothing() -> None:
    engine, connector, _api, _view, _speaker = make(heard="so what did you have for lunch")

    async def script() -> None:
        feed(engine, UTTERANCE)
        await until(lambda: engine.parts.transcriber.calls == 1)  # type: ignore[attr-defined]
        await asyncio.sleep(0.1)

    asyncio.run(running(engine, script))
    assert connector.setups == []


def test_power_off_speaks_the_refusal_and_opens_no_session() -> None:
    api = FakeApi(power="off")
    engine, connector, _api, view, _speaker = make(api=api)

    async def script() -> None:
        feed(engine, UTTERANCE)
        await until(lambda: bool(api.spoken))

    asyncio.run(running(engine, script))
    assert connector.setups == []
    assert api.spoken[0] == ("I'm switched off; turn me on from the header.", "eleven-zoya")
    assert (State.OFF, "") in view.states
    assert view.powers[0] == "off"


def test_a_stopped_service_still_chats_with_the_local_persona() -> None:
    engine, connector, _api, _view, _speaker = make(api=FakeApi(up=False))

    async def script() -> None:
        feed(engine, UTTERANCE)
        await until(lambda: bool(connector.sessions))

    asyncio.run(running(engine, script))
    assert "LOCAL PERSONA OF producer" in connector.setups[0].instruction
    assert not engine.service_up


def test_a_drop_reconnects_with_the_resumption_handle() -> None:
    engine, connector, _api, _view, _speaker = make()

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        first = connector.sessions[0]
        first.push(Resumable("handle-1"))
        first.push(ConnectionError("1006"))
        await until(lambda: len(connector.sessions) == 2)

    asyncio.run(running(engine, script))
    assert connector.setups[0].handle == ""
    assert connector.setups[1].handle == "handle-1"
    assert any("Reconnecting in" in line for line in engine.parts.activity.lines())


def test_go_away_reconnects_at_once() -> None:
    engine, connector, _api, _view, _speaker = make()

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        connector.sessions[0].push(GoAway())
        await until(lambda: len(connector.sessions) == 2)

    asyncio.run(running(engine, script))


def test_three_failures_fall_back_to_the_team_path() -> None:
    api = FakeApi()
    engine, connector, _api, _view, _speaker = make(api=api, connector=FakeConnector(fail=5))

    async def script() -> None:
        feed(engine, UTTERANCE)
        await until(lambda: bool(api.spoken))

    asyncio.run(running(engine, script))
    assert len(connector.setups) == 3
    assert api.commands == ["@producer what are you working on?"]
    assert api.spoken[0] == ("Working on the ruby jhumki reel, 2 of 3 scenes done.", "eleven-zoya")


def ask_reply(text: str) -> list[Event]:
    if text.startswith("(Tool update"):
        return [SaidText("Done now."), TurnComplete()]
    return [
        HeardText(""),
        SaidText("I'll ask Zoya."),
        ToolCall("c1", "ask_team", {"member": "Zoya", "request": "what are you working on"}),
    ]


def test_ask_team_posts_the_job_and_returns_the_real_reply() -> None:
    api = FakeApi()
    connector = FakeConnector(reply=ask_reply)
    engine, connector, _api, _view, _speaker = make(api=api, connector=connector)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions and connector.sessions[0].results))

    asyncio.run(running(engine, script))
    assert api.commands == ["@producer what are you working on"]
    call, result = connector.sessions[0].results[0]
    assert call.id == "c1"
    assert result == {
        "status": "done",
        "job": "j1",
        "reply": "Working on the ruby jhumki reel, 2 of 3 scenes done.",
    }
    lines = engine.parts.activity.lines()
    assert any("📞 ask_team(" in line for line in lines)
    assert any("📥 ask_team (" in line for line in lines)


def test_a_slow_job_answers_still_running_then_passes_the_reply_on() -> None:
    api = FakeApi()
    api.job_states = ["in_progress"] * 3 + ["completed"]
    connector = FakeConnector(reply=ask_reply)
    engine, connector, _api, _view, _speaker = make(api=api, connector=connector)
    engine.parts.tools.clock = Clock(sleep=lambda _s: __import__("time").sleep(0.1))

    async def script() -> None:
        engine.talk("chief")
        await until(
            lambda: (
                any(t.startswith("(Tool update") for t in connector.sessions[0].texts)
                if connector.sessions
                else False
            )
        )

    asyncio.run(running(engine, script))
    _call, first = connector.sessions[0].results[0]
    assert first["status"] == "unverified"
    assert first["state"] == "still running"
    update = next(t for t in connector.sessions[0].texts if t.startswith("(Tool update"))
    assert "status=done" in update
    assert "2 of 3 scenes" in update


def test_mute_ends_the_conversation_and_shows_muted() -> None:
    engine, connector, _api, view, _speaker = make()

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        engine.mute(True)
        await until(lambda: any("Idle" in line for line in engine.parts.activity.lines()))

    asyncio.run(running(engine, script))
    assert view.states[-1][0] is State.MUTED
    engine.feed(b"\x00\x00")  # muted: dropped before it reaches the queue


def test_the_echo_gate() -> None:
    gate = EchoGate(tail_s=0.25, latency_s=0.2, barge_in=False, barge_threshold=2500)
    assert gate.total_tail_s == pytest.approx(0.45)
    assert not gate.allows(9000, playing=True, since_end_s=0)  # barge-in off
    assert not gate.allows(800, playing=False, since_end_s=0.2)  # echo tail
    assert gate.allows(3000, playing=False, since_end_s=0.2)  # real speech ends the tail
    assert gate.allows(800, playing=False, since_end_s=1.0)
    gate.barge_in = True
    assert gate.allows(9000, playing=True, since_end_s=0)
    assert not gate.allows(800, playing=True, since_end_s=0)


def test_a_direct_wake_name_opens_a_session_with_its_member(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("WARNING"):
        engine, connector, _api, view, _speaker = make(
            heard="Zed, what are you working on?",
            wake_names={"zed": "producer", "nia": "intern"},
        )
    assert engine.direct == {"zed": "producer"}
    assert any("no team member 'intern' yet" in r.getMessage() for r in caplog.records)

    async def script() -> None:
        feed(engine, UTTERANCE)
        await until(lambda: bool(connector.sessions and connector.sessions[0].texts))

    asyncio.run(running(engine, script))
    assert connector.setups[0].voice == "Leda"
    assert connector.sessions[0].texts[0] == "what are you working on?"
    assert (State.WAKE, "Zoya") in view.states


def test_voices_accept_a_member_key_not_on_the_team_yet() -> None:
    settings = VoiceAppSettings(voices={"chief": "Charon", "assistant": "Despina"})
    assert settings.voices["assistant"] == "Despina"


def test_idle_counts_only_the_owners_speech() -> None:
    engine, connector, _api, _view, _speaker = make()

    async def chatter() -> None:  # server messages keep coming; none is the owner speaking
        while True:
            session = connector.sessions[-1]
            for event in (AudioOut(b"\x01\x00"), SaidText("..."), Resumable("h"), HeardText(" ")):
                session.push(event)
            await asyncio.sleep(0.05)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        pusher = asyncio.create_task(chatter())
        try:
            await until(lambda: any("Idle" in line for line in engine.parts.activity.lines()), 3)
        finally:
            pusher.cancel()

    asyncio.run(running(engine, script))


def test_go_away_while_idle_closes_instead_of_reconnecting() -> None:
    engine, _connector, _api, _view, _speaker = make()
    talk = conversation_module.Conversation(engine, Wake("chief", ""))
    talk.last_activity -= 100
    with pytest.raises(conversation_module.Quiet):
        asyncio.run(talk.on_event(GoAway()))
    talk.last_activity = time.monotonic()
    with pytest.raises(conversation_module.Reconnect):
        asyncio.run(talk.on_event(GoAway()))


def test_a_wake_name_mid_conversation_is_answered_or_switches_member() -> None:
    engine, connector, _api, view, _speaker = make(idle_close_s=5.0)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        first = connector.sessions[0]
        first.push(HeardText(f"Hey {NAME}"))
        await until(lambda: len(first.texts) == 2)  # acknowledged in the same session
        first.push(TurnComplete())
        first.push(HeardText("Hey Mona,"))
        await until(lambda: len(connector.sessions) == 2)

    asyncio.run(running(engine, script))
    assert connector.sessions[0].texts[1] == greeting_turn()
    assert connector.setups[0].voice == "Charon"
    assert connector.setups[1].voice == "Despina"
    assert (State.WAKE, "Mona") in view.states


class SlowSpeaker(FakeSpeaker):
    def __init__(self) -> None:
        super().__init__()
        self.ready = False

    def open(self) -> None:
        time.sleep(0.3)
        self.ready = True
        super().open()


def test_the_live_connection_starts_while_the_speaker_opens() -> None:
    speaker = SlowSpeaker()
    seen: list[bool] = []

    class Watching(FakeConnector):
        @contextlib.asynccontextmanager
        async def connect(self, setup: Setup) -> AsyncIterator[FakeSession]:
            seen.append(speaker.ready)
            async with super().connect(setup) as session:
                yield session

    connector = Watching()
    engine, _connector, _api, _view, _speaker = make(connector=connector)
    engine.parts.speaker = speaker

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions and connector.sessions[0].texts))

    asyncio.run(running(engine, script))
    assert seen[0] is False  # connecting began before the speaker was open
    assert speaker.opened == speaker.closed == 1
    assert any("Output latency 50 ms" in line for line in engine.parts.activity.lines())


def test_the_output_latency_is_measured_once_per_process(monkeypatch: pytest.MonkeyPatch) -> None:
    reads: list[int] = []

    class Stream:
        def __init__(self, **_kw: Any) -> None:
            return

        @property
        def latency(self) -> float:
            reads.append(1)
            return 0.12

        def start(self) -> None:
            return

        def stop(self) -> None:
            return

        def close(self) -> None:
            return

    monkeypatch.setattr(audio, "sound_device", lambda: SimpleNamespace(RawOutputStream=Stream))
    speaker = audio.Speaker()
    for _ in range(3):
        speaker.open()
        speaker.close()
    assert len(reads) == 1
    assert speaker.latency_s == pytest.approx(0.12)
