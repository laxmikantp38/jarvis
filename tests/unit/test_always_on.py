"""Always-on: the health report, the watchdog, the run marker and the lifecycle messages.

Every clock is a fake and every channel a recorder: nothing is sent and nothing sleeps.
"""

from __future__ import annotations

import shutil
import threading
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.app.system import lifecycle as lifecycle_module
from aos.app.system.health import (
    DISK_LOW_BYTES,
    HealthService,
    last_activity,
    stalled_jobs,
)
from aos.app.system.lifecycle import Lifecycle, RunMarker
from aos.app.system.loop import TickLoop
from aos.app.system.state import SystemState
from aos.app.system.watchdog import Watchdog
from aos.app.team.team import Team
from aos.domain.ai.usage import Attempt, Outcome
from aos.domain.team.job import Job, JobStatus, Step
from aos.ports.notification import NotificationRequest
from tests.unit.test_durable_jobs import BASE, Desk, MemoryJobs, build, until

ZONE = UTC


class Clock:
    def __init__(self) -> None:
        self.at = BASE

    def __call__(self) -> datetime:
        return self.at

    def advance(self, **gap: float) -> None:
        self.at += timedelta(**gap)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def team() -> Iterator[tuple[Team, MemoryJobs]]:
    jobs, desk = MemoryJobs(), Desk()
    built = build(jobs, desk)
    yield built, jobs
    built.shutdown()


def a_loop(clock: Clock) -> Iterator[TickLoop]:
    loop = TickLoop(3600, clock)
    yield loop
    loop.stop()
    loop.join(2)


@pytest.fixture
def loop(clock: Clock) -> Iterator[TickLoop]:
    yield from a_loop(clock)


def go(loop: TickLoop) -> None:
    """Start a loop whose one piece of work does nothing, and wait until it has ticked."""
    loop.start(lambda: None)
    until(lambda: loop.last_tick is not None)


def running_job(job_id: str, clock: Clock, *, quiet: timedelta, **more: Any) -> Job:
    """An in-progress job whose last sign of life was `quiet` ago."""
    seen = clock() - quiet
    return Job(
        id=job_id,
        member="engineer",
        title=f"work {job_id}",
        brief="b",
        created_at=seen - timedelta(minutes=1),
        status=JobStatus.IN_PROGRESS,
        started_at=seen,
        **more,
    )


# --- the pause switch ----------------------------------------------------------------------------


class TestPauseState:
    def test_a_pause_is_written_through_and_survives_a_restart(self, tmp_path: Path) -> None:
        path = tmp_path / "state" / "system.json"
        state = SystemState(path)
        assert state.paused is False

        state.pause(BASE, pause_alarms=True)

        again = SystemState(path)  # a new process reading the same file
        assert again.paused is True
        assert again.state.pause_alarms is True
        assert again.state.since == BASE
        again.resume()
        assert SystemState(path).paused is False

    def test_a_second_pause_keeps_the_original_start(self, tmp_path: Path) -> None:
        state = SystemState(tmp_path / "s.json")
        state.pause(BASE)
        state.pause(BASE + timedelta(hours=1), pause_alarms=True)
        assert state.state.since == BASE

    def test_a_damaged_file_starts_unpaused_rather_than_failing(self, tmp_path: Path) -> None:
        path = tmp_path / "s.json"
        path.write_text("{not json", encoding="utf-8")
        assert SystemState(path).paused is False

    def test_a_non_text_since_does_not_break_start_up(self, tmp_path: Path) -> None:
        path = tmp_path / "s.json"
        path.write_text('{"paused": true, "since": 12345}', encoding="utf-8")
        assert SystemState(path).paused is False

    def test_a_pause_keeps_an_earlier_alarm_hold_unless_resumed(self, tmp_path: Path) -> None:
        state = SystemState(tmp_path / "s.json")
        state.pause(BASE, pause_alarms=True)
        state.pause(BASE)
        assert state.state.pause_alarms is True
        state.resume()
        state.pause(BASE)
        assert state.state.pause_alarms is False

    def test_what_may_fire_while_paused(self, tmp_path: Path) -> None:
        state = SystemState(tmp_path / "s.json")
        assert state.may_fire(alarm=False) and state.may_fire(alarm=True)
        state.pause(BASE)
        assert state.may_fire(alarm=False) is False
        assert state.may_fire(alarm=True) is True  # alarms still ring
        state.pause(BASE, pause_alarms=True)
        assert state.may_fire(alarm=True) is False


