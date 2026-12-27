"""The voice app's state machine with fake audio, a fake live session and a fake service."""

from __future__ import annotations

import asyncio
import contextlib
import math
import time
from array import array
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from aos.adapters.system.settings import VoiceAppSettings
from aos.common.timeutil import utc_now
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
from aos.voice_app.memory import VoiceMemory
from aos.voice_app.persona import TOOLS, VOICE_STYLE, greeting_turn
from aos.voice_app.standby import Quiet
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

    def play_wav(self, _data: bytes) -> None:
        return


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
        self.pictures: list[bytes] = []
        self.results: list[tuple[ToolCall, dict[str, Any]]] = []
        self.inbox: asyncio.Queue[Event | BaseException] = asyncio.Queue()

    async def send_audio(self, pcm: bytes) -> None:
        self.audio.append(pcm)

    async def send_picture(self, jpeg: bytes) -> None:
        self.pictures.append(jpeg)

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
        **{
            **VoiceAppSettings().model_dump(),
            "idle_close_s": 0.4,
            "wake_engine": "cloud",
            **overrides,
        }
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
        audio=speaker,
        activity=Activity(console=False),
        view=view,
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


class MonaApi(FakeApi):
    """The direct save does not understand the wording, so the assistant is asked."""

    def remind(self, _text: str, _when: str, _call: bool) -> dict[str, Any]:
        return {"ok": False, "understood": False}

    def __init__(self, reply: str) -> None:
        super().__init__()
        self.reply = reply

    def reply_to(self, _member: str, _job_id: str) -> str:
        return self.reply


def wake_reply(text: str) -> list[Event]:
    if text.startswith("(Tool update"):
        return [SaidText("Done now."), TurnComplete()]
    return [
        HeardText("Wake me up at 6:30 in the morning"),
        ToolCall("r1", "set_reminder", {"text": "wake me up", "when": "6:30 am"}),
    ]


def reminder_turn(reply: str) -> tuple[MonaApi, dict[str, Any]]:
    api = MonaApi(reply)
    connector = FakeConnector(reply=wake_reply)
    engine, connector, _api, _view, _speaker = make(api=api, connector=connector)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions and connector.sessions[0].results))

    asyncio.run(running(engine, script))
    call, result = connector.sessions[0].results[0]
    assert call.name == "set_reminder"
    return api, result


def test_wake_me_up_is_a_set_reminder_call_to_the_assistant() -> None:
    api, result = reminder_turn("Saved: wake me up at 06:30 on 2026-12-06, I will call you.")
    assert len(api.commands) == 1
    command = api.commands[0]
    assert command.startswith("@assistant Create this reminder exactly: wake me up at 6:30 am")
    assert "routine.add" in command
    assert "deliver=call" in command
    assert result["status"] == "done"
    assert "06:30" in result["reply"]


def test_a_reply_that_confirms_nothing_is_not_reported_as_set() -> None:
    _api, result = reminder_turn("Noted, sir.")
    assert result["status"] == "unverified"
    assert "do not say it is set" in result["note"]
    _api, asked = reminder_turn("6:30 has already passed today. Do you mean tomorrow?")
    assert asked["status"] == "unverified"


class DirectApi(MonaApi):
    def __init__(self, answer: dict[str, Any]) -> None:
        super().__init__("")
        self.answer = answer

    def remind(self, _text: str, _when: str, _call: bool) -> dict[str, Any]:
        return self.answer


def direct_turn(answer: dict[str, Any]) -> tuple[DirectApi, dict[str, Any]]:
    api = DirectApi(answer)
    engine, connector, _api, _view, _speaker = make(
        api=api, connector=FakeConnector(reply=wake_reply)
    )

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions and connector.sessions[0].results))

    asyncio.run(running(engine, script))
    return api, connector.sessions[0].results[0][1]


def test_a_plain_reminder_is_saved_without_asking_the_team() -> None:
    api, result = direct_turn({"ok": True, "item": "wake me up: next Sun 6 Dec, 06:30"})
    assert not api.commands
    assert result["status"] == "done" and "06:30" in result["saved"]


