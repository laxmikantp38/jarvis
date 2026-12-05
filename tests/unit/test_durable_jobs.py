"""The durable task engine: priority, dependencies, pause, cancel, retry and restart.

The team runs against an in-memory job repository and a fake agent that can be
held at a gate, so every scenario is decided by the dispatcher and nothing else.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime, timedelta, tzinfo
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from aos.app.agent.loop import Outcome, Stopped
from aos.app.team.team import Team, TeamError, Wiring
from aos.domain.execution.action import Result
from aos.domain.team.job import Job, JobStatus, Priority
from aos.domain.team.members import roster

BASE = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)


class MemoryJobs:
    def __init__(self) -> None:
        self.rows: dict[str, Job] = {}
        self._lock = threading.Lock()

    def save(self, job: Job) -> None:
        with self._lock:
            self.rows[job.id] = job

    def get(self, job_id: str) -> Job | None:
        return self.rows.get(job_id)

    def recent(self, limit: int = 60) -> list[Job]:
        return sorted(self.rows.values(), key=lambda j: j.created_at, reverse=True)[:limit]

    def open(self) -> list[Job]:
        return [j for j in list(self.rows.values()) if j.status.is_open]

    def retries_of(self, job_id: str) -> list[Job]:
        return [j for j in list(self.rows.values()) if j.retry_of == job_id]

    def for_project(self, project: str, limit: int = 20) -> list[Job]:
        mine = [j for j in list(self.rows.values()) if j.project == project]
        return sorted(mine, key=lambda j: j.created_at, reverse=True)[:limit]

    def by_status(self, statuses: Iterable[JobStatus]) -> list[Job]:
        wanted = set(statuses)
        found = [j for j in list(self.rows.values()) if j.status in wanted]
        return sorted(found, key=lambda j: j.created_at)


class Desk:
    """Fake agents: a brief of 'gate:x' holds until gate x opens, 'fail' raises."""

    def __init__(self) -> None:
        self.started: list[str] = []
        self.gates: dict[str, threading.Event] = {}
        self.make: Callable[[], object] | None = None

    def gate(self, name: str) -> threading.Event:
        return self.gates.setdefault(name, threading.Event())

    def agent(self) -> SimpleNamespace:
        if self.make is not None:
            return self.make()  # type: ignore[return-value]
        desk = self
        agent = SimpleNamespace(observe=lambda *a: None, stop=lambda: False)

        def handle(request: str) -> Outcome:
            desk.started.append(request)
            if request == "fail":
                msg = "boom"
                raise RuntimeError(msg)
            if request.startswith(("gate:", "flaky:")):
                gate = desk.gate(request)
                while not gate.is_set():
                    if agent.stop():  # a step boundary
                        raise Stopped
                    time.sleep(0.01)
            if request.startswith("flaky:") and desk.started.count(request) == 1:
                msg = "first attempt fails"
                raise RuntimeError(msg)
            return Outcome(reply=f"done {request}")

        agent.handle = handle  # type: ignore[attr-defined]
        agent.waiting_on = lambda: ()  # type: ignore[attr-defined]
        agent.parked_calls = lambda: []  # type: ignore[attr-defined]
        return agent


def until(check: Callable[[], bool], seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.01)
    msg = "condition not reached in time"
    raise AssertionError(msg)


def build(  # noqa: PLR0913 - a test builder with optional knobs
    jobs: MemoryJobs,
    desk: Desk,
    *,
    retries: int = 1,
    executor: object = None,
    zone: tzinfo = UTC,
    notify: Callable[..., None] | None = None,
) -> Team:
    ticks = itertools.count()
    wiring = Wiring(
        executor=executor or SimpleNamespace(registry=SimpleNamespace(all=lambda: [])),  # type: ignore[arg-type]
        talk=lambda *a: None,  # type: ignore[arg-type,return-value]
        now=lambda: BASE + timedelta(seconds=next(ticks)),
        jobs=jobs,  # type: ignore[arg-type]
        notify=notify or (lambda *a: None),
        auto_retry_attempts=retries,
        zone=zone,
    )
    # Patched on the class: recovery at construction already needs the fake agents.
    # The `restore_agents` fixture puts the real method back after each test.
    Team._fresh_agent = lambda self, who, **_: desk.agent()  # type: ignore[method-assign,assignment,return-value]
    return Team(members=roster("Assistant"), wiring=wiring)


@pytest.fixture(autouse=True)
def restore_agents() -> Iterator[None]:
    original = Team._fresh_agent
    yield
    Team._fresh_agent = original  # type: ignore[method-assign]


@pytest.fixture
def world() -> Iterator[tuple[Team, MemoryJobs, Desk]]:
    jobs, desk = MemoryJobs(), Desk()
    team = build(jobs, desk)
    yield team, jobs, desk
    for gate in desk.gates.values():
        gate.set()
    team.shutdown()


def status(jobs: MemoryJobs, job: Job) -> JobStatus:
    return jobs.rows[job.id].status


def fill_desk(team: Team, desk: Desk, member: str = "qa") -> list[Job]:
    """Occupy every worker of one member so later jobs have to queue."""
    held = [team.assign(member, f"gate:hold{n}") for n in range(2)]
    until(lambda: len(desk.started) >= 2)
    return held


# --- the I/O matrix -------------------------------------------------------------


def test_urgent_work_starts_before_older_normal_work(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    fill_desk(team, desk)
    normal = team.assign("qa", "normal work")
    urgent = team.assign("qa", "urgent work", priority="urgent")
    assert status(jobs, normal) is JobStatus.ASSIGNED
    desk.gate("gate:hold0").set()
    until(lambda: status(jobs, urgent) is JobStatus.COMPLETED)
    assert desk.started.index("urgent work") < (
        desk.started.index("normal work") if "normal work" in desk.started else 99
    )


def test_a_job_waits_for_its_dependency(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    first = team.assign("qa", "gate:a")
    until(lambda: "gate:a" in desk.started)
    second = team.assign("qa", "after a", depends_on=first.id)
    time.sleep(0.15)
    assert status(jobs, second) is JobStatus.ASSIGNED
    desk.gate("gate:a").set()
    until(lambda: status(jobs, second) is JobStatus.COMPLETED)


def test_a_failed_dependency_fails_the_dependent_job(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _ = world
    first = team.assign("qa", "fail")
    second = team.assign("qa", "after", depends_on=first.id)
    until(lambda: status(jobs, second) is JobStatus.FAILED)
    assert f"dependency {first.id} did not complete" in jobs.rows[second.id].result


def test_a_dependency_cycle_is_refused_and_named(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _ = world
    jobs.save(
        Job(
            id="eeee0001",
            member="qa",
            title="E",
            brief="E",
            created_at=BASE,
            status=JobStatus.PAUSED,
            depends_on=("dddd0001",),
        )
    )
    with pytest.raises(TeamError, match=r"cycle: dddd0001 -> eeee0001 -> dddd0001"):
        team.assign("qa", "D", depends_on="eeee0001", job_id="dddd0001")
    assert "dddd0001" not in jobs.rows


def test_an_unknown_dependency_is_refused(world) -> None:  # type: ignore[no-untyped-def]
    team, _, _ = world
    with pytest.raises(TeamError, match="no job nope"):
        team.assign("qa", "x", depends_on="nope")


def test_pausing_a_running_job_stops_it_after_a_step_and_resume_finishes_it(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    job = team.assign("qa", "gate:p")
    until(lambda: status(jobs, job) is JobStatus.IN_PROGRESS and "gate:p" in desk.started)
    team.pause(job.id)
    until(lambda: status(jobs, job) is JobStatus.PAUSED)
    desk.gate("gate:p").set()
    team.resume(job.id)
    until(lambda: status(jobs, job) is JobStatus.COMPLETED)
    kinds = [s.kind for s in jobs.rows[job.id].steps]
    assert "paused" in kinds
    assert "resumed" in kinds
    assert desk.started.count("gate:p") == 2  # restarted from its brief, as the same job


def test_a_queued_job_can_be_held_and_released(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    fill_desk(team, desk)
    waiting = team.assign("qa", "later")
    team.pause(waiting.id)
    assert status(jobs, waiting) is JobStatus.PAUSED
    desk.gate("gate:hold0").set()
    desk.gate("gate:hold1").set()
    time.sleep(0.2)
    assert status(jobs, waiting) is JobStatus.PAUSED  # a free worker does not take it
    team.resume(waiting.id)
    until(lambda: status(jobs, waiting) is JobStatus.COMPLETED)


def test_cancelling_a_job_cancels_its_open_children(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    team.assign("qa", "gate:hold0")
    until(lambda: len(desk.started) >= 1)
    parent = team.assign("qa", "gate:parent")
    until(lambda: "gate:parent" in desk.started)
    jobs.save(
        Job(
            id="child001",
            member="qa",
            title="child",
            brief="gate:child",
            created_at=BASE,
            status=JobStatus.ASSIGNED,
            parent=parent.id,
        )
    )
    team.cancel(parent.id)
    until(lambda: status(jobs, parent) is JobStatus.CANCELLED)
    assert jobs.rows["child001"].status is JobStatus.CANCELLED


def test_retry_makes_a_new_linked_attempt_and_leaves_the_original(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _ = world
    job = team.assign("qa", "fail", priority="high", project="ghumr")
    until(lambda: status(jobs, job) is JobStatus.FAILED)
    again = team.retry(job.id)
    assert (again.attempt, again.retry_of, again.priority, again.project) == (
        2,
        job.id,
        Priority.HIGH,
        "ghumr",
    )
    assert status(jobs, job) is JobStatus.FAILED
    assert jobs.rows[job.id].attempt == 1


def test_a_completed_job_cannot_be_retried(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, _ = world
    job = team.assign("qa", "quick")
    until(lambda: status(jobs, job) is JobStatus.COMPLETED)
    with pytest.raises(TeamError, match="only a failed or cancelled"):
        team.retry(job.id)


def _seed(jobs: MemoryJobs, job_id: str, state: JobStatus, attempt: int = 1) -> None:
    jobs.save(
        Job(
            id=job_id,
            member="qa",
            title=job_id,
            brief=f"brief {job_id}",
            created_at=BASE,
            status=state,
            attempt=attempt,
        )
    )


def test_restart_requeues_assigned_and_retries_interrupted_work_once() -> None:
    jobs, desk = MemoryJobs(), Desk()
    _seed(jobs, "queued01", JobStatus.ASSIGNED)
    _seed(jobs, "running1", JobStatus.IN_PROGRESS)
    _seed(jobs, "parked01", JobStatus.WAITING_APPROVAL, attempt=2)
    team = build(jobs, desk)
    try:
        assert jobs.rows["running1"].status is JobStatus.FAILED
        assert jobs.rows["running1"].result == "interrupted by a restart"
        retries = [j for j in jobs.rows.values() if j.retry_of == "running1"]
        assert [r.attempt for r in retries] == [2]
        until(lambda: jobs.rows[retries[0].id].status is JobStatus.COMPLETED)
        until(lambda: jobs.rows["queued01"].status is JobStatus.COMPLETED)
        # attempt 2 is already the last allowed one: it stays failed, no third attempt
        assert jobs.rows["parked01"].status is JobStatus.FAILED
        assert not [j for j in jobs.rows.values() if j.retry_of == "parked01"]
        assert desk.started.count("brief queued01") == 1
        assert desk.started.count("brief running1") == 1  # the same attempt never reruns
    finally:
        team.shutdown()


def test_paused_jobs_stay_paused_across_a_restart() -> None:
    jobs, desk = MemoryJobs(), Desk()
    _seed(jobs, "held0001", JobStatus.PAUSED)
    team = build(jobs, desk)
    try:
        time.sleep(0.15)
        assert jobs.rows["held0001"].status is JobStatus.PAUSED
        assert desk.started == []
    finally:
        team.shutdown()


# --- fields ---------------------------------------------------------------------


def test_delegate_fields_are_stored_and_checked(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    fill_desk(team, desk)
    job = team.assign(
        "qa",
        "brief",
        project="Bazaar",
        priority="high",
        deadline="2026-12-01",
        expected_output="a pull request",
    )
    stored = jobs.rows[job.id]
    assert stored.project == "bazaar"
    assert stored.priority is Priority.HIGH
    assert stored.deadline == datetime(2026, 12, 1, 23, 59, 59, tzinfo=UTC)
    assert stored.expected_output == "a pull request"
    for bad in ({"project": "other"}, {"priority": "asap"}, {"deadline": "soon"}):
        with pytest.raises(TeamError):
            team.assign("qa", "x", **bad)


def test_an_overdue_job_is_noted_once_and_not_cancelled(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    fill_desk(team, desk)
    late = team.assign("qa", "late", deadline="2000-01-01T00:00:00+00:00")
    for _ in range(3):
        team.board()
    stored = jobs.rows[late.id]
    assert [s.kind for s in stored.steps].count("overdue") == 1
    assert stored.status.is_open
    assert stored.is_overdue(BASE + timedelta(days=9999))


def test_the_step_log_keeps_the_last_two_hundred_entries() -> None:
    from aos.domain.team.job import Step

    job = Job(id="x", member="qa", title="t", brief="b", created_at=BASE)
    for n in range(250):
        job = job.noted(Step(BASE, "tool", str(n)))
    assert len(job.steps) == 200
    assert job.steps[-1].detail == "249"


def test_old_status_names_read_as_the_new_ones() -> None:
    assert JobStatus("queued") is JobStatus.ASSIGNED
    assert JobStatus("working") is JobStatus.IN_PROGRESS
    assert JobStatus("waiting") is JobStatus.WAITING_APPROVAL
    assert JobStatus("done") is JobStatus.COMPLETED
    assert "done" in JobStatus.COMPLETED.stored_names


# --- the office endpoints -------------------------------------------------------


def _office(team: Team):  # type: ignore[no-untyped-def]
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from aos.entrypoints.api.floor import register_floor

    runtime = SimpleNamespace(
        team=team, settings=SimpleNamespace(server=SimpleNamespace(port=8420))
    )
    app = FastAPI()
    register_floor(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8420")


SAME = {"origin": "http://127.0.0.1:8420"}


def test_the_job_endpoints_pause_resume_cancel_and_retry(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    fill_desk(team, desk)
    client = _office(team)
    job = team.assign("qa", "later")
    paused = client.post(f"/api/jobs/{job.id}/pause", headers=SAME)
    assert paused.json()["status"] == "paused"
    assert client.post(f"/api/jobs/{job.id}/resume", headers=SAME).json()["status"] == "assigned"
    cancelled = client.post(f"/api/jobs/{job.id}/cancel", headers=SAME)
    assert cancelled.json()["status"] == "cancelled"
    retried = client.post(f"/api/jobs/{job.id}/retry", headers=SAME).json()
    assert jobs.rows[retried["job"]].retry_of == job.id


def test_the_job_endpoints_refuse_other_origins_and_bad_requests(world) -> None:  # type: ignore[no-untyped-def]
    team, _, _ = world
    client = _office(team)
    job = team.assign("qa", "x")
    assert client.post(f"/api/jobs/{job.id}/cancel").status_code == 403
    evil = {"origin": "http://evil.example"}
    assert client.post(f"/api/jobs/{job.id}/cancel", headers=evil).status_code == 403
    assert client.post(f"/api/jobs/{job.id}/explode", headers=SAME).status_code == 404
    refused = client.post("/api/jobs/nosuchjob/pause", headers=SAME)
    assert refused.status_code == 400
    assert "no job" in refused.json()["message"]


# --- review fixes -----------------------------------------------------------------


@pytest.fixture
def quick_polls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aos.app.team.team.POLL_SECONDS", 0.01)


def test_a_real_agent_stops_before_its_next_step() -> None:
    import json

    from aos.app.agent.loop import Agent
    from aos.domain.execution.action import Action
    from aos.domain.execution.permission import Level
    from aos.ports.model import Completion

    asked: list[int] = []
    flag = {"stop": False}

    def talk(*_: object) -> Completion:
        asked.append(1)
        flag["stop"] = True  # the owner pauses during step 1
        call = [{"type": "tool_use", "id": "t1", "name": "x.y", "input": {}}]
        return Completion(json.dumps(call), "fake")

    action = Action(
        id="a",
        tool="x.y",
        level=Level.OBSERVE,
        inputs={},
        started_at=BASE,
        finished_at=BASE,
        result=Result.SUCCEEDED,
        fingerprint="f",
    )
    executor = SimpleNamespace(
        registry=SimpleNamespace(
            all=lambda: [], usable=lambda n: SimpleNamespace(level=Level.OBSERVE)
        ),
        run=lambda *a, **k: action,
    )
    agent = Agent(executor=executor, talk=talk, stop=lambda: flag["stop"])  # type: ignore[arg-type]
    with pytest.raises(Stopped):
        agent.handle("go")
    assert len(asked) == 1


def _waiter(team: Team, ids: list[str]) -> tuple[threading.Thread, list[list[Job]]]:
    found: list[list[Job]] = []
    thread = threading.Thread(target=lambda: found.append(team.wait(ids, timeout=20)), daemon=True)
    thread.start()
    return thread, found


def test_wait_keeps_blocking_while_a_job_is_queued_or_paused(world, quick_polls) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    fill_desk(team, desk)
    queued = team.assign("qa", "later")
    held = team.assign("qa", "held")
    team.pause(held.id)
    thread, found = _waiter(team, [queued.id, held.id])
    time.sleep(0.2)
    assert thread.is_alive()  # one is queued behind capacity, the other is paused
    desk.gate("gate:hold0").set()
    desk.gate("gate:hold1").set()
    until(lambda: status(jobs, queued) is JobStatus.COMPLETED)
    time.sleep(0.2)
    assert thread.is_alive()  # still paused
    team.resume(held.id)
    thread.join(5)
    assert not thread.is_alive()
    assert {j.status for j in found[0]} == {JobStatus.COMPLETED}


def test_delegate_stores_the_new_fields_and_refuses_bad_ones(world) -> None:  # type: ignore[no-untyped-def]
    from aos.app.team.tools import Delegate

    team, jobs, desk = world
    fill_desk(team, desk)
    first = team.assign("qa", "base")
    result = Delegate(team).invoke(
        {
            "member": "qa",
            "brief": "more",
            "priority": "urgent",
            "depends_on": first.id.upper(),
            "deadline": "2026-12-01T17",
            "project": "ghumr",
        }
    )
    assert result.ok
    stored = jobs.rows[result.outputs["job_id"]]
    assert stored.priority is Priority.URGENT
    assert stored.depends_on == (first.id,)
    assert stored.deadline == datetime(2026, 12, 1, 17, tzinfo=UTC)  # the hour is kept
    assert stored.project == "ghumr"
    bad = Delegate(team).invoke({"member": "qa", "brief": "x", "priority": "whenever"})
    assert not bad.ok
    assert "priority" in bad.error


def test_a_restart_with_no_retries_leaves_the_job_failed() -> None:
    jobs, desk = MemoryJobs(), Desk()
    _seed(jobs, "running1", JobStatus.IN_PROGRESS)
    team = build(jobs, desk, retries=0)
    try:
        assert jobs.rows["running1"].status is JobStatus.FAILED
        assert not [j for j in jobs.rows.values() if j.retry_of]
    finally:
        team.shutdown()


def test_a_bare_date_deadline_uses_the_configured_zone() -> None:
    from aos.app.team.jobspec import parse_deadline

    zone = ZoneInfo("Asia/Kolkata")
    assert parse_deadline("2026-12-01", zone) == datetime(2026, 12, 1, 18, 29, 59, tzinfo=UTC)
    assert parse_deadline("2026-12-01T17:30", zone) == datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _intake(team: Team):  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from tests.unit.test_intake import build as build_intake
    from tests.unit.test_intake import message

    intake, _, _ = build_intake()
    return replace(intake, team=team), message


def test_intake_controls_a_job_by_id_and_leaves_other_sentences_to_the_team(  # type: ignore[no-untyped-def]
    world, quick_polls
) -> None:
    team, jobs, desk = world
    fill_desk(team, desk)
    job = team.assign("qa", "later")
    intake, message = _intake(team)
    replies: list[str] = []
    intake.handle(message(f"pause {job.id}"), replies.append)
    assert "paused" in replies[-1]
    assert status(jobs, job) is JobStatus.PAUSED
    intake.handle(message("cancel my 3pm meeting"), replies.append)
    assert "cancel my 3pm meeting" in desk.started  # went to the chief, not a job command
    assert "no job" not in replies[-1]


class Parker:
    """A fake agent whose first turn parks on two approvals at once."""

    def __init__(self) -> None:
        self.pending = ["r1", "r2"]
        self.resumed: list[str] = []
        self.observe = lambda *a: None
        self.stop = lambda: False

    def handle(self, request: str) -> Outcome:
        asks = tuple(
            SimpleNamespace(request=SimpleNamespace(id=i), describe=lambda i=i: f"wait {i}")
            for i in self.pending
        )
        return Outcome(reply="need you", waiting=asks)  # type: ignore[arg-type]

    def waiting_on(self) -> tuple[str, ...]:
        return tuple(self.pending)

    def parked_calls(self) -> list[tuple[str, dict[str, str]]]:
        return []

    def resume(self, approval_id: str, *, granted: bool) -> Outcome | None:
        self.resumed.append(approval_id)
        self.pending.remove(approval_id)
        return None if self.pending else Outcome(reply="all done")


def _parked_world() -> tuple[Team, MemoryJobs, Parker, list[tuple[str, bool]]]:
    jobs, desk, parker = MemoryJobs(), Desk(), Parker()
    refused: list[tuple[str, bool]] = []
    desk.make = lambda: parker
    executor = SimpleNamespace(
        registry=SimpleNamespace(all=lambda: []),
        decide=lambda rid, *, granted, via: refused.append((rid, granted)),
    )
    return build(jobs, desk, executor=executor), jobs, parker, refused


def test_two_approvals_in_one_turn_park_again_and_then_finish() -> None:
    team, jobs, parker, _ = _parked_world()
    try:
        job = team.assign("qa", "needs two taps")
        until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
        assert team.decided("r1", granted=True)
        until(
            lambda: (
                status(jobs, job) is JobStatus.WAITING_APPROVAL
                and jobs.rows[job.id].approvals == ("r2",)
            )
        )
        assert team.decided("r2", granted=True)
        until(lambda: status(jobs, job) is JobStatus.COMPLETED)
        assert parker.resumed == ["r1", "r2"]
    finally:
        team.shutdown()


def test_job_waiting_on_finds_assigned_and_chat_jobs_only_while_parked() -> None:
    team, jobs, _parker, _ = _parked_world()
    try:
        assigned = team.assign("qa", "needs two taps")
        until(lambda: status(jobs, assigned) is JobStatus.WAITING_APPROVAL)
        found = team.job_waiting_on("r1")
        assert found is not None
        assert found.id == assigned.id
        assert team.job_waiting_on("nope") is None
        assert team.decided("r1", granted=True)
        until(lambda: jobs.rows[assigned.id].approvals == ("r2",))
        assert team.job_waiting_on("r1") is None  # no longer one of its parked approvals
        assert team.decided("r2", granted=True)
        until(lambda: status(jobs, assigned) is JobStatus.COMPLETED)
        assert team.job_waiting_on("r2") is None
    finally:
        team.shutdown()


def test_job_waiting_on_finds_a_parked_chat_job() -> None:
    team, jobs, _parker, _ = _parked_world()
    try:
        chat = team.talk("chief", "push it")
        until(lambda: status(jobs, chat) is JobStatus.WAITING_APPROVAL)
        found = team.job_waiting_on("r2")
        assert found is not None
        assert found.id == chat.id
        assert found.member == "chief"
    finally:
        team.shutdown()


def test_cancelling_a_parked_job_withdraws_its_approvals() -> None:
    team, jobs, parker, refused = _parked_world()
    try:
        job = team.assign("qa", "needs two taps")
        until(lambda: status(jobs, job) is JobStatus.WAITING_APPROVAL)
        team.cancel(job.id)
        assert status(jobs, job) is JobStatus.CANCELLED
        assert sorted(refused) == [("r1", False), ("r2", False)]
        assert not team.decided("r1", granted=True)
        assert parker.resumed == []
    finally:
        team.shutdown()


def test_dependents_follow_a_dependency_that_was_retried_at_restart() -> None:
    jobs, desk = MemoryJobs(), Desk()
    _seed(jobs, "dep00001", JobStatus.IN_PROGRESS)
    jobs.save(
        Job(
            id="after001",
            member="qa",
            title="after",
            brief="after",
            created_at=BASE,
            status=JobStatus.ASSIGNED,
            depends_on=("dep00001",),
        )
    )
    team = build(jobs, desk)
    try:
        until(lambda: jobs.rows["after001"].status is JobStatus.COMPLETED)
        assert jobs.rows["dep00001"].status is JobStatus.FAILED
    finally:
        team.shutdown()


def test_dependents_follow_a_dependency_that_was_retried_by_hand(world) -> None:  # type: ignore[no-untyped-def]
    team, jobs, desk = world
    dep = team.assign("qa", "flaky:x")
    until(lambda: "flaky:x" in desk.started)
    after = team.assign("qa", "after", depends_on=dep.id)
    team.pause(after.id)  # held while the dependency fails
    desk.gate("flaky:x").set()
    until(lambda: status(jobs, dep) is JobStatus.FAILED)
    again = team.retry(dep.id)
    until(lambda: status(jobs, again) is JobStatus.COMPLETED)
    team.resume(after.id)
    until(lambda: status(jobs, after) is JobStatus.COMPLETED)


def test_only_the_lead_is_retried_when_a_lead_and_its_child_were_cut_short() -> None:
    jobs, desk = MemoryJobs(), Desk()
    _seed(jobs, "lead0001", JobStatus.IN_PROGRESS)
    jobs.save(
        Job(
            id="kid00001",
            member="qa",
            title="kid",
            brief="kid",
            created_at=BASE,
            status=JobStatus.IN_PROGRESS,
            parent="lead0001",
        )
    )
    team = build(jobs, desk)
    try:
        assert jobs.rows["kid00001"].status is JobStatus.FAILED
        assert [j.attempt for j in jobs.rows.values() if j.retry_of == "lead0001"] == [2]
        assert not [j for j in jobs.rows.values() if j.retry_of == "kid00001"]
    finally:
        team.shutdown()


def _seed_old(jobs: MemoryJobs, job_id: str, state: JobStatus, hours: int, approvals=()) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    _seed(jobs, job_id, state)
    jobs.save(
        replace(
            jobs.rows[job_id],
            created_at=BASE + timedelta(seconds=10) - timedelta(hours=hours),
            approvals=tuple(approvals),
        )
    )


def _executor(refused: list[str]):  # type: ignore[no-untyped-def]
    return SimpleNamespace(
        registry=SimpleNamespace(all=lambda: []),
        decide=lambda rid, granted, via: refused.append(rid),
    )


def test_a_restart_closes_parked_jobs_and_withdraws_their_approvals() -> None:
    jobs, desk, refused = MemoryJobs(), Desk(), []
    _seed_old(jobs, "wait1", JobStatus.WAITING_APPROVAL, 1, approvals=["req1"])
    _seed_old(jobs, "wait2", JobStatus.WAITING_INPUT, 1)
    team = build(jobs, desk, executor=_executor(refused))
    try:
        for name in ("wait1", "wait2"):
            assert jobs.rows[name].status is JobStatus.FAILED
            assert jobs.rows[name].result == "closed by a restart while waiting for you"
        assert not [j for j in jobs.rows.values() if j.retry_of]
        assert refused == ["req1"]
        assert (team.closed_waiting, team.closed_stale) == (2, 0)
        assert desk.started == []
    finally:
        team.shutdown()


def test_a_restart_retries_recent_running_jobs_but_not_stale_ones() -> None:
    jobs, desk = MemoryJobs(), Desk()
    _seed_old(jobs, "recent1", JobStatus.IN_PROGRESS, 1)
    _seed_old(jobs, "stale1", JobStatus.IN_PROGRESS, 7)
    team = build(jobs, desk)
    try:
        assert [j.attempt for j in jobs.rows.values() if j.retry_of == "recent1"] == [2]
        assert jobs.rows["stale1"].status is JobStatus.FAILED
        assert jobs.rows["stale1"].result == "interrupted by a restart"
        assert not [j for j in jobs.rows.values() if j.retry_of == "stale1"]
        assert (team.closed_waiting, team.closed_stale) == (0, 1)
    finally:
        team.shutdown()
