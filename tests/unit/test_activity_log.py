"""The activity log: one lifecycle from the owner's command to the outcome, from stored records.

Real SQLite migrated by the real migrations, the real bus (with its parent lookup), the real job
and usage repositories and the real executor, so the events, the `parent_job` column and the
timeline queries are the ones the service uses.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.activity_repository import SqliteActivityRepository
from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.studio_repository import SqliteJobRepository
from aos.adapters.persistence.sqlite.usage_repository import SqliteUsageRepository
from aos.app.activity.timeline import Filters, Timeline
from aos.app.events.bus import EventBus
from aos.app.events.jobs import announce_change
from aos.app.events.qa import verdict_of
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.intake.routing import Routing
from aos.common.logging_setup import REDACTED, register_secret
from aos.domain.ai.usage import Attempt, Outcome
from aos.domain.team.job import Job, JobStatus
from aos.entrypoints.api.activity_api import register_activity_api
from aos.entrypoints.service.event_wiring import event_bus
from aos.ports.execution import ToolResult

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
SECRET = "sk-live-activity-test-0123456789"
COMMAND = "ask Kiara to fix the jhumki page"


class Clock:
    def __init__(self) -> None:
        self.at = NOW

    def __call__(self) -> datetime:
        return self.at

    def tick(self, seconds: float = 1.0) -> datetime:
        self.at += timedelta(seconds=seconds)
        return self.at


class Approvals:
    def __init__(self) -> None:
        self.rows: dict[str, Any] = {}

    def save(self, request: Any) -> None:
        self.rows[request.id] = request

    def get(self, request_id: str) -> Any:
        return self.rows.get(request_id)


class Actions:
    def __init__(self) -> None:
        self.rows: list[Any] = []

    def append(self, action: Any) -> None:
        self.rows.append(action)

    def completed_fingerprints(self) -> set[str]:
        return set()


class Repo:
    """repo.status and repo.diff; the diff happens to print a key."""

    def __init__(self, clock: Clock, outputs: dict[str, str]) -> None:
        self.clock = clock
        self.outputs = outputs

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        self.clock.tick(2)  # the run takes two seconds
        return ToolResult(ok=True, outputs=self.outputs)


@dataclass
class World:
    sessions: sessionmaker[Session]
    database: Path
    bus: EventBus
    jobs: SqliteJobRepository
    usage: SqliteUsageRepository
    clock: Clock
    timeline: Timeline

    def save(self, job: Job) -> Job:
        """Store a job the way the team does: compare with the stored one, then announce."""
        before = self.jobs.get(job.id)
        self.jobs.save(job)
        announce_change(self.bus, before, job)
        return job

    def move(self, job: Job, status: JobStatus, result: str = "") -> Job:
        now = self.clock.tick()
        if status in {JobStatus.COMPLETED, JobStatus.FAILED}:
            return self.save(job.finished(now, result, ok=status is JobStatus.COMPLETED))
        started = job.started_at or (now if status is JobStatus.IN_PROGRESS else None)
        return self.save(replace(job, status=status, started_at=started))

    def executor(self, job: Job) -> Executor:
        def announce(kind: str, data: dict[str, str]) -> None:
            self.bus.emit(kind, member=job.member, job_id=job.id, project=job.project, data=data)

        return Executor(
            registry=build_registry(),
            tools={
                "repo.status": Repo(self.clock, {"status": "2 files changed"}),
                "repo.diff": Repo(self.clock, {"diff": f"+ NVIDIA_API_KEY={SECRET}"}),
            },
            approvals=Approvals(),  # type: ignore[arg-type]
            actions=Actions(),  # type: ignore[arg-type]
            now=self.clock,
            announce=announce,
        )

    def call(self, job: Job, provider: str, outcome: Outcome, fallback_from: str = "") -> None:
        self.usage.record(
            Attempt(
                at=self.clock.tick(),
                member=job.member,
                job_id=job.id,
                provider_id=provider,
                model_id=f"{provider}-model",
                outcome=outcome,
                latency_ms=900,
                input_tokens=100,
                output_tokens=20,
                fallback_from=fallback_from,
            )
        )


def migrated(database: Path, monkeypatch: pytest.MonkeyPatch) -> sessionmaker[Session]:
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    return session_factory(create_sqlite_engine(database))


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    database = tmp_path / "aos.db"
    sessions = migrated(database, monkeypatch)
    clock = Clock()
    register_secret(SECRET)
    yield World(
        sessions,
        database,
        event_bus(sessions, clock),
        SqliteJobRepository(sessions),
        SqliteUsageRepository(sessions),
        clock,
        Timeline(SqliteActivityRepository(sessions)),
    )


def job(job_id: str, member: str, title: str, at: datetime, parent: str = "") -> Job:
    return Job(job_id, member, title, title, at, parent=parent, project="ghumr", origin="telegram")


class FakeTeam:
    """Just enough of the team for the router to start one job."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.wiring = SimpleNamespace(events=world.bus)

    def talk(self, member: str, text: str, **fields: Any) -> Job:
        return self.world.save(job("ceo00001", member or "chief", text, self.world.clock()))

    def label(self, project: str) -> str:
        return ""

    def wait(self, ids: list[str], timeout: float) -> list[Job]:
        return []

    def member(self, key: str) -> Any:
        return SimpleNamespace(key=key, name=key.title())


