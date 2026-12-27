"""Task Manager, Team Management, Notifications and Settings over HTTP.

The team is the real one (real dispatcher, fake agents), so a refusal is the team's own
wording and a created job really lands on the board.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.system.settings import Settings
from aos.app.deciding.advisor import Advisor
from aos.app.team.team import Team
from aos.common.timeutil import utc_now
from aos.domain.ai.usage import UsageLine
from aos.domain.events.entry import LogEvent
from aos.domain.team.job import Job, JobStatus, Step
from aos.domain.work.project import Project
from aos.domain.work.task import Task
from aos.entrypoints.api.command_api import register_command_api
from aos.entrypoints.api.notifications_api import categories_of, register_notifications_api
from aos.entrypoints.api.settings_api import register_settings_api
from aos.entrypoints.api.tasks_api import register_tasks_api
from aos.entrypoints.api.team_api import register_team_api
from aos.entrypoints.api.today_api import register_today_api
from tests.unit.test_durable_jobs import Desk, MemoryJobs, build, until
from tests.unit.test_four_workspaces import Projects as Workspaces
from tests.unit.test_intake import FakeTasks
from tests.unit.test_intake import build as build_intake

ZONE = ZoneInfo("Asia/Kolkata")
SAME = {"Origin": "http://127.0.0.1:8420"}


class Bus:
    def __init__(self, events: list[LogEvent]) -> None:
        self.events = events

    def newest(self, limit: int = 100, type: str = "") -> list[LogEvent]:
        return self.events[-limit:]

    def last_id(self) -> int:
        return self.events[-1].id if self.events else 0


class Tasks:
    def __init__(self) -> None:
        self.rows: dict[str, Task] = {}

    def open_tasks(self, project_key: str | None = None) -> list[Task]:
        return [
            t
            for t in self.rows.values()
            if t.is_open and (project_key is None or t.project_key == project_key)
        ]

    def get(self, task_id: str) -> Task | None:
        return self.rows.get(task_id)

    def save(self, task: Task) -> None:
        self.rows[task.id] = task


PROJECTS = [
    Project(key="ghumr", name="GHUMR", objective="", site="https://g.example"),
    Project(key="bazaar", name="GHUMR Bazaar", objective="", site="https://b.example"),
    Project(key="railzy", name="Railzy", objective="", repo="railzy"),
    Project(key="etu", name="Explore The Unmapped", objective="", brand="etu"),
]


def runtime_for(team: Team, events: list[LogEvent] | None = None) -> Any:
    by_key = {p.key: p for p in PROJECTS}
    return SimpleNamespace(
        settings=Settings(environment="dev", timezone="Asia/Kolkata"),
        zone=ZONE,
        team=team,
        projects=SimpleNamespace(all=lambda: PROJECTS, get=by_key.get),
        tasks=Tasks(),
        bus=Bus(events or []),
        usage=SimpleNamespace(
            board=lambda: SimpleNamespace(by_member=[UsageLine("qa", 3, 600, 400, 0.25)])
        ),
        ai=SimpleNamespace(ladder=lambda key: []),
        executor=SimpleNamespace(approvals=SimpleNamespace(get=lambda i: None, pending=lambda: [])),
        notifier=SimpleNamespace(
            tally=SimpleNamespace(
                delivered=2, deferred=1, batched=0, suppressed_duplicate=0, failed=0
            ),
            pending=1,
        ),
        facts=SimpleNamespace(all=lambda: {"city": "Delhi"}),
        events=SimpleNamespace(recent=lambda n: []),
        channels=[SimpleNamespace(name="console", reaches_a_real_person=False)],
        social_accounts=SimpleNamespace(
            all=lambda: [
                SimpleNamespace(
                    workspace="ghumr",
                    platform="instagram",
                    handle="@g",
                    connected=False,
                    credential="k",
                )
            ]
        ),
    )


@pytest.fixture
def world() -> Iterator[tuple[TestClient, Team, MemoryJobs, Desk, Any]]:
    jobs, desk = MemoryJobs(), Desk()
    original = Team._fresh_agent
    team = build(jobs, desk)
    runtime = runtime_for(team)
    app = FastAPI()
    register_tasks_api(app, runtime)
    register_team_api(app, runtime)
    register_notifications_api(app, runtime)
    register_settings_api(app, runtime)
    yield TestClient(app, base_url="http://127.0.0.1:8420"), team, jobs, desk, runtime
    for gate in desk.gates.values():
        gate.set()
    team.shutdown()
    Team._fresh_agent = original  # type: ignore[method-assign]


def stuff(jobs: MemoryJobs, job_id: str, project: str, status: JobStatus, **more: Any) -> Job:
    job = Job(
        id=job_id,
        member="engineer",
        title=f"job {job_id}",
        brief="b",
        created_at=utc_now() - timedelta(hours=1),
        status=status,
        project=project,
        **more,
    )
    jobs.save(job)
    return job


# --- Task Manager: the board -----------------------------------------------------------------


def test_the_board_lists_open_and_finished_jobs_with_their_card_fields(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, _desk, _rt = world
    stuff(jobs, "a1", "ghumr", JobStatus.ASSIGNED, deadline=utc_now() - timedelta(hours=2))
    stuff(jobs, "a2", "bazaar", JobStatus.COMPLETED, finished_at=utc_now())
    body = web.get("/api/tasks/board").json()
    cards = {j["id"]: j for j in body["jobs"]}
    assert set(cards) == {"a1", "a2"}
    one = cards["a1"]
    assert one["status"] == "assigned"
    assert one["overdue"] is True
    assert one["member_name"] == "Kiara Malhotra"
    assert one["project_name"] == "GHUMR"
    assert [m["key"] for m in body["members"]][:2] == ["chief", "assistant"]
    assert body["projects"][0]["key"] == "ghumr"


def test_the_workspace_filter_returns_only_that_workspaces_jobs(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, _desk, _rt = world
    stuff(jobs, "g1", "ghumr", JobStatus.ASSIGNED)
    stuff(jobs, "b1", "bazaar", JobStatus.ASSIGNED)
    body = web.get("/api/tasks/board?project=ghumr").json()
    assert [j["id"] for j in body["jobs"]] == ["g1"]
    assert body["project"] == "ghumr"
    assert web.get("/api/tasks/board?project=nope").json()["project"] == "all"


def test_progress_is_steps_out_of_the_step_budget(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, _desk, _rt = world
    steps = tuple(Step(utc_now(), "tool", f"s{n}") for n in range(3))
    stuff(jobs, "p1", "ghumr", JobStatus.IN_PROGRESS, steps=steps)
    card = web.get("/api/tasks/board").json()["jobs"][0]
    assert card["steps"] == 3
    assert card["step_budget"] == 30


def test_finished_jobs_are_capped_but_open_work_never_is(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, _desk, _rt = world
    for n in range(45):
        stuff(jobs, f"d{n}", "ghumr", JobStatus.COMPLETED, finished_at=utc_now())
    stuff(jobs, "open1", "ghumr", JobStatus.PAUSED)
    body = web.get("/api/tasks/board").json()
    assert body["finished_total"] == 45
    assert body["finished_shown"] == 40
    assert len(body["jobs"]) == 41


# --- Task Manager: a new task ----------------------------------------------------------------


def test_a_new_task_is_created_and_waits_in_the_board(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, desk, _rt = world
    tomorrow = (datetime.now(ZONE) + timedelta(days=1)).strftime("%Y-%m-%dT10:00")
    reply = web.post(
        "/api/tasks",
        json={
            "title": "Fix the signup",
            "brief": "gate:new",
            "member": "qa",
            "project": "railzy",
            "priority": "high",
            "deadline": tomorrow,
            "expected_output": "a passing run",
        },
        headers=SAME,
    )
    assert reply.status_code == 200, reply.text
    job_id = reply.json()["job"]
    until(lambda: bool(desk.started))
    saved = jobs.rows[job_id]
    assert (saved.member, saved.project, saved.priority.value) == ("qa", "railzy", "high")
    assert saved.deadline is not None
    cards = {j["id"]: j for j in web.get("/api/tasks/board").json()["jobs"]}
    assert cards[job_id]["title"] == "Fix the signup"
    assert cards[job_id]["expected_output"] == "a passing run"


def test_a_task_outside_the_employees_workspaces_is_refused_inline(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, _desk, _rt = world
    reply = web.post(
        "/api/tasks",
        json={"title": "Plan vlog", "member": "qa", "project": "etu"},
        headers=SAME,
    )
    assert reply.status_code == 400
    assert reply.json()["ok"] is False
    assert "does not work on etu" in reply.json()["message"]
    assert not jobs.rows


@pytest.mark.parametrize(
    ("body", "word"),
    [
        ({"member": "qa"}, "title or a brief"),
        ({"title": "x"}, "who does it"),
        ({"title": "x", "member": "nobody"}, "nobody called"),
        ({"title": "x", "member": "qa", "priority": "whenever"}, "priority"),
        ({"title": "x", "member": "qa", "deadline": "soon"}, "deadline"),
        ({"title": "x", "member": "qa", "project": "mars"}, "project"),
        ({"title": "x", "member": "qa", "depends_on": "ghost"}, "ghost"),
    ],
)
def test_a_bad_form_says_what_is_wrong(world, body, word) -> None:  # type: ignore[no-untyped-def]
    web = world[0]
    reply = web.post("/api/tasks", json=body, headers=SAME)
    assert reply.status_code == 400
    assert word in reply.json()["message"]


def test_a_change_from_another_site_is_refused(world) -> None:  # type: ignore[no-untyped-def]
    web = world[0]
    other = {"Origin": "http://evil.example"}
    assert (
        web.post("/api/tasks", json={"title": "x", "member": "qa"}, headers=other).status_code
        == 403
    )
    assert web.post("/api/owner-tasks", json={"title": "x"}, headers=other).status_code == 403
    assert web.post("/api/team/qa/pause", headers=other).status_code == 403


def test_a_task_in_full_has_its_log_dependencies_and_attempts(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, _desk, _rt = world
    first = stuff(
        jobs, "r1", "ghumr", JobStatus.FAILED, steps=(Step(utc_now(), "tool", "did a thing"),)
    )
    stuff(jobs, "r2", "ghumr", JobStatus.ASSIGNED, retry_of=first.id, attempt=2, depends_on=("r1",))
    body = web.get("/api/tasks/job/r2").json()
    assert [a["id"] for a in body["attempts"]] == ["r1", "r2"]
    assert [a["current"] for a in body["attempts"]] == [False, True]
    assert body["dependencies"] == [{"id": "r1", "title": "job r1", "status": "failed"}]
    assert web.get("/api/tasks/job/r1").json()["log"][0]["detail"] == "did a thing"
    assert web.get("/api/tasks/job/zzz").status_code == 404


# --- Task Manager: the owner's own list ------------------------------------------------------


def test_the_owner_list_adds_completes_and_drops(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, _jobs, _desk, rt = world
    a = web.post(
        "/api/owner-tasks", json={"title": "Call the printer", "project": "ghumr"}, headers=SAME
    )
    b = web.post("/api/owner-tasks", json={"title": "Old idea", "project": "bazaar"}, headers=SAME)
    assert a.status_code == b.status_code == 200
    listed = web.get("/api/owner-tasks").json()["tasks"]
    assert {t["title"] for t in listed} == {"Call the printer", "Old idea"}
    only = web.get("/api/owner-tasks?project=ghumr").json()["tasks"]
    assert [t["title"] for t in only] == ["Call the printer"]
    assert web.post(f"/api/owner-tasks/{a.json()['id']}/done", headers=SAME).status_code == 200
    assert web.post(f"/api/owner-tasks/{b.json()['id']}/drop", headers=SAME).status_code == 200
    assert web.get("/api/owner-tasks").json()["tasks"] == []
    assert web.post(f"/api/owner-tasks/{a.json()['id']}/done", headers=SAME).status_code == 409
    assert web.post("/api/owner-tasks/zzz/done", headers=SAME).status_code == 404
    assert web.post("/api/owner-tasks/zzz/explode", headers=SAME).status_code == 404
    assert len(rt.tasks.rows) == 2


@pytest.mark.parametrize(
    "body",
    [
        {"title": " ", "project": "ghumr"},
        {"title": "x"},
        {"title": "x", "project": "mars"},
        {"title": "x", "project": "ghumr", "attention": "loud"},
    ],
)
def test_a_bad_owner_task_is_refused(world, body) -> None:  # type: ignore[no-untyped-def]
    web = world[0]
    reply = web.post("/api/owner-tasks", json=body, headers=SAME)
    assert reply.status_code == 400
    assert reply.json()["ok"] is False


# --- Team Management -------------------------------------------------------------------------


def test_every_employee_has_a_card_with_counts_and_todays_spend(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, _desk, _rt = world
    for n, status in enumerate([JobStatus.COMPLETED, JobStatus.COMPLETED, JobStatus.FAILED]):
        stuff(jobs, f"q{n}", "ghumr", status, finished_at=utc_now())
    body = web.get("/api/team").json()
    cards = {m["key"]: m for m in body["members"]}
    assert list(cards) == ["chief", "assistant", "engineer", "qa", "manager", "producer", "growth"]
    dev = cards["engineer"]
    assert (dev["done"], dev["failed"], dev["success_rate"]) == (2, 1, 67)
    qa = cards["qa"]
    assert qa["success_rate"] is None
    assert (qa["tokens_today"], qa["cost_today"]) == (1000, 0.25)
    assert [w["key"] for w in qa["workspaces"]] == ["ghumr", "bazaar", "railzy"]
    assert qa["photo"] == "" or qa["photo"].startswith("/static/people/")


def test_an_employee_page_has_history_log_tools_and_models(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, _desk, rt = world
    stuff(jobs, "h1", "ghumr", JobStatus.COMPLETED, finished_at=utc_now())
    rt.bus.events.append(LogEvent(1, utc_now(), "task.completed", "engineer", "h1", "ghumr", {}))
    rt.bus.events.append(LogEvent(2, utc_now(), "task.completed", "qa", "x", "ghumr", {}))
    body = web.get("/api/team/engineer").json()
    assert body["name"] == "Kiara Malhotra"
    assert [h["id"] for h in body["history"]] == ["h1"]
    assert [e["id"] for e in body["log"]] == [1]
    assert "repo." in body["tools"]
    assert body["models"] == []
    assert web.get("/api/team/qa").json()["key"] == "qa"
    assert web.get("/api/team/nobody").status_code == 404


def test_pausing_and_resuming_all_of_an_employees_work(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, jobs, _desk, _rt = world
    stuff(jobs, "w1", "ghumr", JobStatus.ASSIGNED)
    stuff(jobs, "w2", "ghumr", JobStatus.ASSIGNED)
    other = Job(
        id="o1", member="qa", title="t", brief="b", created_at=utc_now(), status=JobStatus.ASSIGNED
    )
    jobs.save(other)
    said = web.post("/api/team/engineer/pause", headers=SAME)
    assert said.status_code == 200
    assert "Paused 2 of 2" in said.json()["message"]
    assert jobs.rows["w1"].status is JobStatus.PAUSED
    assert jobs.rows["o1"].status is JobStatus.ASSIGNED
    assert (
        "Nothing to pause" in web.post("/api/team/engineer/pause", headers=SAME).json()["message"]
    )
    back = web.post("/api/team/engineer/resume", headers=SAME)
    assert "Resumed 2 of 2" in back.json()["message"]
    assert web.post("/api/team/nobody/pause", headers=SAME).status_code == 404
    assert web.post("/api/team/qa/explode", headers=SAME).status_code == 404


# --- Notifications ---------------------------------------------------------------------------


def event(id: int, type_: str, member: str = "", **data: Any) -> LogEvent:
    return LogEvent(
        id, datetime(2026, 11, 28, 9, id, tzinfo=UTC), type_, member, "j", "ghumr", data
    )


@pytest.mark.parametrize(
    ("made", "groups"),
    [
        (event(1, "task.completed", "chief"), ["tasks"]),
        (event(2, "task.failed", "engineer"), ["tasks", "development"]),
        (event(3, "approval.requested", "manager"), ["approvals", "marketing"]),
        (event(4, "system.started"), ["system"]),
        (event(5, "agent.completed", "producer"), ["tasks", "videos"]),
        (event(6, "task.created", "chief", title="Make a reel for Diwali"), ["tasks", "videos"]),
        (event(7, "project.memory_added"), ["system"]),
    ],
)
def test_an_event_belongs_to_the_filter_groups_it_matches(made, groups) -> None:  # type: ignore[no-untyped-def]
    assert categories_of(made) == groups


def test_the_feed_is_newest_first_labelled_and_carries_the_policy(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, _jobs, _desk, rt = world
    rt.bus.events.extend([event(1, "task.created", "qa"), event(2, "approval.requested", "chief")])
    rt.settings.notifications.quiet_hours = "23:00-06:00"
    body = web.get("/api/notifications").json()
    assert [i["id"] for i in body["items"]] == [2, 1]
    assert body["items"][0]["workspace"] == "GHUMR"
    assert body["items"][1]["member_name"] == "Ananya Iyer"
    assert body["policy"]["quiet_hours"] == "23:00-06:00"
    assert body["policy"]["keys"]["daily_budget"] == "notifications.daily_budget"
    assert body["today"]["delivered"] == 2
    assert body["categories"][0] == "tasks"


# --- Settings --------------------------------------------------------------------------------


def test_settings_show_each_value_with_the_key_it_lives_in(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, _jobs, _desk, rt = world
    body = web.get("/api/settings/summary").json()
    name = next(r for r in body["general"] if r["key"] == "ASSISTANT_NAME")
    assert name["value"] == rt.settings.agent_name
    assert any(r["key"] == "timezone" and r["value"] == "Asia/Kolkata" for r in body["general"])
    assert any(r["key"] == "access.trusted_shell" for r in body["security"])
    assert any(r["value"] == "no, loopback only" for r in body["security"])
    assert {r["label"] for r in body["system"]["rows"]} >= {
        "Environment",
        "Version",
        "Start at login",
    }
    assert body["integrations"]["social"][0]["workspace_name"] == "GHUMR"
    assert body["integrations"]["social"][0]["connected"] is False


def test_telegram_not_connected_names_the_reason_and_the_config_keys(world) -> None:  # type: ignore[no-untyped-def]
    web = world[0]
    telegram = web.get("/api/settings/summary").json()["integrations"]["telegram"]
    assert telegram["connected"] is False
    assert telegram["why"]
    assert "telegram.chat_id" in telegram["keys"]


def test_memory_and_audit_are_read_only_documents(world) -> None:  # type: ignore[no-untyped-def]
    web = world[0]
    assert web.get("/api/settings/memory").json() == {"facts": [{"key": "city", "value": "Delhi"}]}
    assert web.get("/api/settings/audit").json() == {"events": []}
    assert web.post("/api/settings/summary", headers=SAME).status_code == 405


# --- the command bar goes through intake -----------------------------------------------------


@pytest.fixture
def commands() -> Iterator[tuple[TestClient, list[tuple[str, str, str]]]]:
    from dataclasses import replace

    talked: list[tuple[str, str, str]] = []
    jobs = MemoryJobs()

    class FakeTeam:
        wiring = SimpleNamespace(jobs=jobs)

        def talk(self, member, text, origin="", project="", read_only=False):  # type: ignore[no-untyped-def]
            talked.append((member, project, text))
            jobs.save(Job("n1", member, text, text, utc_now()))
            return SimpleNamespace(id="n1", project=project)

        def label(self, project):  # type: ignore[no-untyped-def]
            return ""

        def wait(self, ids, timeout=0):  # type: ignore[no-untyped-def]
            return [SimpleNamespace(status=SimpleNamespace(is_open=False), result="all fine")]

        def reported(self, job_id):  # type: ignore[no-untyped-def]
            pass

    intake = replace(build_intake()[0], team=FakeTeam(), projects=Workspaces())
    app = FastAPI()
    register_command_api(
        app,
        SimpleNamespace(
            settings=SimpleNamespace(server=SimpleNamespace(port=8420)),
            intake=intake,
            team=FakeTeam(),
        ),
    )  # type: ignore[arg-type]
    yield TestClient(app, base_url="http://127.0.0.1:8420"), talked


def test_a_command_infers_the_workspace_and_reports_the_job(commands) -> None:  # type: ignore[no-untyped-def]
    web, talked = commands
    body = web.post("/api/command", json={"text": "fix the Railzy login bug"}, headers=SAME).json()
    assert talked == [("engineer", "railzy", "fix the Railzy login bug")]
    assert body["lines"] == ["all fine"]
    assert body["job"] == "n1"


def test_an_ambiguous_command_gets_the_workspace_question_and_starts_nothing(commands) -> None:  # type: ignore[no-untyped-def]
    web, talked = commands
    body = web.post(
        "/api/command", json={"text": "update on Bazaar and GHUMR sales"}, headers=SAME
    ).json()
    assert body["lines"] == ["Which workspace - GHUMR or GHUMR Bazaar?"]
    assert body["job"] == "" and talked == []


def test_an_intake_command_runs_without_the_team_and_the_guard_applies(commands) -> None:  # type: ignore[no-untyped-def]
    web, talked = commands
    body = web.post("/api/command", json={"text": "status"}, headers=SAME).json()
    assert body["ok"] is True and body["lines"] and talked == []
    assert web.post("/api/command", json={"text": ""}, headers=SAME).status_code == 400
    assert (
        web.post(
            "/api/command", json={"text": "status"}, headers={"Origin": "http://evil.example"}
        ).status_code
        == 403
    )


# --- today's plan ---------------------------------------------------------------------------


def test_today_shows_what_the_advisor_recommends() -> None:
    from aos.domain.work.task import Task

    tasks = FakeTasks()
    tasks.items = [
        Task(id="t1", project_key="railzy", title="Fix the signup", created_at=utc_now())
    ]
    advisor = Advisor(tasks=tasks, projects=Workspaces(), now=utc_now)  # type: ignore[arg-type]
    runtime = SimpleNamespace(
        advisor=advisor, clock=SimpleNamespace(now_local=lambda: datetime.now(ZONE))
    )
    app = FastAPI()
    register_today_api(app, runtime)  # type: ignore[arg-type]
    body = TestClient(app).get("/api/today").json()
    assert body["now"]["title"] == "Fix the signup"
    assert body["now"]["reason"]
    assert any(r["title"] == "Fix the signup" for r in body["ranking"])
    assert set(body) >= {"plan", "not_today", "worth_dropping", "capacity"}


def test_today_with_nothing_open_says_rest() -> None:
    advisor = Advisor(tasks=FakeTasks(), projects=Workspaces(), now=utc_now)  # type: ignore[arg-type]
    runtime = SimpleNamespace(
        advisor=advisor, clock=SimpleNamespace(now_local=lambda: datetime.now(ZONE))
    )
    app = FastAPI()
    register_today_api(app, runtime)  # type: ignore[arg-type]
    body = TestClient(app).get("/api/today").json()
    assert body["now"]["title"] == "" and body["now"]["reason"]
    assert body["plan"] == []


# --- smaller fixes ---------------------------------------------------------------------------


def test_an_alarm_event_has_its_own_category() -> None:
    assert categories_of(event(1, "alarm.fired", "chief")) == ["alarms"]


def test_the_owner_list_can_edit_and_delete(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, _jobs, _desk, rt = world
    rt.tasks.remove = lambda i: bool(rt.tasks.rows.pop(i, None))
    made = web.post(
        "/api/owner-tasks", json={"title": "Old", "project": "ghumr"}, headers=SAME
    ).json()["id"]
    edit = web.post(
        f"/api/owner-tasks/{made}/edit", json={"title": "New", "notes": "n"}, headers=SAME
    )
    assert edit.status_code == 200
    assert (rt.tasks.rows[made].title, rt.tasks.rows[made].notes) == ("New", "n")
    assert web.delete(f"/api/owner-tasks/{made}", headers=SAME).status_code == 200
    assert web.delete(f"/api/owner-tasks/{made}", headers=SAME).status_code == 404
    assert (
        web.delete("/api/owner-tasks/x", headers={"Origin": "http://evil.example"}).status_code
        == 403
    )


def test_settings_reachability_follows_the_host_and_lists_channels(world) -> None:  # type: ignore[no-untyped-def]
    web, _team, _jobs, _desk, _rt = world
    body = web.get("/api/settings/summary").json()
    assert body["integrations"]["channels"] == [
        {"name": "console", "reach": "local only", "order": "primary"}
    ]
    assert any(r["value"] == "no, loopback only" for r in body["security"])
