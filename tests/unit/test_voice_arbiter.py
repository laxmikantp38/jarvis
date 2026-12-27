"""The voice among several computers: who answers, what is kept, and what never waits."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from typing import Any

import pytest

from aos.app.devices.wake import Verdict
from aos.app.devices.wake_client import WakeTurn
from aos.app.identity.talk import REFUSED
from aos.app.team import facts
from aos.domain.team.members import roster
from aos.voice_app import computer_tools, local_wake
from aos.voice_app.conversation import Conversation
from aos.voice_app.engine import Engine
from aos.voice_app.live import ToolCall
from aos.voice_app.look import State
from aos.voice_app.persona import TOOLS
from aos.voice_app.wake import Wake
from tests.unit.test_devices_wake import FakeDesk, finish
from tests.unit.test_team_facts import UNKNOWN, done, facts_of
from tests.unit.test_voice_engine import NAME, PEOPLE, UTTERANCE, feed, make, running, tone, until
from tests.unit.test_voice_identity import StopApi
from tests.unit.test_voice_local_wake import QUIET, SENTENCE, STEP, called, calls, local

WORDS = tone(0.7, 8000)


def among(engine: Engine, desk: FakeDesk) -> FakeDesk:
    engine.parts.turn = WakeTurn(lambda: desk)
    return desk


def test_alone_the_wake_path_asks_nobody() -> None:
    engine, connector, *_ = local()
    desk = among(engine, FakeDesk(says=False, shared=False))

    async def script() -> None:
        engine.feed(called(NAME.lower()))
        feed(engine, QUIET)
        await until(lambda: bool(connector.sessions))

    asyncio.run(running(engine, script))
    assert desk.sent == [] and engine.parts.turn._worker is None


def test_the_winner_keeps_what_he_said_while_it_was_asking() -> None:
    engine, connector, *_ = local(wake_sound=False)
    desk = among(engine, FakeDesk(takes=0.25))
    before, mark = tone(0.6, 3000), called(NAME.lower())

    async def script() -> None:
        feed(engine, before)
        engine.feed(mark)
        feed(engine, SENTENCE)
        await until(lambda: bool(connector.sessions))
        whole = len(before + mark + SENTENCE)
        await until(lambda: len(b"".join(connector.sessions[0].audio)) >= whole)

    asyncio.run(running(engine, script))
    finish(engine.parts.turn)
    assert b"".join(connector.sessions[0].audio).startswith(before + mark + SENTENCE[:STEP])
    assert desk.events == ["heard", "done"]
    assert desk.sent[0]["loudness"] > 0.4  # how loud it was, not the quiet after it


@pytest.mark.parametrize(
    ("said", "offs"), [(f"{NAME}, emergency stop", 1), (f"{NAME} open the browser", 0)]
)
def test_the_loser_is_silent_but_still_obeys_an_emergency_stop(said: str, offs: int) -> None:
    engine, connector, _api, view, speaker, _gate = local(heard=said)
    api: Any = StopApi()
    engine.parts.tools.api = api
    among(engine, FakeDesk(says=False))

    async def script() -> None:
        engine.feed(called(NAME.lower()))
        feed(engine, WORDS + QUIET)
        await until(lambda: calls(engine) == 1)
        await asyncio.sleep(0.1)

    asyncio.run(running(engine, script))
    assert connector.sessions == [] and speaker.played == []
    assert State.WAKE not in [state for state, _ in view.states]
    assert api.offs == offs
    assert any("Not answering" in line for line in engine.parts.activity.lines())


def test_the_loser_transcribes_neither_the_name_alone_nor_a_long_request() -> None:
    engine, connector, *_, gate = local()
    gate.refractory_s = 0.0
    desk = among(engine, FakeDesk(says=False))

    async def script() -> None:
        for sound in (QUIET, tone(5, 8000) + QUIET):
            asked = len(desk.sent)
            engine.feed(called(NAME.lower()))
            feed(engine, sound)
            await until(lambda n=asked: len(desk.sent) > n)  # type: ignore[misc]
            await until(lambda: engine.queue is not None and engine.queue.empty())

    asyncio.run(running(engine, script))
    assert calls(engine) == 0 and connector.sessions == []


def test_the_button_works_while_another_computer_answers() -> None:
    engine, connector, *_ = local()
    among(engine, FakeDesk(says=False))

    async def script() -> None:
        engine.feed(called(NAME.lower()))
        await asyncio.sleep(0.1)
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))

    asyncio.run(running(engine, script))


def test_the_cloud_gate_asks_too_but_never_about_an_emergency_stop() -> None:
    api = StopApi()
    engine, connector, *_ = make(api=api)
    desk = among(engine, FakeDesk(says=False))

    async def script() -> None:
        feed(engine, UTTERANCE)
        await until(lambda: "done" in desk.events)
        assert connector.sessions == []
        engine.parts.transcriber.heard = f"{NAME} emergency stop"  # type: ignore[attr-defined]
        feed(engine, UTTERANCE)
        await until(lambda: api.offs == 1)

    asyncio.run(running(engine, script))
    assert desk.events.count("heard") == 1


# --- the turn is always given back ---------------------------------------------------------------


def test_muted_while_asking_opens_nothing_and_gives_the_turn_back() -> None:
    engine, connector, *_ = local()
    desk = among(engine, FakeDesk(takes=0.2))

    async def script() -> None:
        engine.feed(called(NAME.lower()))
        await until(lambda: bool(desk.sent))
        engine.mute(True)
        await until(lambda: "done" in desk.events)

    asyncio.run(running(engine, script))
    assert connector.sessions == [] and engine.parts.audio.played == []  # type: ignore[attr-defined]


@pytest.mark.parametrize("end", ["mute", "emergency", "crash", "off"])
def test_the_turn_is_given_back_however_the_talk_ends(
    end: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = StopApi()
    engine, connector, *_ = make(api=api, idle_close_s=5.0)
    desk = among(engine, FakeDesk())

    async def broken(_self: Conversation) -> None:
        raise RuntimeError("boom")

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        if end == "mute":
            engine.mute(True)
        await until(lambda: "done" in desk.events)

    async def crash() -> None:
        task = asyncio.create_task(engine.main())
        await until(lambda: engine.queue is not None)
        engine.talk("chief")
        with pytest.raises(RuntimeError, match="boom"):
            await task

    async def by_voice() -> None:
        feed(engine, UTTERANCE)
        await until(lambda: "done" in desk.events)

    async def emergency() -> None:
        engine._post(Wake("chief", "emergency stop"))
        await until(lambda: "done" in desk.events and api.offs == 1)

    if end == "crash":
        monkeypatch.setattr(Conversation, "converse", broken)
        asyncio.run(crash())
    elif end == "off":  # asked, won, and then the system is switched off
        api.power_state = "off"
        asyncio.run(running(engine, by_voice))
    else:
        asyncio.run(running(engine, emergency if end == "emergency" else script))
    finish(engine.parts.turn)
    assert desk.events[-1] == "done" and desk.events.count("done") == 1


# --- "on my mac", by voice -----------------------------------------------------------------------


def test_which_computer_is_offered_only_when_there_is_another() -> None:
    assert computer_tools.offered(TOOLS, others=False) is TOOLS
    told = {t["name"]: t for t in computer_tools.offered(TOOLS, others=True)}
    for name in computer_tools.NAMES:
        assert "computer" in told[name]["parameters"]["properties"]
        assert "computer" not in told[name]["parameters"].get("required", [])
    assert "computer" not in str(told["ask_team"]["parameters"])
    assert "WHICH" not in str(TOOLS) and all(
        "computer" not in t.get("parameters", {}).get("properties", {}) for t in TOOLS
    )


class ActApi(StopApi):
    def __init__(self, status: str = "done") -> None:
        super().__init__()
        self.status, self.bodies = status, list[dict[str, Any]]()

    def post(self, path: str, body: dict[str, Any], _timeout: float = 0) -> dict[str, Any]:
        self.posts.append(path)
        if path.endswith("/act"):
            self.bodies.append(body)
        return {"status": self.status, "evidence": "Mac: opened"}


def test_a_named_computer_goes_to_the_services_own_rules() -> None:
    api: Any = ActApi("needs_approval")
    said = computer_tools.act(api, "open_app", {"app": "word", "computer": " my mac "})
    assert api.bodies == [
        {"tool": "desktop.open", "inputs": {"app": "word"}, "source": "voice-app",
         "computer": "my mac"}
    ]  # fmt: skip
    assert said["status"] == "unverified" and "spoken yes does not count" in said["note"]
    computer_tools.act(api, "open_app", {"app": "word", "computer": ""})
    assert "computer" not in api.bodies[1]
    assert computer_tools.target_of("open_app", {"app": "word", "computer": "mac"}) == "word on mac"


def test_the_identity_guard_covers_another_computer_too() -> None:
    api = ActApi()
    engine, connector, *_ = make(api=api, idle_close_s=5.0)
    among(engine, FakeDesk())

    class Guard:
        def __getattr__(self, _name: str) -> Any:
            return lambda *_: ""

        def withholds_private(self) -> bool:
            return True

        def refuses(self, tool: str) -> str:
            return REFUSED if tool in computer_tools.NAMES else ""

    engine.parts.identity = Guard()  # type: ignore[assignment]

    async def script() -> None:
        engine.talk("chief")
        await until(lambda: bool(connector.sessions))
        session = connector.sessions[0]
        session.push(ToolCall("1", "open_app", {"app": "word", "computer": "mac"}))
        await until(lambda: bool(session.results))
        assert session.results[0][1]["reason"] == REFUSED

    asyncio.run(running(engine, script))
    assert api.bodies == []


# --- the team's facts in the live instruction ----------------------------------------------------


@pytest.fixture
def _no_facts_after() -> Any:
    before = list(facts._current)
    yield
    facts._current[:] = before


@pytest.mark.usefixtures("_no_facts_after")
@pytest.mark.parametrize("guard", [False, True])
def test_every_member_is_told_the_facts_once_without_scores(guard: bool) -> None:
    facts.publish(facts_of([done("a1", "engineer", "fix the checkout page")], UNKNOWN, guard=guard))
    engine, *_ = make()
    assert [p.key for p in PEOPLE] == [m.key for m in roster(NAME)]
    for one in PEOPLE:
        told = asyncio.run(Conversation(engine, Wake(one.key, "hello")).setup()).instruction
        assert told.count(facts.MARK) == 1, one.key
        assert "unknown speaker" in told and "0.31" not in told
        assert ("fix the checkout page" in told) is not guard


@pytest.mark.usefixtures("_no_facts_after")
def test_without_a_team_the_talk_still_opens() -> None:
    facts._current.clear()
    engine, *_ = make()
    told = asyncio.run(Conversation(engine, Wake("chief", "hello")).setup()).instruction
    assert facts.MARK not in told and "PERSONA OF chief" in told


def test_the_limit_holds_on_the_real_loop() -> None:
    engine, connector, *_ = local()

    class Stuck(FakeDesk):
        def wake(self, body: Mapping[str, Any]) -> Verdict:
            if body["event"] == "heard":
                time.sleep(0.7)
            return super().wake(body)

    among(engine, Stuck())
    took: list[float] = []

    async def script() -> None:
        engine.feed(called(NAME.lower()))
        began = time.monotonic()
        await until(lambda: any("in time" in x for x in engine.parts.activity.lines()))
        took.append(time.monotonic() - began)

    asyncio.run(running(engine, script))
    assert took[0] < 0.6 and connector.sessions == []
    assert local_wake.chime() not in engine.parts.audio.played  # type: ignore[attr-defined]
