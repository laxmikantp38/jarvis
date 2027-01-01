"""Each request is sized up first: simple ones take the quick list, multi-step ones plan."""

from __future__ import annotations

import json
from datetime import UTC
from types import SimpleNamespace
from typing import Any

import pytest

from aos.app.agent.loop import Agent, Outcome
from aos.app.ai.ladder import ModelLadder
from aos.app.eval.report import format_summary, summarize
from aos.app.team.routing import PLAN_NOTE, PROMOTED, QuickStart, route, with_plan
from aos.app.team.team import Team, Wiring
from aos.domain.ai.registry import QUICK_LIST, SHARED_LISTS
from aos.domain.execution.registry import UnregisteredTool
from aos.domain.team.complexity import Level, level_of
from aos.domain.team.members import roster
from aos.ports.model import Completion
from tests.unit.test_durable_jobs import MemoryJobs
from tests.unit.test_eval_baseline import FakeAgent, case, runner_for
from tests.unit.test_model_switching import KIMI, LAGUNA, LIGHTNING, STEADY, World
from tests.unit.test_persistent_conversation import clock

# --- the classifier ---------------------------------------------------------------------------

MATRIX = [
    ("hi", Level.SIMPLE),
    ("kya scene hai?", Level.SIMPLE),
    ("what is 18% of 2400?", Level.SIMPLE),
    ("what did we decide about the Anarkali reel last time?", Level.CONTEXTUAL),
    ("compare our top 3 Bazaar products and recommend one", Level.ANALYTICAL),
    ("plan and launch a Diwali campaign for GHUMR", Level.MULTI_STEP),
]
MORE = [
    ("hello", Level.SIMPLE),
    ("good morning Meera", Level.SIMPLE),
    ("thanks!", Level.SIMPLE),
    ("how are you?", Level.SIMPLE),
    ("explain what SEO means in one line", Level.SIMPLE),
    ("convert 5 km to miles", Level.SIMPLE),
    ("what does GST stand for?", Level.SIMPLE),
    ("tell me a joke", Level.SIMPLE),
    ("pichli baar humne kya decide kiya tha?", Level.CONTEXTUAL),
    ("what is the status of my tasks?", Level.CONTEXTUAL),
    ("kal ki meeting yaad hai?", Level.CONTEXTUAL),
    ("why are Bazaar sales down this week?", Level.ANALYTICAL),
    ("which is better for reels, 9:16 or 4:5? pros and cons", Level.ANALYTICAL),
    ("research what our competitors charge for kurta sets", Level.ANALYTICAL),
    ("send the invoice to Rohit", Level.ANALYTICAL),
    ("write a caption for the Varanasi saree", Level.ANALYTICAL),
    ("reel bana do is saree ki", Level.ANALYTICAL),
    ("fix the checkout bug and deploy it", Level.MULTI_STEP),
    ("redesign the GHUMR homepage end to end", Level.MULTI_STEP),
    ("Zoya ko bolo ek reel banaye aur Meera caption likhe", Level.MULTI_STEP),
    ("make a content calendar for Bazaar and schedule the posts", Level.MULTI_STEP),
]


@pytest.mark.parametrize(("text", "level"), MATRIX + MORE)
def test_each_message_gets_its_level(text: str, level: Level) -> None:
    assert level_of(text) is level


@pytest.mark.parametrize(
    "text",
    [
        "make a reel for this jhumki",
        "publish it",
        "deploy",
        "fix this",
        "build it",
        "create one",
        "send it",
        "delegate this",
    ],
)
def test_an_action_word_is_never_simple(text: str) -> None:
    assert level_of(text) >= Level.ANALYTICAL


def test_short_words_are_matched_whole_and_long_messages_are_not_simple() -> None:
    assert level_of("what should I use? any good week for it?") is Level.SIMPLE
    assert level_of(" ".join(["word"] * 30)) is Level.CONTEXTUAL
    assert level_of(" ".join(["word"] * 70)) is Level.ANALYTICAL
    assert level_of("") is Level.SIMPLE
    assert Level.MULTI_STEP.label == "multi-step"


# --- the model order --------------------------------------------------------------------------


def test_quick_list_is_shared_and_seeded_on_a_fresh_install() -> None:
    w = World()
    assert QUICK_LIST in SHARED_LISTS
    seeded = [h.refs for h in w.registry.history(QUICK_LIST)]
    assert seeded == [(LAGUNA, "nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b")]


def test_prefer_puts_the_quick_list_first_without_repeats() -> None:
    w = World()
    refs = [r.model.ref for r in w.registry.ladder("engineer", QUICK_LIST)]
    assert refs == [LIGHTNING, KIMI, LAGUNA]
    assert w.ladder.preferring(QUICK_LIST)([], "", []).text == LIGHTNING.split(":", 1)[1]


