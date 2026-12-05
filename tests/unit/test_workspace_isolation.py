"""Isolation between workspaces: autopilot, scopes, files, read-only runs, stored jobs, serving."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date, time
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.execution.catalogue import build_registry
from aos.app.marketing.autopilot import Autopilot
from aos.app.team.file_scope import FileScope, ScopedFiles
from aos.app.team.jobspec import observes
from aos.app.team.team import TeamError, _current_job
from aos.app.work.project_memory import ProjectMemory
from aos.domain.team.job import Job, JobStatus
from aos.domain.team.members import find, roster
from aos.domain.work.project import Division, keys_of
from aos.entrypoints.api.floor import register_floor
from aos.entrypoints.api.overview_pages import register_interface
from aos.entrypoints.service.team_tools_wiring import team_and_memory_tools as _team_tools
from tests.unit.test_durable_jobs import Desk, MemoryJobs, build, until
from tests.unit.test_four_workspaces import NOW, Projects, _Entries

ROOT = Path(__file__).resolve().parents[2]
TEAM = roster("Assistant")


class TestAutopilot:
    def autopilot(self, assign, brands=("ghumr", "bazaar")):  # type: ignore[no-untyped-def]
        return Autopilot(
            assign=assign,
            brands=brands,
            at=time(9, 30),
            zone=ZoneInfo("UTC"),
            marker=Path("unused"),
            workspace_of=lambda b: {"ghumr": "ghumr", "bazaar": "bazaar"}.get(b, ""),
        )

    def test_one_manager_job_per_brand_in_its_own_workspace(self) -> None:
        sent: list[tuple[str, str, str, str]] = []

        def assign(member, brief, title, project):  # type: ignore[no-untyped-def]
            sent.append((member, brief, title, project))
            return SimpleNamespace(id=project)

        jobs = self.autopilot(assign).run(date(2026, 11, 30))
        assert [j.id for j in jobs] == ["ghumr", "bazaar"]  # type: ignore[attr-defined]
        assert [(m, p) for m, _, _, p in sent] == [("manager", "ghumr"), ("manager", "bazaar")]
        assert "brand: ghumr." in sent[0][1] and "bazaar" not in sent[0][1]
        assert "brand: bazaar." in sent[1][1] and "ghumr" not in sent[1][1]
        assert "this brand only" in sent[0][1]

    def test_one_failing_brand_does_not_stop_the_rest(self) -> None:
        def assign(member, brief, title, project):  # type: ignore[no-untyped-def]
            if project == "ghumr":
                raise TeamError("refused")
            return SimpleNamespace(id=project)

        jobs = self.autopilot(assign, ("ghumr", "orphan", "bazaar")).run(date(2026, 11, 30))
        assert [j.id for j in jobs] == ["bazaar"]  # type: ignore[attr-defined]

    def test_the_run_endpoint_returns_a_list_and_survives_a_bad_brand(self) -> None:
        def assign(member, brief, title, project):  # type: ignore[no-untyped-def]
            if project == "ghumr":
                raise TeamError("refused")
            return SimpleNamespace(id="j-" + project)

        runtime = SimpleNamespace(
            autopilot=self.autopilot(assign),
            zone=ZoneInfo("UTC"),
            settings=SimpleNamespace(server=SimpleNamespace(port=8420)),
        )
        app = FastAPI()
        register_floor(app, runtime)  # type: ignore[arg-type]
        web = TestClient(app, base_url="http://127.0.0.1:8420")
        done = web.post("/api/marketing/run", headers={"origin": "http://127.0.0.1:8420"})
        assert done.status_code == 200
        assert done.json() == {"job": "j-bazaar", "jobs": ["j-bazaar"]}


class TestScopes:
    def test_may_work_in_rules(self) -> None:
        by = {m.key: m for m in TEAM}
        for key in ("engineer", "qa", "manager", "producer"):
            assert by[key].may_work_in("")
            assert by[key].may_work_in("freelance") and by[key].may_work_in("naxova")
            assert not by[key].may_work_in("etu")
        assert by["manager"].division is not None
        assert by["chief"].may_work_in("") and by["chief"].may_work_in("etu")

    def test_real_memory_tools_refuse_etu_for_a_no_project_business_job(self) -> None:
        jobs = MemoryJobs()
        team = build(jobs, Desk())
        memory = ProjectMemory(Projects(), _Entries(), lambda: NOW, None)  # type: ignore[arg-type]
        jobs.save(Job("m1", "manager", "t", "b", NOW))
        recall = next(t for t in _team_tools(team, memory) if t.name == "memory.recall")
        token = _current_job.set("m1")
        try:
            denied = recall.invoke({"project": "etu"})
            fine = recall.invoke({"project": "ghumr"})
        finally:
            _current_job.reset(token)
        assert not denied.ok and "does not work in etu" in denied.error
        assert fine.ok

    def test_real_talk_checks_scope_and_resolves_the_old_key(self) -> None:
        team = build(MemoryJobs(), Desk())
        with pytest.raises(TeamError, match="does not work on etu"):
            team.talk("engineer", "plan my vlog", project="etu")
        with pytest.raises(TeamError, match="does not work on etu"):
            team.talk("producer", "plan my vlog", project="content")
        job = team.talk("chief", "plan my vlog", project="content")
        assert job.project == "etu"

    def test_chat_threads_are_kept_per_member_and_workspace(self) -> None:
        team = build(MemoryJobs(), Desk())
        team.talk("qa", "a", project="ghumr")
        team.talk("qa", "b", project="railzy")
        team.talk("qa", "c", project="ghumr")
        team.talk("chief", "d", read_only=True)
        threads = sorted(team._chats)
        assert threads == ["chief::ro", "qa:ghumr:rw", "qa:railzy:rw"]

    def test_stored_jobs_out_of_scope_are_failed_cleanly_at_startup(self) -> None:
        jobs = MemoryJobs()
        jobs.save(Job("old1", "producer", "t", "b", NOW, project="etu", status=JobStatus.ASSIGNED))
        jobs.save(
            Job("old2", "producer", "t", "b", NOW, project="etu", status=JobStatus.IN_PROGRESS)
        )
        jobs.save(Job("ok", "manager", "t", "b", NOW, project="ghumr", status=JobStatus.PAUSED))
        build(jobs, Desk())
        for key in ("old1", "old2"):
            job = jobs.get(key)
            assert job is not None and job.status is JobStatus.FAILED
            assert "reassigned: roles changed" in job.result
        assert jobs.rows["ok"].status is JobStatus.PAUSED
        assert not any(j.retry_of in {"old1", "old2"} for j in jobs.rows.values())

    def test_a_resumed_job_is_checked_again(self) -> None:
        jobs = MemoryJobs()
        team = build(jobs, Desk())
        jobs.save(Job("p1", "producer", "t", "b", NOW, project="etu", status=JobStatus.ASSIGNED))
        team._dispatch()
        until(lambda: jobs.rows["p1"].status is JobStatus.FAILED)
        assert "reassigned" in jobs.rows["p1"].result

    def test_read_only_runs_only_observing_tools_and_children_inherit_it(self) -> None:
        registry = build_registry(trusted_shell=False, auto_publish=False)
        chief = find(TEAM, "chief")
        allowed = {s.name for s in registry.all() if chief.holds(s.name) and observes(s)}  # type: ignore[union-attr]
        assert "files.read" in allowed and "team.delegate" in allowed
        for banned in ("files.write", "memory.remember", "shell.run", "marketing.publish"):
            assert banned not in allowed
        jobs = MemoryJobs()
        team = build(jobs, Desk())
        job = team.talk("chief", "overall report", read_only=True)
        assert job.read_only and jobs.rows[job.id].read_only
        token = _current_job.set(job.id)
        try:
            child = team.assign("qa", "look at things")
        finally:
            _current_job.reset(token)
        assert child.read_only
        assert job.retried("n", NOW).read_only


def _personal_copy(key: str):  # type: ignore[no-untyped-def]
    """A personal-division member for the file rules: the roster has none now."""
    who = find(TEAM, key)
    if key == "producer" and who is not None:
        return replace(who, division=Division.PERSONAL, workspaces=("etu",))
    return who


class TestFileScope:
    def rig(self, tmp_path: Path):  # type: ignore[no-untyped-def]
        from aos.adapters.execution.filesystem import ReadFile

        business, personal, other = tmp_path / "biz", tmp_path / "vlogs", tmp_path / "misc"
        for folder in (business, personal, other):
            folder.mkdir()
            (folder / "f.txt").write_text(folder.name, encoding="utf-8")
        folders = FileScope((business.resolve(),), (personal.resolve(),))
        who = {"member": ""}
        tool = ScopedFiles(
            ReadFile((tmp_path.resolve(),)),
            lambda: ("", who["member"]),
            _personal_copy,
            folders,
            tmp_path,
        )
        return tool, who, (business, personal, other)

    def test_personal_member_reads_only_personal_folders(self, tmp_path: Path) -> None:
        tool, who, (business, personal, other) = self.rig(tmp_path)
        who["member"] = "producer"
        assert tool.invoke({"path": str(personal / "f.txt")}).ok
        refused = tool.invoke({"path": str(business / "f.txt")})
        assert not refused.ok and "business workspace" in refused.error
        refused = tool.invoke({"path": str(other / "f.txt")})
        assert not refused.ok and "[workspaces.etu]" in refused.error
        assert not tool.invoke({"path": str(personal / ".." / "biz" / "f.txt")}).ok

    def test_business_member_cannot_read_personal_folders(self, tmp_path: Path) -> None:
        tool, who, (business, personal, other) = self.rig(tmp_path)
        who["member"] = "manager"
        assert tool.invoke({"path": str(business / "f.txt")}).ok
        assert tool.invoke({"path": str(other / "f.txt")}).ok
        refused = tool.invoke({"path": str(personal / "f.txt")})
        assert not refused.ok and refused.stage == "division"

    def test_the_chief_is_not_restricted_and_empty_config_means_no_personal_folders(
        self, tmp_path: Path
    ) -> None:
        tool, who, (business, personal, _) = self.rig(tmp_path)
        who["member"] = "chief"
        assert tool.invoke({"path": str(personal / "f.txt")}).ok
        assert tool.invoke({"path": str(business / "f.txt")}).ok
        assert FileScope((), ()).reason(Division.PERSONAL, personal) is not None

    def test_the_setting_defaults_to_no_folders(self) -> None:
        from aos.adapters.system.settings import WorkspaceSettings

        assert WorkspaceSettings().folders == []


class TestRootServing:
    def dist(self, tmp_path: Path) -> TestClient:
        (tmp_path / "assets").mkdir()
        (tmp_path / "index.html").write_text("<html>app</html>", encoding="utf-8")
        (tmp_path / "assets" / "a.js").write_text("1", encoding="utf-8")
        (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
        app = FastAPI()
        runtime = SimpleNamespace(settings=SimpleNamespace(agent_name="x"))
        register_interface(app, runtime, tmp_path)  # type: ignore[arg-type]
        return TestClient(app)

    def test_dotted_names_below_an_app_route_are_pages(self, tmp_path: Path) -> None:
        web = self.dist(tmp_path)
        assert web.get("/projects/railzy.in").text == "<html>app</html>"
        assert web.get("/missing.ico").status_code == 404
        assert web.get("/other/x.y").status_code == 404

    def test_assets_never_escape_the_assets_folder(self, tmp_path: Path) -> None:
        web = self.dist(tmp_path)
        assert web.get("/assets/%2e%2e/index.html").status_code == 404
        assert "immutable" in web.get("/assets/a.js").headers["cache-control"]


class TestMigrationRename:
    def config(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
        monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(tmp_path / "aos.db"))
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "migrations"))
        command.upgrade(config, "0014")
        return config, sqlite3.connect(tmp_path / "aos.db")

    def seed(self, db: sqlite3.Connection, *, with_project: bool) -> None:
        if with_project:
            db.execute(
                "INSERT INTO project (key,name,objective,status,summary) VALUES "
                "('content','Explore The Unmapped','grow','active','old summary')"
            )
        db.execute(
            "INSERT INTO expense_record (id,paise,category,recurrence,occurred_on,recorded_at,"
            "project_key) VALUES ('e1',100,'tools','once','2026-01-01','2026-01-01','content')"
        )
        db.execute(
            "INSERT INTO decision (id,statement,reasoning,decided_on,recorded_at,project_key) "
            "VALUES ('d1','s','r','2026-01-01','2026-01-01','content')"
        )
        db.execute(
            "INSERT INTO experiment (id,hypothesis,action,metric,baseline,target,started_on,"
            "ends_on,project_key) VALUES ('x1','h','a','m',1,2,'2026-01-01','2026-02-01',"
            "'content')"
        )
        db.execute(
            "INSERT INTO event_log (at,type,data,project) VALUES ('2026-01-01','t','{}','content')"
        )
        db.commit()

    def check(self, db: sqlite3.Connection, key: str) -> None:
        for sql in (
            "SELECT project_key FROM expense_record",
            "SELECT project_key FROM decision",
            "SELECT project_key FROM experiment",
            "SELECT project FROM event_log",
        ):
            assert db.execute(sql).fetchone() == (key,), sql

    def test_every_table_is_renamed_even_without_the_project_row(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config, db = self.config(tmp_path, monkeypatch)
        self.seed(db, with_project=False)
        db.close()
        command.upgrade(config, "0015")
        db = sqlite3.connect(tmp_path / "aos.db")
        self.check(db, "etu")
        assert db.execute("SELECT key, division FROM project").fetchall() == [("etu", "personal")]

    def test_an_existing_etu_is_merged_not_overwritten_and_made_personal(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config, db = self.config(tmp_path, monkeypatch)
        self.seed(db, with_project=True)
        db.execute(
            "INSERT INTO project (key,name,objective,status,summary,site) VALUES "
            "('etu','My Channel','','active','','https://etu.example')"
        )
        db.commit()
        db.close()
        command.upgrade(config, "0015")
        db = sqlite3.connect(tmp_path / "aos.db")
        row = db.execute(
            "SELECT name, objective, summary, site, division FROM project WHERE key='etu'"
        ).fetchone()
        assert row == ("My Channel", "grow", "old summary", "https://etu.example", "personal")
        assert db.execute("SELECT count(*) FROM project").fetchone() == (1,)
        self.check(db, "etu")

    def test_downgrade_renames_back(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        config, db = self.config(tmp_path, monkeypatch)
        self.seed(db, with_project=True)
        db.close()
        command.upgrade(config, "0015")
        command.downgrade(config, "0014")
        db = sqlite3.connect(tmp_path / "aos.db")
        self.check(db, "content")
        assert db.execute("SELECT key FROM project").fetchall() == [("content",)]

    def test_old_keys_still_read_as_the_new_one(self) -> None:
        assert keys_of("etu") == ("etu", "content")
        assert keys_of("Content") == ("etu", "content")
        assert keys_of("ghumr") == ("ghumr",)
