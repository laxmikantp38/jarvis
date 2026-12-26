"""Four workspaces: division, social accounts, the publish guard, roles, inference, labels.

Nothing here posts to a real account: publishing goes through a dry-run publisher.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config

from aos.adapters.social.dry_run import DryRunPublisher
from aos.adapters.system.settings import BrandSettings
from aos.app.intake.router import Intake
from aos.app.intake.workspaces import Reading, read
from aos.app.marketing.destinations import PublishGuard, sync_connected
from aos.app.marketing.studio import Studio, StudioError
from aos.app.team import memory_tools
from aos.app.team.team import TeamError
from aos.app.work.projects import default_projects
from aos.domain.execution.action import Result
from aos.domain.marketing.asset import Asset, AssetKind
from aos.domain.team.job import Job
from aos.domain.team.members import find, roster
from aos.domain.work.project import Division, resolve_key
from aos.domain.work.social import SocialAccount, credential_key, default_accounts
from aos.entrypoints.service import team_wiring
from tests.unit.test_durable_jobs import Desk, MemoryJobs, build

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)
TEAM = roster("Assistant")


class Projects:
    def __init__(self) -> None:
        self.rows = {p.key: p for p in default_projects()}

    def all(self):  # type: ignore[no-untyped-def]
        return list(self.rows.values())

    def get(self, key):  # type: ignore[no-untyped-def]
        return self.rows.get(resolve_key(key))


class Accounts:
    def __init__(self, connected: set[tuple[str, str]] | None = None) -> None:
        live = connected or set()
        self.rows = [
            SocialAccount(
                a.workspace,
                a.platform,
                a.handle,
                a.url,
                (a.workspace, a.platform) in live,
                a.credential,
            )
            for a in default_accounts()
        ]

    def all(self):  # type: ignore[no-untyped-def]
        return list(self.rows)

    def get(self, project, platform):  # type: ignore[no-untyped-def]
        key = (project, platform)
        return next((a for a in self.rows if (a.workspace, a.platform) == key), None)

    def add_missing(self, accounts):  # type: ignore[no-untyped-def]
        self.rows.extend(accounts)
        return len(accounts)

    def set_connected(self, project, platform, *, connected):  # type: ignore[no-untyped-def]
        old = self.get(project, platform)
        assert old is not None
        self.rows[self.rows.index(old)] = SocialAccount(
            old.workspace, old.platform, old.handle, old.url, connected, old.credential
        )


class Actions:
    def __init__(self) -> None:
        self.rows: list = []

    def append(self, action) -> None:  # type: ignore[no-untyped-def]
        self.rows.append(action)


class Assets:
    def __init__(self) -> None:
        self.rows: dict[str, Asset] = {}

    def get(self, key):  # type: ignore[no-untyped-def]
        return self.rows.get(key)

    def save(self, asset) -> None:  # type: ignore[no-untyped-def]
        self.rows[asset.id] = asset


def studio_with(connected: set[tuple[str, str]], tmp_path: Path):  # type: ignore[no-untyped-def]
    accounts, actions, assets = Accounts(connected), Actions(), Assets()
    for brand in ("ghumr", "bazaar"):
        assets.save(Asset(brand + "1", brand, AssetKind.IMAGE, "a.jpg", NOW, caption="hello"))
    dry = {key: DryRunPublisher(key[1]) for key in connected}
    guard = PublishGuard(
        Projects(),  # type: ignore[arg-type]
        accounts,  # type: ignore[arg-type]
        lambda k: find(TEAM, k),
        actions,  # type: ignore[arg-type]
        lambda: NOW,
    )
    studio = Studio(
        brands={},
        catalogue=None,  # type: ignore[arg-type]
        fetcher=None,  # type: ignore[arg-type]
        makers=None,  # type: ignore[arg-type]
        assets=assets,  # type: ignore[arg-type]
        plans=None,  # type: ignore[arg-type]
        root=tmp_path,
        now=lambda: NOW,
        publishers=dry,  # type: ignore[arg-type]
        guard=guard,
    )
    return studio, dry, actions


class TestSeed:
    def test_the_workspaces_with_divisions(self) -> None:
        spaces = {p.key: p for p in default_projects() if p.is_workspace}
        assert set(spaces) == {"ghumr", "bazaar", "railzy", "etu", "personal"}
        assert spaces["etu"].division is Division.PERSONAL
        assert spaces["personal"].division is Division.PERSONAL
        assert all(spaces[k].division is Division.BUSINESS for k in ("ghumr", "bazaar", "railzy"))
        assert spaces["railzy"].site == "https://railzy.in"
        assert "train travel" in spaces["railzy"].summary

    def test_old_content_key_resolves_to_etu(self) -> None:
        assert resolve_key("Content") == "etu"
        assert Projects().get("content").name == "Explore The Unmapped"  # type: ignore[union-attr]

    def test_accounts_are_seeded_unconnected_with_per_workspace_keys(self) -> None:
        found = default_accounts()
        assert {(a.workspace, a.platform) for a in found} == {
            (w, p) for w in ("ghumr", "etu") for p in ("youtube", "facebook", "instagram")
        }
        assert not any(a.connected for a in found)
        keys = {(a.workspace, a.platform): a.credential for a in found}
        assert keys[("ghumr", "instagram")] != keys[("etu", "instagram")]
        assert credential_key("etu", "youtube") == "youtube_refresh_token_etu"


class TestPublishGuard:
    def test_business_job_cannot_publish_to_personal(self, tmp_path: Path) -> None:
        studio, dry, actions = studio_with({("etu", "instagram"), ("ghumr", "instagram")}, tmp_path)
        with pytest.raises(StudioError) as refused:
            studio.publish(
                "ghumr1", ["instagram"], project="ghumr", member="manager", workspace="etu"
            )
        text = str(refused.value)
        assert "GHUMR (business)" in text and "Explore The Unmapped (personal)" in text
        assert all(not d.sent for d in dry.values())
        assert [a.result for a in actions.rows] == [Result.REFUSED]
        assert actions.rows[0].error == text

    def test_personal_job_cannot_publish_to_business(self, tmp_path: Path) -> None:
        studio, dry, actions = studio_with({("ghumr", "youtube")}, tmp_path)
        with pytest.raises(StudioError, match="cross-workspace"):
            studio.publish("ghumr1", ["youtube"], project="etu", member="producer")
        assert not dry[("ghumr", "youtube")].sent
        assert len(actions.rows) == 1

    def test_not_connected_is_refused(self, tmp_path: Path) -> None:
        studio, _, actions = studio_with(set(), tmp_path)
        studio.publishers[("ghumr", "youtube")] = DryRunPublisher("youtube")
        with pytest.raises(StudioError, match="not connected"):
            studio.publish("ghumr1", ["youtube"], project="ghumr", member="manager")
        assert "not connected" in actions.rows[0].error

    def test_a_job_with_no_workspace_is_refused(self, tmp_path: Path) -> None:
        studio, _, _ = studio_with({("ghumr", "youtube")}, tmp_path)
        with pytest.raises(StudioError, match="belongs to a workspace"):
            studio.publish("ghumr1", ["youtube"], member="manager")

    def test_matching_workspace_and_division_goes_through_dry_run(self, tmp_path: Path) -> None:
        studio, dry, actions = studio_with({("ghumr", "instagram")}, tmp_path)
        asset = studio.publish("ghumr1", ["instagram"], project="ghumr", member="manager")
        assert dry[("ghumr", "instagram")].sent == [("image", "a.jpg", "hello")]
        assert "instagram" in asset.published
        assert actions.rows == []

    def test_connected_flag_follows_live_publishers_by_brand(self) -> None:
        accounts = Accounts()
        sync_connected(accounts, Projects(), [("ghumr", "youtube")])  # type: ignore[arg-type]
        assert [(a.workspace, a.platform) for a in accounts.rows if a.connected] == [
            ("ghumr", "youtube")
        ]
        sync_connected(accounts, Projects(), [])  # type: ignore[arg-type]
        assert not any(a.connected for a in accounts.rows)

    def test_a_configured_brand_gets_a_row_and_can_publish(self, tmp_path: Path) -> None:
        studio, dry, _ = studio_with({("bazaar", "instagram")}, tmp_path)
        accounts = Accounts()  # no Bazaar row seeded
        assert accounts.get("bazaar", "instagram") is None
        sync_connected(accounts, Projects(), [("bazaar", "instagram")])  # type: ignore[arg-type]
        row = accounts.get("bazaar", "instagram")
        assert row is not None and row.connected and row.credential == "meta_token_bazaar"
        studio.guard._accounts = accounts  # type: ignore[union-attr]
        done = studio.publish("bazaar1", ["instagram"], project="bazaar", member="manager")
        assert "instagram" in done.published
        assert dry[("bazaar", "instagram")].sent

    def test_bazaar_on_ghumrs_meta_ids_passes_the_guard(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(team_wiring, "secret", lambda name: "token" if "meta" in name else "")
        brands = [
            BrandSettings(key=key, name=key, site="", facebook_page_id="1", instagram_user_id="2")
            for key in ("ghumr", "bazaar")
        ]
        live = team_wiring._publishers(brands)
        accounts = Accounts()  # no Bazaar row seeded
        sync_connected(accounts, Projects(), live)  # type: ignore[arg-type]
        studio, _, _ = studio_with(set(), tmp_path)
        studio.guard._accounts = accounts  # type: ignore[union-attr]
        for platform in ("facebook", "instagram"):
            assert studio.guard is not None
            allowed = studio.guard.check(
                job_project="bazaar", member="manager", brand="bazaar", platform=platform
            )
            assert allowed is None

    def test_an_assets_brand_decides_the_destination(self, tmp_path: Path) -> None:
        studio, dry, actions = studio_with(
            {("ghumr", "instagram"), ("bazaar", "instagram")}, tmp_path
        )
        with pytest.raises(StudioError, match="cross-workspace"):
            studio.publish("bazaar1", ["instagram"], project="ghumr", member="manager")
        with pytest.raises(StudioError, match="belongs to GHUMR Bazaar"):
            studio.publish(
                "bazaar1", ["instagram"], project="ghumr", member="manager", workspace="ghumr"
            )
        assert all(not d.sent for d in dry.values())
        assert len(actions.rows) == 2

    def test_the_real_publish_tool_refuses_cross_workspace_and_division(
        self, tmp_path: Path
    ) -> None:
        from aos.app.marketing.tools import studio_tools

        studio, dry, _ = studio_with({("ghumr", "instagram")}, tmp_path)
        who = {"project": "ghumr", "member": "manager"}
        tool = next(
            t
            for t in studio_tools(studio, lambda: (who["project"], who["member"]))
            if t.name == "marketing.publish"
        )
        assert tool.invoke({"asset_id": "bazaar1", "platforms": "instagram"}).ok is False
        who["member"] = "manager"
        assert tool.invoke({"asset_id": "ghumr1", "platforms": "instagram"}).ok
        assert len(dry[("ghumr", "instagram")].sent) == 1

    def test_the_owners_own_click_goes_through_the_guard(self, tmp_path: Path) -> None:
        from aos.app.marketing.destinations import as_owner
        from aos.app.marketing.tools import studio_tools

        studio, dry, actions = studio_with({("ghumr", "instagram")}, tmp_path)
        tool = next(
            t for t in studio_tools(studio, lambda: ("", "")) if t.name == "marketing.publish"
        )
        assert not tool.invoke({"asset_id": "ghumr1", "platforms": "instagram"}).ok
        with as_owner():
            assert tool.invoke({"asset_id": "ghumr1", "platforms": "instagram"}).ok
            bad = tool.invoke({"asset_id": "ghumr1", "platforms": "youtube"})
        assert (not bad.ok and "not connected" in bad.error) or "no youtube" in bad.error
        assert len(dry[("ghumr", "instagram")].sent) == 1
        assert actions.rows


class _Entries:
    def for_project(self, project):  # type: ignore[no-untyped-def]
        return []

    def count(self, project):  # type: ignore[no-untyped-def]
        return 0


class TestTeamScopes:
    def test_roster_roles(self) -> None:
        by_key = {m.key: m for m in TEAM}
        assert by_key["engineer"].title == "Chief Technical Officer (CTO)"
        assert by_key["qa"].workspaces == ("ghumr", "bazaar", "railzy")
        assert by_key["qa"].title == "QA Manager"
        assert by_key["chief"].title == "Chief of Staff"
        assert by_key["manager"].title == "Social Media & Content Manager"
        assert not by_key["manager"].holds("marketing.make_video")
        assert by_key["producer"].title == "Video Editor / UGC Video Editor"
        assert by_key["producer"].workspaces == ("ghumr", "bazaar", "railzy")
        assert by_key["producer"].holds("marketing.make_video")
        assert not by_key["producer"].holds("marketing.publish")
        assert not by_key["producer"].holds("marketing.make_image")
        assert by_key["chief"].may_work_in("etu") and by_key["chief"].may_work_in("railzy")

    def test_work_outside_a_members_workspaces_is_refused(self) -> None:
        team = build(MemoryJobs(), Desk())
        assert team.assign("producer", "edit a video", project="railzy").project == "railzy"
        with pytest.raises(TeamError, match="does not work on etu"):
            team.assign("engineer", "x", project="etu")
        with pytest.raises(TeamError, match="does not work on etu"):
            team.assign("producer", "vlog plan", project="content")
        assert team.assign("chief", "vlog plan", project="content").project == "etu"
        assert team.assign("qa", "check", project="railzy").project == "railzy"

    def test_label_prefix_names_the_workspace(self) -> None:
        sent: list[str] = []
        team = build(MemoryJobs(), Desk(), notify=lambda origin, text, files: sent.append(text))
        object.__setattr__(
            team.wiring, "workspace_name", lambda key: {"bazaar": "GHUMR Bazaar"}.get(key, "")
        )
        assert team.label("bazaar") == "GHUMR Bazaar: "
        assert team.label("freelance") == ""
        job = Job("b1", "manager", "t", "b", NOW, origin="telegram", project="bazaar")
        team._report(job.finished(NOW, "done", ok=True))
        assert sent == ["GHUMR Bazaar: Meera Kapoor: done"]

    def test_memory_follows_the_members_workspaces(self) -> None:
        from aos.app.work.project_memory import ProjectMemory

        memory = ProjectMemory(Projects(), _Entries(), lambda: NOW, None)  # type: ignore[arg-type]

        def may(member: str, project: str) -> bool:
            who = find(TEAM, member)
            return who is None or who.may_work_in(project)

        who = {"project": "", "member": "manager"}
        tool = memory_tools.Recall(memory, lambda: (who["project"], who["member"]), may)
        denied = tool.invoke({"project": "etu"})
        assert not denied.ok and "does not work in etu" in denied.error
        assert tool.invoke({"project": "ghumr"}).ok
        who["member"] = "producer"
        assert not tool.invoke({"project": "etu"}).ok
        assert tool.invoke({"project": "railzy"}).ok
        who["member"] = "chief"
        assert tool.invoke({"project": "etu"}).ok


class TestInference:
    def test_railzy_is_named(self) -> None:
        seen = read("Check Railzy for website errors", Projects().all())
        assert (seen.workspace, seen.member, seen.ask) == ("railzy", "qa", "")

    def test_ambiguous_marketing_asks(self) -> None:
        seen = read("Create an Instagram campaign", Projects().all())
        assert seen.ask == "Which workspace - GHUMR, GHUMR Bazaar or Railzy?"
        assert seen.workspace == ""

    def test_personal_vlog_goes_to_the_ceo(self) -> None:
        seen = read("Suggest five YouTube Shorts from my latest vlog", Projects().all())
        assert (seen.workspace, seen.member) == ("etu", "chief")

    def test_bazaar_is_not_also_ghumr(self) -> None:
        for text in ("post for GHUMR Bazaar", "fix bazaar.ghumr.in checkout"):
            assert read(text, Projects().all()).workspace == "bazaar"
        assert read("post on ghumr.in", Projects().all()).workspace == "ghumr"

    def test_two_named_asks_and_overall_runs_read_only(self) -> None:
        both = read("compare ghumr and railzy traffic", Projects().all())
        assert both.ask.startswith("Which workspace")
        assert read("overall performance report", Projects().all()).everything
        assert read("what time is it", Projects().all()) == read("hello", Projects().all())

    def test_intake_asks_runs_and_prefixes(self) -> None:
        intake, talked = fake_intake()
        assert intake._delegate("Create an Instagram campaign", "a").startswith("Which workspace")
        assert talked == []
        reply = intake._delegate("Check Railzy for website errors", "b")
        assert reply == "Railzy: all fine"
        assert talked[0][:2] == ("qa", "railzy")
        intake._delegate("Suggest five YouTube Shorts from my latest vlog", "c")
        assert talked[1][:2] == ("chief", "etu")
        intake._delegate("overall report", "d")
        assert talked[2][:2] == ("chief", "") and "read-only" in talked[2][2]
        assert talked[2][3] is True

    def test_a_reply_naming_a_workspace_runs_the_waiting_request(self) -> None:
        intake, talked = fake_intake()
        question = intake._delegate("Create an Instagram campaign", "tg")
        assert "GHUMR" in question and "Explore" not in question
        intake._delegate("GHUMR Bazaar", "tg")
        assert talked[0][:2] == ("manager", "bazaar")
        assert talked[0][2].startswith("Create an Instagram campaign")
        intake._delegate("GHUMR", "tg")
        assert talked[1][:2] == ("chief", "ghumr")  # nothing pending now: an ordinary message

    def test_an_answer_that_names_nothing_clears_the_wait(self) -> None:
        intake, talked = fake_intake()
        intake._delegate("Create an Instagram campaign", "tg")
        intake._delegate("never mind", "tg")
        assert talked[0][:2] == ("chief", "")
        assert "tg" not in intake.pending

    def test_a_stale_question_is_forgotten(self) -> None:
        intake, talked = fake_intake()
        intake._delegate("Create an Instagram campaign", "tg")
        object.__setattr__(intake, "now", lambda: NOW + timedelta(minutes=11))
        intake._delegate("Railzy", "tg")
        assert talked[0][2] == "Railzy"

    def test_youtube_content_includes_the_personal_workspace_in_the_question(self) -> None:
        seen = read("Make a youtube thumbnail", Projects().all())
        assert seen.ask == "Which workspace - GHUMR, GHUMR Bazaar, Railzy or Explore The Unmapped?"

    def test_no_question_without_options(self) -> None:
        only_business = [p for p in Projects().all() if not p.is_workspace]
        assert read("Create an Instagram campaign", only_business) == Reading()

    def test_overall_with_one_workspace_goes_to_that_workspace(self) -> None:
        seen = read("overall traffic for Railzy", Projects().all())
        assert (seen.workspace, seen.everything) == ("railzy", False)

    def test_urls_and_channel_names(self) -> None:
        for text in ("check https://www.railzy.in/pnr", "railzy.in is down"):
            assert read(text, Projects().all()).workspace == "railzy"
        assert read("see https://www.ghumr.in", Projects().all()).workspace == "ghumr"
        assert read("my channel needs ideas", Projects().all()).workspace == "etu"
        assert read("grow the GHUMR youtube channel", Projects().all()).workspace == "ghumr"

    def test_weak_signals_go_to_the_chief(self) -> None:
        for text in ("update on Bazaar", "check GHUMR sales", "post an offer for Railzy"):
            assert read(text, Projects().all()).member == "chief", text
        assert read("fix the Railzy login bug", Projects().all()).member == "engineer"


def fake_intake():  # type: ignore[no-untyped-def]
    talked: list[tuple[str, str, str, bool]] = []

    class FakeTeam:
        def talk(self, member, text, origin="", project="", read_only=False):  # type: ignore[no-untyped-def]
            talked.append((member, project, text, read_only))
            return SimpleNamespace(id="j1", project=project)

        def label(self, project):  # type: ignore[no-untyped-def]
            return {"railzy": "Railzy: "}.get(project, "")

        def wait(self, ids, timeout=0):  # type: ignore[no-untyped-def]
            return [SimpleNamespace(status=SimpleNamespace(is_open=False), result="all fine")]

        def reported(self, job_id):  # type: ignore[no-untyped-def]
            pass

    intake = object.__new__(Intake)
    object.__setattr__(intake, "team", FakeTeam())
    object.__setattr__(intake, "projects", Projects())
    object.__setattr__(intake, "pending", {})
    object.__setattr__(intake, "now", lambda: NOW)
    return intake, talked


class TestMigration:
    def test_content_becomes_etu_and_nothing_is_lost(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        database = tmp_path / "aos.db"
        monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "migrations"))
        command.upgrade(config, "0014")
        db = sqlite3.connect(database)
        db.execute(
            "INSERT INTO project (key,name,objective,status) VALUES "
            "('content','Explore The Unmapped','grow','active'),('ghumr','GHUMR','g','active')"
        )
        db.execute(
            "INSERT INTO task (id,project_key,title,status,attention,confidentiality,notes,"
            "created_at) VALUES ('t1','content','x','open','normal','private','','2026-01-01')"
        )
        db.execute(
            "INSERT INTO project_memory (project,kind,text,source,created_at,pinned) VALUES "
            "('content','fact','a','me','2026-01-01',0)"
        )
        doc = json.dumps({"id": "j1", "project": "content"})
        db.execute(
            "INSERT INTO team_job (id,member,status,priority,project,created_at,doc) VALUES "
            "('j1','producer','completed','normal','content','2026-01-01',?)",
            (doc,),
        )
        db.commit()
        db.close()

        command.upgrade(config, "0015")

        db = sqlite3.connect(database)
        assert db.execute("SELECT key, division FROM project ORDER BY key").fetchall() == [
            ("etu", "personal"),
            ("ghumr", "business"),
        ]
        assert db.execute("SELECT project_key FROM task").fetchone() == ("etu",)
        assert db.execute("SELECT project FROM project_memory").fetchone() == ("etu",)
        job = db.execute("SELECT project, json_extract(doc,'$.project') FROM team_job")
        assert job.fetchone() == ("etu", "etu")
        db.close()