# --- the loop ----------------------------------------------------------------------------------


class TestTickLoop:
    def test_a_failing_tick_is_recorded_and_the_loop_carries_on(self, clock: Clock) -> None:
        loop = TickLoop(0.01, clock)
        calls: list[int] = []
        done = threading.Event()

        def work() -> None:
            calls.append(1)
            if len(calls) == 1:
                msg = "first one fails"
                raise RuntimeError(msg)
            done.set()

        loop.start(work)
        assert done.wait(3)
        loop.stop()
        loop.join(2)
        assert len(calls) >= 2
        assert loop.last_tick is not None
        assert loop.last_error == ""  # cleared by the tick that worked

    def test_a_loop_being_stopped_is_never_restarted(self, clock: Clock, loop: TickLoop) -> None:
        go(loop)
        loop.stop()
        loop.join(2)
        assert not loop.alive
        assert loop.restart_if_dead() is False  # the stop flag is set: shutting down

    def test_only_a_dead_loop_is_restarted(self, clock: Clock, loop: TickLoop) -> None:
        assert loop.restart_if_dead() is False  # never started
        go(loop)
        assert loop.alive
        assert loop.restart_if_dead() is False  # alive, even if slow: never doubled
        loop.stop()
        loop.join(2)
        assert not loop.alive
        loop._stop.clear()
        assert loop.restart_if_dead() is True
        assert loop.alive


# --- health --------------------------------------------------------------------------------------


def health_for(  # noqa: PLR0913 - a test builder with optional knobs
    clock: Clock,
    team: Team,
    loop: TickLoop,
    state: SystemState,
    *,
    probe: Callable[[], None] = lambda: None,
    recent: list[Attempt] | None = None,
    channels: list[Any] | None = None,
    telegram: tuple[bool, bool, str] = (False, False, ""),
    path: Path | None = None,
) -> HealthService:
    return HealthService(
        now=clock,
        started_at=BASE - timedelta(hours=2),
        version="9.9.9",
        probe_db=probe,
        loop=loop,
        team=team,
        usage=SimpleNamespace(recent=lambda n: (recent or [])[:n]),  # type: ignore[arg-type]
        channels=channels or [],
        telegram=lambda: telegram,
        state=state,
        disk_path=path or Path.cwd(),
    )


def by_key(report: dict[str, Any]) -> dict[str, dict[str, str]]:
    return {c["key"]: c for c in report["checks"]}


def attempt(clock: Clock, outcome: Outcome, ago: int = 5) -> Attempt:
    return Attempt(
        at=clock() - timedelta(minutes=ago),
        member="engineer",
        job_id="",
        provider_id="p",
        model_id="m",
        outcome=outcome,
    )


