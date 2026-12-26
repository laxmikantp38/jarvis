"""Kabir talks to the owner like the Chief of Staff does and hands work to the team like the Chief of Staff does.

The team and the intake are the real ones (real dispatcher, fake agents that record what they
were asked), as in the other conversation tests. No model, no network, no Telegram.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import Engine

from aos.adapters.system.settings import Settings
from aos.app.growth.tools import LATEST, MESSAGE, SPECS, growth_tools
from aos.app.intake.addressing import replied_to
from aos.app.team import team as team_module
from aos.app.team.team import Team, TeamError, Wiring
from aos.domain.execution.permission import Level
from aos.domain.scheduling.trigger import NotificationClass
from aos.domain.team.job import Job, JobStatus
from aos.domain.team.members import roster
from aos.entrypoints.api.tasks_api import job_json
from aos.entrypoints.service.growth_wiring import message_owner, says_as_kabir
from aos.ports.channel import InboundMessage
from tests.unit.test_durable_jobs import MemoryJobs, until
from tests.unit.test_kabir_growth import make as growth_service
from tests.unit.test_persistent_conversation import (
    BASE,
    SAME,
    Heard,
    clock,
    conversation_for,
    engine,  # noqa: F401 - the fixture
    intake_for,
    restore_agents,  # noqa: F401 - the autouse fixture
    say,
    team_for,
    web,  # noqa: F401 - the fixture
)

MEMBERS = {m.key: m for m in roster("Chief", "Kabir")}


# --- who Kabir is now --------------------------------------------------------------------------


def test_kabir_can_hand_work_to_the_team_and_wait_for_it_but_not_act_outward() -> None:
    kabir = MEMBERS["growth"]
    assert kabir.delegates
    for tool in ("team.delegate", "team.wait", "team.status", "team.important", MESSAGE, LATEST):
        assert kabir.holds(tool), tool
    for outward in ("marketing.make_image", "shell.run", "repo.write",
                    "system.power", "telegram.call_owner", "files.write", "automation.create"):  # fmt: skip
        assert not kabir.holds(outward), outward
    assert kabir.workspaces == ("ghumr",)


def test_the_team_can_reach_kabir_for_growth_numbers() -> None:
    for key in ("engineer", "manager"):  # they delegate, so they ask him
        assert MEMBERS[key].delegates and MEMBERS[key].holds("team.delegate")
        assert "member growth" in MEMBERS[key].brief
    for key in ("qa", "producer"):  # leaf workers read his saved report
        assert MEMBERS[key].holds(LATEST) and not MEMBERS[key].holds("growth.spend")
        assert not MEMBERS[key].holds("growth.report") and not MEMBERS[key].delegates
    assert "member growth" not in MEMBERS["qa"].brief


def test_the_new_tools_carry_the_right_levels_and_the_old_guards_stay() -> None:
    levels = {s.name: s.level for s in SPECS}
    assert levels[MESSAGE] is Level.SAFE and levels[LATEST] is Level.OBSERVE
    assert levels["growth.spend"] is Level.APPROVAL
    assert "never ask a colleague for paid advertising" in MEMBERS["growth"].brief


# --- the owner's words reach him ----------------------------------------------------------------


@pytest.mark.parametrize("channel", ["telegram", "cli"])
def test_a_message_that_starts_with_his_name_is_answered_as_kabir(
    engine: Engine,
    channel: str,
) -> None:
    conversation = conversation_for(engine)
    heard = Heard()
    team = team_for(conversation, heard)
    lines = say(intake_for(team), "Kabir, how is checkout doing?", channel)
    assert lines[0].startswith("Kabir: ")
    assert heard.requests and heard.requests[0].endswith("how is checkout doing?")
    assert "Kabir" not in heard.requests[0].splitlines()[-1]  # his name is not part of the ask
    thread = conversation.repo.active("growth", 10)
    assert [m.speaker for m in thread] == ["owner", "assistant"]
    # the chief's thread only notes where the words went, as for every named member
    assert [m.text for m in conversation.repo.active("chief", 10)] == ["Sent to Kabir"]
    team.shutdown()


def test_the_chat_picks_kabir_and_keeps_his_own_thread(web: Any) -> None:  # noqa: F811
    client, conversation = web
    sent = client.post(
        "/api/command",
        json={"text": "what should we fix first?", "member": "growth"},
        headers=SAME,
    )
    assert sent.status_code == 200 and sent.json()["lines"]
    assert [m.speaker for m in conversation.repo.active("growth", 10)] == ["owner", "assistant"]
    assert conversation.repo.active("chief", 10) == []
    body = client.get("/api/conversation?member=growth").json()
    assert [m["speaker"] for m in body["messages"]] == ["you", "growth"]


def test_a_reply_to_one_of_his_messages_goes_to_him_and_is_labelled(engine: Engine) -> None:  # noqa: F811
    conversation = conversation_for(engine)
    heard = Heard()
    team = team_for(conversation, heard)
    intake = intake_for(team)
    lines: list[str] = []
    intake.handle(
        InboundMessage(
            "telegram", "id", "owner", "what is behind that?", BASE,
            reply_to_text="GHUMR: Kabir: Daily growth report - ghumr.in\nPeriod: 2026-12-13",
        ),
        lines.append,
    )  # fmt: skip
    assert lines[0].startswith("GHUMR: Kabir: ") or lines[0].startswith("Kabir: ")
    assert [m.speaker for m in conversation.repo.active("growth", 10)] == ["owner", "assistant"]
    assert conversation.repo.active("chief", 10) == []
    team.shutdown()


def test_a_reply_to_the_chief_or_a_plain_message_still_goes_to_the_chief(
    engine: Engine,  # noqa: F811
) -> None:
    conversation = conversation_for(engine)
    team = team_for(conversation, Heard())
    intake = intake_for(team)
    intake.handle(
        InboundMessage(
            "telegram", "i1", "owner", "and then?", BASE, reply_to_text="All done, sir."
        ),
        lambda _: None,
    )
    say(intake, "just a thought", "telegram")
    assert len(conversation.repo.active("chief", 10)) == 4
    assert conversation.repo.active("growth", 10) == []
    team.shutdown()


def test_naming_someone_else_in_a_reply_wins_over_the_quoted_member(engine: Engine) -> None:  # noqa: F811
    conversation = conversation_for(engine)
    team = team_for(conversation, Heard())
    intake_for(team).handle(
        InboundMessage("telegram", "i1", "owner", "Meera, plan a reel", BASE,
                       reply_to_text="Kabir: Weekly report"),
        lambda _: None,
    )  # fmt: skip
    assert conversation.repo.active("growth", 10) == []
    assert len(conversation.repo.active("manager", 10)) == 2
    team.shutdown()


def test_replied_to_reads_who_a_message_was_from() -> None:
    people = tuple(MEMBERS.values())
    assert replied_to("Kabir: Weekly report", people) == "growth"
    assert replied_to("GHUMR: Kabir: Weekly report", people) == "growth"
    assert replied_to("Kabir needs your OK:\nSpend Rs 300?", people) == "growth"
    assert replied_to("Kabir needs your approval: Spend Rs 300", people) == "growth"
    assert replied_to("Meera Kapoor: the plan is ready", people) == "manager"
    assert replied_to("Dev Malhotra: pushed to a branch", people) == "engineer"
    assert replied_to("All good, sir", people) == ""
    assert replied_to("", people) == ""
    assert replied_to("Chief: done", people) == ""  # the chief means the default


# --- Kabir starts a message --------------------------------------------------------------------


def test_he_starts_a_message_under_his_own_name_through_the_notifier(tmp_path: Path) -> None:
    sent: list[Any] = []
    settings = Settings()
    service = growth_service(
        tmp_path,
        message=message_owner(settings, SimpleNamespace(submit=sent.append)),  # type: ignore[arg-type]
    )
    tools = growth_tools(service)
    assert tools[MESSAGE].invoke({"text": "Checkout dropped 20% since Friday."}).ok
    assert tools[MESSAGE].invoke({"text": "Stock is out on the best seller", "important": "yes"}).ok
    plain, urgent = sent
    assert plain.body == "Kabir: Checkout dropped 20% since Friday."
    assert (plain.notification_class, urgent.notification_class) == (
        NotificationClass.NORMAL,
        NotificationClass.IMPORTANT,
    )
    assert plain.project_key == "ghumr" and plain.speaker == "growth"
    assert plain.dedupe_key != urgent.dedupe_key
    assert says_as_kabir(settings, "Kabir: already named") == "Kabir: already named"


def test_a_message_from_him_is_refused_when_empty_paused_or_unreachable(tmp_path: Path) -> None:
    sent: list[Any] = []
    fine = growth_service(tmp_path / "a", message=lambda t, i: sent.append(t))
    assert not growth_tools(fine)[MESSAGE].invoke({"text": "  "}).ok
    paused = growth_service(
        tmp_path / "b", message=lambda t, i: sent.append(t), paused=lambda: True
    )
    assert "paused" in growth_tools(paused)[MESSAGE].invoke({"text": "hi"}).error
    nowhere = growth_service(tmp_path / "c")
    assert not growth_tools(nowhere)[MESSAGE].invoke({"text": "hi"}).ok
    assert sent == []


def test_the_saved_report_is_readable_by_colleagues_without_a_refresh(tmp_path: Path) -> None:
    service = growth_service(tmp_path)
    tool = growth_tools(service)[LATEST]
    assert not tool.invoke({}).ok  # nothing saved yet, and it does not go and fetch one
    service.run("daily", send=False)
    assert "growth report" in tool.invoke({}).outputs["report"].lower()


# --- the hand-offs -------------------------------------------------------------------------------


class Bus:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def emit(self, kind: str, **fields: Any) -> None:
        self.events.append((kind, fields))

    def flush(self, *_: Any) -> None: ...

    def forget(self, *_: Any) -> None: ...

    def progress(self, *_: Any) -> None: ...


def crew(**limits: int) -> tuple[Team, Bus, MemoryJobs]:
    heard = Heard()
    Team._fresh_agent = lambda self, who, **_: heard.agent()  # type: ignore[method-assign,assignment,return-value]
    bus, jobs = Bus(), MemoryJobs()
    team = Team(
        members=roster("Chief", "Kabir"),
        wiring=Wiring(
            executor=SimpleNamespace(registry=SimpleNamespace(all=lambda: [])),  # type: ignore[arg-type]
            talk=lambda *a: None,  # type: ignore[arg-type,return-value]
            now=clock(),
            jobs=jobs,  # type: ignore[arg-type]
            notify=lambda *a: None,
            zone=UTC,
            events=bus,  # type: ignore[arg-type]
            workspace_name=lambda key: {"ghumr": "GHUMR"}.get(key, ""),
            **limits,
        ),
    )
    return team, bus, jobs


def as_running(team: Team, job: Job) -> Any:
    """Make `job` the job this thread is running, as a worker does."""
    jobs: MemoryJobs = team.wiring.jobs  # type: ignore[assignment]
    jobs.save(replace(job, status=JobStatus.IN_PROGRESS))
    return team_module._current_job.set(job.id)


def a_job(key: str, job_id: str, parent: str = "") -> Job:
    return Job(id=job_id, member=key, title=f"work of {key}", brief="b", created_at=BASE,
               parent=parent, project="ghumr")  # fmt: skip


def test_kabir_hands_work_to_a_colleague_and_it_shows_who_asked(restore_agents: None) -> None:  # noqa: F811
    team, bus, _ = crew()
    token = as_running(team, a_job("growth", "k1"))
    try:
        made = team.assign(
            "manager", "Plan two reels on the Anarkali, evidence: funnel.", title="Reels"
        )
    finally:
        team_module._current_job.reset(token)
    until(lambda: (j := team.job(made.id)) is not None and j.status is JobStatus.COMPLETED)
    assert made.parent == "k1" and made.member == "manager" and made.project == "ghumr"
    assert team.requester_of(made) == "growth"
    handoffs = [f for kind, f in bus.events if kind == "task.handed_off"]
    assert len(handoffs) == 1
    assert handoffs[0]["data"]["title"] == "Kabir asked Meera Kapoor: Reels"
    assert (handoffs[0]["member"], handoffs[0]["job_id"]) == ("growth", made.id)
    runtime = SimpleNamespace(
        team=team, projects=SimpleNamespace(get=lambda key: None, all=lambda: [])
    )
    card = job_json(runtime, team.job(made.id), BASE)  # type: ignore[arg-type]
    assert (card["requested_by"], card["requested_by_name"]) == ("growth", "Kabir")
    team.shutdown()


def test_the_owners_own_request_has_no_requester(restore_agents: None) -> None:  # noqa: F811
    team, bus, _ = crew()
    made = team.assign("engineer", "Look at the tracking script.")
    until(lambda: (j := team.job(made.id)) is not None and j.status is JobStatus.COMPLETED)
    assert team.requester_of(made) == ""
    assert not [1 for kind, _ in bus.events if kind == "task.handed_off"]
    team.shutdown()


def test_the_ceo_and_kabir_cannot_hand_the_same_work_back_and_forth(restore_agents: None) -> None:  # noqa: F811
    team, _, _ = crew()
    first = a_job("chief", "c1")
    token = as_running(team, first)
    try:
        asked = team.assign("growth", "What does checkout say?")
    finally:
        team_module._current_job.reset(token)
    token = as_running(team, replace(team.job(asked.id), status=JobStatus.IN_PROGRESS))  # type: ignore[arg-type]
    try:
        with pytest.raises(TeamError, match="already waiting further up"):
            team.assign("chief", "Decide it")
    finally:
        team_module._current_job.reset(token)
    team.shutdown()


def test_a_chain_of_hand_offs_stops_at_the_depth_cap(restore_agents: None) -> None:  # noqa: F811
    team, _, _ = crew(max_handoff_depth=3)
    jobs: MemoryJobs = team.wiring.jobs  # type: ignore[assignment]
    jobs.save(replace(a_job("chief", "j1"), status=JobStatus.COMPLETED))
    jobs.save(replace(a_job("growth", "j2", "j1"), status=JobStatus.COMPLETED))
    jobs.save(replace(a_job("manager", "j3", "j2"), status=JobStatus.IN_PROGRESS))
    token = team_module._current_job.set("j3")
    try:
        with pytest.raises(TeamError, match="3 jobs deep"):
            team.assign("producer", "Make the reel")
    finally:
        team_module._current_job.reset(token)
    token = team_module._current_job.set("j2")  # two deep is still allowed
    try:
        assert team.assign("engineer", "Check the pixel").parent == "j2"
    finally:
        team_module._current_job.reset(token)
    team.shutdown()


def test_one_member_cannot_hand_over_more_than_the_hourly_cap(restore_agents: None) -> None:  # noqa: F811
    team, _, _ = crew(max_handoffs_per_hour=2)
    token = as_running(team, a_job("growth", "k1"))
    try:
        team.assign("manager", "one")
        team.assign("engineer", "two")
        with pytest.raises(TeamError, match="has already handed over 2 jobs this hour"):
            team.assign("producer", "three")
    finally:
        team_module._current_job.reset(token)
    token = as_running(team, a_job("manager", "m1"))  # another member's hour is their own
    try:
        assert team.assign("producer", "reel").parent == "m1"
    finally:
        team_module._current_job.reset(token)
    team.shutdown()


def test_the_cap_does_not_count_hand_offs_older_than_an_hour(restore_agents: None) -> None:  # noqa: F811
    team, _, jobs = crew(max_handoffs_per_hour=1)
    old = replace(a_job("manager", "old", "k1"), created_at=BASE - timedelta(hours=3),
                  status=JobStatus.COMPLETED)  # fmt: skip
    jobs.save(old)
    token = as_running(team, a_job("growth", "k1"))
    try:
        assert team.assign("manager", "fresh").parent == "k1"
    finally:
        team_module._current_job.reset(token)
    team.shutdown()
