"""The quick computer commands over the real registry and executor with fake tools: the
allow-list, switches, approval, "it", the chat path, the API, the emergency stop and timing."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.computer.commands import ComputerCommands
from aos.app.computer.control import ALLOWED, ComputerControl, Switch
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import Channel
from aos.domain.execution.permission import Level
from aos.entrypoints.api.computer_api import register_computer_api
from aos.ports.channel import InboundMessage
from aos.ports.execution import ToolResult
from tests.unit.test_approvals_api import Approvals

NOW = datetime(2026, 12, 27, 10, 0, tzinfo=UTC)


class Log:
    def __init__(self) -> None:
        self.rows: list[Action] = []

    def append(self, action: Action) -> None:
        self.rows.append(action)

    def recent(self, limit: int = 50) -> list[Action]:
        return self.rows[::-1][:limit]

    def completed_fingerprints(self) -> set[str]:
        return {a.fingerprint for a in self.rows if a.result is Result.SUCCEEDED}


@dataclass
class Fake:
    name: str
    result: ToolResult = field(
        default_factory=lambda: ToolResult(ok=True, outputs={"status": "done"}, landed=("ok",))
    )
    calls: list[dict[str, str]] = field(default_factory=list)

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        self.calls.append(dict(inputs))
        return self.result


class Player(Fake):
    """media.control: a player with a volume."""

    volume = 80

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        self.calls.append(dict(inputs))
        if inputs["action"] == "volume" and inputs.get("value", "").isdigit():
            self.volume = int(inputs["value"])
        outputs = {"status": "done", "playing": "yes", "volume": str(self.volume), "muted": "no"}
        return ToolResult(ok=True, outputs=outputs, landed=(inputs["action"],))


def world(tmp_path: Path, **extra: Any) -> SimpleNamespace:
    tools: dict[str, Any] = {name: Fake(name) for name in ALLOWED}
    tools["media.control"] = Player("media.control")
    refused = ("desktop.type", "desktop.click", "browser.fill", "browser.click", "system.kill",
               "system.power", "system.powershell", "files.delete")  # fmt: skip
    tools.update({name: Fake(name) for name in refused})
    registry = build_registry()
    executor = Executor(registry, tools, Approvals(), Log(), lambda: NOW)
    held: list[str] = []
    control = ComputerControl(
        executor=executor,
        switch=Switch(tmp_path / "computer.json"),
        held=lambda: held[0] if held else None,
        **extra,
    )
    executor.decisions.append(lambda r, granted: control.decided(r, granted=granted))
    return SimpleNamespace(control=control, tools=tools, executor=executor, held=held)


@pytest.mark.parametrize(
    "tool",
    ["desktop.type", "desktop.click", "browser.fill", "browser.click", "system.kill",
     "system.power", "system.powershell", "files.delete", "marketing.publish", "no.such"],
)  # fmt: skip
def test_tools_off_the_list_are_refused_and_recorded(tmp_path: Path, tool: str) -> None:
    w = world(tmp_path)
    done = w.control.act(tool, {})
    assert done.status == "refused" and done.stage == "not_allowed"
    assert all(not t.calls for t in w.tools.values())
    assert w.executor.actions.rows[-1].result is Result.REFUSED


def test_nothing_on_the_list_is_high_risk_or_needs_approval_as_shipped() -> None:
    registry = build_registry()
    assert all(registry.get(name).level < Level.APPROVAL for name in ALLOWED)


def test_unknown_inputs_are_refused(tmp_path: Path) -> None:
    w = world(tmp_path)
    assert w.control.act("desktop.open", {"app": "x", "text": "rm"}).stage == "inputs"
    assert not w.tools["desktop.open"].calls


def test_switched_off_and_standby_refuse_acting_but_not_reading(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.held.append("this computer is on standby")
    assert w.control.act("desktop.open", {"app": "chrome"}).evidence.endswith("standby")
    assert w.control.act("files.find", {"query": "a"}).status == "done"
    assert not w.tools["desktop.open"].calls


def test_the_switch_refuses_everything_and_survives_a_restart(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.control.switch.set(False)
    for tool in ALLOWED:
        assert w.control.act(tool, {}).status == "refused"
    assert all(not t.calls for t in w.tools.values())
    assert Switch(tmp_path / "computer.json").on is False
    assert Switch(None, default=False).on is False


def test_an_l2_call_asks_and_runs_only_after_a_real_approval(tmp_path: Path) -> None:
    asked: list[str] = []
    told: list[str] = []
    w = world(tmp_path, tell=told.append)
    w.control.ask_owner = lambda request: asked.append(request.id)
    w.executor.registry.set_level("desktop.open", Level.APPROVAL)
    done = w.control.act("desktop.open", {"app": "chrome"})
    assert done.status == "needs_approval" and asked == [done.approval_id]
    assert not w.tools["desktop.open"].calls
    chat = ComputerCommands(w.control)
    assert chat.take(message("yes")) is None  # a yes is never a command here
    assert not w.tools["desktop.open"].calls
    w.executor.decide(done.approval_id, granted=True, via=Channel.LOCAL_UI)
    for _ in range(200):
        if told:
            break
        time.sleep(0.01)
    assert w.tools["desktop.open"].calls == [{"app": "chrome"}]


def test_a_refused_approval_runs_nothing(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.executor.registry.set_level("desktop.open", Level.APPROVAL)
    done = w.control.act("desktop.open", {"app": "chrome"})
    w.executor.decide(done.approval_id, granted=False, via=Channel.LOCAL_UI)
    time.sleep(0.05)
    assert not w.tools["desktop.open"].calls


def test_only_a_read_back_result_is_done(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.tools["media.play"].result = ToolResult(
        ok=True, outputs={"status": "unverified", "note": "not moving"}
    )
    assert w.control.act("media.play", {"query": "x"}).status == "unverified"
    w.tools["media.play"].result = ToolResult(ok=False, error="no video", stage="no_player")
    done = w.control.act("media.play", {"query": "x"})
    assert (done.status, done.evidence) == ("failed", "no video")
    w.tools["desktop.open"].result = ToolResult(
        ok=True, outputs={"status": "ambiguous", "matches": "A, B"}
    )
    assert w.control.act("desktop.open", {"app": "x"}).status == "unverified"


def message(text: str, channel: str = "telegram", **extra: Any) -> InboundMessage:
    return InboundMessage(channel, "1", "owner", text, NOW, **extra)


def test_play_pause_another_close_hit_the_right_target(tmp_path: Path) -> None:
    w = world(tmp_path)
    chat = ComputerCommands(w.control)
    for said in ("play bollywood songs from 2011", "pause", "another one", "play romantic songs"):
        assert chat.take(message(said)), said
    assert chat.take(message("next"))  # media was last, so this is the next song
    assert chat.take(message("close it"))
    assert [c["action"] for c in w.tools["media.control"].calls] == ["pause", "next", "next"]
    assert len(w.tools["browser.close"].calls) == 1
    assert not w.tools["desktop.window"].calls
    assert chat.take(message("close it")) is None  # nothing left to point at
    chat.take(message("open notepad"))
    chat.take(message("close it"))
    assert w.tools["desktop.window"].calls == [{"app": "notepad", "action": "close"}]


@pytest.mark.parametrize(
    "extra",
    [
        {"secondhand": True},
        {"reply_to_text": "open chrome"},
        {"member": "engineer"},
        {"channel": "whatsapp"},
    ],
)
def test_forwarded_quoted_group_and_member_words_are_never_commands(
    tmp_path: Path, extra: dict[str, Any]
) -> None:
    w = world(tmp_path)
    assert ComputerCommands(w.control).take(message("open chrome", **extra)) is None
    assert not w.tools["desktop.open"].calls


def test_an_app_that_is_not_there_goes_to_the_team(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.tools["desktop.open"].result = ToolResult(ok=False, error="none", stage="not_found")
    assert ComputerCommands(w.control).take(message("open sesame")) is None


def test_telegram_is_answered_with_the_evidence_line(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.tools["desktop.open"].result = ToolResult(
        ok=True, outputs={"status": "done"}, landed=("opened Chrome; its window is up",)
    )
    said = ComputerCommands(w.control).take(message("open chrome"))
    assert said is not None and said.startswith("opened Chrome; its window is up (")


def test_the_volume_is_lowered_for_a_talk_and_put_back(tmp_path: Path) -> None:
    w = world(tmp_path, player_open=lambda: True)
    player = w.tools["media.control"]
    assert w.control.duck(True) and player.volume == 20
    assert not w.control.duck(True)
    assert w.control.duck(False) and player.volume == 80


def test_no_player_means_no_call_and_no_record(tmp_path: Path) -> None:
    w = world(tmp_path)
    assert not w.control.duck(True) and not w.control.duck(False)
    assert not w.executor.actions.rows


def test_the_path_adds_little_time(tmp_path: Path) -> None:
    w = world(tmp_path)
    chat = ComputerCommands(w.control)
    began = time.perf_counter()
    for _ in range(20):
        chat.take(message("pause"))
    assert (time.perf_counter() - began) / 20 < 0.2


def client(tmp_path: Path) -> tuple[TestClient, SimpleNamespace]:
    w = world(tmp_path)
    runtime = SimpleNamespace(
        computer=w.control,
        settings=SimpleNamespace(
            server=SimpleNamespace(port=8420), computer=SimpleNamespace(enabled=True)
        ),
    )
    app = FastAPI()
    register_computer_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8420"), w


HERE = {"Origin": "http://127.0.0.1:8420"}


def test_the_api_acts_shows_and_switches(tmp_path: Path) -> None:
    http, w = client(tmp_path)
    body = {"tool": "desktop.open", "inputs": {"app": "chrome"}, "source": "voice-app"}
    assert http.post("/api/computer/act", json=body, headers=HERE).json()["status"] == "done"
    page = http.get("/api/computer").json()
    assert page["enabled"] and page["recent"][0]["tool"] == "desktop.open"
    assert http.get("/api/computer/running").json() == {"running": []}
    off = http.post("/api/computer/switch", json={"on": False}, headers=HERE).json()
    assert off["enabled"] is False
    assert http.post("/api/computer/act", json=body, headers=HERE).json()["status"] == "refused"
    assert len(w.tools["desktop.open"].calls) == 1


@pytest.mark.parametrize("path", ["act", "switch", "stop", "duck"])
def test_another_site_is_refused(tmp_path: Path, path: str) -> None:
    http, w = client(tmp_path)
    body = {"tool": "desktop.open", "inputs": {"app": "x"}, "on": False}
    answer = http.post(f"/api/computer/{path}", json=body, headers={"Origin": "http://evil.example"})
    assert answer.status_code == 403
    assert w.control.switch.on and not w.tools["desktop.open"].calls


def test_stop_silences_and_forgets_what_waits(tmp_path: Path) -> None:
    w = world(tmp_path, silence=lambda: "Paused the music.")
    assert w.control.stop() == "Paused the music."
