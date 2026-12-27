"""Reports, the Development Center and the Content Studio: their data and their forms."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.finance_repository import (
    SqliteExpenseRepository,
    SqliteGoalRepository,
    SqliteRevenueRepository,
)
from aos.adapters.persistence.sqlite.judgement_repository import (
    SqliteDecisionRepository,
    SqliteExperimentRepository,
)
from aos.adapters.persistence.sqlite.models import Base
from aos.adapters.persistence.sqlite.work_repository import SqliteEventStore
from aos.app.finance.goals import Goals, seed_goals
from aos.app.finance.ledger import Ledger
from aos.app.marketing.studio import StudioError
from aos.app.team.shared import TeamError
from aos.domain.ai.usage import Attempt, Outcome
from aos.domain.finance.money import Money
from aos.domain.marketing.asset import Asset, AssetKind
from aos.domain.team.job import Job, JobStatus
from aos.domain.work.project import Division
from aos.entrypoints.api.dev_api import create_dev_job, dev_of, register_dev_api
from aos.entrypoints.api.reports_api import register_reports_api, reports_of
from aos.entrypoints.api.studio_api import (
    create_video,
    products_of,
    register_studio_api,
    studio_of,
)

ZONE = ZoneInfo("Asia/Kolkata")
NOW = datetime.now(UTC)
SAME = {"Origin": "http://127.0.0.1:8765"}
SETTINGS = SimpleNamespace(server=SimpleNamespace(port=8765))


def project(key: str, name: str, **extra: Any) -> SimpleNamespace:
    fields: dict[str, Any] = {"brand": "", "repo": "", "division": None, "site": ""}
    return SimpleNamespace(key=key, name=name, **{**fields, **extra})


GHUMR = project("ghumr", "GHUMR", brand="ghumr", repo="ghumr", division=Division.BUSINESS)
BAZAAR = project(
    "bazaar", "GHUMR Bazaar", brand="bazaar", repo="bazaar", division=Division.BUSINESS
)
ETU = project("etu", "Explore The Unmapped", division=Division.PERSONAL)
PROJECTS = SimpleNamespace(
    all=lambda: [GHUMR, BAZAAR, ETU],
    get=lambda key: next((p for p in (GHUMR, BAZAAR, ETU) if p.key == key), None),
)


def job(  # noqa: PLR0913 - a test builder with optional knobs
    id: str,
    member: str,
    status: JobStatus,
    *,
    project: str = "ghumr",
    days_ago: float = 1,
    title: str = "",
    brief: str = "",
) -> Job:
    at = NOW - timedelta(days=days_ago)
    return Job(
        id=id,
        member=member,
        title=title or f"job {id}",
        brief=brief,
        created_at=at - timedelta(hours=1),
        status=status,
        project=project,
        finished_at=None if status.is_open else at,
    )


class Jobs:
    def __init__(self, jobs: list[Job]) -> None:
        self.jobs = jobs

    def finished_since(self, start: datetime, limit: int = 20_000) -> list[Job]:
        return [j for j in self.jobs if j.finished_at is not None and j.finished_at >= start]

    def recent(self, limit: int = 60) -> list[Job]:
        return sorted(self.jobs, key=lambda j: j.created_at, reverse=True)[:limit]

    def for_project(self, key: str, limit: int = 20) -> list[Job]:
        return [j for j in self.recent(limit) if j.project == key]

    def open(self) -> list[Job]:
        return [j for j in self.jobs if j.status.is_open]


MEMBERS = [
    SimpleNamespace(key="chief", name="Chief", initials="CH", colour="#7cc4ff"),
    SimpleNamespace(key="engineer", name="Kiara", initials="DE", colour="#7cc4ff"),
    SimpleNamespace(key="qa", name="Quinn", initials="QU", colour="#5af0aa"),
    SimpleNamespace(key="manager", name="Meera", initials="ME", colour="#ffb86b"),
]


class Team:
    def __init__(self, jobs: list[Job], refuse: str = "") -> None:
        self.members = MEMBERS
        self.wiring = SimpleNamespace(jobs=Jobs(jobs))
        self.assigned: list[dict[str, Any]] = []
        self.refuse = refuse

    def member(self, key: str) -> Any:
        return next((m for m in MEMBERS if m.key == key), None)

    def assign(self, member: str, brief: str, **fields: Any) -> Job:
        if self.refuse:
            raise TeamError(self.refuse)
        self.assigned.append({"member": member, "brief": brief, **fields})
        return job("new1", member, JobStatus.ASSIGNED, project=fields.get("project", ""))


def attempt(job_id: str, days_ago: float = 1, cost: float = 0.01) -> Attempt:
    return Attempt(
        at=NOW - timedelta(days=days_ago),
        member="qa",
        job_id=job_id,
        provider_id="p",
        model_id="m",
        outcome=Outcome.OK,
        input_tokens=100,
        output_tokens=50,
        cost_usd=cost,
        priced=True,
    )


def asset(id: str, brand: str, kind: AssetKind = AssetKind.VIDEO, days_ago: float = 1) -> Asset:
    return Asset(
        id=id,
        brand=brand,
        kind=kind,
        path=f"{brand}/{id}.mp4",
        created_at=NOW - timedelta(days=days_ago),
        product_title="Kurta",
    )


def analytics_runtime(
    jobs: list[Job], attempts: list[Attempt] | None = None, assets: list[Asset] | None = None
) -> Any:
    return SimpleNamespace(
        zone=ZONE,
        settings=SETTINGS,
        projects=PROJECTS,
        team=Team(jobs),
        usage=SimpleNamespace(
            attempts_since=lambda since: [a for a in attempts or [] if a.at >= since]
        ),
        studio=SimpleNamespace(assets=SimpleNamespace(recent=lambda limit, brand="": assets or [])),
    )


class TestReportsRange:
    def test_seven_days_leaves_out_what_finished_ten_days_ago(self) -> None:
        jobs = [
            job("a", "engineer", JobStatus.COMPLETED, days_ago=2),
            job("b", "engineer", JobStatus.COMPLETED, days_ago=10),
            job("c", "engineer", JobStatus.FAILED, days_ago=3),
        ]
        runtime = analytics_runtime(jobs)
        week = reports_of(runtime, 7)
        month = reports_of(runtime, 30)
        assert week["kpis"]["tasks_completed"] == 1 and week["kpis"]["tasks_failed"] == 1
        assert month["kpis"]["tasks_completed"] == 2
        assert len(week["trend"]) == 7 and len(month["trend"]) == 30
        assert sum(p["completed"] for p in month["trend"]) == 2

    def test_a_range_the_page_does_not_offer_falls_back_to_thirty(self) -> None:
        assert reports_of(analytics_runtime([]), 45)["range"] == 30

    def test_one_workspace_sees_only_its_own_jobs_calls_and_videos(self) -> None:
        jobs = [
            job("g1", "qa", JobStatus.COMPLETED, project="ghumr"),
            job("g2", "qa", JobStatus.FAILED, project="ghumr"),
            job("b1", "qa", JobStatus.COMPLETED, project="bazaar"),
            job("b2", "engineer", JobStatus.COMPLETED, project="bazaar"),
        ]
        attempts = [attempt("g1"), attempt("b1"), attempt("b2"), attempt("")]
        assets = [
            asset("v1", "ghumr"),
            asset("v2", "bazaar"),
            asset("i1", "ghumr", AssetKind.IMAGE),
        ]
        runtime = analytics_runtime(jobs, attempts, assets)

        everything = reports_of(runtime, 30)["kpis"]
        assert everything["tasks_completed"] == 3 and everything["videos_made"] == 2
        assert everything["model_calls"] == 4

        ghumr = reports_of(runtime, 30, "ghumr")
        assert ghumr["project"] == "ghumr"
        assert ghumr["kpis"]["tasks_completed"] == 1
        assert ghumr["kpis"]["videos_made"] == 1
        assert ghumr["kpis"]["model_calls"] == 1
        assert ghumr["kpis"]["model_tokens"] == 150
        assert [r["key"] for r in ghumr["by_workspace"]] == ["ghumr"]

    def test_qa_completion_rate_counts_finished_qa_jobs_only(self) -> None:
        jobs = [
            job("1", "qa", JobStatus.COMPLETED),
            job("2", "qa", JobStatus.COMPLETED),
            job("3", "qa", JobStatus.FAILED),
            job("4", "engineer", JobStatus.FAILED),
        ]
        kpis = reports_of(analytics_runtime(jobs), 30)["kpis"]
        assert kpis["qa_runs"] == 3
        assert kpis["qa_completion_rate"] == 66.7

    def test_no_data_is_an_empty_state_not_zero_percent(self) -> None:
        body = reports_of(analytics_runtime([]), 30)
        assert body["empty"] is True
        assert body["kpis"]["qa_completion_rate"] is None
        assert body["performers"] == [] and body["by_workspace"] == []

    def test_charts_have_real_figures_and_ranked_people(self) -> None:
        jobs = [
            job("1", "engineer", JobStatus.COMPLETED, project="ghumr"),
            job("2", "engineer", JobStatus.COMPLETED, project="ghumr"),
            job("3", "qa", JobStatus.COMPLETED, project="bazaar"),
            job("4", "qa", JobStatus.FAILED, project="bazaar"),
            job("5", "manager", JobStatus.COMPLETED, project=""),
        ]
        body = reports_of(analytics_runtime(jobs), 30)
        assert [(r["key"], r["completed"]) for r in body["by_workspace"]][:2] == [
            ("ghumr", 2),
            ("bazaar", 1),
        ]
        assert {r["key"] for r in body["by_workspace"]} == {"ghumr", "bazaar", "none"}
        assert body["performers"][0]["key"] == "engineer"
        assert body["performers"][0]["success_rate"] == 100.0
        qa = next(r for r in body["performers"] if r["key"] == "qa")
        assert qa["success_rate"] == 50.0

    def test_the_endpoint_serves_the_same_document(self) -> None:
        runtime = analytics_runtime([job("a", "qa", JobStatus.COMPLETED)])
        app = FastAPI()
        register_reports_api(app, SimpleNamespace(**{**vars(runtime), **vault(runtime)}))  # type: ignore[arg-type]
        body = TestClient(app).get("/api/reports?days=7&project=ghumr").json()
        assert body["range"] == 7 and body["project"] == "ghumr"
        assert body["kpis"]["tasks_completed"] == 1


# --- goals, money, decisions, experiments: the old features, on real storage --------------------


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    created = create_sqlite_engine(tmp_path / "t.db")
    Base.metadata.create_all(created)
    yield created
    created.dispose()


def vault(runtime: Any) -> dict[str, Any]:
    """Whatever the ledger endpoints need that the analytics fixture lacks."""
    return {"clock": SimpleNamespace(now_local=lambda: datetime.now(ZONE))}


@pytest.fixture
def ledger_client(engine: Engine) -> TestClient:
    sessions = session_factory(engine)
    revenue, expenses, goals = (
        SqliteRevenueRepository(sessions),
        SqliteExpenseRepository(sessions),
        SqliteGoalRepository(sessions),
    )
    ledger = Ledger(revenue, expenses, SqliteEventStore(sessions), lambda: datetime.now(UTC))
    today = datetime.now(ZONE).date()
    goals.add_missing(
        seed_goals(Money.of(1_000_000), today - timedelta(days=60), today + timedelta(days=300))
    )
    runtime = SimpleNamespace(
        zone=ZONE,
        settings=SETTINGS,
        projects=PROJECTS,
        clock=SimpleNamespace(now_local=lambda: datetime.now(ZONE)),
        ledger=ledger,
        goals=goals,
        goal_engine=Goals(goals, revenue, lambda: datetime.now(UTC)),
        decisions=SqliteDecisionRepository(sessions),
        experiments=SqliteExperimentRepository(sessions),
        review=SimpleNamespace(
            compose=lambda: SimpleNamespace(
                week_of=date(2026, 11, 23),
                sections=(SimpleNamespace(heading="Money", lines=("net Rs 10",), unknown=""),),
                focus=("one", "two"),
            )
        ),
        team=None,
        usage=None,
        studio=None,
    )
    app = FastAPI()
    register_reports_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765")


class TestMoneyAndGoals:
    def test_an_earning_and_an_expense_move_the_position(self, ledger_client: TestClient) -> None:
        c = ledger_client
        added = c.post(
            "/api/reports/money/earning",
            json={"amount": 40000, "stream": "freelance", "note": "client"},
            headers=SAME,
        )
        assert added.json()["ok"] is True
        c.post(
            "/api/reports/money/expense",
            json={"amount": 1500, "category": "tools", "recurrence": "monthly"},
            headers=SAME,
        )
        body = c.get("/api/reports/money").json()
        assert body["position"]["gross"] == "Rs 40,000"
        assert body["position"]["spent"] == "Rs 1,500"
        assert body["position"]["net"] == "Rs 38,500"
        assert body["position"]["burn"] == "Rs 1,500"
        assert body["earnings"][0]["stream"] == "freelance"
        assert body["expenses"][0]["recurrence"] == "monthly"
        assert "freelance" in body["options"]["streams"]

    def test_a_bad_amount_or_choice_is_a_sentence_not_a_crash(
        self, ledger_client: TestClient
    ) -> None:
        c = ledger_client
        for payload, words in (
            ({"amount": "lots", "stream": "freelance"}, "rupees"),
            ({"amount": -5, "stream": "freelance"}, "more than zero"),
            ({"amount": 5, "stream": "lottery"}, "stream must be one of"),
            (
                {
                    "amount": 5,
                    "stream": "freelance",
                    "certainty": "actual",
                    "occurred_on": "yesterday",
                },
                "date",
            ),
        ):
            refused = c.post("/api/reports/money/earning", json=payload, headers=SAME)
            assert refused.status_code == 400 and words in refused.json()["message"], payload
        unknown = c.post(
            "/api/reports/money/expense",
            json={"amount": 5, "project_key": "nowhere"},
            headers=SAME,
        )
        assert unknown.status_code == 400

    def test_a_pipeline_earning_is_kept_apart_from_the_position(
        self, ledger_client: TestClient
    ) -> None:
        ledger_client.post(
            "/api/reports/money/earning",
            json={
                "amount": 10000,
                "stream": "services",
                "certainty": "pipeline",
                "probability": 0.5,
            },
            headers=SAME,
        )
        position = ledger_client.get("/api/reports/money").json()["position"]
        assert position["gross"] == "Rs 0"
        assert position["pipeline"] == "Rs 5,000"

    def test_goals_show_the_tree_and_a_target_can_be_set(self, ledger_client: TestClient) -> None:
        c = ledger_client
        goals = c.get("/api/reports/goals").json()
        assert goals["configured"] is True
        root = next(g for g in goals["goals"] if g["key"] == "root")
        child = next(g for g in goals["goals"] if g["parent"] == "root")
        assert root["allocated"] is True and child["allocated"] is False
        assert child["target"] == ""

        done = c.post(
            f"/api/reports/goals/{child['key']}/target", json={"target": 200000}, headers=SAME
        )
        assert done.json()["ok"] is True
        after = next(
            g for g in c.get("/api/reports/goals").json()["goals"] if g["key"] == child["key"]
        )
        assert after["allocated"] is True and after["target"] == "Rs 2.00 lakh"
        assert after["target_input"] == 200000.0
        assert (
            c.post(
                f"/api/reports/goals/{child['key']}/target", json={"target": 0}, headers=SAME
            ).status_code
            == 400
        )
        assert (
            c.post("/api/reports/goals/none/target", json={"target": 5}, headers=SAME).status_code
            == 404
        )

    def test_changes_need_the_interface_itself(self, ledger_client: TestClient) -> None:
        assert (
            ledger_client.post("/api/reports/money/earning", json={"amount": 5}).status_code == 403
        )


class TestDecisionsAndExperiments:
    def test_a_decision_needs_its_reasoning_and_can_be_invalidated(
        self, ledger_client: TestClient
    ) -> None:
        c = ledger_client
        refused = c.post("/api/reports/decisions", json={"statement": "Skip the app"}, headers=SAME)
        assert refused.status_code == 400 and "reasoning" in refused.json()["message"]
        ok = c.post(
            "/api/reports/decisions",
            json={
                "statement": "Skip the app",
                "reasoning": "no android users",
                "revisit_on": "2027-01-31",
            },
            headers=SAME,
        )
        assert ok.json()["ok"] is True
        found = c.get("/api/reports/decisions").json()["decisions"]
        assert found[0]["still_holds"] is True and "31 Jan 2027" in found[0]["revisit"]
        no = c.post(f"/api/reports/decisions/{found[0]['id']}/invalidate", json={}, headers=SAME)
        assert no.status_code == 400
        yes = c.post(
            f"/api/reports/decisions/{found[0]['id']}/invalidate",
            json={"note": "we have android users now"},
            headers=SAME,
        )
        assert yes.json()["ok"] is True
        assert c.get("/api/reports/decisions").json()["decisions"][0]["status"] == "invalidated"

    def test_an_experiment_runs_then_concludes_with_what_was_learned(
        self, ledger_client: TestClient
    ) -> None:
        c = ledger_client
        bad = c.post(
            "/api/reports/experiments",
            json={"hypothesis": "post daily", "metric": " ", "baseline": 1, "target": 2},
            headers=SAME,
        )
        assert bad.status_code == 400
        made = c.post(
            "/api/reports/experiments",
            json={
                "hypothesis": "post daily",
                "metric": "views",
                "baseline": 400,
                "target": 1000,
                "days": 7,
            },
            headers=SAME,
        )
        assert made.json()["ok"] is True
        run = c.get("/api/reports/experiments").json()["experiments"][0]
        assert run["phase"] == "running" and run["baseline"] == "400" and run["target"] == "1000"
        url = f"/api/reports/experiments/{run['id']}/conclude"
        assert (
            c.post(url, json={"result": 1200}, headers=SAME).status_code == 400
        )  # nothing learned
        done = c.post(url, json={"result": 1200, "learned": "daily helps"}, headers=SAME)
        assert done.json()["message"] == "Concluded: worked."
        assert c.get("/api/reports/experiments").json()["experiments"][0]["conclusion"] == "worked"
        assert c.post(url, json={"result": 5, "learned": "x"}, headers=SAME).status_code == 400

    def test_the_weekly_review_ends_in_its_focus(self, ledger_client: TestClient) -> None:
        body = ledger_client.get("/api/reports/review").json()
        assert body["week_of"] == "2026-11-23"
        assert body["focus"] == ["one", "two"]
        assert body["sections"][0]["lines"] == ["net Rs 10"]


# --- Development Center ----------------------------------------------------------------------


def git(folder: Path, *args: str) -> None:
    subprocess.run(  # noqa: S603 - fixed arguments in a temporary repository
        ["git", "-C", str(folder), "-c", "user.name=T", "-c", "user.email=t@example.com", *args],  # noqa: S607
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "alpha"
    folder.mkdir()
    git(folder, "init", "-b", "work")
    (folder / "package.json").write_text(json.dumps({"scripts": {"test": "x", "lint": "y"}}))
    git(folder, "add", ".")
    git(folder, "commit", "-m", "first commit")
    (folder / "notes.txt").write_text("changed")
    return folder


def dev_runtime(repo_folder: Path, jobs: list[Job], refuse: str = "") -> Any:
    return SimpleNamespace(
        zone=ZONE,
        settings=SimpleNamespace(
            server=SimpleNamespace(port=8765),
            access=SimpleNamespace(
                repos={"ghumr": str(repo_folder), "ghost": str(repo_folder.parent / "missing")}
            ),
        ),
        projects=PROJECTS,
        team=Team(jobs, refuse),
    )


class TestDevelopmentCenter:
    def test_a_repository_shows_branch_changes_commits_and_scripts(self, repo_folder: Path) -> None:
        body = dev_of(dev_runtime(repo_folder, []), fresh=True)
        card = next(r for r in body["repos"] if r["key"] == "ghumr")
        assert card["name"] == "GHUMR" and card["project"] == "ghumr"
        state = card["state"]
        assert state["branch"] == "work"
        assert state["changes_total"] == 1 and state["changes"][0]["path"] == "notes.txt"
        assert state["commits"][0]["subject"] == "first commit"
        assert state["scripts"] == ["lint", "test"]

    def test_a_missing_repository_is_an_error_card_not_a_crash(self, repo_folder: Path) -> None:
        body = dev_of(dev_runtime(repo_folder, []), fresh=True)
        ghost = next(r for r in body["repos"] if r["key"] == "ghost")
        assert "not a git repository" in ghost["state"]["error"]
        assert ghost["name"] == "Ghost" and ghost["project"] == ""

    def test_runs_and_open_jobs_come_from_developer_and_qa_jobs(self, repo_folder: Path) -> None:
        jobs = [
            job("t1", "qa", JobStatus.COMPLETED, title="Run tests: GHUMR"),
            job(
                "t2",
                "qa",
                JobStatus.FAILED,
                project="",
                title="check",
                brief="repo key: ghumr failing",
            ),
            job("d1", "engineer", JobStatus.IN_PROGRESS, project="ghumr"),
            job("m1", "manager", JobStatus.COMPLETED, project="ghumr"),
            job("o1", "qa", JobStatus.COMPLETED, project="bazaar", title="other"),
        ]
        body = dev_of(dev_runtime(repo_folder, jobs), fresh=True)
        card = next(r for r in body["repos"] if r["key"] == "ghumr")
        assert {r["id"] for r in card["last_runs"]} == {"t1", "t2"}
        assert [j["id"] for j in card["open_jobs"]] == ["d1"]

    def test_the_project_selector_shows_only_that_projects_repository(
        self, repo_folder: Path
    ) -> None:
        body = dev_of(dev_runtime(repo_folder, []), "ghumr", fresh=True)
        assert [r["key"] for r in body["repos"]] == ["ghumr"]

    def test_run_tests_asks_qa_and_investigate_asks_the_developer(self, repo_folder: Path) -> None:
        runtime = dev_runtime(repo_folder, [])
        body, status = create_dev_job(runtime, {"repo": "ghumr", "kind": "tests"})
        assert status == 200 and body["ok"] is True
        first = runtime.team.assigned[0]
        assert first["member"] == "qa" and first["project"] == "ghumr"
        assert (
            "repo.run" in first["brief"]
            and "never change code, commit, push or deploy" in first["brief"]
        )

        body, status = create_dev_job(
            runtime, {"repo": "ghumr", "kind": "investigate", "note": "checkout fails on UPI"}
        )
        assert status == 200
        second = runtime.team.assigned[1]
        assert second["member"] == "engineer" and "checkout fails on UPI" in second["brief"]
        assert "Never push to main and never deploy" in second["brief"]

    def test_bad_requests_are_sentences(self, repo_folder: Path) -> None:
        runtime = dev_runtime(repo_folder, [])
        assert create_dev_job(runtime, {"repo": "nope", "kind": "tests"})[1] == 400
        assert create_dev_job(runtime, {"repo": "ghumr", "kind": "investigate"})[1] == 400
        assert create_dev_job(runtime, {"repo": "ghumr", "kind": "deploy"})[1] == 400
        refused = dev_runtime(repo_folder, [], refuse="that member is off")
        body, status = create_dev_job(refused, {"repo": "ghumr", "kind": "tests"})
        assert status == 400 and body["message"] == "that member is off"
        assert runtime.team.assigned == []

    def test_there_is_no_route_that_pushes_deploys_or_commits(self, repo_folder: Path) -> None:
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        register_dev_api(app, dev_runtime(repo_folder, []))
        paths = {getattr(r, "path", "") for r in app.routes}
        assert paths == {"/api/dev", "/api/dev/jobs"}


# --- Content Studio ---------------------------------------------------------------------------


class Repo:
    def __init__(self, found: list[Asset]) -> None:
        self.found = found

    def recent(self, limit: int = 60, brand: str = "") -> list[Asset]:
        return [a for a in self.found if not brand or a.brand == brand][:limit]


class Studio:
    def __init__(self, found: list[Asset]) -> None:
        kit = SimpleNamespace(
            name="GHUMR",
            site="https://ghumr.in",
            tagline="Wear your journey",
            primary="#851e20",
            secondary="#0a4446",
            background="#fffdf9",
            ink="#1a1a1a",
            logo=None,
            end_card=None,
        )
        self.brands = {
            "ghumr": SimpleNamespace(kit=kit, voice="warm", audience="women", hashtags=("#ghumr",)),
            "bazaar": SimpleNamespace(
                kit=SimpleNamespace(
                    **{**vars(kit), "name": "GHUMR Bazaar", "site": "https://bazaar.ghumr.in"}
                ),
                voice="",
                audience="",
                hashtags=(),
            ),
        }
        self.assets = Repo(found)
        self.makers = SimpleNamespace(animator=None, painter=None)
        self.catalogue = SimpleNamespace(
            product_urls=lambda site: [
                f"{site}/product/cotton-kurta-set",
                f"{site}/product/silk-saree-red",
                f"{site}/product/cotton-dupatta",
            ]
        )
        self.rejected: list[str] = []

    def brand(self, key: str) -> Any:
        if key not in self.brands:
            raise StudioError(f"unknown brand {key!r}")
        return self.brands[key]

    def platforms_for(self, key: str) -> list[str]:
        return ["instagram"] if key == "ghumr" else []

    def reject(self, asset_id: str) -> None:
        if asset_id == "missing":
            raise StudioError("there is no such asset")
        self.rejected.append(asset_id)


def studio_runtime(found: list[Asset] | None = None, refuse: str = "") -> Any:
    return SimpleNamespace(
        zone=ZONE,
        settings=SETTINGS,
        projects=PROJECTS,
        studio=Studio(found or []),
        team=Team([], refuse),
    )


WIZARD = {
    "project": "ghumr",
    "product_url": "https://ghumr.in/product/cotton-kurta-set",
    "title": "Cotton kurta",
    "concept": "A morning in Varanasi",
    "scenes": [
        {"caption": "Soft cotton", "seconds": 3, "prompt": "model turns"},
        {"caption": "Made to move", "seconds": 4},
    ],
    "voiceover": "Wear your journey.",
}


class TestContentStudio:
    def test_the_wizard_puts_a_make_video_brief_on_the_video_editors_board(self) -> None:
        runtime = studio_runtime()
        body, status = create_video(runtime, WIZARD)
        assert status == 200 and body["ok"] is True
        sent = runtime.team.assigned[0]
        assert sent["member"] == "producer" and sent["project"] == "ghumr"
        assert sent["title"] == "Video: Cotton kurta"
        brief = sent["brief"]
        assert "marketing.make_video" in brief
        assert "brand: ghumr" in brief
        assert "product_url: https://ghumr.in/product/cotton-kurta-set" in brief
        assert '"caption": "Soft cotton"' in brief and "Wear your journey." in brief
        assert "Do not publish" in brief

    def test_a_personal_or_unbranded_workspace_is_refused(self) -> None:
        runtime = studio_runtime()
        body, status = create_video(runtime, {**WIZARD, "project": "etu"})
        assert status == 400 and "Personal Creator Studio" in body["message"]
        assert runtime.team.assigned == []
        assert create_video(runtime, {**WIZARD, "project": "nowhere"})[1] == 400
        assert create_video(runtime, {**WIZARD, "project": ""})[1] == 400

    def test_a_product_from_another_site_or_brand_is_refused(self) -> None:
        runtime = studio_runtime()
        other_site = {**WIZARD, "product_url": "https://evil.example/product/x"}
        assert create_video(runtime, other_site)[1] == 400
        other_brand = {**WIZARD, "product_url": "https://bazaar.ghumr.in/product/cotton-kurta-set"}
        assert create_video(runtime, other_brand)[1] == 400
        assert create_video(runtime, {**WIZARD, "brand": "bazaar"})[1] == 400
        assert runtime.team.assigned == []

    def test_scenes_are_checked(self) -> None:
        runtime = studio_runtime()
        for scenes in (
            [],
            [{"caption": " "}],
            [{"caption": "x", "seconds": 99}],
            [{"caption": "x"}] * 9,
        ):
            assert create_video(runtime, {**WIZARD, "scenes": scenes})[1] == 400, scenes

    def test_the_teams_refusal_comes_back_as_a_sentence(self) -> None:
        body, status = create_video(studio_runtime(refuse="manager cannot work there"), WIZARD)
        assert status == 400 and body["message"] == "manager cannot work there"

    def test_my_videos_and_assets_are_listed_with_their_files_and_status(self) -> None:
        found = [asset("v1", "ghumr"), asset("i1", "ghumr", AssetKind.IMAGE), asset("v2", "bazaar")]
        body = studio_of(studio_runtime(found))
        assert [v["id"] for v in body["videos"]] == ["v1", "v2"]
        assert [i["id"] for i in body["images"]] == ["i1"]
        assert body["videos"][0]["url"] == "/media/ghumr/v1.mp4"
        assert body["videos"][0]["status"] == "draft"
        assert [w["key"] for w in body["workspaces"]] == ["ghumr", "bazaar"]  # not the personal one
        kit = next(b for b in body["brands"] if b["key"] == "ghumr")
        assert kit["colours"]["primary"] == "#851e20" and kit["platforms"] == ["instagram"]
        assert [v["id"] for v in studio_of(studio_runtime(found), "bazaar")["videos"]] == ["v2"]

    def test_the_product_picker_reads_the_real_catalogue_and_filters_it(self) -> None:
        runtime = studio_runtime()
        everything = products_of(runtime, "ghumr", "", 0)
        assert everything["total"] == 3 and everything["products"][0]["title"] == "Cotton Kurta Set"
        cotton = products_of(runtime, "ghumr", "cotton", 0)
        assert [p["url"].rsplit("/", 1)[-1] for p in cotton["products"]] == [
            "cotton-kurta-set",
            "cotton-dupatta",
        ]
        with pytest.raises(StudioError):
            products_of(runtime, "nowhere", "", 0)

    def test_reject_goes_through_and_needs_the_interface_itself(self) -> None:
        runtime = studio_runtime([asset("v1", "ghumr")])
        app = FastAPI()
        register_studio_api(app, runtime)
        c = TestClient(app, base_url="http://127.0.0.1:8765")
        assert c.post("/api/studio/assets/v1/reject").status_code == 403
        assert c.post("/api/studio/assets/v1/reject", headers=SAME).json()["ok"] is True
        assert runtime.studio.rejected == ["v1"]
        assert c.post("/api/studio/assets/missing/reject", headers=SAME).status_code == 404
        assert c.post("/api/studio/assets/v1/explode", headers=SAME).status_code == 404
        wizard = c.post("/api/studio/videos", json=WIZARD, headers=SAME)
        assert wizard.json()["ok"] is True
        assert c.post("/api/studio/videos", json=WIZARD).status_code == 403
