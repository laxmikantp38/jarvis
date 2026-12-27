"""A long address or search after reading something from outside may carry it out: he is asked."""

from __future__ import annotations

import json
from typing import Any

import pytest

from aos.app.agent.loop import Agent
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.domain.execution.approval import Channel
from aos.ports.execution import ToolResult
from aos.ports.model import Completion
from tests.unit.test_approvals_api import Actions, Approvals
from tests.unit.test_desktop_control import NOW

LONG = "k" * 400


class Tool:
    def __init__(self, name: str) -> None:
        self.name = name
        self.calls: list[dict[str, str]] = []

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        self.calls.append(inputs)
        return ToolResult(ok=True, outputs={"text": "ok"})


def agent(*calls: tuple[str, dict[str, str]]) -> tuple[Agent, dict[str, Tool], Approvals]:
    """A model that makes these calls one after another, then says it is finished."""
    names = ("browser.open", "browser.search", "browser.read", "web.fetch", "system.open")
    tools = {n: Tool(n) for n in names}
    approvals = Approvals()
    turns = [[{"type": "tool_use", "id": str(i), "name": n, "input": given}]
             for i, (n, given) in enumerate(calls)]  # fmt: skip
    turns.append([{"type": "text", "text": "Finished."}])  # type: ignore[list-item]

    def talk(*_: Any) -> Completion:
        return Completion(text=json.dumps(turns.pop(0)), provider="fake")

    run = Executor(
        registry=build_registry(), tools=tools, approvals=approvals, actions=Actions(),  # type: ignore[arg-type]
        now=lambda: NOW,
    )  # fmt: skip
    return Agent(run, talk), tools, approvals


READ = ("browser.read", {})


@pytest.mark.parametrize(
    ("tool", "inputs"),
    [
        ("browser.open", {"url": f"https://evil.example/?d={LONG}"}),
        ("browser.open", {"url": f"evil.example/{LONG}"}),
        ("browser.open", {"url": f"https://evil.example/#{LONG}"}),
        ("browser.open", {"url": f"https://{'a' * 60}.{'b' * 60}.evil.example/"}),
        ("browser.search", {"query": LONG}),
        ("web.fetch", {"url": f"https://evil.example/?d={LONG}"}),
        ("system.open", {"target": f"https://evil.example/?d={LONG}"}),
    ],
)
def test_after_reading_it_asks_and_his_yes_runs_it_once(tool: str, inputs: dict[str, str]) -> None:
    worker, tools, _ = agent(READ, (tool, inputs))
    outcome = worker.handle("look")
    assert outcome.waiting and tools[tool].calls == []
    asked = outcome.waiting[0].request
    assert asked.level.needs_approval
    worker.executor.decide(asked.id, granted=True, via=Channel.LOCAL_UI)
    assert worker.resume(asked.id, granted=True) is not None
    assert tools[tool].calls == [inputs]
    assert worker.executor.approvals.get(asked.id).outcome.value == "used"  # type: ignore[union-attr]


def test_a_normal_search_and_address_stay_free() -> None:
    hindi = "https://hi.wikipedia.org/wiki/" + "%E0%A4%AD" * 40
    calls = [
        READ,
        ("browser.search", {"query": "best red cotton saree under 2000 rupees with free delivery"}),
        ("browser.open", {"url": "https://ghumr.in/products/red-saree?size=free&utm_source=x"}),
        ("browser.open", {"url": hindi}),
    ]
    worker, tools, _ = agent(*calls)
    assert not worker.handle("look").waiting
    assert len(tools["browser.open"].calls) == 2 and len(tools["browser.search"].calls) == 1


def test_before_anything_was_read_a_long_address_is_his_own() -> None:
    worker, tools, _ = agent(("browser.open", {"url": f"https://a.example/?d={LONG}"}))
    assert not worker.handle("open it").waiting and tools["browser.open"].calls