def test_an_override_still_answers_first() -> None:
    w = World()
    w.registry.set_override("engineer", "steady", 60)
    refs = [r.model.ref for r in w.registry.ladder("engineer", QUICK_LIST)]
    assert refs == [STEADY, LIGHTNING, KIMI, LAGUNA]


def test_an_empty_or_failing_quick_list_leaves_the_member_list_to_answer() -> None:
    w = World()
    w.registry.set_ladder(QUICK_LIST, [])
    assert w.ladder.preferring(QUICK_LIST)([], "", []).text == "moonshotai/kimi-k3.1-pro"
    w.registry.set_ladder(QUICK_LIST, [STEADY])
    w.broken.add("sample/steady-70b")
    assert w.ladder.preferring(QUICK_LIST)([], "", []).text == "moonshotai/kimi-k3.1-pro"


def test_a_turn_with_an_image_ignores_the_preference() -> None:
    w = World()
    seen: list[str] = []
    real = w.registry.ladder

    def spy(member: str, prefer: str = "") -> list[Any]:
        seen.append(prefer)
        return real(member, prefer)

    w.registry.ladder = spy  # type: ignore[method-assign]
    image = [{"role": "user", "content": [{"type": "image", "source": {}}]}]
    answer = w.ladder.preferring(QUICK_LIST)(image, "", [])  # type: ignore[arg-type]
    assert seen[0] == "" and answer.text == "nvidia/nemotron-3.5-super-vl-120b-a12b"


# --- the step budget and promotion ------------------------------------------------------------


def _tool_call(n: int) -> Completion:
    blocks = [{"type": "tool_use", "id": f"t{n}", "name": "nope", "input": {}}]
    return Completion(json.dumps(blocks), "f")


def _unknown(name: str) -> None:
    raise UnregisteredTool(name)


def _agent(talk: Any, observed: list[tuple[str, str]]) -> Agent:
    executor = SimpleNamespace(
        registry=SimpleNamespace(all=lambda: [], usable=_unknown),
        run=lambda name, inputs, target="": SimpleNamespace(
            result=None, outputs={}, describe=lambda: "no such tool", tool=name
        ),
    )
    return Agent(executor=executor, talk=talk, observe=lambda k, d: observed.append((k, d)))  # type: ignore[arg-type]


def test_a_simple_job_still_calling_tools_at_its_budget_is_promoted_and_never_stops_short() -> None:
    calls: list[str] = []

    def quick(m: list, s: str, t: list) -> Completion:
        calls.append("quick")
        return _tool_call(len(calls))

    def full(m: list, s: str, t: list) -> Completion:
        calls.append("full")
        if calls.count("full") < 3:
            return _tool_call(len(calls))
        return Completion(json.dumps([{"type": "text", "text": "done"}]), "f")

    observed: list[tuple[str, str]] = []
    agent = _agent(full, observed)
    agent.talk = QuickStart(quick, full, 4, agent)
    outcome = agent.handle("hi")
    assert calls == ["quick"] * 4 + ["full"] * 3
    assert outcome.reply == "done" and outcome.steps == 7
    assert observed.count(("promoted", PROMOTED)) == 1


def test_route_only_puts_a_simple_job_on_the_quick_list_and_resets_a_held_agent() -> None:
    w = World()
    agent = _agent(w.ladder, [])
    route(agent, Level.SIMPLE, 4)
    assert isinstance(agent.talk, QuickStart) and agent.talk.full is w.ladder
    route(agent, Level.ANALYTICAL, 4)
    assert agent.talk is w.ladder
    plain = _agent(lambda *a: None, [])  # a talk with no model list cannot prefer
    route(plain, Level.SIMPLE, 4)
    assert not isinstance(plain.talk, QuickStart)


def test_the_plan_paragraph_is_for_top_level_multi_step_work_only() -> None:
    assert with_plan("x", Level.MULTI_STEP).endswith(PLAN_NOTE)
    assert with_plan("x", Level.MULTI_STEP, child=True) == "x"
    assert with_plan("x", Level.ANALYTICAL) == "x"
    assert "tool" in PLAN_NOTE and "must" not in PLAN_NOTE


# --- the team ---------------------------------------------------------------------------------


class Recorder:
    def __init__(self) -> None:
        self.requests: list[str] = []
        self.observe, self.stop = (lambda *a: None), (lambda: False)
        self.talk: Any = lambda *a: None

    def handle(self, request: str) -> Outcome:
        self.requests.append(request)
        return Outcome(reply="ok")

    def waiting_on(self) -> tuple[str, ...]:
        return ()

    def parked_calls(self) -> list:
        return []