class TestHealth:
    def test_a_healthy_service_reports_ok_with_every_item(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop, tmp_path: Path
    ) -> None:
        go(loop)
        service = health_for(clock, team[0], loop, SystemState(tmp_path / "s.json"))
        report = service.report()

        assert report["status"] == "ok"
        assert report["version"] == "9.9.9"
        assert report["uptime_seconds"] == 7200
        assert report["paused"] is False
        assert set(by_key(report)) == {
            "database",
            "scheduler",
            "workers",
            "model",
            "telegram",
            "disk",
        }
        assert all(c["status"] in {"ok", "warn", "fail"} and c["reason"] for c in report["checks"])
        assert report["percent"] == 100
        assert report["passed"] == report["total"] == 6

    def test_it_only_reads(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop, tmp_path: Path
    ) -> None:
        jobs = team[1]
        jobs.save(running_job("r1", clock, quiet=timedelta(hours=2)))
        before = dict(jobs.rows)
        service = health_for(clock, team[0], loop, SystemState(tmp_path / "s.json"))
        service.report()
        service.report()
        assert jobs.rows == before  # not even a stalled job is touched

    def test_an_unreachable_database_is_down(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop, tmp_path: Path
    ) -> None:
        def broken() -> None:
            msg = "locked"
            raise OSError(msg)

        go(loop)
        report = health_for(
            clock, team[0], loop, SystemState(tmp_path / "s.json"), probe=broken
        ).report()
        assert report["status"] == "down"
        assert by_key(report)["database"]["status"] == "fail"

    def test_the_scheduler_ages_from_ok_to_warn_to_fail(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop, tmp_path: Path
    ) -> None:
        go(loop)
        service = health_for(clock, team[0], loop, SystemState(tmp_path / "s.json"))
        assert by_key(service.report())["scheduler"]["status"] == "ok"
        clock.advance(seconds=100)
        assert by_key(service.report())["scheduler"]["status"] == "warn"
        clock.advance(minutes=3)
        report = service.report()
        assert by_key(report)["scheduler"]["status"] == "fail"
        assert report["status"] == "down"

    def test_workers_show_the_queue_the_oldest_job_and_a_stall(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop, tmp_path: Path
    ) -> None:
        go(loop)
        jobs = team[1]
        jobs.save(running_job("r1", clock, quiet=timedelta(minutes=5)))
        jobs.save(
            Job(
                id="q1",
                member="qa",
                title="t",
                brief="b",
                created_at=BASE,
                status=JobStatus.ASSIGNED,
            )
        )
        service = health_for(clock, team[0], loop, SystemState(tmp_path / "s.json"))
        workers = by_key(service.report())["workers"]
        assert workers["status"] == "ok"
        assert "1 queued, 1 running, oldest 5 min" in workers["reason"]

        jobs.save(running_job("r2", clock, quiet=timedelta(minutes=45)))
        workers = by_key(service.report())["workers"]
        assert workers["status"] == "warn"
        assert "1 stalled" in workers["reason"]

    def test_the_last_model_call_warns_once_and_fails_after_three_in_a_row(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop, tmp_path: Path
    ) -> None:
        go(loop)
        state = SystemState(tmp_path / "s.json")

        def model(recent: list[Attempt]) -> dict[str, str]:
            return by_key(health_for(clock, team[0], loop, state, recent=recent).report())["model"]

        assert model([])["status"] == "ok"
        assert model([attempt(clock, Outcome.OK)])["status"] == "ok"
        one_bad = [attempt(clock, Outcome.TIMEOUT), attempt(clock, Outcome.OK, 9)]
        assert model(one_bad)["status"] == "warn"
        three_bad = [attempt(clock, Outcome.FAILED, n) for n in (1, 2, 3)]
        assert model(three_bad)["status"] == "fail"

    def test_telegram_is_judged_only_where_it_is_expected(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop, tmp_path: Path
    ) -> None:
        go(loop)
        state = SystemState(tmp_path / "s.json")

        def telegram(**kw: Any) -> dict[str, str]:
            return by_key(health_for(clock, team[0], loop, state, **kw).report())["telegram"]

        assert telegram()["status"] == "ok"  # dev: console only
        live = (True, True, "no bot token is stored")
        assert telegram(telegram=live)["status"] == "fail"
        assert telegram(telegram=(True, False, "Telegram is switched off"))["status"] == "warn"
        up = [SimpleNamespace(name="telegram", connected=True)]
        down = [SimpleNamespace(name="telegram", connected=False)]
        assert telegram(telegram=live, channels=up)["status"] == "ok"
        assert telegram(telegram=live, channels=down)["status"] == "fail"

    def test_disk_space_has_a_warning_and_a_floor(
        self,
        clock: Clock,
        team: tuple[Team, MemoryJobs],
        loop: TickLoop,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        go(loop)
        free = [50 * 1024**3]
        monkeypatch.setattr(shutil, "disk_usage", lambda p: SimpleNamespace(free=free[0]))
        service = health_for(clock, team[0], loop, SystemState(tmp_path / "s.json"))

        def disk() -> str:
            return by_key(service.report())["disk"]["status"]

        assert disk() == "ok"
        free[0] = 3 * 1024**3
        assert disk() == "warn"
        free[0] = 1 * 1024**3
        assert disk() == "fail"

    def test_a_check_that_blows_up_is_a_fail_not_a_hole(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop, tmp_path: Path
    ) -> None:
        go(loop)
        service = health_for(clock, team[0], loop, SystemState(tmp_path / "s.json"))
        service._usage = SimpleNamespace(recent=lambda n: 1 / 0)  # type: ignore[assignment]
        report = service.report()
        assert by_key(report)["model"]["status"] == "fail"
        assert len(report["checks"]) == 6

    def test_a_pause_shows_in_the_report_and_the_workers_line(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop, tmp_path: Path
    ) -> None:
        go(loop)
        state = SystemState(tmp_path / "s.json")
        state.pause(BASE)
        report = health_for(clock, team[0], loop, state).report()
        assert report["paused"] is True
        assert report["paused_since"] == BASE.isoformat()
        assert "(paused)" in by_key(report)["workers"]["reason"]
        assert report["status"] == "ok"  # a deliberate pause is not an illness


class TestStalledJobs:
    def test_quiet_for_thirty_minutes_is_stalled_and_the_note_does_not_count_as_activity(
        self, clock: Clock
    ) -> None:
        job = running_job("a", clock, quiet=timedelta(minutes=31))
        assert [j.id for j, _ in stalled_jobs([job], clock())] == ["a"]
        noted = job.noted(Step(clock(), "stalled", "no progress"))
        assert last_activity(noted) == last_activity(job)
        assert [j.id for j, _ in stalled_jobs([noted], clock())] == ["a"]

    def test_a_job_that_stepped_recently_is_fine(self, clock: Clock) -> None:
        job = running_job("a", clock, quiet=timedelta(minutes=90))
        busy = job.noted(Step(clock() - timedelta(minutes=2), "tool", "working"))
        assert stalled_jobs([busy], clock()) == []

    def test_past_its_deadline_it_stalls_after_five_quiet_minutes(self, clock: Clock) -> None:
        late = running_job(
            "a", clock, quiet=timedelta(minutes=6), deadline=clock() - timedelta(minutes=1)
        )
        on_time = running_job(
            "b", clock, quiet=timedelta(minutes=6), deadline=clock() + timedelta(hours=1)
        )
        assert [j.id for j, _ in stalled_jobs([late, on_time], clock())] == ["a"]

    def test_only_work_in_progress_can_stall(self, clock: Clock) -> None:
        parked = running_job("a", clock, quiet=timedelta(hours=3))
        parked = replace(parked, status=JobStatus.WAITING_APPROVAL)
        assert stalled_jobs([parked], clock()) == []


# --- the watchdog ------------------------------------------------------------------------------


class Alerts:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def __call__(self, key: str, title: str, body: str) -> None:
        self.sent.append((key, title, body))

    def keys(self) -> list[str]:
        return [k for k, _, _ in self.sent]


def watchdog_for(
    clock: Clock, team: Team, loop: TickLoop, alerts: Alerts, free: list[int] | None = None
) -> Watchdog:
    space = free if free is not None else [100 * 1024**3]
    return Watchdog(
        now=clock, loop=loop, team=team, disk_free=lambda: space[0], alert=alerts, interval=3600
    )


class TestWatchdog:
    def test_a_quiet_pass_says_nothing(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        alerts = Alerts()
        assert watchdog_for(clock, team[0], loop, alerts).check() == []
        assert alerts.sent == []

    def test_a_stuck_scheduler_is_reported_once_and_not_restarted_while_alive(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        alerts = Alerts()
        dog = watchdog_for(clock, team[0], loop, alerts)
        clock.advance(minutes=4)

        assert dog.check() == ["scheduler"]
        assert "stuck" in alerts.sent[0][2]
        assert loop.alive  # the same thread: never doubled
        clock.advance(minutes=1)
        assert dog.check() == []  # still bad, still only one message
        assert alerts.keys() == ["scheduler"]

    def test_a_dead_scheduler_loop_is_restarted_and_the_owner_told(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        loop.stop()
        loop.join(2)
        loop._stop.clear()
        alerts = Alerts()
        clock.advance(minutes=4)

        assert watchdog_for(clock, team[0], loop, alerts).check() == ["scheduler"]
        assert loop.alive
        assert "restarted" in alerts.sent[0][2]

    def test_the_scheduler_alert_waits_an_hour_before_it_can_repeat(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        alerts = Alerts()
        dog = watchdog_for(clock, team[0], loop, alerts)
        clock.advance(minutes=4)
        assert dog.check() == ["scheduler"]
        loop.last_tick = clock()  # it recovers
        assert dog.check() == []
        clock.advance(minutes=4)  # stalls again, 4 minutes after the first message
        assert dog.check() == []
        assert alerts.keys() == ["scheduler"]
        loop.last_tick = clock()
        dog.check()
        clock.advance(hours=1)  # an hour on, the same trouble may be said again
        assert dog.check() == ["scheduler"]
        assert alerts.keys() == ["scheduler", "scheduler"]

    def test_a_stall_that_returns_inside_the_hour_is_said_once_the_hour_is_up(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        alerts = Alerts()
        dog = watchdog_for(clock, team[0], loop, alerts)
        clock.advance(minutes=4)
        assert dog.check() == ["scheduler"]
        loop.last_tick = clock()
        dog.check()  # recovered
        clock.advance(minutes=10)
        assert dog.check() == []  # stalled again, but too soon to say so
        clock.advance(minutes=61)  # still stalled an hour after the first message
        assert dog.check() == ["scheduler"]

    def test_when_every_tick_fails_it_says_so_not_stuck(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        loop.last_error = "RuntimeError: database is locked"
        alerts = Alerts()
        clock.advance(minutes=4)
        watchdog_for(clock, team[0], loop, alerts).check()
        assert "every tick is failing: RuntimeError: database is locked" in alerts.sent[0][2]
        assert "stuck" not in alerts.sent[0][2]

    def test_a_finished_jobs_keys_are_forgotten(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        jobs = team[1]
        jobs.save(running_job("h1", clock, quiet=timedelta(minutes=40)))
        dog = watchdog_for(clock, team[0], loop, Alerts())
        dog.check()
        assert "job:h1" in dog._sent
        jobs.save(replace(jobs.rows["h1"], status=JobStatus.COMPLETED))
        dog.check()
        assert not any(k.startswith("job:") for k in (*dog._sent, *dog._active))

    def test_a_hung_job_is_flagged_and_reported_once_and_left_running(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        jobs = team[1]
        jobs.save(running_job("h1", clock, quiet=timedelta(minutes=40)))
        alerts = Alerts()
        dog = watchdog_for(clock, team[0], loop, alerts)

        assert dog.check() == ["job:h1"]
        stored = jobs.rows["h1"]
        assert stored.status is JobStatus.IN_PROGRESS  # never killed
        assert any(s.kind == "stalled" for s in stored.steps)
        assert "h1" in alerts.sent[0][2]

        clock.advance(minutes=30)
        loop.last_tick = clock()
        assert dog.check() == []
        assert alerts.keys() == ["job:h1"]  # once per job

    def test_a_second_hung_job_is_its_own_message(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        jobs = team[1]
        jobs.save(running_job("h1", clock, quiet=timedelta(minutes=40)))
        alerts = Alerts()
        dog = watchdog_for(clock, team[0], loop, alerts)
        dog.check()
        jobs.save(running_job("h2", clock, quiet=timedelta(minutes=50)))
        assert dog.check() == ["job:h2"]

    def test_low_disk_is_reported_once_per_episode(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)
        free = [DISK_LOW_BYTES - 1]
        alerts = Alerts()
        dog = watchdog_for(clock, team[0], loop, alerts, free)
        assert dog.check() == ["disk"]
        assert dog.check() == []
        free[0] = 50 * 1024**3
        assert dog.check() == []
        free[0] = 1
        clock.advance(minutes=10)
        loop.last_tick = clock()
        assert dog.check() == []  # back below within the hour: not repeated
        free[0] = 50 * 1024**3
        dog.check()
        clock.advance(hours=2)
        loop.last_tick = clock()
        free[0] = 1
        assert dog.check() == ["disk"]

    def test_a_failing_alert_does_not_stop_the_watch(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        go(loop)

        def broken(*_: str) -> None:
            msg = "no channel"
            raise RuntimeError(msg)

        dog = Watchdog(
            now=clock, loop=loop, team=team[0], disk_free=lambda: 1, alert=broken, interval=3600
        )
        assert dog.check() == ["disk"]

    def test_an_unstarted_loop_is_not_a_stall(
        self, clock: Clock, team: tuple[Team, MemoryJobs], loop: TickLoop
    ) -> None:
        alerts = Alerts()
        clock.advance(hours=1)
        assert watchdog_for(clock, team[0], loop, alerts).check() == []


# --- the run marker and the lifecycle messages ----------------------------------------------------


class Phone:
    def __init__(self) -> None:
        self.requests: list[NotificationRequest] = []
        self.events: list[tuple[str, dict[str, object]]] = []

    def submit(self, request: NotificationRequest) -> None:
        self.requests.append(request)

    def announce(self, kind: str, data: dict[str, object]) -> None:
        self.events.append((kind, data))

    def texts(self) -> list[str]:
        return [r.body for r in self.requests]


def lifecycle_for(
    tmp_path: Path,
    clock: Clock,
    phone: Any,
    *,
    resumed: int = 0,
    beat: datetime | None = None,
) -> tuple[Lifecycle, RunMarker]:
    marker = RunMarker(tmp_path / "state" / "running", clock)
    return (
        Lifecycle(
            marker=marker,
            notifier=phone,
            announce=getattr(phone, "announce", lambda *a: None),
            name="Helper",
            version="1.2.3",
            zone=ZONE,
            now=clock,
            last_beat=lambda: beat,
            resumed=lambda: resumed,
            started_data={"environment": "dev"},
        ),
        marker,
    )


class TestLifecycle:
    def test_a_first_start_says_started_with_the_version_and_nothing_about_recovery(
        self, tmp_path: Path, clock: Clock
    ) -> None:
        phone = Phone()
        lifecycle, marker = lifecycle_for(tmp_path, clock, phone)

        assert lifecycle.on_start() == ""

        assert phone.texts() == ["Helper started (v1.2.3)"]
        assert phone.events == [
            (
                "system.started",
                {"environment": "dev", "kind": "started", "message": "Helper started (v1.2.3)"},
            )
        ]
        assert marker.unclean_since() is not None  # running now: a crash would leave this

    def test_a_clean_stop_removes_the_marker_so_the_next_start_is_not_a_recovery(
        self, tmp_path: Path, clock: Clock
    ) -> None:
        phone = Phone()
        first, marker = lifecycle_for(tmp_path, clock, phone)
        first.on_start()
        first.on_clean_stop()
        assert marker.unclean_since() is None
        assert phone.texts()[-1] == "Helper stopped."

        second, _ = lifecycle_for(tmp_path, clock, phone, resumed=3)
        assert second.on_start() == ""
        assert not any("on again" in t for t in phone.texts())

    def test_an_unclean_stop_is_found_by_the_next_start_with_the_time_and_job_count(
        self, tmp_path: Path, clock: Clock
    ) -> None:
        phone = Phone()
        crashed, _ = lifecycle_for(tmp_path, clock, phone)
        crashed.on_start()  # ...and then the process dies: no clean stop

        clock.advance(hours=3)
        died = BASE + timedelta(hours=2, minutes=30)  # the last heartbeat before it went quiet
        again = Phone()
        recovering, _ = lifecycle_for(tmp_path, clock, again, resumed=2, beat=died)
        said = recovering.on_start()

        when = "Sat 28 Nov, 11:30"
        assert said == f"I am on again. I stopped unexpectedly at {when}. 2 jobs continued."
        assert again.texts() == [said]  # one message, not two
        assert again.events[-1][0] == "system.health_changed"

    def test_a_computer_that_was_off_is_not_called_a_crash(
        self, tmp_path: Path, clock: Clock
    ) -> None:
        crashed, _ = lifecycle_for(tmp_path, clock, Phone())
        crashed.on_start()
        clock.advance(hours=9)
        phone = Phone()
        marker = RunMarker(tmp_path / "state" / "running", clock)
        again = Lifecycle(
            marker=marker,
            notifier=phone,
            announce=phone.announce,
            name="Helper",
            version="1.2.3",
            zone=ZONE,
            now=clock,
            last_beat=lambda: BASE + timedelta(minutes=5),
            resumed=lambda: 0,
            boot_time=lambda: BASE + timedelta(hours=8),  # booted after the last sign of life
        )
        said = again.on_start()
        assert said.startswith("I am on again. The computer was off since")
        assert "unexpected" not in said

    def test_one_job_is_not_plural(self, tmp_path: Path, clock: Clock) -> None:
        crashed, _ = lifecycle_for(tmp_path, clock, Phone())
        crashed.on_start()
        again, _ = lifecycle_for(tmp_path, clock, Phone(), resumed=1)
        assert again.on_start().endswith("1 job continued.")

    def test_detection_does_not_depend_on_the_crashing_process(
        self, tmp_path: Path, clock: Clock
    ) -> None:
        """Only the marker file, written at start, carries the news across."""
        RunMarker(tmp_path / "state" / "running", clock).mark_running()
        assert RunMarker(tmp_path / "state" / "running", clock).unclean_since() == BASE

    def test_a_stop_message_that_cannot_be_sent_in_time_does_not_hold_up_shutdown(
        self, tmp_path: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(lifecycle_module, "STOP_MESSAGE_WAIT", 0.05)
        release = threading.Event()

        class Stuck:
            def submit(self, request: NotificationRequest) -> None:
                release.wait(5)

        lifecycle, marker = lifecycle_for(tmp_path, clock, Stuck())
        marker.mark_running()
        started = threading.Event()
        threading.Thread(target=lambda: (lifecycle.on_clean_stop(), started.set())).start()
        assert started.wait(3)  # returned long before the 5 s hang
        release.set()
        assert marker.unclean_since() is None  # and it still counted as a clean stop

    def test_a_notifier_that_raises_never_breaks_start_up(
        self, tmp_path: Path, clock: Clock
    ) -> None:
        class Broken:
            def submit(self, request: NotificationRequest) -> None:
                msg = "down"
                raise RuntimeError(msg)

        lifecycle, _ = lifecycle_for(tmp_path, clock, Broken())
        assert lifecycle.on_start() == ""


class TestRestartClosedNotice:
    def test_the_start_notice_says_how_many_waiting_jobs_were_closed(
        self, tmp_path: Path, clock: Clock
    ) -> None:
        first, _ = lifecycle_for(tmp_path, clock, Phone())
        first.on_start()
        marker = RunMarker(tmp_path / "state" / "running", clock)
        again = Lifecycle(
            marker=marker,
            notifier=Phone(),
            announce=lambda *a: None,
            name="Helper",
            version="1.2.3",
            zone=ZONE,
            now=clock,
            last_beat=lambda: None,
            resumed=lambda: 0,
            closed=lambda: (2, 0),
        )
        said = again.on_start()
        assert "2 jobs were waiting for your OK when I restarted; I closed them." in said
