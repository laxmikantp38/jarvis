"""The Command Center's overview document and the root serving rules."""

from __future__ import annotations

import json
import re
from datetime import datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.team.presence import Presence, State
from aos.common.timeutil import utc_now
from aos.domain.events.entry import LogEvent
from aos.domain.execution.approval import Outcome
from aos.domain.scheduling.recurrence import Recurrence
from aos.domain.scheduling.trigger import Trigger
from aos.domain.team.job import Job, JobStatus
from aos.entrypoints.api.overview_pages import overview_of, register_interface, register_overview

ZONE = ZoneInfo("Asia/Kolkata")


class Jobs:
    def __init__(self, jobs: list[Job]) -> None:
        self.jobs = jobs

    def recent(self, limit: int = 60) -> list[Job]:
        return self.jobs[:limit]

    def open(self) -> list[Job]:
        return [j for j in self.jobs if j.status.is_open]

    def for_project(self, project: str, limit: int = 20) -> list[Job]:
        return [j for j in self.jobs if j.project == project][:limit]


class Bus:
    def __init__(self, events: list[LogEvent]) -> None:
        self.events = events

    def newest(self, limit: int = 100, type: str = "") -> list[LogEvent]:
        return self.events[-limit:]

    def for_project(self, project: str, limit: int = 30) -> list[LogEvent]:
        return [e for e in self.events if e.project == project][-limit:]

    def last_id(self) -> int:
        return self.events[-1].id if self.events else 0


def member(key: str, name: str) -> SimpleNamespace:
    return SimpleNamespace(
        key=key,
        name=name,
        title="Role",
        seat=SimpleNamespace(value="desk"),
        colour="#00BFFF",
        initials=name[:2].upper(),
    )


def job(
    id: str, who: str, project: str, status: JobStatus, finished: datetime | None = None
) -> Job:
    return Job(
        id=id,
        member=who,
        title=f"job {id}",
        brief="",
        created_at=utc_now() - timedelta(hours=3),
        status=status,
        project=project,
        finished_at=finished,
    )


def runtime(
    jobs: list[Job] | None = None,
    events: list[LogEvent] | None = None,
    *,
    team: bool = True,
    triggers: list[Trigger] | None = None,
    approvals: list[Any] | None = None,
) -> Any:
    members = [member("chief", "Chief"), member("dev", "Kiara")]
    states = {
        "chief": Presence("chief", State.WORKING, "writing", "g1", utc_now()),
        "dev": Presence("dev", State.IDLE),
    }
    the_team = (
        SimpleNamespace(
            members=members,
            wiring=SimpleNamespace(jobs=Jobs(jobs or [])),
            presence=SimpleNamespace(presence=lambda key: states[key]),
            member=lambda key: next((m for m in members if m.key == key), None),
        )
        if team
        else None
    )
    return SimpleNamespace(
        settings=SimpleNamespace(agent_name="Helper", server=SimpleNamespace(port=8420)),
        zone=ZONE,
        team=the_team,
        projects=SimpleNamespace(
            all=lambda: [
                SimpleNamespace(key="bazaar", name="GHUMR Bazaar", site="b.example"),
                SimpleNamespace(key="ghumr", name="GHUMR", site="g.example"),
                SimpleNamespace(key="personal", name="Personal"),
            ]
        ),
        triggers=SimpleNamespace(all=lambda: triggers or []),
        bus=Bus(events or []),
        executor=SimpleNamespace(approvals=SimpleNamespace(pending=lambda: approvals or [])),
        usage=SimpleNamespace(totals=lambda: SimpleNamespace(calls=3, tokens=900, cost_usd=0.5)),
    )


def event(id: int, project: str) -> LogEvent:
    return LogEvent(id, utc_now(), "task.created", "chief", f"j{id}", project, {"title": f"t{id}"})


def test_an_empty_system_returns_zeros_and_empty_lists() -> None:
    body = overview_of(runtime(team=False))
    assert body["online"] is False
    assert body["kpis"] == {
        "active": 0,
        "in_progress": 0,
        "completed_today": 0,
        "approvals": 0,
        "employees_online": 0,
        "employees_working": 0,
    }
    assert body["team"] == body["completed"] == body["events"] == body["triggers"] == []
    assert body["name"] == "Helper"
    assert [p["key"] for p in body["project_cards"]] == [
        "ghumr",
        "bazaar",
    ]  # workspaces, stores first
    assert [p["key"] for p in body["projects"]] == ["ghumr", "bazaar"]
    assert body["project_cards"][0]["open"] == 0