def test_a_refused_reminder_says_why_and_does_not_ask_the_team() -> None:
    api, result = direct_turn({"ok": False, "understood": True, "message": "already passed"})
    assert not api.commands
    assert result == {"status": "failed", "reason": "already passed"}


def test_the_voice_must_call_a_tool_before_claiming_a_reminder() -> None:
    assert "set_reminder" in {t["name"] for t in TOOLS}
    assert 'Never say "noted", "done", "set"' in VOICE_STYLE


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
    engine.parts.audio = speaker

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


class MemoryApi(FakeApi):
    """A service that keeps the owner's memory, like the Personal workspace."""

    def __init__(self) -> None:
        super().__init__()
        self.saved: list[tuple[str, str, str]] = []

    def remember(self, workspace: str, text: str, kind: str) -> str:
        self.saved.append((workspace, text, kind))
        return "Remembered."

    def memories(self, workspace: str, query: str = "", limit: int = 10) -> list[dict[str, Any]]:
        return [{"text": t, "created_at": "2026-12-06"} for w, t, _ in self.saved if w == workspace]

    def alarms(self) -> dict[str, Any]:
        return {"alarms": []}


def test_a_new_conversation_starts_from_the_last_ones_turns_and_handle() -> None:
    engine, connector, _api, _view, _speaker = make(api=MemoryApi())

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        first = connector.sessions[0]
        first.push(Resumable("handle-1"))
        first.push(HeardText("My son's name is Ravi."))
        first.push(SaidText("Got it."))
        first.push(TurnComplete())
        await until(lambda: any("Idle" in line for line in engine.parts.activity.lines()), 3)
        engine.talk("assistant")
        await until(lambda: len(connector.sessions) == 2)

    asyncio.run(running(engine, script))
    later = connector.setups[1].instruction
    assert "My son's name is Ravi." in later
    assert "Now: " in later
    assert connector.setups[1].handle == ""  # another member: her own session
    assert engine.parts.memory.handle("desk:chief") == "handle-1"  # in memory only


def test_remember_and_recall_go_to_the_personal_memory() -> None:
    api = MemoryApi()
    engine, connector, _api, _view, _speaker = make(api=api, idle_close_s=5.0)

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        session = connector.sessions[0]
        session.push(ToolCall("c1", "remember", {"text": "He works in IST", "kind": "person"}))
        await until(lambda: len(session.results) == 1)
        session.push(ToolCall("c2", "recall", {"query": "time zone"}))
        await until(lambda: len(session.results) == 2)

    asyncio.run(running(engine, script))
    results = connector.sessions[0].results
    assert api.saved == [("personal", "He works in IST", "fact")]
    assert results[0][1]["status"] == "done"
    assert "He works in IST" in results[1][1]["entries"]


def stand_by_reply(_text: str) -> list[Event]:
    return [AudioOut(b"\x01\x00" * 480), ToolCall("q1", "stand_by", {"until": "call ends"})]


def test_stand_by_closes_the_talk_and_only_the_name_with_im_back_resumes() -> None:
    connector = FakeConnector(reply=stand_by_reply)
    engine, connector, _api, view, _speaker = make(heard=NAME, connector=connector)
    transcriber = engine.parts.transcriber

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: (State.DND, "") in view.states)
        feed(engine, UTTERANCE)  # the plain wake word: ignored
        await until(lambda: transcriber.calls == 1)  # type: ignore[attr-defined]
        await asyncio.sleep(0.1)
        assert len(connector.setups) == 1
        connector.reply = spoken_reply
        transcriber.heard = f"{NAME}, call khatam, I'm back"  # type: ignore[attr-defined]
        feed(engine, UTTERANCE)
        await until(lambda: len(connector.sessions) == 2 and bool(connector.sessions[1].texts))

    asyncio.run(running(engine, script))
    assert connector.sessions[0].results == []  # no tool result: nothing left to answer
    assert engine.quiet is None
    assert connector.sessions[1].texts[0] == f"{NAME}, call khatam, I'm back"
    lines = engine.parts.activity.lines()
    assert any("Do not disturb: wake word ignored" in line for line in lines)
    assert any("Do not disturb ended by him saying he is back" in line for line in lines)


