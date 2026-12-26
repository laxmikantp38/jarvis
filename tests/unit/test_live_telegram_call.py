"""A live conversation inside a Telegram call: the call engine with a fake call line, the audio
bridge with a fake pytgcalls, the call desk's live path, "call me" routing and the PC voice
pausing. No real calls, no audio devices, no network."""

from __future__ import annotations

import asyncio
import time
from array import array
from datetime import UTC, datetime
from enum import Flag, auto
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.adapters.channel import telegram_live_call as live_call
from aos.adapters.channel.telegram_caller import TelegramCaller
from aos.adapters.channel.telegram_live_call import (
    CHUNK_BYTES,
    FRAME_BYTES,
    Bridge,
    CallAudio,
    Resampler,
)
from aos.adapters.notification.voice_delivery import CallDesk, VoiceCourier
from aos.domain.scheduling.trigger import NotificationClass
from aos.entrypoints.service.call_wiring import NO_LIVE, ON_A_CALL, RINGING_LIVE, owner_ring
from aos.ports.caller import CallOutcome, CallResult
from aos.ports.channel import OutboundMessage
from aos.voice_app import call_engine, tool_calls
from aos.voice_app import conversation as conversation_module
from aos.voice_app.call_engine import (
    CALL_STYLE,
    HUNG_UP,
    LOST,
    LOST_LINE,
    QUIET,
    TIME_LIMIT,
    CallEngine,
    CallHooks,
    goodbye_turn,
    opening_turn,
)
from aos.voice_app.engine import Parts
from aos.voice_app.live import AudioOut, Event, HeardText, SaidText, ToolCall, TurnComplete
from tests.unit.test_telegram_account_messaging import call_tool
from tests.unit.test_voice_engine import (
    PEOPLE,
    FakeApi,
    FakeConnector,
    FakeTranscriber,
    FakeView,
    MonaApi,
)

# --------------------------------------------------------------------------- fakes


class FakeCallAudio:
    """Plays for a moment after each chunk, like a real line."""

    def __init__(self) -> None:
        self.level = 0.0
        self.latency_s = 0.05
        self.played: list[bytes] = []
        self.wavs: list[bytes] = []
        self._until = 0.0

    def open(self) -> None:
        return

    def close(self) -> None:
        return

    def play(self, pcm: bytes) -> None:
        self.played.append(pcm)
        self._until = time.monotonic() + 0.05

    def clear(self) -> None:
        self._until = 0.0

    @property
    def playing(self) -> bool:
        return time.monotonic() < self._until

    def since_end_s(self) -> float:
        return time.monotonic() - self._until if self._until else 1e9

    def play_wav(self, data: bytes) -> None:
        self.wavs.append(data)


def spoken(_text: str) -> list[Event]:
    return [AudioOut(b"\x01\x00" * 480), SaidText("Yes sir."), TurnComplete()]


class Hooks:
    def __init__(self) -> None:
        self.began = 0
        self.ended: list[str] = []

    def hooks(self) -> CallHooks:
        return CallHooks(began=self._began, ended=self.ended.append)

    def _began(self) -> None:
        self.began += 1


def make_call(
    connector: FakeConnector | None = None,
    api: FakeApi | None = None,
    quiet_s: float = 0.3,
    limit_s: float = 60.0,
) -> tuple[CallEngine, FakeConnector, FakeApi, FakeCallAudio, Hooks]:
    from aos.adapters.system.settings import VoiceAppSettings
    from aos.voice_app.activity import Activity
    from aos.voice_app.tools import Clock, Tools

    connector = connector or FakeConnector(reply=spoken)
    api = api or FakeApi()
    audio, hooks = FakeCallAudio(), Hooks()
    parts = Parts(
        settings=VoiceAppSettings(),
        name="Marvis",
        owner="Owner",
        people=PEOPLE,
        transcriber=FakeTranscriber(""),
        connector=connector,
        tools=Tools(api, Clock(sleep=lambda _s: None)),  # type: ignore[arg-type]
        audio=audio,
        activity=Activity(console=False),
        view=FakeView(),
    )
    engine = CallEngine(parts, hooks.hooks(), quiet_s=quiet_s, limit_s=limit_s)
    return engine, connector, api, audio, hooks


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conversation_module, "FIRST_BACKOFF_S", 0.01)
    monkeypatch.setattr(tool_calls, "SLOW_S", 0.2)


