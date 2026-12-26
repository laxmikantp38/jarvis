"""The header switch: ON / PAUSING / OFF over the global pause, one test per case it must handle.

The team is the real one (real dispatcher, fake agents), as in the pause tests; the notifier is
the real one on a fake channel. Nothing is sent anywhere and no model is asked.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.system.settings import Settings
from aos.app.agent.loop import Outcome, Stopped
from aos.app.intake.router import Intake
from aos.app.scheduling.scheduler import Scheduler
from aos.app.system.actions import SystemActions
from aos.app.system.power import OFF_LINE, PowerState
from aos.app.system.quit import QuitSwitch
from aos.app.system.state import SystemState
from aos.domain.scheduling.trigger import Kind, NotificationClass
from aos.domain.team.job import Job, JobStatus
from aos.entrypoints.api.system_api import register_system_api
from aos.entrypoints.service.system_wiring import _may_fire, switched_off
from aos.ports.channel import InboundMessage
from aos.ports.notification import NotificationRequest
from tests.unit.test_channel_notifier import FakeChannel, notifier
from tests.unit.test_durable_jobs import BASE, status, until
from tests.unit.test_global_pause import SAME, Station, station, three_engineer_jobs
from tests.unit.test_intake import NOW
from tests.unit.test_intake import build as build_intake
from tests.unit.test_scheduler import KOLKATA, FakeTriggers, RecordingNotifier, a_trigger

__all__ = ["station"]  # the shared fixture, imported for its name


def a_report(key: str = "report-1", *, alarm: bool = False) -> NotificationRequest:
    return NotificationRequest(
        dedupe_key=key,
        title=f"Report {key}",
        body="The weekly numbers.",
        notification_class=NotificationClass.IMPORTANT,
        due_at=datetime(2026, 12, 5, 6, 0, tzinfo=UTC),
        alarm=alarm,
    )


def wired(s: Station, **extra: Any) -> SystemActions:
    """The station's actions with the parts turning on reaches, recorded."""
    return SystemActions(
        state=s.state,
        team=s.team,
        waking=SimpleNamespace(acknowledge=lambda: None),  # type: ignore[arg-type]
        events=SimpleNamespace(append=s.audit.append),  # type: ignore[arg-type]
        announce=lambda kind, data: s.feed.append((kind, data)),
        now=s.team.wiring.now,
        zone=KOLKATA,
        **extra,
    )


def a_long_step(s: Station) -> SimpleNamespace:
    """An agent whose one step runs until its gate opens, whatever is asked meanwhile."""
    agent = SimpleNamespace(observe=lambda *a: None, stop=lambda: False)

    def handle(request: str) -> Outcome:
        s.desk.started.append(request)
        s.desk.gate(f"step:{request}").wait(5)  # the step itself is never cut
        if agent.stop():  # the boundary after it
            raise Stopped
        return Outcome(reply=f"done {request}")

    agent.handle = handle
    agent.waiting_on = lambda: ()
    agent.parked_calls = lambda: []
    return agent


# --- the matrix --------------------------------------------------------------------------


class TestTurningOff:
    def test_idle_it_is_off_at_once(self, station: Station) -> None:
        assert station.actions.power().state is PowerState.ON

        station.actions.pause()

        power = station.actions.power()
        assert power.state is PowerState.OFF
        assert power.running == 0
        assert power.since is not None

    def test_busy_it_is_pausing_until_the_running_jobs_park_then_off(
        self, station: Station
    ) -> None:
        station.desk.make = lambda: a_long_step(station)
        one, two, _three = three_engineer_jobs(station)

        station.actions.pause()

        power = station.actions.power()
        assert power.state is PowerState.PAUSING
        assert power.running == 2
        # Neither step is cut: both stay in progress until their current step ends.
        assert status(station.jobs, one) is JobStatus.IN_PROGRESS
        assert status(station.jobs, two) is JobStatus.IN_PROGRESS
        station.desk.gate("step:gate:one").set()
        until(lambda: status(station.jobs, one) is JobStatus.PAUSED)
        assert station.actions.power().running == 1
        assert station.actions.power().state is PowerState.PAUSING
        station.desk.gate("step:gate:two").set()
        until(lambda: status(station.jobs, two) is JobStatus.PAUSED)
        until(lambda: station.actions.power().state is PowerState.OFF)

    def test_the_emergency_stop_leaves_it_off(self, station: Station) -> None:
        three_engineer_jobs(station)
        station.actions.emergency_stop()
        until(lambda: station.actions.power().state is PowerState.OFF)


