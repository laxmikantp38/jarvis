"""Owner automations: every row of the spec's matrix, on a fake clock, team and repository."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.scheduling.automation_notify import QuietAutomations
from aos.app.scheduling.automation_tool import CreateAutomation
from aos.app.scheduling.automations import GRACE, AutomationError, AutomationService
from aos.app.scheduling.routine import DAILY_SUMMARY, WEEKLY_REPORT, default_automations
from aos.app.team.shared import refuse_outside
from aos.domain.scheduling.automation import Automation, Outcome, Run
from aos.domain.team.job import Job, JobStatus
from aos.domain.team.members import MANAGER, roster
from aos.entrypoints.api.automations_api import register_automations_api

ZONE = ZoneInfo("Asia/Kolkata")
MONDAY_9 = datetime(2026, 12, 7, 9, 0, tzinfo=ZONE).astimezone(UTC)  # a Monday
MEMBERS = roster("Assistant")
OWN = {"Origin": "http://127.0.0.1:8765"}

MEERA_MONDAYS = {
    "name": "Plan the week's posts",
    "member": "manager",
    "workspace": "ghumr",
    "instructions": "Plan the week's GHUMR posts.",
    "schedule": "weekly",
    "days": [0],
    "time": "10:00",
}


class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


class Repo:
    """The automation repository, in memory."""

    def __init__(self) -> None:
        self.rows: dict[str, Automation] = {}
        self.run_rows: list[Run] = []

    def all(self) -> list[Automation]:
        return list(self.rows.values())

    def get(self, automation_id: str) -> Automation | None:
        return self.rows.get(automation_id)

    def save(self, automation: Automation) -> None:
        self.rows[automation.id] = automation

    def delete(self, automation_id: str) -> bool:
        self.run_rows = [r for r in self.run_rows if r.automation_id != automation_id]
        return self.rows.pop(automation_id, None) is not None

    def add_missing(self, automations: list[Automation]) -> list[str]:
        added = [a.id for a in automations if a.id not in self.rows]
        for a in automations:
            self.rows.setdefault(a.id, a)
        return added

    def add_run(self, run: Run) -> Run:
        saved = replace(run, id=len(self.run_rows) + 1)
        self.run_rows.append(saved)
        return saved

    def save_run(self, run: Run) -> None:
        self.run_rows = [run if r.id == run.id else r for r in self.run_rows]

    def runs(self, automation_id: str, limit: int = 50) -> list[Run]:
        return [r for r in reversed(self.run_rows) if r.automation_id == automation_id][:limit]

    def open_runs(self) -> list[Run]:
        return [r for r in self.run_rows if r.outcome is Outcome.RUNNING]

    def latest_runs(self) -> dict[str, Run]:
        return {r.automation_id: r for r in self.run_rows}


class FakeTeam:
    """Hands out jobs like the team does, refusing a member outside their workspaces."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.jobs: dict[str, Job] = {}

    def assign(
        self, member: str, brief: str, *, title: str = "", origin: str = "", project: str = ""
    ) -> Job:
        who = next(m for m in MEMBERS if m.key == member)
        refuse_outside(who, project)
        job = Job(
            id=f"j{len(self.jobs) + 1}",
            member=member,
            title=title,
            brief=brief,
            created_at=self.clock(),
            origin=origin,
            project=project,
            status=JobStatus.ASSIGNED,
        )
        self.jobs[job.id] = job
        return job

    def job(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def finish(self, job_id: str, *, ok: bool) -> None:
        self.jobs[job_id] = self.jobs[job_id].finished(self.clock(), "the result", ok=ok)


class World:
    def __init__(self, at: datetime = MONDAY_9) -> None:
        self.clock = Clock(at)
        self.repo = Repo()
        self.team = FakeTeam(self.clock)
        self.switched_off = False
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.told: list[str] = []
        self.service = AutomationService(
            repo=self.repo,
            team=self.team,
            members=MEMBERS,
            zone=ZONE,
            now=self.clock,
            workspaces=lambda: ["ghumr", "bazaar", "railzy", "etu", "personal"],
            off=lambda: self.switched_off,
            emit=lambda kind, **rest: self.events.append((kind, rest)),
            tell=self.told.append,
        )

    def at(self, local_hour: int, minute: int = 0, days: int = 0) -> datetime:
        local = MONDAY_9.astimezone(ZONE).replace(hour=local_hour, minute=minute)
        self.clock.at = (local + timedelta(days=days)).astimezone(UTC)
        return self.clock.at

    def outcomes(self, automation_id: str) -> list[Outcome]:
        return [r.outcome for r in reversed(self.repo.runs(automation_id))]


@pytest.fixture
def world() -> World:
    return World()


# --- create -------------------------------------------------------------------------------


def test_create_saves_it_with_its_next_run(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS)
    assert (made.member, made.workspace, made.enabled) == (MANAGER, "ghumr", True)
    assert made.next_due_at == datetime(2026, 12, 7, 10, 0, tzinfo=ZONE).astimezone(UTC)
    assert world.repo.get(made.id) == made


def test_an_employee_outside_the_workspace_is_refused(world: World) -> None:
    with pytest.raises(AutomationError, match="does not work on personal"):
        world.service.create(MEERA_MONDAYS | {"workspace": "personal"})
    with pytest.raises(AutomationError, match="no workspace 'nowhere'"):
        world.service.create(MEERA_MONDAYS | {"workspace": "nowhere"})
    with pytest.raises(AutomationError, match="Choose who does it"):
        world.service.create(MEERA_MONDAYS | {"member": "nobody"})
    assert world.repo.rows == {}


def test_a_bad_schedule_or_a_past_one_off_is_refused(world: World) -> None:
    with pytest.raises(AutomationError, match="Choose how it repeats"):
        world.service.create(MEERA_MONDAYS | {"schedule": "hourly"})
    with pytest.raises(AutomationError, match="already passed"):
        world.service.create(MEERA_MONDAYS | {"schedule": "once", "date": "2026-12-01"})


# --- fire ---------------------------------------------------------------------------------


def test_a_due_automation_makes_exactly_one_job_and_records_the_run(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS)
    assert world.service.tick(world.at(9, 59)) == 0
    assert world.service.tick(world.at(10, 0)) == 1
    assert world.service.tick(world.at(10, 0)) == 0  # the same instant never fires twice
    [job] = world.team.jobs.values()
    assert (job.member, job.project, job.brief) == (
        "manager",
        "ghumr",
        MEERA_MONDAYS["instructions"],
    )
    assert (job.title, job.origin) == ("Plan the week's posts", f"automation:{made.id}")
    [run] = world.repo.runs(made.id)
    assert (run.outcome, run.job_id) == (Outcome.RUNNING, job.id)
    assert world.repo.rows[made.id].next_due_at == world.at(10, 0, days=7)
    kind, linked = world.events[0]
    assert kind == "automation.fired" and linked["job_id"] == job.id
    assert linked["member"] == "manager" and linked["project"] == "ghumr"


def test_run_now_fires_at_once_and_leaves_the_schedule(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS)
    run = world.service.run_now(made.id)
    assert run.outcome is Outcome.RUNNING and run.job_id in world.team.jobs
    assert world.repo.rows[made.id].next_due_at == made.next_due_at


def test_a_fire_while_the_last_job_is_open_is_skipped(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS | {"schedule": "daily"})
    world.service.tick(world.at(10, 0))
    world.service.tick(world.at(10, 0, days=1))
    assert world.outcomes(made.id) == [Outcome.RUNNING, Outcome.SKIPPED_RUNNING]
    assert len(world.team.jobs) == 1
    world.team.finish("j1", ok=True)
    world.service.tick(world.at(10, 0, days=2))
    assert world.outcomes(made.id)[0] is Outcome.COMPLETED
    assert len(world.team.jobs) == 2


def test_while_switched_off_it_is_skipped_and_catches_up_once_only_if_asked(world: World) -> None:
    plain = world.service.create(MEERA_MONDAYS)
    catching = world.service.create(MEERA_MONDAYS | {"name": "Catch up", "catch_up": True})
    world.switched_off = True
    world.service.tick(world.at(10, 0))
    assert world.team.jobs == {}
    assert world.outcomes(plain.id) == world.outcomes(catching.id) == [Outcome.SKIPPED_OFF]
    world.switched_off = False
    assert world.service.tick(world.at(11, 0)) == 1
    assert world.service.tick(world.at(11, 1)) == 0
    [job] = world.team.jobs.values()
    assert job.origin == f"automation:{catching.id}"
    with pytest.raises(AutomationError, match="switched off"):
        world.switched_off = True
        world.service.run_now(plain.id)


def test_a_fire_missed_while_the_machine_was_off_is_skipped(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS)
    world.clock.at = made.next_due_at + GRACE + timedelta(minutes=1)  # type: ignore[operator]
    world.service.tick(world.clock.at)
    assert world.outcomes(made.id) == [Outcome.SKIPPED_MISSED] and world.team.jobs == {}


def test_a_failed_job_marks_the_run_failed(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS)
    world.service.run_now(made.id)
    world.team.finish("j1", ok=False)
    [run] = world.service.history(made.id)
    assert run.outcome is Outcome.FAILED and run.error == "the result"


def test_a_job_the_team_refuses_is_an_error_run_and_he_is_told(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS)
    world.repo.save(replace(world.repo.rows[made.id], workspace="personal"))  # changed under it
    run = world.service.run_now(made.id)
    assert run.outcome is Outcome.ERROR and "does not work on personal" in run.error
    assert world.told and "could not start" in world.told[0]


def test_a_paused_automation_never_fires_until_resumed(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS)
    world.service.set_enabled(made.id, False)
    assert world.service.tick(world.at(10, 0)) == 0
    world.service.set_enabled(made.id, True)
    assert world.repo.rows[made.id].next_due_at == world.at(10, 0, days=7)
    assert world.service.tick(world.at(10, 0, days=7)) == 1


def test_edit_keeps_the_schedule_unless_it_changed(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS)
    renamed = world.service.update(made.id, MEERA_MONDAYS | {"name": "Week plan"})
    assert (renamed.name, renamed.next_due_at) == ("Week plan", made.next_due_at)
    moved = world.service.update(made.id, MEERA_MONDAYS | {"time": "11:30"})
    assert moved.next_due_at == world.at(11, 30)


def test_delete_removes_it_but_a_built_in_report_can_only_be_paused(world: World) -> None:
    made = world.service.create(MEERA_MONDAYS)
    world.service.delete(made.id)
    assert world.repo.rows == {}
    world.service.seed(default_automations())
    with pytest.raises(AutomationError, match="Pause it instead"):
        world.service.delete(DAILY_SUMMARY)


# --- the built-in reports -------------------------------------------------------------------


def test_the_reports_are_seeded_once_and_off(world: World) -> None:
    assert world.service.seed(default_automations()) == [DAILY_SUMMARY, WEEKLY_REPORT]
    assert world.service.seed(default_automations()) == []
    daily, weekly = world.repo.rows[DAILY_SUMMARY], world.repo.rows[WEEKLY_REPORT]
    assert not daily.enabled and not weekly.enabled
    assert (daily.member, weekly.member) == ("chief", "chief")
    assert daily.recurrence.describe() == "every day at 21:00"
    assert weekly.recurrence.describe() == "Sun at 19:00"


def test_the_daily_summary_once_on_makes_the_chiefs_job_with_its_facts(world: World) -> None:
    world.service.facts = lambda a: "Facts: 3 jobs done" if a.id == DAILY_SUMMARY else ""
    world.service.seed(default_automations())
    world.service.set_enabled(DAILY_SUMMARY, True)
    assert world.service.tick(world.at(21, 0)) == 1
    [job] = world.team.jobs.values()
    assert (job.member, job.project) == ("chief", "")
    assert job.brief.startswith("Daily summary") and job.brief.endswith("Facts: 3 jobs done")


# --- notices --------------------------------------------------------------------------------


class Heard:
    def __init__(self) -> None:
        self.said: list[tuple[str, str]] = []

    def __call__(self, origin: str, text: str, files: tuple[str, ...]) -> None:
        self.said.append(("plain", text))

    def reply(self, origin: str, text: str, files: tuple[str, ...], job_id: str) -> None:
        self.said.append(("reply", text))

    def approval(self, text: str, ids: tuple[str, ...], files: tuple[str, ...]) -> None:
        self.said.append(("approval", text))


@pytest.mark.parametrize(
    ("notify", "done_heard", "failed_heard"),
    [("finish", True, True), ("failure", False, True), ("never", False, False)],
)
def test_results_reach_him_per_its_notify_setting(
    world: World, notify: str, done_heard: bool, failed_heard: bool
) -> None:
    made = world.service.create(MEERA_MONDAYS | {"notify": notify})
    heard = Heard()
    quiet = QuietAutomations(heard, world.repo.get, world.team.job)
    world.service.run_now(made.id)
    world.team.finish("j1", ok=True)
    quiet.reply(made.source, "done", (), "j1")
    world.team.jobs["j2"] = replace(world.team.jobs["j1"], id="j2", status=JobStatus.FAILED)
    quiet.reply(made.source, "failed", (), "j2")
    quiet.approval("needs your OK", ("a1",), ())
    quiet.reply("telegram", "his own ask", (), "")
    said = [text for _, text in heard.said]
    assert ("done" in said, "failed" in said) == (done_heard, failed_heard)
    assert "needs your OK" in said and "his own ask" in said  # never held back


# --- by voice or chat -----------------------------------------------------------------------


def test_the_tool_makes_an_automation_from_his_words(world: World) -> None:
    tool = CreateAutomation(world.service)
    said = tool.invoke(
        {
            "name": "Week plan",
            "member": "Meera",
            "workspace": "ghumr",
            "instructions": "Plan the week's GHUMR posts.",
            "time": "10 am",
            "days": "mon",
        }
    )
    assert said.ok, said.error
    assert said.outputs["schedule"] == "Mon at 10:00" and said.outputs["who"] == "Meera Kapoor"
    assert said.outputs["next_run"] == "Mon 7 Dec, 10:00"


def test_the_tool_explains_a_refusal(world: World) -> None:
    tool = CreateAutomation(world.service)
    base = {"name": "x", "member": "manager", "instructions": "y", "time": "10 am"}
    outside = tool.invoke(base | {"workspace": "etu"})
    assert not outside.ok and "does not work on etu" in outside.outputs["reason"]
    bad_time = tool.invoke(base | {"workspace": "ghumr", "time": "soon"})
    assert not bad_time.ok and "hours and minutes" in bad_time.error
    assert world.repo.rows == {}


# --- the API --------------------------------------------------------------------------------


def _client(world: World) -> TestClient:
    projects = [SimpleNamespace(key="ghumr", name="GHUMR", is_workspace=True)]
    runtime = SimpleNamespace(
        automations=world.service,
        settings=SimpleNamespace(server=SimpleNamespace(port=8765)),
        projects=SimpleNamespace(all=lambda: projects),
    )
    app = FastAPI()
    register_automations_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_the_api_creates_pauses_runs_and_shows_history(world: World) -> None:
    web = _client(world)
    saved = web.post("/api/automations", json=MEERA_MONDAYS, headers=OWN).json()
    assert saved["ok"] and "Next run: Mon 7 Dec, 10:00" in saved["message"]
    [row] = web.get("/api/automations").json()["automations"]
    assert (row["member_name"], row["status"], row["next_local"]) == (
        "Meera Kapoor",
        "scheduled",
        "Mon 7 Dec, 10:00",
    )
    key = row["id"]
    paused = web.post(f"/api/automations/{key}/enabled", json={"enabled": False}, headers=OWN)
    assert paused.json()["message"] == "Paused."
    assert web.get("/api/automations").json()["automations"][0]["status"] == "paused"
    ran = web.post(f"/api/automations/{key}/run", headers=OWN).json()
    assert ran["ok"] and ran["message"] == "Started: job j1."
    [run] = web.get(f"/api/automations/{key}/history").json()["runs"]
    assert (run["outcome"], run["job_id"], run["trigger"]) == ("running", "j1", "manual")
    assert web.delete(f"/api/automations/{key}", headers=OWN).json()["ok"]
    assert web.get(f"/api/automations/{key}/history").status_code == 404


def test_the_api_refuses_a_bad_form_and_a_foreign_page(world: World) -> None:
    web = _client(world)
    bad = web.post("/api/automations", json=MEERA_MONDAYS | {"workspace": "etu"}, headers=OWN)
    assert bad.status_code == 400 and "does not work on etu" in bad.json()["message"]
    assert web.post("/api/automations", json=MEERA_MONDAYS).status_code == 403
    assert web.post("/api/automations/nope/run", headers=OWN).status_code == 404