def _run(monkeypatch: pytest.MonkeyPatch, text: str, *, on: bool = True, child: bool = False):
    agent = Recorder()
    monkeypatch.setattr(Team, "_fresh_agent", lambda self, who, **_: agent)
    team = Team(
        members=roster("Assistant"),
        wiring=Wiring(
            executor=SimpleNamespace(registry=SimpleNamespace(all=lambda: [])),  # type: ignore[arg-type]
            talk=lambda *a: None,  # type: ignore[arg-type,return-value]
            now=clock(),
            jobs=MemoryJobs(),  # type: ignore[arg-type]
            notify=lambda origin, text, files: None,
            zone=UTC,
            route_by_complexity=on,
        ),
    )
    if child:
        from aos.app.team.team import _current_job

        parent = team.talk("chief", "boss work")
        token = _current_job.set(parent.id)
        try:
            job = team.assign("engineer", text)
        finally:
            _current_job.reset(token)
        team.wait([parent.id, job.id], 5)
    else:
        job = team.talk("chief", text)
        team.wait([job.id], 5)
    team.shutdown()
    return team.job(job.id), agent


def test_the_job_notes_its_level_and_multi_step_work_is_asked_to_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job, agent = _run(monkeypatch, "plan and launch a Diwali campaign for GHUMR")
    assert [s.detail for s in job.steps if s.kind == "understood"] == [
        "understood: level 4 (multi-step)"
    ]
    assert agent.requests[-1].endswith(PLAN_NOTE)


def test_a_child_job_is_sized_but_never_asked_to_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    job, agent = _run(monkeypatch, "plan and launch a Diwali campaign", child=True)
    assert any(s.detail.startswith("understood: level 4") for s in job.steps)
    assert not agent.requests[-1].endswith(PLAN_NOTE)


def test_flag_off_is_todays_behaviour(monkeypatch: pytest.MonkeyPatch) -> None:
    job, agent = _run(monkeypatch, "plan and launch a Diwali campaign", on=False)
    assert not any(s.kind == "understood" for s in job.steps)
    assert not agent.requests[-1].endswith(PLAN_NOTE)


# --- the evaluation ---------------------------------------------------------------------------


def test_each_case_records_its_level_and_the_summary_shows_a_pass_rate_per_level() -> None:
    routed: list[str] = []

    def route_eval(agent: Any, prompt: str) -> str:
        routed.append(prompt)
        return prompt

    runner = runner_for({"chief": FakeAgent("hello there")}, route=route_eval)
    results = runner.run(
        [
            case(id="a", prompt="hi"),
            case(id="b", prompt="plan and launch a campaign", must_include_any=["nope"]),
        ]
    )
    assert [r.level for r in results] == [1, 4] and routed == ["hi", "plan and launch a campaign"]
    by_level = summarize(results)["by_level"]
    assert by_level["1 simple"]["pass_rate"] == 1.0
    assert by_level["4 multi-step"]["pass_rate"] == 0.0
    run = {"label": "x", "summary": summarize(results), "cases": []}
    assert "1 simple" in format_summary(run)


def test_an_older_run_with_no_levels_still_prints() -> None:
    results = runner_for({"chief": FakeAgent()}).run([case()])
    summary = summarize(results)
    del summary["by_level"]
    assert "Run 'x'" in format_summary({"label": "x", "summary": summary, "cases": []})


def test_the_team_routes_an_evaluation_case_like_a_real_job() -> None:
    team = Team(
        members=roster("Assistant"),
        recover=False,
        wiring=Wiring(
            executor=SimpleNamespace(registry=SimpleNamespace(all=lambda: [])),  # type: ignore[arg-type]
            talk=lambda *a: None,  # type: ignore[arg-type,return-value]
            now=clock(),
            jobs=MemoryJobs(),  # type: ignore[arg-type]
            notify=lambda origin, text, files: None,
            route_by_complexity=True,
        ),
    )
    w = World()
    agent = _agent(w.ladder, [])
    assert team.route_eval(agent, "hi") == "hi"
    assert isinstance(agent.talk, QuickStart)
    assert team.route_eval(agent, "plan and launch a campaign").endswith(PLAN_NOTE)
    assert isinstance(agent.talk, ModelLadder)
    team.shutdown()


def test_a_brief_that_has_its_steps_is_not_asked_for_a_plan() -> None:
    brief = "Learn this.\n1. Read the page.\n2. Save the lesson."
    assert with_plan(brief, Level.MULTI_STEP) == brief
    assert with_plan("Learn this.", Level.MULTI_STEP) != "Learn this."