class TestSchedulerWhileOff:
    def test_a_due_alarm_and_report_are_skipped_and_named_for_the_report(
        self, tmp_path: Path
    ) -> None:
        alarm = a_trigger("wake", kind=Kind.ALARM, notification_class=NotificationClass.NORMAL)
        brief = a_trigger(
            "brief", kind=Kind.BRIEFING, notification_class=NotificationClass.IMPORTANT
        )
        state = SystemState(tmp_path / "s.json")
        sent = RecordingNotifier()
        scheduler = Scheduler(
            FakeTriggers([alarm, brief]), sent, KOLKATA, may_fire=_may_fire(state)
        )
        scheduler.prepare(datetime(2026, 8, 29, 18, 0, tzinfo=UTC))
        due = datetime(2026, 8, 30, 0, 30, tzinfo=UTC)
        state.pause(due, pause_alarms=True)  # the header's off holds alarms too

        assert scheduler.tick(due) == 0
        scheduler.tick(due + timedelta(minutes=1))  # a second tick does not name them twice

        assert sent.requests == []
        assert sorted(state.state.skipped) == sorted(
            [(alarm.key, alarm.title), (brief.key, brief.title)]
        )
        assert SystemState(tmp_path / "s.json").state.skipped == state.state.skipped  # kept
        state.resume()
        assert state.state.skipped == ()  # the next time off starts a clean list


class TestChatWhileOff:
    def test_direct_chat_gets_the_off_line_without_a_model_call(self) -> None:
        intake, _, _ = build_intake()
        asked: list[str] = []
        agent = SimpleNamespace(handle=asked.append)
        off = SimpleNamespace(state=SimpleNamespace(paused=True))
        talking = replace(intake, agent=agent, system=off)  # type: ignore[arg-type]
        replies: list[str] = []

        talking.handle(
            InboundMessage("telegram", "1", "42", "write me a caption", received_at=NOW),
            replies.append,
        )

        assert replies == [OFF_LINE]
        assert asked == []

    def test_commands_still_answer_while_off(self) -> None:
        intake, _, _ = build_intake()
        off = SimpleNamespace(state=SimpleNamespace(paused=True))
        talking: Intake = replace(intake, system=off)  # type: ignore[arg-type]
        replies: list[str] = []
        talking.handle(
            InboundMessage("telegram", "1", "42", "tasks", received_at=NOW), replies.append
        )
        assert replies and replies[-1] != OFF_LINE


class TestNotificationsWhileOff:
    def test_a_report_is_held_while_off_and_released_once_on(self, tmp_path: Path) -> None:
        state = SystemState(tmp_path / "s.json")
        phone = FakeChannel("telegram")
        send = notifier([phone])
        send._switched_off = switched_off(state)
        state.pause(BASE)

        send.submit(a_report())

        assert phone.sent == []
        assert send.held_while_off == 1
        state.resume()
        assert send.release_switched_off() == 1
        assert [m.dedupe_key for m in phone.sent] == ["report-1"]
        assert send.release_switched_off() == 0  # nothing goes twice

    def test_an_alarm_still_goes_out_in_a_pause_that_lets_alarms_ring(self, tmp_path: Path) -> None:
        state = SystemState(tmp_path / "s.json")
        phone = FakeChannel("telegram")
        send = notifier([phone])
        send._switched_off = switched_off(state)
        state.pause(BASE)  # alarms still ring
        send.submit(a_report("wake", alarm=True))
        assert [m.dedupe_key for m in phone.sent] == ["wake"]

        state.resume()
        state.pause(BASE, pause_alarms=True)  # off from the header holds alarms too
        send.submit(a_report("wake-2", alarm=True))
        assert [m.dedupe_key for m in phone.sent] == ["wake"]

    def test_many_held_go_out_oldest_first_capped_with_an_and_n_more_line(
        self, tmp_path: Path
    ) -> None:
        state = SystemState(tmp_path / "s.json")
        phone = FakeChannel("telegram")
        send = notifier([phone], budget=100)
        send._switched_off = switched_off(state)
        state.pause(BASE)
        for n in range(25):
            send.submit(a_report(f"r{n:02d}"))
        state.resume()

        assert send.release_switched_off() == 25

        keys = [m.dedupe_key for m in phone.sent]
        assert keys[:20] == [f"r{n:02d}" for n in range(5, 25)]  # the newest 20, oldest first
        assert len(keys) == 21
        last = phone.sent[-1]
        assert last.title == "and 5 more held while I was off"
        assert all(f"Report r{n:02d}" in last.body for n in range(5))  # none dropped silently


