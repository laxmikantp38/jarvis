"""Edge rules of the Reports, Development Center and Content Studio endpoints."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.execution.repo_tools import read_state
from aos.app.reports.analytics import window_start
from aos.domain.marketing.asset import AssetKind
from aos.domain.team.job import JobStatus
from aos.entrypoints.api.dev_api import dev_of
from aos.entrypoints.api.reports_api import reports_of
from aos.entrypoints.api.studio_api import create_video, register_studio_api, studio_of
from tests.unit.test_reports_dev_studio import (
    SAME,
    WIZARD,
    ZONE,
    analytics_runtime,
    asset,
    dev_runtime,
    engine,  # noqa: F401 - a fixture the ledger client needs
    git,
    job,
    ledger_client,  # noqa: F401 - a fixture used below
    repo_folder,  # noqa: F401 - a fixture used below
    studio_runtime,
)


class TestWindows:
    def test_the_window_starts_at_local_midnight_of_the_first_day(self) -> None:
        now = datetime(2026, 11, 28, 10, 0, tzinfo=ZONE)
        assert window_start(now, ZONE, 7) == datetime(2026, 11, 22, 0, 0, tzinfo=ZONE)
        assert window_start(now, ZONE, 1) == datetime(2026, 11, 28, 0, 0, tzinfo=ZONE)

    def test_kpis_and_trend_count_the_same_jobs(self) -> None:
        # Finished early on the first local day of a 7 day window: more than 6.5 days ago.
        first_day = window_start(datetime.now(UTC), ZONE, 7)
        import dataclasses

        early = job("e", "qa", JobStatus.COMPLETED)
        early = dataclasses.replace(early, finished_at=first_day + timedelta(minutes=30))
        body = reports_of(analytics_runtime([early]), 7)
        assert body["kpis"]["tasks_completed"] == 1
        assert sum(p["completed"] for p in body["trend"]) == 1

    def test_a_long_job_finished_in_range_counts_however_early_it_began(self) -> None:
        import dataclasses

        long = dataclasses.replace(
            job("l", "engineer", JobStatus.COMPLETED, days_ago=1),
            created_at=datetime.now(UTC) - timedelta(days=60),
        )
        assert reports_of(analytics_runtime([long]), 7)["kpis"]["tasks_completed"] == 1


class TestMoneyEdits:
    def test_a_probability_of_zero_is_kept_and_out_of_range_is_refused(
        self,
        ledger_client: TestClient,  # noqa: F811
    ) -> None:
        c = ledger_client
        base = {"amount": 1000, "stream": "services", "certainty": "pipeline"}
        assert c.post(
            "/api/reports/money/earning", json={**base, "probability": 0}, headers=SAME
        ).json()["ok"]
        found = c.get("/api/reports/money").json()["earnings"][0]
        assert found["probability"] == 0.0
        for bad in (1.5, -0.1, "lots"):
            refused = c.post(
                "/api/reports/money/earning", json={**base, "probability": bad}, headers=SAME
            )
            assert refused.status_code == 400 and "0 to 1" in refused.json()["message"]

    def test_goals_follow_the_records_and_reading_them_writes_nothing(
        self,
        ledger_client: TestClient,  # noqa: F811
    ) -> None:
        c = ledger_client

        def root() -> dict[str, Any]:
            return next(
                g for g in c.get("/api/reports/goals").json()["goals"] if g["key"] == "root"
            )

        assert root()["current"] == "Rs 0"
        c.post(
            "/api/reports/money/earning", json={"amount": 40000, "stream": "services"}, headers=SAME
        )
        assert root()["current"] == "Rs 40,000"
        record = c.get("/api/reports/money").json()["earnings"][0]
        c.delete(f"/api/reports/money/earning/{record['id']}", headers=SAME)
        assert root()["current"] == "Rs 0"

    def test_an_earning_and_an_expense_can_be_edited_and_deleted(
        self,
        ledger_client: TestClient,  # noqa: F811
    ) -> None:
        c = ledger_client
        c.post(
            "/api/reports/money/earning", json={"amount": 100, "stream": "services"}, headers=SAME
        )
        c.post("/api/reports/money/expense", json={"amount": 50, "category": "tools"}, headers=SAME)
        earning = c.get("/api/reports/money").json()["earnings"][0]
        expense = c.get("/api/reports/money").json()["expenses"][0]

        edited = c.post(
            f"/api/reports/money/earning/{earning['id']}",
            json={"amount": 250, "stream": "freelance", "note": "fixed"},
            headers=SAME,
        )
        assert edited.json()["ok"] is True
        c.post(
            f"/api/reports/money/expense/{expense['id']}",
            json={"amount": 75, "category": "legal"},
            headers=SAME,
        )
        body = c.get("/api/reports/money").json()
        assert (
            body["earnings"][0]["amount"] == "Rs 250"
            and body["earnings"][0]["stream"] == "freelance"
        )
        assert (
            body["expenses"][0]["amount"] == "Rs 75" and body["expenses"][0]["category"] == "legal"
        )

        assert c.delete(f"/api/reports/money/earning/{earning['id']}", headers=SAME).json()["ok"]
        assert c.delete(f"/api/reports/money/expense/{expense['id']}", headers=SAME).json()["ok"]
        gone = c.get("/api/reports/money").json()
        assert gone["earnings"] == [] and gone["expenses"] == []
        assert (
            c.delete(f"/api/reports/money/earning/{earning['id']}", headers=SAME).status_code == 404
        )
        assert (
            c.post(
                f"/api/reports/money/expense/{expense['id']}", json={"amount": 1}, headers=SAME
            ).status_code
            == 404
        )
        assert c.delete(f"/api/reports/money/earning/{earning['id']}").status_code == 403

    def test_experiment_days_and_decision_alternatives(
        self,
        ledger_client: TestClient,  # noqa: F811
    ) -> None:
        c = ledger_client
        run = {"hypothesis": "post daily", "metric": "views", "baseline": 1, "target": 2}
        for days in (0, -3, 400):
            refused = c.post("/api/reports/experiments", json={**run, "days": days}, headers=SAME)
            assert refused.status_code == 400 and "between 1 and" in refused.json()["message"]
        assert c.post("/api/reports/experiments", json=run, headers=SAME).json()["ok"] is True
        c.post(
            "/api/reports/decisions",
            json={"statement": "Skip", "reasoning": "no users", "alternatives": ["Build", "Wait"]},
            headers=SAME,
        )
        assert c.get("/api/reports/decisions").json()["decisions"][0]["alternatives"] == [
            "Build",
            "Wait",
        ]


class TestDevelopmentRules:
    def test_a_repository_key_matches_as_a_whole_word_in_any_case(self, repo_folder: Path) -> None:  # noqa: F811
        jobs = [
            job("a", "qa", JobStatus.COMPLETED, project="", title="Check ghumr-bazaar checkout"),
            job("b", "qa", JobStatus.COMPLETED, project="", title="Retest GHUMR checkout"),
        ]
        runtime = dev_runtime(repo_folder, jobs)
        runtime.settings.access.repos = {"GHUMR": str(repo_folder)}
        card = dev_of(runtime, fresh=True)["repos"][0]
        assert [r["id"] for r in card["last_runs"]] == ["b"]

    def test_a_repository_with_no_commit_yet_still_shows_its_branch(self, tmp_path: Path) -> None:
        folder = tmp_path / "fresh"
        folder.mkdir()
        git(folder, "init", "-b", "start")
        (folder / "a.txt").write_text("x")
        state = read_state(folder)
        assert "error" not in state
        assert state["branch"] == "start" and state["commits"] == []
        assert state["changes_total"] == 1

    def test_a_rename_is_one_change_and_every_change_is_counted(self, repo_folder: Path) -> None:  # noqa: F811
        git(repo_folder, "mv", "package.json", "manifest.json")
        for n in range(20):
            (repo_folder / f"new{n}.txt").write_text("x")
        state = read_state(repo_folder)
        assert state["changes_total"] == 22  # 20 new files, notes.txt and one rename
        paths = [c["path"] for c in state["changes"]]  # type: ignore[index]
        assert len(paths) == 12 and "package.json" not in paths


def _business_runtime(found: list[Any]) -> Any:
    return studio_runtime(found)


class TestStudioRules:
    def test_a_personal_or_unknown_selection_lists_no_assets(self) -> None:
        found = [asset("v1", "ghumr"), asset("v2", "bazaar")]
        runtime = _business_runtime(found)
        assert studio_of(runtime, "etu")["videos"] == []
        assert studio_of(runtime, "etu")["images"] == []
        assert [v["id"] for v in studio_of(runtime, "all")["videos"]] == ["v1", "v2"]

    def test_assets_of_a_brand_without_a_business_workspace_are_not_listed(self) -> None:
        orphan = asset("x", "railzy-brand", AssetKind.VIDEO)
        body = studio_of(_business_runtime([asset("v1", "ghumr"), orphan]), "all")
        assert [v["id"] for v in body["videos"]] == ["v1"]

    def test_no_studio_is_an_empty_document_not_a_server_error(self) -> None:
        runtime = studio_runtime()
        runtime.studio = None
        assert studio_of(runtime)["videos"] == [] and studio_of(runtime)["workspaces"] == []
        app = FastAPI()
        register_studio_api(app, runtime)
        c = TestClient(app, base_url="http://127.0.0.1:8765")
        assert c.get("/api/studio").status_code == 200
        assert c.get("/api/studio/products?brand=ghumr").status_code == 503
        assert c.post("/api/studio/videos", json=WIZARD, headers=SAME).status_code == 503

    def test_the_same_shop_is_accepted_whatever_the_case_www_or_port(self) -> None:
        for url in (
            "https://WWW.Ghumr.in/product/cotton-kurta-set",
            "https://ghumr.in:443/product/cotton-kurta-set",
            "https://www.ghumr.in/product/cotton-kurta-set",
        ):
            runtime = studio_runtime()
            assert create_video(runtime, {**WIZARD, "product_url": url})[1] == 200, url
        runtime = studio_runtime()
        assert (
            create_video(
                runtime, {**WIZARD, "product_url": "https://ghumr.in.evil.example/product/x"}
            )[1]
            == 400
        )

    def test_zero_seconds_is_refused_and_the_total_is_capped(self) -> None:
        runtime = studio_runtime()
        zero = {**WIZARD, "scenes": [{"caption": "x", "seconds": 0}]}
        body, status = create_video(runtime, zero)
        assert status == 400 and "1 and 15" in body["message"]
        long = {**WIZARD, "scenes": [{"caption": f"s{i}", "seconds": 15} for i in range(7)]}
        body, status = create_video(runtime, long)
        assert status == 400 and "90" in body["message"]
        ok = {**WIZARD, "scenes": [{"caption": f"s{i}", "seconds": 15} for i in range(6)]}
        assert create_video(runtime, ok)[1] == 200
