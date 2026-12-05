"""An agent cannot send a reply that claims an action no tool performed.

The model is a script and the executor a fake that records calls; nothing touches the network.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace

from aos.app.agent.loop import Agent
from aos.domain.execution.action import Action, Result
from aos.domain.execution.claims import unbacked_claims
from aos.domain.execution.permission import Level
from aos.ports.model import Completion

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)


def action(tool: str, result: Result = Result.SUCCEEDED) -> Action:
    return Action(
        id="a",
        tool=tool,
        level=Level.OBSERVE,
        inputs={},
        started_at=NOW,
        finished_at=NOW,
        result=result,
        fingerprint="f",
        error="x" if result is Result.REFUSED else "",
    )


class FakeExecutor:
    def __init__(self, refuse: bool = False) -> None:
        self.refuse = refuse
        self.registry = SimpleNamespace(
            all=lambda: [],
            usable=lambda name: SimpleNamespace(level=SimpleNamespace(needs_approval=False)),
        )

    def run(self, name: str, inputs: dict[str, str], **_: object) -> Action:
        return action(name, Result.REFUSED if self.refuse else Result.SUCCEEDED)


def say(text: str) -> Completion:
    return Completion(json.dumps([{"type": "text", "text": text}]), "fake")


def call(tool: str) -> Completion:
    block = {"type": "tool_use", "id": "t1", "name": tool, "input": {}}
    return Completion(json.dumps([block]), "fake")


def agent(script: list[Completion], **fields: object) -> tuple[Agent, list[list[object]]]:
    seen: list[list[object]] = []
    queue = iter(script)

    def talk(messages: list, system: str, tools: list) -> Completion:
        seen.append(list(messages))
        return next(queue)

    executor = fields.pop("executor", FakeExecutor())
    return Agent(executor=executor, talk=talk, **fields), seen  # type: ignore[arg-type]


def test_backed_claim_is_untouched() -> None:
    bot, seen = agent([call("repo.push"), say("I've pushed the branch")])
    out = bot.handle("push")
    assert out.reply == "I've pushed the branch"
    assert out.unbacked == ()
    assert len(seen) == 2


def test_unbacked_claim_gets_one_correction_then_clean_reply() -> None:
    bot, seen = agent([say("I have published the post"), say("I did not publish anything.")])
    out = bot.handle("post it")
    assert len(seen) == 2
    assert "I have published" in str(seen[1][-1]["content"])  # type: ignore[index]
    assert out.reply == "I did not publish anything."
    assert out.unbacked == ("I have published",)


def test_unbacked_twice_appends_the_note() -> None:
    bot, seen = agent([say("I have deployed it"), say("I have deployed it, really")])
    out = bot.handle("deploy")
    assert len(seen) == 2
    assert out.reply.endswith("Note: I have no record of doing this: I have deployed.")
    assert out.unbacked


def test_hedged_is_not_a_claim() -> None:
    assert unbacked_claims("I could not push. I will publish once you approve.", ()) == []


def test_refused_tool_never_backs_a_claim() -> None:
    bot, _ = agent(
        [call("repo.push"), say("I pushed it"), say("I pushed it")],
        executor=FakeExecutor(refuse=True),
    )
    out = bot.handle("push")
    assert "no record" in out.reply


def test_delegated_passive_claim_is_not_checked_but_first_person_is() -> None:
    bot, seen = agent([call("team.wait"), say("The fix has been committed.")])
    out = bot.handle("fix")
    assert out.unbacked == () and len(seen) == 2
    bot, seen = agent([call("team.wait"), say("I committed the fix."), say("Colleague did.")])
    out = bot.handle("fix")
    assert len(seen) == 3 and out.reply == "Colleague did."


def test_last_step_gets_the_note_without_a_correction() -> None:
    bot, seen = agent([say("I have deployed it")], max_steps=1)
    out = bot.handle("deploy")
    assert len(seen) == 1
    assert "Note: I have no record" in out.reply


def test_flag_off_is_todays_behaviour() -> None:
    bot, seen = agent([say("I have deployed it")], verify_claims=False)
    out = bot.handle("deploy")
    assert out.reply == "I have deployed it" and len(seen) == 1 and out.unbacked == ()