class Router(Routing):
    def __init__(self, team: FakeTeam) -> None:
        self.team = team  # type: ignore[assignment]
        self.projects = SimpleNamespace(all=list)
        self.pending = {}

    def now(self) -> datetime:
        return NOW


def lifecycle(world: World) -> dict[str, Job]:
    """Telegram "ask Kiara to fix X": the chief hands it to Kiara, Kiara to Ananya for a check."""
    Router(FakeTeam(world))._through_team("chief", COMMAND, "telegram", "ghumr")
    ceo = world.move(world.jobs.get("ceo00001"), JobStatus.IN_PROGRESS)  # type: ignore[arg-type]
    world.call(ceo, "nvidia", Outcome.OK)
    dev = world.save(
        job("dev00001", "engineer", "Fix the jhumki page", world.clock.tick(), "ceo00001")
    )
    dev = world.move(dev, JobStatus.IN_PROGRESS)
    world.call(dev, "nvidia", Outcome.FAILED)
    world.call(dev, "groq", Outcome.OK, fallback_from="nvidia/nvidia-model")
    tools = world.executor(dev)
    tools.run("repo.status", {"repo": "ghumr"}, "ghumr")
    tools.run("repo.diff", {"repo": "ghumr"}, "ghumr")
    asked = tools.request("shell.run", {"command": "npm test"}, target="npm test")
    dev = world.move(dev, JobStatus.WAITING_APPROVAL)
    tools.decide(asked.id, granted=True, via=_channel())
    dev = world.move(dev, JobStatus.IN_PROGRESS)
    qa = world.save(job("qa000001", "qa", "Check the jhumki fix", world.clock.tick(), "dev00001"))
    qa = world.move(qa, JobStatus.IN_PROGRESS)
    qa = world.move(qa, JobStatus.COMPLETED, "PASS: the page loads, ran npm test, 12 passed")
    dev = world.move(dev, JobStatus.COMPLETED, "Fixed and checked by Ananya.")
    ceo = world.move(ceo, JobStatus.COMPLETED, "Done: the jhumki page is fixed.")
    return {"ceo": ceo, "dev": dev, "qa": qa}


def _channel() -> Any:
    from aos.domain.execution.approval import Channel

    return Channel.LOCAL_UI


def quiet_lifecycle(world: World) -> Job:
    """A second, unrelated lifecycle with one good groq call and nothing failing."""
    other = world.save(job("bkp00001", "chief", "Weekly backup check", world.clock.tick()))
    other = world.move(other, JobStatus.IN_PROGRESS)
    world.call(other, "groq", Outcome.OK)
    return world.move(other, JobStatus.COMPLETED, "All backups present.")


def types_of(world: World, job_id: str) -> list[str]:
    return [e.type for e in world.bus.after(0, 5000) if e.job_id == job_id]


def kinds(node: dict[str, Any]) -> list[str]:
    return [i["kind"] for i in node["items"]]


def child(node: dict[str, Any], member: str) -> dict[str, Any]:
    return next(
        i["job"] for i in node["items"] if i["kind"] == "job" and i["job"]["member"] == member
    )


# --- the events ----------------------------------------------------------------------


def test_an_owner_command_is_logged_with_its_channel_and_workspace(world: World) -> None:
    lifecycle(world)
    said = next(e for e in world.bus.after(0, 5000) if e.type == "command.received")
    assert said.job_id == "ceo00001"
    assert said.data == {
        "text": COMMAND,
        "channel": "telegram",
        "workspace": "ghumr",
        "member": "chief",
    }


def test_each_tool_run_is_logged_under_its_job_with_result_and_duration(world: World) -> None:
    lifecycle(world)
    runs = [e for e in world.bus.after(0, 5000) if e.type == "tool.ran"]
    assert [r.data["tool"] for r in runs] == ["repo.status", "repo.diff"]
    assert {r.job_id for r in runs} == {"dev00001"}
    assert {r.parent_job for r in runs} == {"ceo00001"}  # one query on the lead finds them
    assert {r.data["result"] for r in runs} == {"ok"}
    assert runs[0].data["duration_ms"] == "2000"
    assert runs[0].data["summary"] == "status: 2 files changed"