def test_the_shape_and_counts() -> None:
    now = utc_now()
    jobs = [
        job("a", "chief", "ghumr", JobStatus.IN_PROGRESS),
        job("b", "dev", "bazaar", JobStatus.ASSIGNED),
        job("c", "dev", "bazaar", JobStatus.COMPLETED, now),
        job("d", "dev", "ghumr", JobStatus.COMPLETED, now - timedelta(days=2)),
    ]
    due = now + timedelta(hours=2)
    trigger = Trigger("t", "Morning", "", Recurrence(time(8, 0)), next_due_at=due)
    body = overview_of(runtime(jobs, [event(1, "ghumr"), event(2, "bazaar")], triggers=[trigger]))
    assert body["kpis"]["active"] == 2
    assert body["kpis"]["in_progress"] == 1
    assert body["kpis"]["completed_today"] == 1
    assert body["kpis"]["employees_online"] == 2
    assert body["kpis"]["employees_working"] == 1
    assert body["last_event_id"] == 2
    assert body["completed"][0]["title"] == "job c"
    assert body["completed"][0]["member_name"] == "Kiara"
    assert body["usage"] == {"calls": 3, "tokens": 900, "cost_usd": 0.5}
    assert body["triggers"][0]["title"] == "Morning"
    chief = next(m for m in body["team"] if m["key"] == "chief")
    assert chief["state"] == "working" and chief["job"] == "job a"
    bazaar = next(c for c in body["project_cards"] if c["key"] == "bazaar")
    assert (bazaar["open"], bazaar["in_progress"], bazaar["completed"]) == (1, 0, 1)
    assert "link" not in bazaar
    assert [e["id"] for e in bazaar["recent"]] == [2]


def test_the_project_filter_narrows_counts_feed_cards_and_team() -> None:
    jobs = [
        job("a", "chief", "ghumr", JobStatus.IN_PROGRESS),
        job("b", "dev", "bazaar", JobStatus.ASSIGNED),
    ]
    body = overview_of(runtime(jobs, [event(1, "ghumr"), event(2, "bazaar")]), "bazaar")
    assert body["project"] == "bazaar"
    assert body["kpis"]["active"] == 1
    assert [e["project"] for e in body["events"]] == ["bazaar"]
    assert [c["key"] for c in body["project_cards"]] == ["bazaar"]
    chief = next(m for m in body["team"] if m["key"] == "chief")
    assert chief["job"] == "" and chief["doing"] == ""  # her work is on the other project
    dev = next(m for m in body["team"] if m["key"] == "dev")
    assert dev["job"] == "job b"


def test_an_unknown_project_means_all() -> None:
    body = overview_of(runtime([job("a", "chief", "ghumr", JobStatus.ASSIGNED)]), "nope")
    assert body["project"] == "all"
    assert body["kpis"]["active"] == 1


def test_the_endpoint_serves_the_document() -> None:
    app = FastAPI()
    register_overview(app, runtime())
    response = TestClient(app).get("/api/overview", params={"project": "ghumr"})
    assert response.status_code == 200
    assert response.json()["project"] == "ghumr"
    assert response.headers["cache-control"] == "no-store"


