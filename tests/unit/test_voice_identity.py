"""The speaker check inside the real conversation loop, and what the guard keeps out of it."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.adapters.system.settings import Settings
from aos.app.identity.listening import PhraseTap
from aos.app.identity.talk import REFUSED, TalkIdentity
from aos.app.team.companion import Companion
from aos.domain.identity.people import Role
from aos.domain.team.companion import Mode
from aos.domain.team.members import ASSISTANT
from aos.entrypoints.service import identity_wiring
from aos.entrypoints.service.voice_wiring import _real_builder
from aos.voice_app import computer_tools, wiring
from aos.voice_app.activity import Activity
from aos.voice_app.live import HeardText, ToolCall
from aos.voice_app.manner import speaker_moved
from aos.voice_app.view import StateView
from aos.voice_app.wake import Wake
from aos.voice_app.wiring import heard_by
from tests.unit.identity_support import RAVI, STRANGER, engine_in, person, speech
from tests.unit.test_voice_engine import NAME, FakeApi, FakeConnector, feed, make, running, until


class StopApi(FakeApi):
    """Also takes the computer tools and the switch."""

    def __init__(self) -> None:
        super().__init__()
        self.posts: list[str] = []
        self.offs = 0

    def post(self, path: str, _body: dict[str, Any], _timeout: float = 0) -> dict[str, Any]:
        self.posts.append(path)
        return {"status": "done", "evidence": "playing"}

    def power_off(self) -> None:
        self.offs += 1


def talking(tmp_path: Path, guard: bool, stranger: bool = False) -> tuple[Any, Any, Any]:
    engine, connector, _api, _view, _speaker = make(api=StopApi(), idle_close_s=5.0)
    people: Any = engine_in(tmp_path)
    people.store.change(lambda p: p.put(person()))
    people.voice.vector = STRANGER if stranger else people.voice.vector
    check = TalkIdentity(people, guard, start=lambda work: work())
    check.moved = lambda: speaker_moved(engine)
    engine.parts.identity, engine.parts.speaker_is_owner = check, check.may_be_owner
    engine.parts.memory.add_turn("chief", "owner", "the secret plan is mangoes")
    engine.parts.memory.keep_handle("desk:chief", "old-session")
    engine.hold("Zoya finished the private report")
    return engine, connector, people


def talk(engine: Any, connector: FakeConnector) -> tuple[Any, dict[str, Any]]:
    """A talk with four seconds of speech, then a team request. (setup, the tool's answer)"""

    async def script() -> None:
        engine._post(Wake("chief", "hello"))
        await until(lambda: bool(connector.sessions and connector.sessions[0].texts))
        session = connector.sessions[0]
        feed(engine, speech(4))
        await until(lambda: any("Speaker check" in t for t in session.texts))
        session.push(ToolCall("t1", "team_status", {}))
        await until(lambda: bool(session.results))

    asyncio.run(running(engine, script))
    return connector.setups[0], connector.sessions[0].results[0][1]


def test_the_note_reaches_the_member_and_nothing_else_changes(tmp_path: Path) -> None:
    engine, connector, _people = talking(tmp_path, guard=False, stranger=True)
    setup, answer = talk(engine, connector)
    texts = connector.sessions[0].texts
    assert sum("unknown speaker" in t for t in texts) == 1
    assert setup.handle == "old-session" and "private report" in texts[0]
    assert "Zoya" in str(answer)


def test_the_guard_keeps_private_things_from_a_stranger(tmp_path: Path) -> None:
    engine, connector, _people = talking(tmp_path, guard=True, stranger=True)
    setup, answer = talk(engine, connector)
    assert "mangoes" not in setup.instruction and setup.handle == ""
    assert not any("private report" in t for t in connector.sessions[0].texts)
    assert answer["status"] == "failed" and "Zoya" not in str(answer)
    assert engine.held  # still waiting for him


def test_the_guard_opens_the_tools_for_the_owner_only_after_the_check(tmp_path: Path) -> None:
    engine, connector, _people = talking(tmp_path, guard=True)
    setup, answer = talk(engine, connector)
    assert "mangoes" not in setup.instruction  # not known yet when the talk began
    assert "Zoya" in str(answer)
    assert engine.parts.identity.speaker is None  # the talk is over


def test_an_enrolment_phrase_never_reaches_the_voice(tmp_path: Path) -> None:
    engine, _connector, people = talking(tmp_path, guard=False)
    tap = PhraseTap(lambda: "")
    engine.parts.identity = TalkIdentity(people, tap=tap)
    fed: list[bytes] = []
    engine.feed = fed.append
    on_chunk = heard_by(engine)
    on_chunk(b"\x01\x00")
    tap.recording = True
    on_chunk(b"\x02\x00")
    engine.parts.identity = None
    on_chunk(b"\x03\x00")
    assert fed == [b"\x01\x00", b"\x03\x00"]


# --- her manner follows the speaker -------------------------------------------------------------


def with_her(engine: Any, connector: Any, then: Callable[[Any], Coroutine[Any, Any, None]]) -> None:
    async def script() -> None:
        engine._post(Wake(ASSISTANT, "hello"))
        await until(lambda: bool(connector.sessions and connector.sessions[0].texts))
        await then(connector.sessions[0])

    asyncio.run(running(engine, script))


def test_a_stranger_makes_her_professional_with_his_own_words_only(tmp_path: Path) -> None:
    engine, connector, _people = talking(tmp_path, guard=False, stranger=True)

    async def then(session: Any) -> None:
        assert "Your manner right now: Companion" in connector.setups[0].instruction
        before = len(session.texts)
        feed(engine, speech(4))
        await until(lambda: bool(engine.current.mode_note))  # it waits for his next words
        feed(engine, speech(1))
        await until(lambda: any("From now on" in t for t in session.texts))
        note = next(t for t in session.texts if "From now on" in t)
        assert "'sir'" in note and "do not reply" in note.lower()
        assert len(session.texts) <= before + 2
        assert not engine.current.mode_note
        assert engine.current.spoken_as is Mode.PROFESSIONAL

    with_her(engine, connector, then)


def test_a_quiet_room_gets_no_note_until_somebody_speaks_or_a_tool_answers(tmp_path: Path) -> None:
    engine, connector, _people = talking(tmp_path, guard=False)

    async def then(session: Any) -> None:
        talk = engine.current
        await until(lambda: not talk.generating)
        talk.mode_note = "(a waiting note)"
        texts = len(session.texts)
        waiting = talk.waiting_since
        await talk._forward(session, bytes(2048))
        assert len(session.texts) == texts and talk.mode_note
        session.push(ToolCall("t1", "team_status", {}))
        await until(lambda: bool(session.results))
        assert session.results[0][1]["aside"] == "(a waiting note)"
        assert len(session.texts) == texts and talk.waiting_since == waiting

    with_her(engine, connector, then)


@pytest.mark.parametrize("why", ["nobody", "guard_and_nobody", "no_owner", "short", "failed", "me"])
def test_not_checked_is_not_unknown(tmp_path: Path, why: str) -> None:
    people: Any = engine_in(tmp_path)
    people.voice.vector = STRANGER
    if why == "no_owner":
        people.store.change(lambda p: p.put(person("Ravi", RAVI, Role.TEAM)))
    elif why not in ("nobody", "guard_and_nobody"):
        people.store.change(lambda p: p.put(person()))
    if why == "me":
        people.voice.vector = person().voice.vector  # type: ignore[union-attr]
    if why == "failed":
        people.voice.before = lambda: (_ for _ in ()).throw(OSError("no model"))
    check = TalkIdentity(people, why == "guard_and_nobody", start=lambda work: work())
    moves: list[bool] = []
    check.moved = lambda: moves.append(True)
    check.opened()
    check.heard(speech(1 if why == "short" else 4))
    assert check.may_be_owner() and not moves


def test_a_failed_check_after_a_stranger_does_not_bring_the_companion_back(tmp_path: Path) -> None:
    now = [100.0]
    people: Any = engine_in(tmp_path)
    people.store.change(lambda p: p.put(person()).put(person("Ravi", RAVI, Role.TEAM)))
    people.voice.vector = RAVI
    check = TalkIdentity(people, clock=lambda: now[0], start=lambda work: work())
    moves: list[bool] = []
    check.moved = lambda: moves.append(check.may_be_owner())
    check.opened()
    check.heard(speech(4))
    assert moves == [False]  # recognised, but not him
    people.voice.before = lambda: (_ for _ in ()).throw(OSError("no model"))
    now[0] += 60
    check.heard(speech(4))
    assert not check.may_be_owner() and moves == [False]
    check.closed()
    assert check.may_be_owner()


# --- the computer tools and the emergency stop --------------------------------------------------


@pytest.mark.parametrize("name", sorted(computer_tools.NAMES))
def test_the_guard_covers_every_computer_tool(tmp_path: Path, name: str) -> None:
    engine, connector, _people = talking(tmp_path, guard=True, stranger=True)

    async def then(session: Any) -> None:
        session.push(ToolCall("t1", name, {"query": "x", "action": "close", "app": "x"}))
        await until(lambda: bool(session.results))
        assert session.results[0][1]["reason"] == REFUSED

    with_her(engine, connector, then)
    assert "/api/computer/act" not in engine.parts.tools.api.posts


def test_a_late_result_is_kept_for_him_when_somebody_else_is_speaking(tmp_path: Path) -> None:
    engine, connector, _people = talking(tmp_path, guard=True, stranger=True)
    engine.held.clear()

    async def then(session: Any) -> None:
        assert not await engine.current.tools._deliver("(Tool update: the private file.)")
        assert not any("private file" in t for t in session.texts)

    with_her(engine, connector, then)
    assert engine.held == [("(Tool update: the private file.)", "")]


@pytest.mark.parametrize("when", ["wake", "in_talk", "do_not_disturb"])
def test_anyone_can_stop_everything_by_voice_with_the_guard_on(tmp_path: Path, when: str) -> None:
    engine, connector, _people = talking(tmp_path, guard=True, stranger=True)
    api = engine.parts.tools.api

    async def script() -> None:
        if when == "wake":
            engine._post(Wake("chief", f"{NAME}, emergency stop"))
        elif when == "in_talk":
            engine._post(Wake("chief", "hello"))
            await until(lambda: bool(connector.sessions and connector.sessions[0].texts))
            feed(engine, speech(4))
            await until(lambda: engine.parts.identity.speaker is not None)
            connector.sessions[0].push(HeardText("emergency stop"))
        else:
            engine.parts.transcriber.heard = f"{NAME} emergency stop"
            await engine.resume_of(b"")
        await until(lambda: api.offs == 1)

    asyncio.run(running(engine, script))
    assert api.offs == 1 and "/api/computer/stop" in api.posts


def test_the_service_builds_the_voice_with_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Secrets:
        def get(self, _name: str) -> str:
            return "k"

    check = TalkIdentity(engine_in(tmp_path))
    monkeypatch.setattr(wiring, "KeyringSecretStore", Secrets)
    monkeypatch.setattr(wiring, "state_dir", lambda _env: tmp_path)
    monkeypatch.setattr(wiring, "gate_of", lambda *_a: None)
    monkeypatch.setattr(wiring.Companion, "of", lambda _env: Companion())
    monkeypatch.setattr(
        identity_wiring, "identity_for", lambda _settings: SimpleNamespace(talk=check)
    )
    moved: list[Any] = []
    monkeypatch.setattr(wiring, "speaker_moved", moved.append)
    view = StateView(lambda _state: None, NAME)
    try:
        app = _real_builder()(Settings(), Activity(console=False), view)
        assert app.engine is not None and app.engine.parts.identity is check
        assert app.engine.parts.speaker_is_owner()
        check.moved()
        assert moved == [app.engine]
    finally:
        view.close()