def converse(engine: CallEngine, during: Any = None) -> str:
    async def run() -> str:
        side = asyncio.create_task(during()) if during else None
        try:
            return await asyncio.wait_for(engine.converse(), 10)
        finally:
            if side is not None:
                side.cancel()

    return asyncio.run(run())


async def until(check: Any, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting")
        await asyncio.sleep(0.02)


# --------------------------------------------------------------------------- the call engine


def test_answering_opens_with_yes_sir_and_quiet_ends_with_a_goodbye() -> None:
    engine, connector, _api, audio, hooks = make_call()
    how = converse(engine)
    chief = engine.display("chief")
    session = connector.sessions[0]
    assert session.texts[0] == opening_turn(chief)
    assert f'"Yes sir, {chief} here."' in session.texts[0]
    assert session.texts[-1] == goodbye_turn()
    assert "I'll be here if you need me, sir." in goodbye_turn()
    assert CALL_STYLE in connector.setups[0].instruction
    assert audio.played
    assert how.startswith(QUIET)
    assert hooks.began == 1 and hooks.ended == [QUIET]


def test_his_hang_up_ends_the_conversation_at_once() -> None:
    engine, connector, _api, _audio, hooks = make_call(quiet_s=60)

    async def hang_up() -> None:
        await until(lambda: bool(connector.sessions))
        engine.hang_up()

    how = converse(engine, hang_up)
    assert how.startswith(HUNG_UP)
    assert hooks.ended == [HUNG_UP]
    assert goodbye_turn() not in connector.sessions[0].texts


def test_the_hard_cap_says_goodbye_and_ends() -> None:
    engine, connector, _api, _audio, hooks = make_call(quiet_s=60, limit_s=0.4)
    how = converse(engine)
    assert how.startswith(TIME_LIMIT)
    assert connector.sessions[0].texts[-1] == goodbye_turn()
    assert hooks.ended == [TIME_LIMIT]


def remind_reply(text: str) -> list[Event]:
    if text.startswith("(He just answered"):
        return [
            HeardText("Remind me at 5 pm to call the CA"),
            ToolCall("r1", "set_reminder", {"text": "call the CA", "when": "5 pm"}),
        ]
    return spoken(text)


def test_an_instruction_on_the_call_goes_through_the_same_tools() -> None:
    api = MonaApi("Saved: call the CA at 17:00 on 2026-12-06, I will call you.")
    engine, connector, _api, _audio, _hooks = make_call(FakeConnector(reply=remind_reply), api)
    converse(engine)
    assert api.commands[0].startswith(
        "@assistant Create this reminder exactly: call the CA at 5 pm"
    )
    call, result = connector.sessions[0].results[0]
    assert call.name == "set_reminder" and result["status"] == "done"
    assert "17:00" in result["reply"]


def test_mona_switches_member_on_the_same_call() -> None:
    engine, connector, _api, _audio, _hooks = make_call(quiet_s=0.5)

    async def mona() -> None:
        await until(lambda: bool(connector.sessions))
        connector.sessions[0].push(HeardText("Mona, what's my day?"))

    converse(engine, mona)
    assert len(connector.sessions) >= 2
    assert connector.setups[0].voice == "Charon"
    assert connector.setups[1].voice == "Despina"
    assert connector.sessions[1].texts[0] == "what's my day?"


def test_a_lost_live_line_says_sorry_on_the_call_and_ends() -> None:
    api = FakeApi()
    engine, connector, _api, audio, hooks = make_call(FakeConnector(fail=5), api)
    how = converse(engine)
    assert len(connector.setups) == 2  # a call gives up sooner than the desk voice
    assert api.spoken[0][0] == LOST_LINE
    assert audio.wavs == [b"RIFF"]  # said into the call, in the service's own voice
    assert how.startswith(LOST) and hooks.ended == [LOST]


def test_the_call_cannot_approve_by_voice() -> None:
    from aos.voice_app.persona import TOOLS

    assert "cannot approve" in CALL_STYLE and '"yes" and the approval id in Telegram' in CALL_STYLE
    assert not any("approve" in t["name"] and "waiting" not in t["name"] for t in TOOLS)


def test_switched_off_while_ringing_speaks_the_refusal_and_ends() -> None:
    api = FakeApi(power="off")
    engine, connector, _api, audio, _hooks = make_call(api=api)
    how = converse(engine)
    assert connector.setups == [] and audio.wavs
    assert how.startswith(call_engine.OFF)


# --------------------------------------------------------------------------- audio and bridge


def tone(count: int, value: int = 1000) -> bytes:
    return array("h", [value] * count).tobytes()


def test_the_resamplers_keep_the_level_and_the_length() -> None:
    down, up = Resampler(48_000, 16_000), Resampler(24_000, 48_000)
    out = b"".join(down(tone(480)) for _ in range(10))
    assert len(out) == 4800 // 3 * 2
    assert set(array("h", out)) == {1000}
    doubled = b"".join(up(tone(240)) for _ in range(10))
    assert abs(len(doubled) - 4800 * 2) <= 4
    assert set(array("h", doubled)) <= {0, 1000} and array("h", doubled)[-1] == 1000


def test_call_audio_frames_out_and_chunks_in() -> None:
    audio = CallAudio()
    heard: list[bytes] = []
    audio.listen(heard.append)
    audio.play(tone(240))  # 10 ms at 24 kHz -> one 48 kHz frame
    assert audio.playing
    frame = audio.next_frame()
    assert len(frame) == FRAME_BYTES and audio.level > 0
    assert audio.next_frame() == b"\x00" * FRAME_BYTES
    assert not audio.playing
    for _ in range(7):
        audio.heard(tone(480))  # 70 ms at 48 kHz
    assert [len(c) for c in heard] == [CHUNK_BYTES]


class Status(Flag):
    DISCARDED_CALL = auto()
    INCOMING_CALL = auto()
    LEFT_CALL = DISCARDED_CALL


class Direction(Flag):
    OUTGOING = auto()
    INCOMING = auto()


class StreamFrames(SimpleNamespace):
    pass


class ChatUpdate(SimpleNamespace):
    Status = Status


TYPES = SimpleNamespace(
    StreamFrames=StreamFrames,
    ChatUpdate=ChatUpdate,
    Direction=Direction,
    Device=SimpleNamespace(MICROPHONE="mic"),
    ExternalMedia=SimpleNamespace(AUDIO="external audio"),
    MediaStream=lambda source, params: ("media", source, params),
    RecordStream=lambda audio, params: ("record", audio, params),
)
RAW = SimpleNamespace(AudioParameters=lambda rate, channels: (rate, channels))
PEER = 777


class FakeCalls:
    def __init__(self) -> None:
        self.handlers: list[Any] = []
        self.log: list[Any] = []
        self.frames: list[bytes] = []

    def add_handler(self, func: Any) -> None:
        self.handlers.append(func)

    def remove_handler(self, func: Any) -> None:
        self.handlers.remove(func)

    async def play(self, peer: int, stream: Any) -> None:
        self.log.append(("play", peer, stream))

    async def record(self, peer: int, stream: Any) -> None:
        self.log.append(("record", peer, stream))

    async def send_frame(self, peer: int, device: Any, data: bytes) -> None:
        assert peer == PEER and device == "mic"
        self.frames.append(data)

    async def leave_call(self, peer: int) -> None:
        self.log.append(("leave", peer))

    async def update(self, update: Any) -> None:
        for handler in list(self.handlers):
            await handler(None, update)


class FakeTalk:
    def __init__(self, calls: FakeCalls, audio: Any, he_hangs_up: bool) -> None:
        self.calls, self.audio, self.he_hangs_up = calls, audio, he_hangs_up
        self.heard: list[bytes] = []
        self.hung = asyncio.Event()

    def hear(self, chunk: bytes) -> None:
        self.heard.append(chunk)

    def hang_up(self) -> None:
        self.hung.set()

    async def converse(self) -> str:
        self.audio.play(tone(2400))  # 100 ms of the voice
        frames = [SimpleNamespace(frame=tone(480)) for _ in range(7)]
        await self.calls.update(
            StreamFrames(chat_id=PEER, direction=Direction.INCOMING, frames=frames)
        )
        await self.calls.update(
            StreamFrames(chat_id=5, direction=Direction.INCOMING, frames=frames)
        )
        await asyncio.sleep(0.15)
        if not self.he_hangs_up:
            return "quiet"
        await self.calls.update(ChatUpdate(chat_id=5, status=Status.INCOMING_CALL))
        await self.calls.update(ChatUpdate(chat_id=PEER, status=Status.DISCARDED_CALL))
        await asyncio.wait_for(self.hung.wait(), 2)
        return HUNG_UP


def bridged(he_hangs_up: bool) -> tuple[str, FakeCalls, list[FakeTalk]]:
    calls, talks = FakeCalls(), []

    def start(audio: Any) -> FakeTalk:
        talks.append(FakeTalk(calls, audio, he_hangs_up))
        return talks[-1]

    how = asyncio.run(Bridge(calls, TYPES, RAW, PEER).run(start))
    return how, calls, talks


def test_the_bridge_carries_raw_frames_both_ways_until_he_hangs_up() -> None:
    how, calls, talks = bridged(he_hangs_up=True)
    assert how == HUNG_UP
    assert ("record", PEER, ("record", True, (48_000, 1))) in calls.log
    assert ("leave", PEER) not in calls.log  # he ended it; nothing to hang up
    assert calls.frames and all(len(f) == FRAME_BYTES for f in calls.frames)
    assert any(f != b"\x00" * FRAME_BYTES for f in calls.frames)
    assert [len(c) for c in talks[0].heard] == [CHUNK_BYTES]  # the other chat's frames ignored
    assert calls.handlers == []


def test_the_bridge_hangs_up_when_the_conversation_ends() -> None:
    how, calls, _talks = bridged(he_hangs_up=False)
    assert how == "quiet" and calls.log[-1] == ("leave", PEER)


def test_a_live_call_rings_with_raw_audio_and_reports_how_it_ended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live_call, "FRAME_S", 0.01)
    calls = FakeCalls()

    class Client:
        def __init__(self, *_a: Any, **_kw: Any) -> None: ...

        async def start(self) -> None: ...

        async def stop(self) -> None: ...

        async def get_users(self, target: str) -> Any:
            assert target == "owner"
            return SimpleNamespace(id=PEER)

    class PyTgCalls(FakeCalls):
        def __new__(cls, _client: Any) -> Any:
            return calls

    calls.start = lambda: asyncio.sleep(0)  # type: ignore[attr-defined]
    modules = {
        "pyrogram": SimpleNamespace(Client=Client),
        "pytgcalls": SimpleNamespace(PyTgCalls=PyTgCalls),
        "pytgcalls.types": TYPES,
        "pytgcalls.types.raw": RAW,
    }
    caller = TelegramCaller(1, "h", "s", "@owner", library=modules.__getitem__)
    result = caller.talk(lambda audio: FakeTalk(calls, audio, False), ring_seconds=30)
    assert result == CallResult(CallOutcome.ANSWERED, "live: quiet")
    assert calls.log[0] == ("play", PEER, ("media", "external audio", (48_000, 1)))