@pytest.fixture
def built(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>app</html>", encoding="utf-8")
    (tmp_path / "assets" / "a.js").write_text("1", encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    return tmp_path


def client(dist: Path) -> TestClient:
    app = FastAPI()
    register_overview(app, runtime())
    register_interface(app, runtime(), dist)
    return TestClient(app)


def test_any_path_returns_the_app_and_assets_are_served(built: Path) -> None:
    c = client(built)
    for path in ("/", "/ai", "/ai/health", "/approvals", "/deep/link"):
        assert c.get(path).text == "<html>app</html>"
    asset = c.get("/assets/a.js")
    assert asset.text == "1" and "immutable" in asset.headers["cache-control"]
    assert c.get("/assets/missing.js").status_code == 404
    assert c.get("/favicon.svg").status_code == 200


def test_reserved_paths_are_never_the_app(built: Path) -> None:
    c = client(built)
    assert c.get("/api/overview").headers["content-type"].startswith("application/json")
    for path in (
        "/api/nope",
        "/media/x.png",
        "/static/x.css",
        "/legacy/nope",
        "/api",
        "/assets",
        "/media",
        "/static",
        "/legacy",
        "/legacy/",
    ):
        assert c.get(path).status_code == 404, path


def test_dotted_paths_are_files_not_pages(built: Path) -> None:
    (built / "robots.txt").write_text("User-agent: *", encoding="utf-8")
    c = client(built)
    assert c.get("/robots.txt").text == "User-agent: *"
    assert c.get("/favicon.svg").status_code == 200
    for path in ("/missing.ico", "/a/b/missing.png", "/index.html"):
        assert c.get(path).status_code == 404, path


def test_the_catch_all_is_the_last_route() -> None:
    from aos.entrypoints.api.app import create_app

    routes = create_app(runtime()).routes  # type: ignore[arg-type]
    assert {getattr(r, "path", "") for r in routes[-2:]} == {"/", "/{path:path}"}


def test_the_old_prefix_redirects_to_the_plain_path(built: Path) -> None:
    c = client(built)
    for old, new in (
        ("/app", "/"),
        ("/app/", "/"),
        ("/app/ai", "/ai"),
        ("/app/approvals", "/approvals"),
    ):
        response = c.get(old, follow_redirects=False)
        assert response.status_code == 301
        assert response.headers["location"] == new
    assert (
        c.get("/app/ai?tab=health", follow_redirects=False).headers["location"] == "/ai?tab=health"
    )


def test_the_old_prefix_never_redirects_to_another_host(built: Path) -> None:
    c = client(built)
    for old, new in (
        ("/app//evil.example", "/evil.example"),
        ("/app/%2F%2Fevil.example", "/evil.example"),
        ("/app/x%23y", "/x%23y"),
    ):
        response = c.get(old, follow_redirects=False)
        assert response.status_code == 301
        assert response.headers["location"] == new, old


def test_files_outside_the_build_are_never_served(built: Path) -> None:
    (built.parent / "secret.txt").write_text("secret", encoding="utf-8")
    response = client(built).get("/assets/%2e%2e/secret.txt")
    assert response.status_code == 404
    assert "secret" not in response.text
    for prefix in ("assets", "media", "static", "legacy", "api"):
        for tail in (f"/{prefix}/%2e%2e/secret.txt", f"/{prefix}/..%2fsecret.txt"):
            assert client(built).get(tail).status_code == 404, tail


def test_without_a_build_the_page_says_so(tmp_path: Path) -> None:
    response = client(tmp_path / "nothing").get("/tasks")
    assert response.status_code == 200
    assert "Interface not built yet" in response.text
    assert "Helper" in response.text


def test_no_old_page_is_linked_from_the_overview_or_the_not_built_page(tmp_path: Path) -> None:
    body = overview_of(runtime())
    assert "link" not in json.dumps(body)
    page = client(tmp_path / "nothing").get("/").text
    assert "href=" not in page


def test_a_pending_approval_counts() -> None:
    pending = [
        SimpleNamespace(
            id="a",
            action="x",
            target="y",
            level=SimpleNamespace(value="L2"),
            consequences="",
            expires_at=utc_now() + timedelta(hours=1),
            tool="t",
            status=lambda now: Outcome.PENDING,
        )
    ]
    assert overview_of(runtime(approvals=pending))["kpis"]["approvals"] == 1


def test_a_failing_section_does_not_break_the_overview() -> None:
    rt = runtime()
    rt.triggers = SimpleNamespace(all=lambda: 1 / 0)
    rt.executor = SimpleNamespace(approvals=SimpleNamespace(pending=lambda: 1 / 0))
    body = overview_of(rt)
    assert body["triggers"] == [] and body["kpis"]["approvals"] == 0


def test_the_project_feed_comes_from_that_projects_events() -> None:
    noise = [event(n, "ghumr") for n in range(1, 60)]
    body = overview_of(runtime(events=[*noise, event(60, "bazaar")]), "bazaar")
    assert [e["id"] for e in body["events"]] == [60]  # not lost behind the newest 40 overall


def test_working_counts_only_work_in_the_selection() -> None:
    jobs = [job("a", "chief", "ghumr", JobStatus.IN_PROGRESS)]
    assert overview_of(runtime(jobs), "ghumr")["kpis"]["employees_working"] == 1
    assert overview_of(runtime(jobs), "bazaar")["kpis"]["employees_working"] == 0


def _shape(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _shape(v) for k, v in value.items() if k != "data"}
    if isinstance(value, list):
        return _shape(value[0]) if value else None
    return None


def _same_keys(a: Any, b: Any, where: str = "") -> list[str]:
    if a is None or b is None:
        return []  # an empty list on one side says nothing about the keys
    if isinstance(a, dict) != isinstance(b, dict):
        return [where]
    if not isinstance(a, dict):
        return []
    out = [f"{where}.{k}" for k in a.keys() ^ b.keys()]
    for k in a.keys() & b.keys():
        out += _same_keys(a[k], b[k], f"{where}.{k}")
    return out


def test_the_frontend_fixture_has_the_shape_the_server_returns() -> None:
    fixture = json.loads(
        (Path(__file__).resolve().parents[2] / "frontend/src/fixtures/overview.json").read_text(
            encoding="utf-8"
        )
    )
    now = utc_now()
    jobs = [
        job("a", "chief", "ghumr", JobStatus.IN_PROGRESS),
        job("b", "dev", "ghumr", JobStatus.COMPLETED, now),
    ]
    trigger = Trigger("t", "T", "", Recurrence(time(8, 0)), next_due_at=now + timedelta(hours=1))
    actual = overview_of(runtime(jobs, [event(1, "ghumr")], triggers=[trigger]))
    assert _same_keys(_shape(fixture), _shape(actual)) == []


def test_no_interface_source_uses_the_old_prefix() -> None:
    source = Path(__file__).resolve().parents[2] / "frontend"
    files = [
        *(source / "src").rglob("*.ts*"),
        *(source / "src").rglob("*.css"),
        *(source / "public").rglob("*"),
        source / "index.html",
        source / "vite.config.ts",
    ]
    text_kinds = {".ts", ".tsx", ".css", ".html", ".js", ".json", ".svg", ".txt", ".webmanifest"}
    found = [
        f.name
        for f in files
        if f.is_file()
        and f.suffix in text_kinds
        and re.search(r"""["'`(]/app([/?#]|["'`)])""", f.read_text(encoding="utf-8"))
    ]
    assert found == []