def test_unmuting_ends_do_not_disturb_and_held_follow_ups_are_told() -> None:
    engine, connector, _api, view, _speaker = make()
    engine.quiet = Quiet.starting(None, "call ends")
    engine.parts.memory.promise("j9", "producer", "reel")

    async def script() -> None:
        await until(lambda: (State.DND, "") in view.states)
        engine.hold("(Tool update: ask_team result from Zoya: status=done. Tell him now.)", "j9")
        engine.mute(False)  # the header mic icon
        await until(lambda: bool(connector.sessions and connector.sessions[0].texts))

    asyncio.run(running(engine, script))
    assert engine.quiet is None
    assert connector.sessions[0].texts[0].startswith("(Tool update: ask_team result from Zoya")
    assert engine.parts.memory.follow_ups() == []


def test_do_not_disturb_survives_a_restart_until_it_runs_out(tmp_path: Any) -> None:
    memory = VoiceMemory(tmp_path / "voice.json")
    engine, *_ = make()
    engine.parts.memory = memory
    engine.enter_quiet(Quiet.starting(30, "call ends"))
    again = Quiet.from_dict(VoiceMemory(tmp_path / "voice.json").quiet())
    assert again is not None and again.why == "call ends" and not again.expired()
    gone = Quiet(utc_now() - timedelta(hours=2), utc_now() - timedelta(hours=1), "meeting")
    memory.keep_quiet(gone.to_dict())
    assert engine._load_quiet() is None
    assert memory.quiet() == {}


def test_speech_the_voice_does_not_answer_lets_the_talk_close() -> None:
    engine, *_ = make()
    talk = conversation_module.Conversation(engine, Wake("chief", ""))
    talk.last_activity -= 100
    asyncio.run(talk._heard("so the sprint ends on friday", time.monotonic()))
    assert not talk._idle()  # he may still be waiting for the reply
    assert talk.turn.started is not None
    talk.turn.started -= conversation_module.TURN_GRACE_S + 1
    assert talk._idle()  # nobody answered it: it was not said to the voice
    talk.turn.said.append("Okay.")
    talk._finish_turn()
    assert not talk._idle()  # answered: he was talking to it


def test_the_voice_is_told_to_stand_by_and_to_ignore_bystanders() -> None:
    assert "stand_by" in {t["name"] for t in TOOLS}
    assert "call stand_by" in VOICE_STYLE
    assert "people talking to each other" in VOICE_STYLE


class QuitApi(FakeApi):
    def __init__(self) -> None:
        super().__init__()
        self.quits = 0

    def quit(self) -> str:
        self.quits += 1
        return "Shutting down."


def quit_runner(channel: str) -> tuple[tool_calls.ToolRunner, QuitApi]:
    api = QuitApi()
    parts = SimpleNamespace(tools=Tools(api, Clock(sleep=lambda _s: None)))  # type: ignore[arg-type]
    talk = SimpleNamespace(parts=parts, channel=channel)
    return tool_calls.ToolRunner(talk), api  # type: ignore[arg-type]


def test_quit_app_stops_the_service_only_after_a_yes_and_never_on_a_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tool_calls, "QUIT_SPEECH_S", 0.0)
    desk, api = quit_runner("desk")
    unconfirmed = asyncio.run(desk.result(ToolCall("q1", "quit_app", {})))
    assert unconfirmed["status"] == "failed" and "Shut down everything, sir?" in str(unconfirmed)
    assert api.quits == 0
    done = asyncio.run(desk.result(ToolCall("q2", "quit_app", {"confirmed": True})))
    assert done["status"] == "done" and api.quits == 1

    call, api = quit_runner("call")
    refused = asyncio.run(call.result(ToolCall("q3", "quit_app", {"confirmed": True})))
    assert refused["status"] == "failed" and "use Quit in the app" in refused["reason"]
    assert api.quits == 0


def test_the_voice_asks_once_before_quitting() -> None:
    assert "quit_app" in {t["name"] for t in TOOLS}
    assert '"Shut down everything, sir?"' in VOICE_STYLE
    assert '"Shutting down, sir."' in VOICE_STYLE
    from aos.voice_app.call_engine import CALL_STYLE

    assert "never call quit_app" in CALL_STYLE