# --------------------------------------------------------------------------- desk and routing


class LiveCaller:
    def __init__(self, result: CallResult) -> None:
        self.result = result
        self.talks = 0

    def call(self, _audio: Path, *, ring_seconds: int) -> CallResult:
        raise AssertionError("a live call never plays a file")

    def talk(self, _start: Any, *, ring_seconds: int) -> CallResult:
        self.talks += 1
        return self.result


def desk(caller: Any) -> tuple[CallDesk, list[tuple[str, dict[str, Any]]]]:
    logged: list[tuple[str, dict[str, Any]]] = []

    def announce(kind: str, data: dict[str, Any]) -> None:
        logged.append((kind, data))

    courier = VoiceCourier(lambda _w, _s: Path("x.ogg"), announce, run=lambda w: w())
    noon = datetime(2026, 12, 6, 12, tzinfo=UTC)
    return CallDesk(
        lambda: caller, courier, lambda: noon, announce=announce, run=lambda w: w()
    ), logged


MESSAGE = OutboundMessage("k", "You asked for a call", "status", NotificationClass.CRITICAL)


def test_the_desk_holds_one_live_call_and_logs_it_as_live() -> None:
    caller = LiveCaller(CallResult(CallOutcome.ANSWERED, "live: he hung up after 2 min"))
    calls, logged = desk(caller)
    results: list[CallResult | None] = []
    calls.talk_once(MESSAGE, [], lambda: "", lambda _a: None, results.append)  # type: ignore[arg-type, return-value]
    assert caller.talks == 1 and results[0] is not None
    kind, data = logged[-1]
    assert kind == "notify.call" and data["mode"] == "live" and "2 min" in data["reason"]
    with calls._line:  # a call is on: a second live call does not ring
        assert calls.on_a_call
        calls.talk_once(MESSAGE, [], lambda: "", lambda _a: None)  # type: ignore[arg-type, return-value]
    assert caller.talks == 1 and logged[-1][1]["reason"] == "a call is already on"