class TestTurningOn:
    def test_the_queue_resumes_held_messages_go_and_the_report_is_sent_once(
        self, station: Station
    ) -> None:
        told: list[tuple[str, str]] = []
        released: list[int] = []
        actions = wired(
            station,
            release_held=lambda: released.append(1),
            tell_owner=lambda key, text: told.append((key, text)),
        )
        failed = Job(
            "f1",
            "qa",
            "broke",
            "b",
            BASE,
            status=JobStatus.FAILED,
            finished_at=BASE + timedelta(hours=2),
        )
        station.jobs.save(failed)
        actions.pause()
        station.state.note_skipped("wake", "Morning alarm")
        queued = station.team.assign("qa", "gate:late")
        assert status(station.jobs, queued) is JobStatus.ASSIGNED

        said = actions.resume()

        assert released == [1]
        assert len(told) == 1
        report = told[0][1]
        assert report.startswith("While I was off (since ")
        assert "1 scheduled firing skipped (Morning alarm)" in report
        assert "1 job held" in report
        assert "1 failed" in report
        assert report in said.message
        until(lambda: status(station.jobs, queued) is JobStatus.IN_PROGRESS)
        assert actions.resume().message == "Nothing is paused."  # and nothing is sent again
        assert len(told) == 1
        station.desk.gate("gate:late").set()

    def test_a_telegram_resume_gets_the_report_as_its_reply_not_twice(
        self, station: Station
    ) -> None:
        told: list[str] = []
        actions = wired(station, tell_owner=lambda key, text: told.append(text))
        actions.pause(by="telegram")
        said = actions.resume(by="telegram")
        assert "While I was off" in said.message
        assert told == []


class TestTelegram:
    def test_pause_resume_and_stop_map_to_off_and_on(self, station: Station) -> None:
        intake, _, _ = build_intake()
        talking = replace(intake, system=station.actions)
        replies: list[str] = []

        def say(text: str) -> None:
            talking.handle(
                InboundMessage("telegram", "1", "42", text, received_at=NOW), replies.append
            )

        say("/pause")
        assert station.actions.power().state is PowerState.OFF
        say("/resume")
        assert station.actions.power().state is PowerState.ON
        say("/stop")
        assert station.actions.power().state is PowerState.OFF


# --- the host and the API ----------------------------------------------------------------


def test_the_host_releases_nothing_held_for_later_while_off() -> None:
    from aos.entrypoints.service.host import ServiceHost

    released: list[int] = []
    chased: list[object] = []
    state = SystemState(Path("unused-never-written.json"))
    state._state = state._state.__class__(paused=True, since=BASE)
    runtime = SimpleNamespace(
        scheduler=SimpleNamespace(tick=lambda now: 0),
        footage_watch=SimpleNamespace(run_if_due=lambda now: None),
        autopilot=SimpleNamespace(run_if_due=lambda now: False),
        waking=SimpleNamespace(tick=lambda: None),
        notifier=SimpleNamespace(release_due=lambda: released.append(1)),
        escalation=SimpleNamespace(tick=chased.append),
        bus=SimpleNamespace(flush_due=lambda: None),
        heartbeat=SimpleNamespace(beat=lambda: None),
        system=SimpleNamespace(state=state),
    )
    host = ServiceHost.__new__(ServiceHost)
    host._backup_if_due = lambda: None  # type: ignore[method-assign]
    host._prune_usage_if_due = lambda r: None  # type: ignore[method-assign]
    host._prune_events_if_due = lambda r: None  # type: ignore[method-assign]
    host._work(runtime)  # type: ignore[arg-type]
    assert released == [] and chased == []  # escalations pause while off too
    state._state = state._state.__class__()
    host._work(runtime)  # type: ignore[arg-type]
    assert released == [1] and len(chased) == 1


