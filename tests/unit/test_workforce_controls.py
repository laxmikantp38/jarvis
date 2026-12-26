"""Workforce controls: switching employees on and off, reassigning, shown states, enforced QA.

The real team and dispatcher run against an in-memory board; the agents are fakes that read
their request, so each scenario is decided by the team's own rules.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.agent.loop import Outcome
from aos.app.intake.routing import Routing
from aos.app.team.presence import Event, Presences, State
from aos.app.team.team import Team, TeamError, Wiring
from aos.app.team.workforce import shown_state
from aos.common import service_wait
from aos.domain.execution.action import Action, Result
from aos.domain.execution.permission import Level
from aos.domain.team.job import Job, JobStatus, Step, Verification
from aos.domain.team.members import roster
from aos.domain.team.workforce import MemberState, code_change
from aos.entrypoints.api.team_api import register_team_api
from aos.entrypoints.api.workforce_api import register_workforce_api
from tests.unit.test_durable_jobs import MemoryJobs, until
from tests.unit.test_task_team_apis import runtime_for

BASE = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
CODE = "change the header"


class MemoryStates:
    def __init__(self) -> None:
        self.rows: dict[str, MemberState] = {}

    def all(self) -> list[MemberState]:
        return list(self.rows.values())

    def save(self, state: MemberState) -> None:
        self.rows[state.member] = state


def _write(tool: str = "files.write", path: str = "src/header.tsx") -> Action:
    return Action(
        id="a1",
        tool=tool,
        level=Level(1),
        inputs={"path": path, "repo": "ghumr"} if tool.startswith("repo.") else {"path": path},
        started_at=BASE,
        finished_at=BASE,
        result=Result.SUCCEEDED,
        fingerprint="f",
    )


class Floor:
    """Fake agents. Code briefs write a file; QA briefs answer with `qa_says`."""

    def __init__(self) -> None:
        self.qa_says = "PASS: the header renders and nothing else changed."
        self.gate = threading.Event()
        self.requests: list[str] = []
        self.wait_on_service = False
        self.qa_gate = threading.Event()
        self.qa_gate.set()

    def agent(self) -> SimpleNamespace:
        floor = self
        agent = SimpleNamespace(observe=lambda *a: None, stop=lambda: False)

        def handle(request: str) -> Outcome:
            floor.requests.append(request)
            if "Start your reply with PASS or FAIL" in request:
                floor.qa_gate.wait(5)
                return Outcome(reply=floor.qa_says, actions=(_write(),))  # never re-triggers
            if request.endswith("fail"):
                msg = "boom"
                raise RuntimeError(msg)
            if floor.wait_on_service:
                service_wait.waiting("NVIDIA answered 429; retrying")
                floor.gate.wait(5)
                service_wait.resumed()
            if CODE in request:
                return Outcome(reply="Header changed.", actions=(_write(),))
            return Outcome(reply=f"done {request[-20:]}")

        agent.handle = handle  # type: ignore[attr-defined]
        agent.waiting_on = lambda: ()  # type: ignore[attr-defined]
        agent.parked_calls = lambda: []  # type: ignore[attr-defined]
        return agent


@pytest.fixture
def world() -> Iterator[tuple[Team, MemoryJobs, Floor, list[tuple[str, str]], MemoryStates]]:
    original = Team._fresh_agent
    jobs, floor, told, states = MemoryJobs(), Floor(), [], MemoryStates()
    team = build(jobs, floor, told, states)
    yield team, jobs, floor, told, states
    floor.gate.set()
    team.shutdown()
    Team._fresh_agent = original  # type: ignore[method-assign]


def build(  # noqa: PLR0913 - a test builder with optional knobs
    jobs: MemoryJobs,
    floor: Floor,
    told: list[tuple[str, str]],
    states: MemoryStates,
    *,
    enforce: bool = True,
    now: Callable[[], datetime] | None = None,
) -> Team:
    ticks = itertools.count()
    wiring = Wiring(
        executor=SimpleNamespace(registry=SimpleNamespace(all=lambda: [])),  # type: ignore[arg-type]
        talk=lambda *a: None,  # type: ignore[arg-type,return-value]
        now=now or (lambda: BASE + timedelta(seconds=next(ticks))),
        jobs=jobs,  # type: ignore[arg-type]
        notify=lambda origin, text, files: told.append((origin, text)),
        member_states=states,
        enforce_qa_for_code=enforce,
    )
    Team._fresh_agent = lambda self, who, **_: floor.agent()  # type: ignore[method-assign,assignment,return-value]
    return Team(members=roster("Assistant"), wiring=wiring)


def ended(jobs: MemoryJobs, job_id: str) -> Callable[[], bool]:
    return lambda: (j := jobs.get(job_id)) is not None and not j.status.is_open


def qa_jobs(jobs: MemoryJobs) -> list[Job]:
    return [j for j in jobs.rows.values() if j.qa_for]


# --- switched on or off -----------------------------------------------------------------------


def test_a_switched_off_employee_is_refused_new_work_with_a_reason_and_stand_ins(world) -> None:  # type: ignore[no-untyped-def]
    team, _jobs, _floor, _told, states = world
    team.set_enabled("producer", enabled=False, reason="on leave")
    with pytest.raises(TeamError) as refused:
        team.assign("producer", "cut a reel", project="ghumr")
    said = str(refused.value)
    assert "Zoya Mirza is switched off (on leave)" in said
    assert "Meera Kapoor" in said
    assert "can do it instead" in said
    with pytest.raises(TeamError, match="switched off"):
        team.talk("producer", "hello", project="ghumr")
    assert states.rows["producer"].enabled is False


def test_queued_work_waits_while_switched_off_and_runs_once_back_on(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, floor, _told, _states = world
    team.set_enabled("producer", enabled=False)
    jobs.save(
        Job(
            id="q1",
            member="producer",
            title="reel",
            brief="reel",
            created_at=BASE,
            status=JobStatus.ASSIGNED,
            project="ghumr",
        )
    )
    team.kick()
    time.sleep(0.1)
    assert jobs.get("q1").status is JobStatus.ASSIGNED  # type: ignore[union-attr]
    assert floor.requests == []
    assert team.states()["producer"] is State.PAUSED
    team.set_enabled("producer", enabled=True)
    until(ended(jobs, "q1"))
    assert jobs.get("q1").status is JobStatus.COMPLETED  # type: ignore[union-attr]


def test_the_chief_cannot_be_switched_off_and_a_switch_is_kept(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, floor, told, states = world
    with pytest.raises(TeamError, match="cannot be switched off"):
        team.set_enabled("chief", enabled=False)
    team.set_enabled("qa", enabled=False)
    again = build(jobs, floor, told, states)
    try:
        assert again.enabled("qa") is False
        assert again.enabled("engineer") is True
    finally:
        again.shutdown()


def test_the_router_sends_chat_meant_for_someone_switched_off_to_the_chief() -> None:
    routing = Routing()
    routing.team = SimpleNamespace(enabled=lambda key: key != "producer")  # type: ignore[assignment]
    assert routing._on_duty("producer") == "chief"
    assert routing._on_duty("manager") == "manager"
    assert routing._on_duty("") == ""


# --- reassigning -------------------------------------------------------------------------------


def _failed(jobs: MemoryJobs, tool: str) -> Job:
    job = Job(
        id="f1",
        member="engineer",
        title="check the shop",
        brief="check the shop",
        created_at=BASE,
        status=JobStatus.FAILED,
        project="ghumr",
        finished_at=BASE,
        steps=(Step(BASE, "tool", f"{tool} url=https://g.example"),),
    )
    jobs.save(job)
    return job


def test_a_failed_job_moves_to_someone_who_holds_its_tools_with_a_history_note(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _floor, _told, _states = world
    _failed(jobs, "web.fetch")
    moved = team.reassign("f1", "manager")
    assert moved.id != "f1"
    assert moved.member == "manager"
    assert moved.retry_of == "f1"
    old = jobs.get("f1")
    assert old is not None and old.status is JobStatus.FAILED  # never deleted or rewritten
    assert any(s.kind == "reassigned" and "to Meera Kapoor" in s.detail for s in old.steps)
    until(ended(jobs, moved.id))
    fresh = jobs.get(moved.id)
    assert fresh is not None and any(s.kind == "reassigned" for s in fresh.steps)


def test_reassigning_to_someone_without_the_tools_or_while_running_is_refused(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, floor, _told, _states = world
    _failed(jobs, "repo.diff")
    with pytest.raises(TeamError, match=r"does not hold the tools this job needs: repo\.diff"):
        team.reassign("f1", "manager")
    floor.wait_on_service = True  # holds the job in progress until the gate opens
    running = team.assign("engineer", "look around", project="ghumr")
    until(lambda: jobs.get(running.id).status.is_in_flight and floor.requests != [])  # type: ignore[union-attr]
    with pytest.raises(TeamError, match="only a queued, paused or failed job"):
        team.reassign(running.id, "manager")
    floor.gate.set()


def test_a_queued_job_moves_in_place(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _floor, _told, _states = world
    team.set_enabled("producer", enabled=False)
    jobs.save(
        Job(
            id="q2",
            member="producer",
            title="reel",
            brief="reel",
            created_at=BASE,
            status=JobStatus.ASSIGNED,
            project="ghumr",
        )
    )
    moved = team.reassign("q2", "manager")
    assert moved.id == "q2"
    until(ended(jobs, "q2"))
    done = jobs.get("q2")
    assert done is not None and done.member == "manager"
    assert any("from Zoya Mirza to Meera Kapoor" in s.detail for s in done.steps)


# --- statuses ------------------------------------------------------------------------------------


def test_a_failure_shows_as_error_for_ten_minutes() -> None:
    now = BASE
    failed = Job(
        id="x",
        member="engineer",
        title="t",
        brief="b",
        created_at=BASE,
        status=JobStatus.FAILED,
        finished_at=now - timedelta(minutes=2),
    )
    calm = {"enabled": True, "has_paused": False, "now": now}
    assert shown_state(State.BLOCKED, last_ended=failed, **calm) is State.ERROR  # type: ignore[arg-type]
    old = replace(failed, finished_at=now - timedelta(minutes=11))
    assert shown_state(State.IDLE, last_ended=old, **calm) is State.IDLE  # type: ignore[arg-type]
    assert shown_state(State.WORKING, last_ended=failed, **calm) is State.WORKING  # type: ignore[arg-type]
    paused = {**calm, "has_paused": True}
    assert shown_state(State.IDLE, last_ended=None, **paused) is State.PAUSED  # type: ignore[arg-type]


def test_the_office_shows_error_after_a_failed_job(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _floor, _told, _states = world
    job = team.assign("engineer", "please fail", project="ghumr")
    until(ended(jobs, job.id))
    assert team.states()["engineer"] is State.ERROR


def test_a_job_waiting_on_a_provider_shows_awaiting_external_service(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, floor, _told, _states = world
    floor.wait_on_service = True
    job = team.assign("engineer", "look at the shop", project="ghumr")
    until(lambda: jobs.get(job.id).status is JobStatus.AWAITING_SERVICE)  # type: ignore[union-attr]
    held = jobs.get(job.id)
    assert held is not None and held.steps[-1].kind == "service"
    floor.gate.set()
    until(ended(jobs, job.id))
    assert jobs.get(job.id).status is JobStatus.COMPLETED  # type: ignore[union-attr]


def test_qa_working_on_a_handed_over_job_shows_as_reviewing() -> None:
    floor = Presences(("qa",))
    floor.note(Event(BASE, "qa", "tool", "repo.diff", "j1", review=True))
    assert floor.presence("qa").state is State.REVIEWING
    floor.note(Event(BASE, "qa", "tool", "repo.diff", "j2"))
    assert floor.presence("qa").state is State.WORKING


# --- enforced QA ---------------------------------------------------------------------------------


def test_a_code_change_goes_to_qa_and_a_pass_makes_it_verified_with_one_report(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _floor, told, _states = world
    job = team.assign("engineer", CODE, project="ghumr", origin="telegram")
    until(ended(jobs, job.id))
    (check,) = qa_jobs(jobs)
    assert (check.member, check.parent, check.qa_for) == ("qa", job.id, job.id)
    assert check.read_only is False  # her own tools never write; she may run repo.run
    assert "src/header.tsx" in check.brief
    done = jobs.get(job.id)
    assert done is not None
    assert done.status is JobStatus.VERIFIED
    assert done.verification is Verification.VERIFIED
    assert "QA passed (Ananya Iyer)" in done.result
    mine = [text for origin, text in told if origin == "telegram"]
    assert len(mine) == 1
    assert "QA passed" in mine[0]


def test_the_report_waits_while_qa_checks(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, floor, told, _states = world
    floor.qa_gate.clear()
    job = team.assign("engineer", CODE, project="ghumr", origin="telegram")
    until(lambda: bool(qa_jobs(jobs)) and qa_jobs(jobs)[0].status.is_in_flight)
    assert jobs.get(job.id).status is JobStatus.UNDER_REVIEW  # type: ignore[union-attr]
    assert team.wait([job.id], timeout=0.2)[0].status is JobStatus.UNDER_REVIEW
    assert told == []
    with pytest.raises(TeamError, match="waiting for its QA check"):
        team.pause(job.id)
    floor.qa_gate.set()
    until(ended(jobs, job.id))
    assert len(told) == 1


def test_a_qa_fail_reports_qa_failed_and_marks_the_job_failed_qa(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, floor, told, _states = world
    floor.qa_says = "FAIL: the mobile menu no longer opens."
    job = team.assign("engineer", CODE, project="ghumr", origin="telegram")
    until(ended(jobs, job.id))
    until(lambda: all(not j.status.is_open for j in qa_jobs(jobs)))
    done = jobs.get(job.id)
    assert done is not None
    assert done.status is JobStatus.FAILED
    assert done.verification is Verification.FAILED_QA
    assert done.result.startswith("QA failed: the mobile menu no longer opens.")
    assert any(s.kind == "qa" and "QA failed" in s.detail for s in done.steps)
    (text,) = [t for o, t in told if o == "telegram"]
    assert "QA failed: the mobile menu no longer opens." in text
    assert len(qa_jobs(jobs)) == 1  # QA's own job never starts another check


def test_with_qa_switched_off_the_change_completes_unchecked_and_says_so(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _floor, told, _states = world
    team.set_enabled("qa", enabled=False)
    job = team.assign("engineer", CODE, project="ghumr", origin="telegram")
    until(ended(jobs, job.id))
    done = jobs.get(job.id)
    assert done is not None
    assert done.status is JobStatus.COMPLETED
    assert done.verification is Verification.UNCHECKED
    assert "Ananya Iyer is switched off" in done.result
    assert qa_jobs(jobs) == []
    assert len([t for o, t in told if o == "telegram"]) == 1


def test_without_the_setting_or_without_a_code_change_nothing_goes_to_qa(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, floor, told, states = world
    job = team.assign("engineer", "read the logs", project="ghumr")
    until(ended(jobs, job.id))
    assert jobs.get(job.id).status is JobStatus.COMPLETED  # type: ignore[union-attr]
    team.shutdown()
    off = build(MemoryJobs(), floor, told, states, enforce=False)
    try:
        other = off.assign("engineer", CODE, project="ghumr")
        until(ended(off.wiring.jobs, other.id))  # type: ignore[arg-type]
        assert off.job(other.id).status is JobStatus.COMPLETED  # type: ignore[union-attr]
    finally:
        off.shutdown()


def test_a_restart_completes_a_held_job_whose_check_is_gone(world) -> None:  # type: ignore[no-untyped-def]
    _team, jobs, floor, told, states = world
    held = Job(id="h1", member="engineer", title="t", brief="b", created_at=BASE, origin="tg")
    jobs.save(held.under_review("Header changed."))
    again = build(jobs, floor, told, states)
    try:
        done = jobs.get("h1")
        assert done is not None
        assert done.status is JobStatus.COMPLETED
        assert done.verification is Verification.UNCHECKED
        assert "restart" in done.result
    finally:
        again.shutdown()


def test_only_successful_code_writes_count_as_a_code_change() -> None:
    failed = replace(_write(), result=Result.FAILED, error="disk full")
    read = replace(_write("repo.diff"), level=Level(0))
    assert not code_change([failed, read])
    change = code_change([_write(), _write("repo.branch_and_commit")])
    assert change.files == ("src/header.tsx",)
    assert change.repos == ("ghumr",)


# --- over HTTP -----------------------------------------------------------------------------------


@pytest.fixture
def web(world):  # type: ignore[no-untyped-def]
    team, jobs, _floor, _told, _states = world
    app = FastAPI()
    register_workforce_api(app, runtime_for(team))
    register_team_api(app, runtime_for(team))
    return TestClient(app, base_url="http://127.0.0.1:8420"), team, jobs


SAME = {"Origin": "http://127.0.0.1:8420"}


def test_the_switch_endpoint_turns_an_employee_off_and_the_card_says_so(web) -> None:  # type: ignore[no-untyped-def]
    client, team, _jobs = web
    off = client.post(
        "/api/team/producer/enabled", json={"enabled": False, "reason": "on leave"}, headers=SAME
    )
    assert off.status_code == 200
    assert off.json()["enabled"] is False
    assert "switched off" in off.json()["message"]
    card = client.get("/api/team/producer").json()
    assert (card["enabled"], card["state"]) == (False, "paused")
    assert card["disabled_reason"] == "on leave"

    def code(key: str, body: dict[str, object], headers: dict[str, str] = SAME) -> int:
        return client.post(f"/api/team/{key}/enabled", json=body, headers=headers).status_code

    assert code("chief", {"enabled": False}) == 400
    assert code("nobody", {"enabled": True}) == 404
    assert code("qa", {}) == 400
    assert code("qa", {"enabled": False}, {"Origin": "http://evil.example"}) == 403
    assert team.enabled("qa") is True


def test_the_reassign_endpoint_moves_a_failed_job_or_says_why_not(web) -> None:  # type: ignore[no-untyped-def]
    client, _team, jobs = web
    _failed(jobs, "repo.diff")
    refused = client.post("/api/team/jobs/f1/reassign", json={"member": "manager"}, headers=SAME)
    assert refused.status_code == 400
    assert "repo.diff" in refused.json()["message"]
    moved = client.post("/api/team/jobs/f1/reassign", json={"member": "qa"}, headers=SAME)
    assert moved.status_code == 200
    assert moved.json()["member"] == "qa"
    assert "Ananya Iyer" in moved.json()["message"]
    assert client.post("/api/team/jobs/f1/reassign", json={}, headers=SAME).status_code == 400