def test_a_secret_in_a_tool_output_is_redacted_in_the_summary(world: World) -> None:
    lifecycle(world)
    diff = next(e for e in world.bus.after(0, 5000) if e.data.get("tool") == "repo.diff")
    assert SECRET not in diff.data["summary"]
    assert REDACTED in diff.data["summary"]
    tree = world.timeline.lifecycle("ceo00001")
    assert SECRET not in str(tree)


def test_a_refused_tool_run_is_logged_as_refused(world: World) -> None:
    dev = world.save(job("dev00009", "engineer", "Try a missing tool", NOW))
    world.executor(dev).run("no.such_tool", {}, "x")
    ran = next(e for e in world.bus.after(0) if e.type == "tool.ran")
    assert ran.data["result"] == "refused"
    assert ran.job_id == "dev00009"


def test_the_qa_member_finishing_logs_her_verdict(world: World) -> None:
    lifecycle(world)
    assert "qa.result" in types_of(world, "qa000001")
    verdict = next(e for e in world.bus.after(0, 5000) if e.type == "qa.result")
    assert verdict.data["verdict"] == "pass"
    assert verdict.parent_job == "dev00001"
    assert "qa.result" not in types_of(world, "dev00001")  # only her jobs carry one


def test_a_qa_verdict_is_read_honestly() -> None:
    base = Job("q", "qa", "t", "b", NOW, status=JobStatus.COMPLETED)
    assert verdict_of(replace(base, result="FAIL: 2 tests broke")) == "fail"
    assert verdict_of(replace(base, result="Passed: all green")) == "pass"
    assert verdict_of(replace(base, result="Looked at it, seems fine")) == "unclear"
    assert verdict_of(replace(base, status=JobStatus.FAILED, result="PASS")) == "fail"


# --- one lifecycle --------------------------------------------------------------------


def test_the_drawer_tree_runs_command_ceo_dev_qa_outcome_in_time_order(world: World) -> None:
    lifecycle(world)
    found = world.timeline.lifecycle("qa000001")  # any job in it opens the whole lifecycle
    assert found is not None
    assert found["command"]["text"] == COMMAND
    assert found["command"]["channel"] == "telegram"
    root = found["tree"]
    assert (root["job_id"], root["member"], root["level"]) == ("ceo00001", "chief", 0)
    dev = child(root, "engineer")
    qa = child(dev, "qa")
    assert (dev["level"], qa["level"]) == (1, 2)
    assert "qa" in kinds(qa)
    assert next(i for i in qa["items"] if i["kind"] == "qa")["verdict"] == "pass"
    for node in (root, dev, qa):
        moments = [i["at"] for i in node["items"]]
        assert moments == sorted(moments)
    assert found["outcome"] == {"status": "ok", "result": "Done: the jhumki page is fixed."}
    row = found["lifecycle"]
    assert row["members"][:3] == ["chief", "engineer", "qa"]
    assert row["jobs"] == 3
    assert row["tool_runs"] == 2


def test_model_calls_show_in_the_job_timeline_with_the_fallback_marked(world: World) -> None:
    lifecycle(world)
    dev = child(world.timeline.lifecycle("ceo00001")["tree"], "engineer")  # type: ignore[index]
    calls = [i for i in dev["items"] if i["kind"] == "model"]
    assert [(c["provider"], c["status"]) for c in calls] == [("nvidia", "failed"), ("groq", "ok")]
    assert calls[1]["fallback_from"] == "nvidia/nvidia-model"
    assert calls[0]["latency_ms"] == 900
    row = world.timeline.lifecycle("ceo00001")["lifecycle"]  # type: ignore[index]
    assert row["model_calls"] == 3
    assert row["failed_calls"] == 1
    assert set(row["models"]) == {"nvidia/nvidia-model", "groq/groq-model"}


def test_tool_runs_sit_in_the_job_that_ran_them(world: World) -> None:
    lifecycle(world)
    dev = child(world.timeline.lifecycle("ceo00001")["tree"], "engineer")  # type: ignore[index]
    tools = [i for i in dev["items"] if i["kind"] == "tool"]
    assert [(t["tool"], t["result"], t["duration_ms"]) for t in tools] == [
        ("repo.status", "ok", 2000),
        ("repo.diff", "ok", 2000),
    ]


def test_an_approval_shows_in_the_tree_with_its_outcome(world: World) -> None:
    lifecycle(world)
    dev = child(world.timeline.lifecycle("ceo00001")["tree"], "engineer")  # type: ignore[index]
    approvals = [(i["state"], i["tool"]) for i in dev["items"] if i["kind"] == "approval"]
    assert approvals == [("requested", "shell.run"), ("approved", "shell.run")]
    states = [i["state"] for i in dev["items"] if i["kind"] == "status"]
    assert states[-1] == "completed"