class QuitLog:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.stops = 0
        self.hard_exits: list[int] = []

    def emit(self, kind: str, data: dict[str, Any]) -> None:
        self.events.append((kind, data))

    def stop(self) -> None:
        self.stops += 1


@pytest.fixture
def quits(tmp_path: Path) -> tuple[QuitSwitch, QuitLog]:
    seen = QuitLog()
    switch = QuitSwitch(
        tmp_path / "state" / "quit-requested",
        seen.emit,
        lambda: NOW,
        stop_after_s=0.0,
        hard_exit=seen.hard_exits.append,
    )
    switch.bind(seen.stop)
    return switch, seen


@pytest.fixture
def web(station: Station, quits: tuple[QuitSwitch, QuitLog]) -> TestClient:
    runtime = SimpleNamespace(
        settings=Settings(environment="dev", timezone="Asia/Kolkata", agent_name="Marvis"),
        health=SimpleNamespace(report=dict),
        system=station.actions,
        quit=quits[0],
    )
    app = FastAPI()
    register_system_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8420")


class TestPowerApi:
    def test_read_turn_off_and_on(self, web: TestClient, station: Station) -> None:
        assert web.get("/api/system/power").json() == {"state": "on", "since": None, "running": 0}

        off = web.post("/api/system/power", json={"state": "off"}, headers=SAME).json()
        assert off["state"] == "off" and off["paused"] is True
        assert station.state.state.pause_alarms is True  # off holds alarms too
        assert web.get("/api/system/power").json()["state"] == "off"

        on = web.post("/api/system/power", json={"state": "on"}, headers=SAME).json()
        assert on["state"] == "on" and "While I was off" in on["message"]

    def test_a_change_needs_this_interface_and_a_known_state(self, web: TestClient) -> None:
        assert web.post("/api/system/power", json={"state": "off"}).status_code == 403
        assert (
            web.post("/api/system/power", json={"state": "maybe"}, headers=SAME).status_code == 400
        )


class TestQuit:
    def test_quit_must_come_from_this_interface_and_be_confirmed(
        self, web: TestClient, quits: tuple[QuitSwitch, QuitLog]
    ) -> None:
        switch, seen = quits
        assert web.post("/api/system/quit", json={"confirm": True}).status_code == 403
        assert web.post("/api/system/quit", json={}, headers=SAME).status_code == 400
        assert not switch.flag.exists() and seen.events == []

    def test_quit_writes_the_flag_logs_it_replies_then_stops(
        self, web: TestClient, quits: tuple[QuitSwitch, QuitLog]
    ) -> None:
        switch, seen = quits
        answer = web.post(
            "/api/system/quit", json={"confirm": True, "source": "voice"}, headers=SAME
        )
        assert answer.status_code == 200 and answer.json()["message"].startswith("Marvis is")
        assert switch.flag.read_text(encoding="utf-8").strip().endswith("voice")
        assert seen.events == [("system.quit_requested", {"source": "voice"})]
        until(lambda: seen.stops == 1)
        assert switch.request("app") is False  # already under way: nothing twice
        assert seen.stops == 1

    def test_a_started_service_clears_an_old_quit(self, quits: tuple[QuitSwitch, QuitLog]) -> None:
        switch, _seen = quits
        switch.flag.parent.mkdir(parents=True)
        switch.flag.write_text("old", encoding="utf-8")
        switch.clear()
        assert not switch.flag.exists()
