"""The global pause and the emergency stop: what they reach, that they persist, and who may ask.

The team is the real one (real dispatcher, fake agents); the scheduler, the autopilot, the
API and Telegram's commands run on fakes. Nothing is sent and nothing reads a real key.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.system.settings import Settings
from aos.app.agent.loop import Outcome
from aos.app.intake.router import Intake
from aos.app.marketing.autopilot import Autopilot
from aos.app.scheduling.scheduler import Scheduler
from aos.app.system.actions import ActionResult, SystemActions
from aos.app.system.state import SystemState
from aos.app.team.team import Team
from aos.domain.team.job import Job, JobStatus, Step
from aos.domain.work.event import EventType
from aos.entrypoints.api.overview_pages import _paused
from aos.entrypoints.api.system_api import register_system_api
from aos.ports.channel import InboundMessage
from tests.unit.test_durable_jobs import BASE, Desk, MemoryJobs, build, status, until
from tests.unit.test_intake import NOW
from tests.unit.test_intake import build as build_intake
from tests.unit.test_scheduler import KOLKATA, FakeTriggers, RecordingNotifier, a_trigger

SAME = {"Origin": "http://127.0.0.1:8420"}


# --- the system actions on a real team ---------------------------------------------------


@dataclass
class Station:
    team: Team
    jobs: MemoryJobs
    desk: Desk
    state: SystemState
    actions: SystemActions
    audit: list[Any] = field(default_factory=list)
    feed: list[tuple[str, dict[str, object]]] = field(default_factory=list)
    alarm: list[bool] = field(default_factory=lambda: [False])
    caught_up: list[int] = field(default_factory=list)


@pytest.fixture
def station(tmp_path: Path) -> Iterator[Station]:
    jobs, desk = MemoryJobs(), Desk()
    team = build(jobs, desk)
    state = SystemState(tmp_path / "state" / "system.json")
    team.wiring = replace(team.wiring, paused=lambda: state.paused)
    audit: list[Any] = []
    feed: list[tuple[str, dict[str, object]]] = []
    ringing = [True]
    caught: list[int] = []

    def silence() -> str | None:
        was, ringing[0] = ringing[0], False
        return "Alarm off." if was else None

    actions = SystemActions(
        state=state,
        team=team,
        waking=SimpleNamespace(acknowledge=silence),  # type: ignore[arg-type]
        events=SimpleNamespace(append=audit.append),  # type: ignore[arg-type]
        announce=lambda kind, data: feed.append((kind, data)),
        now=team.wiring.now,
        on_resume=lambda: caught.append(1),
    )
    yield Station(team, jobs, desk, state, actions, audit, feed, ringing, caught)
    for gate in desk.gates.values():
        gate.set()
    team.shutdown()


def three_engineer_jobs(s: Station) -> tuple[Job, Job, Job]:
    """Two running (the desk holds two workers) and one queued behind them."""
    one = s.team.assign("qa", "gate:one")
    two = s.team.assign("qa", "gate:two")
    until(lambda: status(s.jobs, one) is JobStatus.IN_PROGRESS)
    until(lambda: status(s.jobs, two) is JobStatus.IN_PROGRESS)
    three = s.team.assign("qa", "gate:three")
    assert status(s.jobs, three) is JobStatus.ASSIGNED
    return one, two, three


class TestPause:
    def test_running_jobs_park_after_their_step_and_queued_ones_wait(
        self, station: Station
    ) -> None:
        one, two, three = three_engineer_jobs(station)

        said = station.actions.pause()

        assert said.paused and said.jobs == 2
        assert station.state.paused is True
        until(lambda: status(station.jobs, one) is JobStatus.PAUSED)
        until(lambda: status(station.jobs, two) is JobStatus.PAUSED)
        # The freed workers did not take the queued job: nobody picks new work in a pause.
        assert status(station.jobs, three) is JobStatus.ASSIGNED
        assert "gate:three" not in station.desk.started

    def test_a_job_assigned_during_a_pause_waits_until_it_ends(self, station: Station) -> None:
        station.actions.pause()
        late = station.team.assign("qa", "gate:late")
        assert status(station.jobs, late) is JobStatus.ASSIGNED
        assert station.desk.started == []

        station.actions.resume()
        until(lambda: status(station.jobs, late) is JobStatus.IN_PROGRESS)

    def test_resume_puts_back_what_the_pause_held_and_leaves_the_owners_own_pauses(
        self, station: Station
    ) -> None:
        earlier = Job(
            "mine",
            "qa",
            "paused by me",
            "b",
            BASE - timedelta(hours=3),
            status=JobStatus.PAUSED,
            steps=(Step(BASE - timedelta(hours=2), "paused", "job paused"),),
        )
        station.jobs.save(earlier)
        one, two, _three = three_engineer_jobs(station)
        station.actions.pause()
        until(lambda: status(station.jobs, one) is JobStatus.PAUSED)
        until(lambda: status(station.jobs, two) is JobStatus.PAUSED)

        said = station.actions.resume()

        assert said.paused is False and said.jobs == 2
        assert station.state.paused is False
        assert station.jobs.rows["mine"].status is JobStatus.PAUSED  # his own pause stays
        until(lambda: status(station.jobs, one) is JobStatus.IN_PROGRESS)
        until(lambda: status(station.jobs, two) is JobStatus.IN_PROGRESS)
        assert station.caught_up == [1]  # the schedule is caught up the way a restart does

    def test_resume_while_a_job_is_still_finishing_its_step_lets_it_carry_on(
        self, station: Station
    ) -> None:
        one = station.team.assign("qa", "gate:one")
        until(lambda: status(station.jobs, one) is JobStatus.IN_PROGRESS)
        station.actions.pause()
        assert station.team.stopping(one.id)

        station.actions.resume()

        assert not station.team.stopping(one.id)
        station.desk.gate("gate:one").set()
        until(lambda: status(station.jobs, one) is JobStatus.COMPLETED)

    def test_the_pause_is_audited_and_announced(self, station: Station) -> None:
        station.actions.pause(pause_alarms=True, by="phone")
        station.actions.resume(by="phone")

        kinds = [e.type for e in station.audit]
        assert kinds == [EventType.SYSTEM_PAUSED, EventType.SYSTEM_RESUMED]
        assert station.audit[0].payload["by"] == "phone"
        assert station.audit[0].payload["pause_alarms"] == "True"
        assert [(k, d["kind"]) for k, d in station.feed] == [
            ("system.health_changed", "paused"),
            ("system.health_changed", "resumed"),
        ]

    def test_pausing_twice_or_resuming_when_running_is_harmless(self, station: Station) -> None:
        assert station.actions.resume().message == "Nothing is paused."
        station.actions.pause()
        assert station.actions.pause().message.startswith("Already paused")
        assert len(station.audit) == 1  # the second pause was not a new event

    def test_the_pause_survives_a_restart(self, station: Station, tmp_path: Path) -> None:
        station.actions.pause(pause_alarms=True)
        reborn = SystemState(tmp_path / "state" / "system.json")
        assert reborn.paused and reborn.state.pause_alarms


class TestPauseDetails:
    def test_a_pause_that_holds_alarms_keeps_doing_so_when_paused_again_or_stopped(
        self, station: Station
    ) -> None:
        station.actions.pause(pause_alarms=True)
        station.actions.pause()
        assert station.state.state.pause_alarms is True
        station.actions.emergency_stop()
        assert station.state.state.pause_alarms is True
        station.actions.resume()
        station.actions.pause()
        assert station.state.state.pause_alarms is False  # a fresh pause starts clean

    def test_a_pause_that_holds_alarms_silences_one_that_is_ringing(self, station: Station) -> None:
        assert station.alarm == [True]
        station.actions.pause()
        assert station.alarm == [True]  # a plain pause leaves alarms alone
        station.actions.pause(pause_alarms=True)
        assert station.alarm == [False]

    def test_pause_resume_and_stop_from_several_threads_stay_consistent(
        self, station: Station
    ) -> None:
        import threading

        errors: list[BaseException] = []

        def hammer(n: int) -> None:
            try:
                for _ in range(10):
                    (station.actions.pause, station.actions.resume, station.actions.emergency_stop)[
                        n % 3
                    ]()
            except BaseException as failure:
                errors.append(failure)

        threads = [threading.Thread(target=hammer, args=(n,)) for n in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(20)
        assert errors == []
        kinds = [e.type for e in station.audit]
        assert kinds.count(EventType.SYSTEM_PAUSED) >= 1
        # Every resume that did anything followed a pause: the audit trail never goes backwards.
        paused = False
        for kind in kinds:
            if kind is EventType.SYSTEM_RESUMED:
                assert paused
            paused = kind is not EventType.SYSTEM_RESUMED

    def test_a_resumed_chat_job_keeps_its_thread(self) -> None:
        jobs, desk = MemoryJobs(), Desk()
        team = build(jobs, desk)
        heard: list[str] = []
        chat = SimpleNamespace(
            observe=lambda *a: None,
            stop=lambda: False,
            handle=lambda request: (heard.append(request), Outcome(reply="ok"))[1],
            waiting_on=lambda: (),
        )
        try:
            held = Job(
                "c1",
                "qa",
                "t",
                "b",
                BASE,
                status=JobStatus.PAUSED,
                project="ghumr",
                read_only=True,
            )
            jobs.save(held)
            team._chat_jobs.add("c1")
            team._chats["qa:ghumr:ro"] = chat  # type: ignore[assignment]
            team.resume("c1")
            until(lambda: heard != [])
        finally:
            team.shutdown()

    def test_the_host_does_not_tick_alarms_during_a_pause_that_holds_them(self) -> None:
        from aos.entrypoints.service.host import ServiceHost

        ticks: list[str] = []
        state = SystemState(Path("unused-never-written.json"))
        state._state = state._state.__class__(paused=True, pause_alarms=True, since=BASE)
        runtime = SimpleNamespace(
            scheduler=SimpleNamespace(tick=lambda now: ticks.append("scheduler")),
            footage_watch=SimpleNamespace(run_if_due=lambda now: ticks.append("footage")),
            autopilot=SimpleNamespace(run_if_due=lambda now: False),
            waking=SimpleNamespace(tick=lambda: ticks.append("waking")),
            notifier=SimpleNamespace(release_due=lambda: 0),
            bus=SimpleNamespace(flush_due=lambda: None),
            heartbeat=SimpleNamespace(beat=lambda: None),
            usage=SimpleNamespace(prune=lambda days: 0),
            system=SimpleNamespace(state=state),
        )
        host = ServiceHost.__new__(ServiceHost)
        host._usage_pruned = host._events_pruned = "x"
        host._settings = SimpleNamespace(environment="dev")  # type: ignore[assignment]
        host._backup_if_due = lambda: None  # type: ignore[method-assign]
        host._prune_usage_if_due = lambda r: None  # type: ignore[method-assign]
        host._prune_events_if_due = lambda r: None  # type: ignore[method-assign]
        host._work(runtime)  # type: ignore[arg-type]
        assert ticks == ["scheduler"]  # no footage run, and no alarm escalation
        state._state = state._state.__class__(paused=True, pause_alarms=False, since=BASE)
        ticks.clear()
        host._work(runtime)  # type: ignore[arg-type]
        assert ticks == ["scheduler", "waking"]


class TestWorkersGate:
    def test_no_worker_picks_a_job_while_the_gate_is_closed(self) -> None:
        jobs, desk = MemoryJobs(), Desk()
        team = build(jobs, desk)
        closed = [True]
        team.wiring = replace(team.wiring, paused=lambda: closed[0])
        try:
            job = team.assign("qa", "gate:x")
            assert status(jobs, job) is JobStatus.ASSIGNED
            closed[0] = False
            team.kick()
            until(lambda: status(jobs, job) is JobStatus.IN_PROGRESS)
        finally:
            desk.gate("gate:x").set()
            team.shutdown()

    def test_an_approval_granted_during_a_pause_parks_the_job_after_one_step(self) -> None:
        jobs, desk = MemoryJobs(), Desk()
        team = build(jobs, desk)
        team.wiring = replace(team.wiring, paused=lambda: True)
        try:
            job = Job("p1", "qa", "t", "b", BASE, status=JobStatus.WAITING_APPROVAL)
            jobs.save(job)
            agent = SimpleNamespace(
                waiting_on=lambda: ("ap1",), stop=lambda: False, resume=lambda *a, **k: None
            )
            team._agents["p1"] = agent  # type: ignore[assignment]
            assert team.decided("ap1", granted=True)
            assert "p1" in team._stops or status(jobs, job) is not JobStatus.WAITING_APPROVAL
        finally:
            team.shutdown()

    def test_start_up_counts_the_jobs_it_put_back_in_the_queue(self) -> None:
        jobs, desk = MemoryJobs(), Desk()
        jobs.save(Job("r1", "qa", "cut short", "b", BASE, status=JobStatus.IN_PROGRESS))
        jobs.save(Job("q1", "qa", "queued", "b", BASE, status=JobStatus.ASSIGNED))
        jobs.save(Job("n1", "qa", "new", "b", BASE, status=JobStatus.CREATED))
        jobs.save(Job("d1", "qa", "done", "b", BASE, status=JobStatus.COMPLETED))
        team = build(jobs, desk)
        try:
            assert team.recovered == 3  # the retried one, the queued one and the new one
        finally:
            team.shutdown()


class TestEmergencyStop:
    def test_it_pauses_cancels_every_open_job_and_silences_the_alarm(
        self, station: Station
    ) -> None:
        one, two, three = three_engineer_jobs(station)
        parked = Job("pz", "qa", "waiting", "b", BASE, status=JobStatus.WAITING_APPROVAL)
        station.jobs.save(parked)

        said = station.actions.emergency_stop(by="phone")

        assert said.paused is True
        assert said.jobs == 4
        assert station.state.paused is True
        assert station.alarm == [False]  # silenced
        assert "silenced" in said.message
        until(lambda: status(station.jobs, one) is JobStatus.CANCELLED)
        until(lambda: status(station.jobs, two) is JobStatus.CANCELLED)
        assert status(station.jobs, three) is JobStatus.CANCELLED
        assert station.jobs.rows["pz"].status is JobStatus.CANCELLED
        assert station.jobs.open() == []

    def test_it_is_written_to_the_audit_log(self, station: Station) -> None:
        three_engineer_jobs(station)
        station.actions.emergency_stop(by="owner")
        stop = station.audit[-1]
        assert stop.type is EventType.SYSTEM_EMERGENCY_STOP
        assert stop.payload["cancelled"] == "3"
        assert stop.payload["alarm_silenced"] == "True"
        assert station.feed[-1][1]["kind"] == "emergency_stop"

    def test_nothing_is_deleted_only_cancelled(self, station: Station) -> None:
        one, _two, _three = three_engineer_jobs(station)
        station.actions.emergency_stop()
        until(lambda: status(station.jobs, one) is JobStatus.CANCELLED)
        assert set(station.jobs.rows) >= {one.id}  # still on the board, as cancelled


# --- what the pause reaches elsewhere ----------------------------------------------------


class TestSchedulerGate:
    def scheduler(
        self, tmp_path: Path, *triggers: Any
    ) -> tuple[Scheduler, FakeTriggers, RecordingNotifier, SystemState]:
        from aos.domain.scheduling.trigger import Kind

        repo = FakeTriggers(list(triggers))
        notifier = RecordingNotifier()
        state = SystemState(tmp_path / "s.json")
        scheduler = Scheduler(
            repo,
            notifier,
            KOLKATA,
            may_fire=lambda t: state.may_fire(alarm=t.kind is Kind.ALARM),
        )
        return scheduler, repo, notifier, state

    def both(self) -> tuple[Any, Any]:
        from aos.domain.scheduling.trigger import Kind, NotificationClass

        alarm = a_trigger("wake", kind=Kind.ALARM, notification_class=NotificationClass.NORMAL)
        briefing = a_trigger(
            "brief", kind=Kind.BRIEFING, notification_class=NotificationClass.IMPORTANT
        )
        return alarm, briefing

    def test_a_pause_holds_back_the_schedule_but_alarms_still_ring(self, tmp_path: Path) -> None:
        alarm, briefing = self.both()
        scheduler, _, notifier, state = self.scheduler(tmp_path, alarm, briefing)
        scheduler.prepare(datetime(2026, 8, 29, 18, 0, tzinfo=UTC))
        due = datetime(2026, 8, 30, 0, 30, tzinfo=UTC)
        state.pause(due)

        assert scheduler.tick(due) == 1
        assert [r.dedupe_key.split("@")[0] for r in notifier.requests] == ["wake"]

    def test_pause_alarms_too_holds_everything(self, tmp_path: Path) -> None:
        alarm, briefing = self.both()
        scheduler, _, notifier, state = self.scheduler(tmp_path, alarm, briefing)
        scheduler.prepare(datetime(2026, 8, 29, 18, 0, tzinfo=UTC))
        due = datetime(2026, 8, 30, 0, 30, tzinfo=UTC)
        state.pause(due, pause_alarms=True)

        assert scheduler.tick(due) == 0
        assert notifier.requests == []

    def test_what_was_held_is_left_due_and_fires_on_the_first_tick_after_resume(
        self, tmp_path: Path
    ) -> None:
        alarm, briefing = self.both()
        scheduler, repo, notifier, state = self.scheduler(tmp_path, alarm, briefing)
        scheduler.prepare(datetime(2026, 8, 29, 18, 0, tzinfo=UTC))
        due = datetime(2026, 8, 30, 0, 30, tzinfo=UTC)
        state.pause(due, pause_alarms=True)
        scheduler.tick(due)
        assert repo.get("brief").next_due_at <= due  # type: ignore[union-attr]

        state.resume()
        later = due + timedelta(hours=2)

        # Not catch_up, which would silently drop a reminder that cannot survive downtime.
        assert scheduler.tick(later) == 2
        assert {r.dedupe_key.split("@")[0] for r in notifier.requests} == {"wake", "brief"}
        assert scheduler.tick(later) == 0  # and nothing fires twice

    def test_start_up_catch_up_respects_a_persisted_pause(self, tmp_path: Path) -> None:
        alarm, briefing = self.both()
        scheduler, _, notifier, state = self.scheduler(tmp_path, alarm, briefing)
        scheduler.prepare(datetime(2026, 8, 29, 18, 0, tzinfo=UTC))
        state.pause(BASE, pause_alarms=True)
        assert scheduler.catch_up(datetime(2026, 8, 31, 0, 0, tzinfo=UTC)) == []
        assert notifier.requests == []


class TestAutopilotGate:
    def autopilot(self, tmp_path: Path, paused: list[bool]) -> tuple[Autopilot, list[str]]:
        made: list[str] = []
        pilot = Autopilot(
            assign=lambda member, brief, title, project: made.append(project),
            brands=("ghumr",),
            at=time(9, 30),
            zone=ZoneInfo("Asia/Kolkata"),
            marker=tmp_path / "autopilot",
            paused=lambda: paused[0],
        )
        return pilot, made

    def test_no_run_while_paused_and_the_day_is_not_used_up(self, tmp_path: Path) -> None:
        flag = [True]
        pilot, made = self.autopilot(tmp_path, flag)
        noon = datetime(2026, 11, 29, 6, 30, tzinfo=UTC)  # 12:00 in Kolkata

        assert pilot.run_if_due(noon) is False
        assert made == []
        assert not (tmp_path / "autopilot").exists()

        flag[0] = False  # resumed the same day: it still runs, once
        assert pilot.run_if_due(noon) is True
        assert pilot.run_if_due(noon) is False
        assert made == ["ghumr"]


# --- who may ask, over HTTP --------------------------------------------------------------


class FakeSystem:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def pause(self, *, pause_alarms: bool = False, by: str = "owner") -> ActionResult:
        self.calls.append(("pause", pause_alarms))
        return ActionResult(True, "Paused.", paused=True, jobs=1)

    def resume(self, *, by: str = "owner") -> ActionResult:
        self.calls.append(("resume", by))
        return ActionResult(True, "Resumed.", paused=False, jobs=1)

    def emergency_stop(self, *, by: str = "owner") -> ActionResult:
        self.calls.append(("stop", by))
        return ActionResult(True, "Stopped.", paused=True, jobs=2)


@pytest.fixture
def api() -> tuple[TestClient, FakeSystem]:
    system = FakeSystem()
    runtime = SimpleNamespace(
        settings=Settings(environment="dev", timezone="Asia/Kolkata"),
        health=SimpleNamespace(report=lambda: {"status": "ok", "checks": [], "paused": False}),
        system=system,
    )
    app = FastAPI()
    register_system_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8420"), system


class TestSystemApi:
    def test_health_is_a_plain_read(self, api: tuple[TestClient, FakeSystem]) -> None:
        web, system = api
        answer = web.get("/api/health")
        assert answer.status_code == 200
        assert answer.json()["status"] == "ok"
        assert answer.headers["cache-control"] == "no-store"
        assert system.calls == []

    @pytest.mark.parametrize("path", ["pause", "resume", "stop"])
    def test_a_change_from_anywhere_but_this_interface_is_refused(
        self, api: tuple[TestClient, FakeSystem], path: str
    ) -> None:
        web, system = api
        assert web.post(f"/api/system/{path}", json={"confirm": True}).status_code == 403
        other = {"Origin": "http://evil.example"}
        assert (
            web.post(f"/api/system/{path}", json={"confirm": True}, headers=other).status_code
            == 403
        )
        assert system.calls == []

    def test_pause_and_resume_do_what_they_say(self, api: tuple[TestClient, FakeSystem]) -> None:
        web, system = api
        assert web.post("/api/system/pause", json={}, headers=SAME).json()["paused"] is True
        web.post("/api/system/pause", json={"pause_alarms": True}, headers=SAME)
        assert web.post("/api/system/resume", headers=SAME).json()["paused"] is False
        assert system.calls == [("pause", False), ("pause", True), ("resume", "owner")]

    def test_the_emergency_stop_must_be_confirmed(self, api: tuple[TestClient, FakeSystem]) -> None:
        web, system = api
        assert web.post("/api/system/stop", json={}, headers=SAME).status_code == 400
        assert (
            web.post("/api/system/stop", json={"confirm": "yes"}, headers=SAME).status_code == 400
        )
        assert system.calls == []
        done = web.post("/api/system/stop", json={"confirm": True}, headers=SAME)
        assert done.status_code == 200 and done.json()["jobs"] == 2
        assert system.calls == [("stop", "owner")]


# --- Telegram ----------------------------------------------------------------------------


def say(intake: Intake, text: str) -> str:
    replies: list[str] = []
    intake.handle(InboundMessage("telegram", "1", "42", text, received_at=NOW), replies.append)
    return replies[-1]


class TestTelegramCommands:
    def test_bare_pause_resume_and_stop_are_the_global_ones(self) -> None:
        intake, _, _ = build_intake()
        system = FakeSystem()
        wired = replace(intake, system=system)  # type: ignore[arg-type]

        assert say(wired, "/pause") == "Paused."
        assert say(wired, "/resume") == "Resumed."
        assert say(wired, "/stop") == "Stopped."
        assert system.calls == [("pause", False), ("resume", "telegram"), ("stop", "telegram")]

    def test_a_command_with_a_job_id_is_still_that_one_job(self) -> None:
        intake, _, _ = build_intake()
        system = FakeSystem()
        wired = replace(intake, system=system)  # type: ignore[arg-type]

        assert "team is not running" in say(wired, "/pause 1a2b3c4d")
        assert "team is not running" in say(wired, "/stop 1a2b3c4d")
        assert system.calls == []

    def test_without_the_system_wired_they_fall_back_to_the_jobs(self) -> None:
        intake, _, _ = build_intake()
        assert "team is not running" in say(intake, "/pause").lower()


# --- the interface sees it ---------------------------------------------------------------


def test_the_overview_says_whether_the_system_is_paused() -> None:
    assert _paused(SimpleNamespace()) is False  # type: ignore[arg-type]
    on = SimpleNamespace(system=SimpleNamespace(state=SimpleNamespace(paused=True)))
    assert _paused(on) is True  # type: ignore[arg-type]


def test_the_real_runtime_serves_health_and_keeps_a_pause_in_its_state_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from alembic import command
    from alembic.config import Config

    from aos.common import paths
    from aos.entrypoints.api.app import create_app
    from aos.entrypoints.service.wiring import build as build_runtime

    root = tmp_path / "root"
    (root / "data" / "dev").mkdir(parents=True)
    monkeypatch.setattr(paths, "project_root", lambda: root)
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(paths.database_file("dev")))
    repo_root = Path(__file__).resolve().parents[2]
    config = Config(str(repo_root / "alembic.ini"))
    config.set_main_option("script_location", str(repo_root / "migrations"))
    command.upgrade(config, "head")

    runtime = build_runtime(Settings(environment="dev", timezone="Asia/Kolkata"))
    try:
        web = TestClient(create_app(runtime), base_url="http://127.0.0.1:8420")
        body = web.get("/api/health").json()
        assert body["paused"] is False
        assert {c["key"] for c in body["checks"]} >= {"database", "scheduler", "disk"}
        assert next(c for c in body["checks"] if c["key"] == "database")["status"] == "ok"
        machine = web.get("/api/machine").json()  # the meter on every page
        assert set(machine) >= {"cpu", "memory", "disk"}
        assert all(0.0 <= machine[k] <= 100.0 for k in ("cpu", "memory", "disk"))

        assert web.post("/api/system/pause", json={}, headers=SAME).status_code == 200
        assert web.get("/api/health").json()["paused"] is True
        assert web.get("/api/overview").json()["paused"] is True
        assert SystemState(paths.state_dir("dev") / "system.json").paused is True
        assert any(
            e.type is EventType.SYSTEM_PAUSED for e in runtime.events.recent(10)
        )  # the audit log has it

        assert web.post("/api/system/resume", headers=SAME).json()["paused"] is False
        assert SystemState(paths.state_dir("dev") / "system.json").paused is False
    finally:
        runtime.team.shutdown()
