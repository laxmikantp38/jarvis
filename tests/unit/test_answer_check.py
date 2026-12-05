"""A substantial answer is read by an independent model before the owner sees it.

The checker, the writer and the agent are fakes; no model is called.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from aos.app.agent.loop import Agent, Outcome
from aos.app.ai.registry import AiRegistry
from aos.app.review.answer_check import (
    Rules,
    Verdict,
    Verifier,
    briefing_of,
    check,
    parse,
    revision_prompt,
    substantial,
)
from aos.app.team.team import Team, Wiring
from aos.domain.ai.registry import VERIFY_LIST
from aos.domain.execution.action import Action, Result
from aos.domain.execution.permission import Level
from aos.domain.team.members import roster
from aos.ports.model import Completion, ModelUnavailable
from tests.unit.test_durable_jobs import MemoryJobs
from tests.unit.test_persistent_conversation import clock

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
LONG = "x" * 800


def action(tool: str = "repo.status", result: Result = Result.SUCCEEDED) -> Action:
    return Action(
        id="a",
        tool=tool,
        level=Level.OBSERVE,
        inputs={"repo": "ghumr"},
        started_at=NOW,
        finished_at=NOW,
        result=result,
        fingerprint="f",
        outputs={"branch": "main"},
        error="x" if result is Result.REFUSED else "",
    )


def outcome(reply: str = "ok", tools: int = 0, steps: int = 1, by: str = "Writer") -> Outcome:
    return Outcome(reply=reply, actions=(action(),) * tools, steps=steps, answered_by=by)


def verdict_json(kind: str = "pass", missing: list[str] | None = None) -> str:
    return json.dumps(
        {
            "addresses_request": kind == "pass",
            "supported_by_tools": True,
            "assumptions_marked": True,
            "missing": missing or [],
            "verdict": kind,
            "note": "n",
        }
    )


def test_simple_job_is_not_substantial() -> None:
    assert not substantial(outcome("short", tools=1, steps=3), Rules())


@pytest.mark.parametrize(
    "case", [outcome(tools=2), outcome(steps=4), outcome(LONG)], ids=["tools", "steps", "chars"]
)
def test_each_threshold_makes_a_job_substantial(case: Outcome) -> None:
    assert substantial(case, Rules())


def test_refused_tool_calls_do_not_count_as_work() -> None:
    refused = Outcome(reply="no", actions=(action(result=Result.REFUSED),) * 3, steps=1)
    assert not substantial(refused, Rules())


def test_parse_pass_and_revise() -> None:
    assert parse(verdict_json()).verdict == "pass"
    revise = parse("here: " + verdict_json("revise", ["say you are not allowed to push"]))
    assert revise.revise
    assert revise.missing == ("say you are not allowed to push",)


@pytest.mark.parametrize("junk", ["", "no json", "{broken", '{"verdict": "maybe"}', "[1]"])
def test_unparseable_output_is_skipped_never_revise(junk: str) -> None:
    got = parse(junk)
    assert got.skipped and not got.revise


def test_pass_with_unmarked_assumptions_stays_pass() -> None:
    text = json.dumps(
        {
            "addresses_request": True,
            "supported_by_tools": True,
            "assumptions_marked": False,
            "missing": [],
            "verdict": "pass",
            "note": "a small unmarked inference",
        }
    )
    got = parse(text)
    assert got.verdict == "pass" and not got.assumptions_marked and not got.revise


def test_check_sends_the_briefing_with_the_tools_held() -> None:
    seen: list[str] = []

    def talk(messages: list[dict[str, object]], system: str, avoid: str) -> Completion:
        seen.append(str(messages[0]["content"]))
        return Completion(verdict_json(), "fake")

    agent = SimpleNamespace(
        system="Your team: Zoya Mirza", tools=frozenset({"marketing.make_video"})
    )
    check("r", "a", (), "W", talk, briefing=briefing_of(agent))
    assert "<briefing>" in seen[0] and "Zoya Mirza" in seen[0] and "marketing.make_video" in seen[0]
    assert "tools it holds" in briefing_of(SimpleNamespace(system="x" * 9000, tools=None)).lower()
    assert len(briefing_of(SimpleNamespace(system="x" * 9000, tools=None))) < 3100


def test_check_passes_the_request_reply_and_tool_log_and_the_writer_to_avoid() -> None:
    seen: list[Any] = []

    def talk(messages: list[dict[str, object]], system: str, avoid: str) -> Completion:
        seen.append((messages, avoid))
        return Completion(verdict_json(), "fake")

    got = check(
        "push it", "nothing to push", (action("repo.push", Result.REFUSED),), "Writer", talk
    )
    assert got.verdict == "pass"
    text = str(seen[0][0][0]["content"])
    assert "push it" in text and "nothing to push" in text and "repo.push" in text
    assert seen[0][1] == "Writer"


def test_checker_error_and_timeout_are_skipped() -> None:
    def down(*_: object) -> Completion:
        raise ModelUnavailable("no independent model")

    assert check("r", "a", (), "W", down).history() == "checked: skipped (no independent model)"
    import aos.app.review.answer_check as module

    slow = module.CHECK_TIMEOUT_S
    module.CHECK_TIMEOUT_S = 0.05
    try:
        import time

        got = check("r", "a", (), "W", lambda *_: (time.sleep(0.3), Completion("{}", "f"))[1])
    finally:
        module.CHECK_TIMEOUT_S = slow
    assert got.skipped


def test_revision_prompt_lists_the_points() -> None:
    text = revision_prompt(Verdict("revise", missing=("say you are not allowed",)))
    assert "- say you are not allowed" in text


def test_ladder_ask_skips_the_writer_and_never_falls_back_to_global() -> None:
    from aos.app.ai.ladder import ModelLadder
    from tests.unit.test_gateway_capability import Spy, make

    _, registry, seen = make()
    ladder = ModelLadder(
        "verify",
        registry,
        lambda provider, model, k: Spy(model.model_id, seen, set()),
        lambda m, s, t: Completion(text="global", provider="global"),
        borrows=VERIFY_LIST,
    )
    registry.set_ladder(
        VERIFY_LIST,
        ["nvidia:nvidia/nemotron-3-ultra-550b-a55b", "nvidia:mistralai/mistral-large-4-1t-a52b"],
    )
    done = ladder.ask([{"role": "user", "content": "hi"}], "", "Nemotron 3 Ultra")
    assert done.answered_by == "Mistral Large 4"
    registry.set_ladder(VERIFY_LIST, ["nvidia:nvidia/nemotron-3-ultra-550b-a55b"])
    with pytest.raises(ModelUnavailable, match="no independent model"):
        ladder.ask([{"role": "user", "content": "hi"}], "", "Nemotron 3 Ultra")
    registry.set_ladder(VERIFY_LIST, [])
    with pytest.raises(ModelUnavailable, match="no verify models"):
        ladder.ask([{"role": "user", "content": "hi"}])


def test_agent_revise_continues_the_run_and_replaces_the_reply_in_history() -> None:
    script = iter(["first", "second"])
    prompts: list[object] = []

    def talk(messages: list, system: str, tools: list) -> Completion:
        prompts.append(messages[-1]["content"])
        return Completion(
            json.dumps([{"type": "text", "text": next(script)}]), "f", answered_by="W"
        )

    bot = Agent(executor=SimpleNamespace(registry=SimpleNamespace(all=lambda: [])), talk=talk)  # type: ignore[arg-type]
    first = bot.handle("q")
    revised = bot.revise("fix it")
    assert (first.reply, revised.reply if revised else "") == ("first", "second")
    assert revised and revised.steps == 2
    assert prompts[-1] == "fix it"
    assert [m["content"] for m in bot._history] == ["q", "second"]


# --- the team ---------------------------------------------------------------


class Writer:
    def __init__(self, first: Outcome, second: Outcome | None = None) -> None:
        self.first, self.second, self.revisions = first, second, []
        self.observe, self.stop = (lambda *a: None), (lambda: False)

    def handle(self, _request: str) -> Outcome:
        return self.first

    def revise(self, feedback: str) -> Outcome | None:
        self.revisions.append(feedback)
        return self.second

    def waiting_on(self) -> tuple[str, ...]:
        return ()

    def parked_calls(self) -> list:
        return []


def run_job(
    monkeypatch: pytest.MonkeyPatch,
    writer: Writer,
    verifier: Verifier | None,
    *,
    child: bool = False,
) -> tuple[Any, list[str]]:
    monkeypatch.setattr(Team, "_fresh_agent", lambda self, who, **_: writer)
    sent: list[str] = []
    team = Team(
        members=roster("Assistant"),
        wiring=Wiring(
            executor=SimpleNamespace(registry=SimpleNamespace(all=lambda: [])),  # type: ignore[arg-type]
            talk=lambda *a: None,  # type: ignore[arg-type,return-value]
            now=clock(),
            jobs=MemoryJobs(),  # type: ignore[arg-type]
            notify=lambda origin, text, files: sent.append(text),
            zone=UTC,
            verifier=verifier,
        ),
    )
    if child:
        from aos.app.team.team import _current_job

        parent = team.talk("chief", "boss work")
        token = _current_job.set(parent.id)
        try:
            job = team.assign("engineer", "do part", origin="local-ui")
        finally:
            _current_job.reset(token)
        team.wait([parent.id, job.id], 5)
    else:
        job = team.talk("chief", "please check the repo and push", origin="local-ui")
        team.wait([job.id], 5)
    team.shutdown()
    done = team.job(job.id)
    return done, sent


def checker(*replies: str) -> tuple[Verifier, list[str]]:
    asked: list[str] = []
    queue = iter(replies)

    def talk(messages: list, system: str, avoid: str) -> Completion:
        asked.append(avoid)
        reply = next(queue)
        if reply.startswith("raise:"):
            raise ModelUnavailable(reply[6:])
        return Completion(reply, "fake")

    return Verifier(talk), asked


def details(job: Any) -> list[str]:
    return [s.detail for s in job.steps if s.kind == "checked"]


def test_simple_job_skips_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    verifier, asked = checker(verdict_json())
    job, _ = run_job(monkeypatch, Writer(outcome("hello")), verifier)
    assert asked == [] and details(job) == [] and job.result == "hello"


def test_substantial_pass_leaves_the_reply_and_records_it(monkeypatch: pytest.MonkeyPatch) -> None:
    verifier, asked = checker(verdict_json())
    writer = Writer(outcome("all good", tools=3))
    job, _ = run_job(monkeypatch, writer, verifier)
    assert job.result == "all good" and details(job) == ["checked: pass"]
    assert asked == ["Writer"] and writer.revisions == []


def test_revise_runs_exactly_one_revision_and_sends_only_the_revised_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verifier, asked = checker(verdict_json("revise", ["say you are not allowed to push"]))
    writer = Writer(
        outcome("nothing to push", tools=3), outcome("I am not allowed to push", tools=3)
    )
    job, sent = run_job(monkeypatch, writer, verifier)
    assert len(writer.revisions) == 1 and "not allowed to push" in writer.revisions[0]
    assert job.result == "I am not allowed to push"
    assert "nothing to push" not in sent[0]
    assert "checked" not in job.result and len(asked) == 1
    assert details(job) == ["checked: revised (say you are not allowed to push)"]


def test_no_independent_model_skips_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    verifier, _ = checker("raise:no independent model")
    job, _ = run_job(monkeypatch, Writer(outcome("fine", tools=3)), verifier)
    assert job.result == "fine"
    assert details(job) == ["checked: skipped (no independent model)"]


def test_junk_from_the_checker_leaves_the_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    verifier, _ = checker("I think it is fine")
    writer = Writer(outcome("fine", tools=3))
    job, _ = run_job(monkeypatch, writer, verifier)
    assert job.result == "fine" and writer.revisions == []
    assert details(job)[0].startswith("checked: skipped (")


def test_child_job_is_never_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    verifier, asked = checker(verdict_json("revise", ["x"]))
    writer = Writer(outcome("child done", tools=3))
    job, _ = run_job(monkeypatch, writer, verifier, child=True)
    # the boss job is top-level and is checked once; the child it made never is
    assert job.parent and details(job) == [] and len(asked) == 1


def test_flag_off_means_no_check(monkeypatch: pytest.MonkeyPatch) -> None:
    writer = Writer(outcome("fine", tools=3))
    job, _ = run_job(monkeypatch, writer, None)
    assert job.result == "fine" and details(job) == [] and writer.revisions == []


def test_registry_seeds_the_verify_list_on_a_fresh_install() -> None:
    from tests.unit.test_gateway_capability import make

    _, registry, _ = make()
    assert isinstance(registry, AiRegistry)
    assert registry.assignments()[VERIFY_LIST] == [
        "nvidia:nvidia/nemotron-3-ultra-550b-a55b",
        "nvidia:mistralai/mistral-large-4-1t-a52b",
    ]