def test_the_desk_refuses_a_live_call_when_switched_off() -> None:
    caller = LiveCaller(CallResult(CallOutcome.ANSWERED))
    calls, logged = desk(caller)
    calls.talk_once(MESSAGE, [], lambda: "switched off", lambda _a: None)  # type: ignore[arg-type, return-value]
    assert caller.talks == 0 and logged[0][1]["outcome"] == "not placed"


class FakeNotifier:
    def __init__(self, busy: bool = False) -> None:
        self.busy = busy
        self.talked: list[Any] = []
        self.called: list[str] = []

    def blocked_now(self, _request: Any) -> str:
        return ""

    def on_a_call(self) -> bool:
        return self.busy

    def call_refusal(self) -> str:
        return ""

    def talk_now(self, _request: Any, _words: str, start: Any, _done: Any) -> bool:
        self.talked.append(start)
        return True

    def call_now(self, _request: Any, words: str, _done: Any) -> bool:
        self.called.append(words)
        return True


def clock() -> datetime:
    return datetime(2026, 12, 6, 12, tzinfo=UTC)


def test_call_me_is_live_by_default_and_says_a_message_only_when_given_one() -> None:
    rang: list[tuple[str, str]] = []
    lives: list[bool] = []
    tool = call_tool(rang, [], lives)
    assert tool.invoke({}).outputs["mode"] == "live"
    assert tool.invoke({"message": "Sir, gym at six."}).outputs["mode"] == "message"
    assert tool.invoke({"live": "false"}).outputs["mode"] == "message"
    assert lives == [True, False, False]