def test_an_unknown_job_has_no_lifecycle(world: World) -> None:
    assert world.timeline.lifecycle("nope0000") is None


# --- the list and its filters ------------------------------------------------------------


def test_the_list_has_one_row_per_top_level_job_newest_first(world: World) -> None:
    lifecycle(world)
    quiet_lifecycle(world)
    rows = world.timeline.lifecycles(Filters())["lifecycles"]
    assert [r["job_id"] for r in rows] == ["bkp00001", "ceo00001"]
    assert rows[1]["command"]["text"] == COMMAND
    assert rows[1]["duration_ms"] is not None


def test_provider_and_status_filters_keep_only_matching_model_rows(world: World) -> None:
    lifecycle(world)
    quiet_lifecycle(world)
    nvidia_failed = world.timeline.lifecycles(Filters(provider="nvidia", status="failed"))
    assert [r["job_id"] for r in nvidia_failed["lifecycles"]] == ["ceo00001"]
    groq_failed = world.timeline.lifecycles(Filters(provider="groq", status="failed"))
    assert groq_failed["lifecycles"] == []
    groq_ok = world.timeline.lifecycles(Filters(provider="groq", status="ok"))
    assert [r["job_id"] for r in groq_ok["lifecycles"]] == ["bkp00001", "ceo00001"]


def test_search_finds_the_command_or_a_job_title(world: World) -> None:
    lifecycle(world)
    quiet_lifecycle(world)
    found = world.timeline.lifecycles(Filters(text="JHUMKI"))["lifecycles"]
    assert [r["job_id"] for r in found] == ["ceo00001"]
    by_title = world.timeline.lifecycles(Filters(text="backup"))["lifecycles"]
    assert [r["job_id"] for r in by_title] == ["bkp00001"]


def test_member_module_and_status_filters(world: World) -> None:
    lifecycle(world)
    quiet_lifecycle(world)
    ids = lambda f: [r["job_id"] for r in world.timeline.lifecycles(f)["lifecycles"]]  # noqa: E731
    assert ids(Filters(member="qa")) == ["ceo00001"]
    assert ids(Filters(module="tool")) == ["ceo00001"]
    assert ids(Filters(module="approval")) == ["ceo00001"]
    assert ids(Filters(module="model")) == ["bkp00001", "ceo00001"]
    assert ids(Filters(status="failed")) == ["ceo00001"]  # the failed nvidia call
    assert ids(Filters(job="dev00001")) == ["ceo00001"]
    assert ids(Filters(project="bazaar")) == []


def test_pages_continue_from_the_cursor(world: World) -> None:
    lifecycle(world)
    quiet_lifecycle(world)
    first = world.timeline.lifecycles(Filters(), limit=1)
    assert [r["job_id"] for r in first["lifecycles"]] == ["bkp00001"]
    assert first["next"]
    second = world.timeline.lifecycles(
        Filters(), limit=1, before=datetime.fromisoformat(first["next"])
    )
    assert [r["job_id"] for r in second["lifecycles"]] == ["ceo00001"]
    assert second["next"] == ""


def test_history_survives_a_restart(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    lifecycle(world)
    before = world.timeline.lifecycle("ceo00001")
    reopened = session_factory(create_sqlite_engine(world.database))  # a fresh process's view
    after = Timeline(SqliteActivityRepository(reopened)).lifecycle("ceo00001")
    assert after == before


# --- over HTTP ---------------------------------------------------------------------------


def client(world: World) -> TestClient:
    app = FastAPI()
    members = [SimpleNamespace(key="engineer", name="Kiara Malhotra")]
    runtime = SimpleNamespace(activity=world.timeline, team=SimpleNamespace(members=members))
    register_activity_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app)


def test_the_api_filters_lifecycles_and_serves_one_tree(world: World) -> None:
    lifecycle(world)
    quiet_lifecycle(world)
    http = client(world)
    listed = http.get("/api/activity", params={"provider": "nvidia", "status": "failed"})
    assert listed.status_code == 200
    body = listed.json()
    assert [r["job_id"] for r in body["lifecycles"]] == ["ceo00001"]
    assert body["names"] == {"engineer": "Kiara Malhotra"}
    assert "tool" in body["options"]["modules"]
    tree = http.get("/api/activity/job/dev00001").json()
    assert tree["tree"]["job_id"] == "ceo00001"
    assert tree["command"]["text"] == COMMAND


def test_the_api_refuses_bad_filters_and_unknown_jobs(world: World) -> None:
    http = client(world)
    assert http.get("/api/activity", params={"status": "maybe"}).status_code == 400
    assert http.get("/api/activity", params={"since": "yesterday"}).status_code == 400
    assert http.get("/api/activity/job/nope0000").status_code == 404
    since = http.get("/api/activity", params={"since": "2026-12-05"})
    assert since.status_code == 200
