"""The computer tools inside a talk: declared, run, the volume ducked, the emergency order."""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

import pytest

from aos.voice_app import emergency
from aos.voice_app.computer_tools import NAMES
from aos.voice_app.conversation import Conversation
from aos.voice_app.live import ToolCall
from aos.voice_app.persona import TOOLS, VOICE_STYLE
from aos.voice_app.wake import Wake
from tests.unit.test_voice_engine import FakeApi, make, running, until


class ComputerApi(FakeApi):
    def __init__(self) -> None:
        super().__init__()
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.release = threading.Event()
        self.hang = ""

    def post(self, path: str, body: dict[str, Any], _timeout: float = 0.0) -> dict[str, Any]:
        self.posts.append((path, body))
        if path == self.hang:
            self.release.wait(2.0)
        return {"status": "done", "evidence": "playing", "took_ms": 100}

    def power_off(self) -> None:
        self.posts.append(("power_off", {}))


def test_the_computer_tools_are_declared_and_explained() -> None:
    assert {t["name"] for t in TOOLS} >= NAMES
    assert "call\n  the computer tool yourself" in VOICE_STYLE


def test_a_computer_call_runs_and_the_volume_is_turned_down_for_the_talk() -> None:
    async def scenario() -> None:
        api = ComputerApi()
        engine, connector, *_rest = make(api=api)

        async def script() -> None:
            engine.talk("chief")
            await until(lambda: len(connector.sessions) == 1)
            session = connector.sessions[0]
            session.push(ToolCall("1", "play_media", {"query": "arijit songs"}))
            await until(lambda: bool(session.results))
            assert session.results[0][1]["status"] == "done"

        await running(engine, script)
        paths = [p for p, _ in api.posts]
        assert paths == ["/api/computer/duck", "/api/computer/act", "/api/computer/duck"]
        assert [b["on"] for p, b in api.posts if p.endswith("duck")] == [True, False]
        assert engine.parts.memory.last_action()["target"] == "arijit songs"

    asyncio.run(scenario())


def test_the_volume_comes_back_when_the_talk_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(_self: Conversation) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(Conversation, "converse", broken)

    async def scenario() -> None:
        api = ComputerApi()
        engine, *_rest, speaker = make(api=api)
        with pytest.raises(RuntimeError, match="boom"):
            await Conversation(engine, Wake("chief", "")).run()
        assert [b["on"] for _p, b in api.posts] == [True, False]
        assert speaker is engine.parts.audio

    asyncio.run(scenario())


def test_a_failing_duck_does_not_break_the_talk() -> None:
    async def scenario() -> None:
        engine, connector, *_rest = make()  # this api has no `post` at all

        async def script() -> None:
            engine.talk("chief")
            await until(lambda: len(connector.sessions) == 1)

        await running(engine, script)

    asyncio.run(scenario())


@pytest.mark.parametrize("hang", ["", "/api/computer/stop"])
def test_an_emergency_stop_stops_the_computer_then_switches_off_even_if_it_hangs(
    hang: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(emergency, "COMPUTER_STOP_S", 0.1)

    async def scenario() -> None:
        api = ComputerApi()
        api.hang = hang
        engine, *_rest = make(api=api)
        began = time.monotonic()
        await Conversation(engine, Wake("chief", "")).emergency()
        took = time.monotonic() - began
        api.release.set()
        assert [p for p, _ in api.posts] == ["/api/computer/stop", "power_off"]
        assert took < 1.0

    asyncio.run(scenario())
