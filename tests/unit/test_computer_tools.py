"""The voice's computer tools: mapping onto the allow-list, honest results, slow calls."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from typing import Any

import pytest

from aos.app.computer.control import ALLOWED
from aos.voice_app import computer_tools
from aos.voice_app.computer_tools import COMPUTER_TOOLS, NAMES, act, request_for, target_of
from aos.voice_app.live import ToolCall
from aos.voice_app.tools import ServiceDown


@pytest.mark.parametrize(
    ("name", "args", "tool", "inputs"),
    [
        ("play_media", {"query": "songs 2011"}, "media.play", {"query": "songs 2011"}),
        ("control_media", {"action": "next"}, "media.control", {"action": "next"}),
        ("open_app", {"app": "Chrome"}, "desktop.open", {"app": "Chrome"}),
        ("window", {"action": "close"}, "desktop.window", {"app": "", "action": "close"}),
        ("browse", {"action": "open", "value": "ghumr.in"}, "browser.open", {"url": "ghumr.in"}),
        ("browse", {"action": "back"}, "browser.go", {"action": "back"}),
        ("browse", {"action": "scroll"}, "browser.scroll", {"direction": "down"}),
        (
            "browse",
            {"action": "tabs", "value": "close 2"},
            "browser.tabs",
            {"action": "close", "tab": "2"},
        ),
        ("find_file", {"query": "invoice"}, "files.find", {"query": "invoice"}),
        ("find_file", {"what": "disk"}, "files.usage", {}),
        ("computer_status", {}, "system.info", {}),
        ("computer_status", {"what": "screenshot"}, "system.screenshot", {}),
    ],
)
def test_each_voice_call_maps_to_an_allowed_tool(
    name: str, args: dict[str, Any], tool: str, inputs: dict[str, str]
) -> None:
    assert request_for(name, args) == (tool, inputs)
    assert tool in ALLOWED


def test_the_declarations_are_the_seven_short_tools() -> None:
    expected = {"play_media", "control_media", "open_app", "window", "browse", "find_file"}
    assert expected | {"computer_status"} == NAMES
    assert len(str(COMPUTER_TOOLS)) < 2500
    assert target_of("play_media", {"query": "songs"}) == "songs"


class Api:
    def __init__(self, status: str = "done", wait: float = 0.0, down: bool = False) -> None:
        self.status, self.wait, self.down = status, wait, down
        self.sent: list[tuple[str, dict[str, Any]]] = []

    def post(self, path: str, body: dict[str, Any], timeout: float | None = None) -> Any:
        if self.down:
            raise ServiceDown("off")
        self.sent.append((path, body))
        time.sleep(self.wait)
        return {"status": self.status, "evidence": "seen", "took_ms": 1200}


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("done", "done"),
        ("unverified", "unverified"),
        ("needs_approval", "unverified"),
        ("failed", "failed"),
        ("refused", "failed"),
    ],
)
def test_only_done_is_done(status: str, expected: str) -> None:
    api = Api(status)
    assert act(api, "open_app", {"app": "x"})["status"] == expected  # type: ignore[arg-type]
    assert api.sent[0][1]["source"] == "voice-app"


def test_no_service_is_a_failure() -> None:
    assert act(Api(down=True), "open_app", {"app": "x"})["status"] == "failed"  # type: ignore[arg-type]
    asyncio.run(computer_tools.duck(Api(down=True), True))  # type: ignore[arg-type]


def test_a_slow_call_says_starting_and_the_result_follows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(computer_tools, "STARTING_S", 0.05)
    delivered: list[str] = []
    acted: list[tuple[str, str, str]] = []
    tasks: list[asyncio.Task[None]] = []

    async def deliver(text: str) -> bool:
        delivered.append(text)
        return True

    runner = SimpleNamespace(
        parts=SimpleNamespace(
            tools=SimpleNamespace(api=Api(wait=0.2)),
            memory=SimpleNamespace(acted=lambda *a: acted.append(a)),
        ),
        _track=tasks.append,
        _deliver=deliver,
    )

    async def go() -> dict[str, Any]:
        first = await computer_tools.run(runner, ToolCall("1", "play_media", {"query": "songs"}))  # type: ignore[arg-type]
        await asyncio.gather(*tasks)
        return first

    first = asyncio.run(go())
    assert first["state"] == "starting" and first["status"] == "unverified"
    assert "status=done" in delivered[0]
    assert acted == [("play_media", "songs", "done")]


def test_the_spoken_emergency_stop_reaches_the_browser() -> None:
    api = Api()
    asyncio.run(computer_tools.stop(api))  # type: ignore[arg-type]
    assert api.sent == [("/api/computer/stop", {})]