def test_owner_ring_starts_a_live_talk_or_falls_back_to_the_message() -> None:
    def start(_audio: Any) -> Any:
        return None

    notifier = FakeNotifier()
    ring = owner_ring(notifier, clock, lambda: start)  # type: ignore[arg-type]
    assert ring("status", "chief", live=True) == (True, RINGING_LIVE)
    assert notifier.talked == [start]
    no_key = FakeNotifier()
    assert owner_ring(no_key, clock, lambda: None)("status", "chief", live=True) == (True, NO_LIVE)  # type: ignore[arg-type]
    assert no_key.called == ["status"]
    busy = FakeNotifier(busy=True)
    assert owner_ring(busy, clock, lambda: start)("s", "chief", live=True) == (False, ON_A_CALL)  # type: ignore[arg-type]
    assert busy.talked == busy.called == []


def test_the_pc_voice_is_held_on_a_call_and_resumes_after() -> None:
    from aos.entrypoints.service.voice_wiring import VoiceLive
    from tests.unit.test_voice_live_service import Builder, settings

    published: list[dict[str, Any]] = []
    builder = Builder()
    live = VoiceLive()
    live.start(settings(), published.append, lambda: "on", builder)
    try:
        live.hold_for_call()
        state = live.snapshot()
        assert state["state"] == "muted" and state["text"] == "On a call"
        assert not builder.apps[0].mic.is_open
        assert live.set_muted(False)["text"] == "On a call"  # stays held during the call
        live.release_after_call()
        assert live.snapshot()["state"] == "listening"
        assert builder.apps[-1].mic.is_open
    finally:
        live.stop()
