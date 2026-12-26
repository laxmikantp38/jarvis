"""The workspace pages' APIs: overview with site health, the two separate modules, the calendar.

Everything runs against in-memory stand-ins and a fake site probe; nothing touches the network,
the keychain or a real social account.
"""

from __future__ import annotations

import urllib.error
from datetime import UTC, date, datetime, time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.work.projects import default_projects
from aos.domain.content.footage import FootageReserve
from aos.domain.content.item import ContentItem, Copy, Format, Performance, Platform, Stage
from aos.domain.marketing.asset import Asset, AssetKind, AssetStatus, Plan, PlanItem
from aos.domain.marketing.insight import FIRST, SocialInsight
from aos.domain.marketing.publication import LIVE, Publication, PublicationStatus
from aos.domain.scheduling.recurrence import EVERY_DAY, Recurrence
from aos.domain.scheduling.trigger import Trigger
from aos.domain.team.job import Job
from aos.domain.work.project import Project, resolve_key
from aos.domain.work.social import SocialAccount, default_accounts
from aos.entrypoints.api.calendar_api import register_calendar_api
from aos.entrypoints.api.creator_api import register_creator_api
from aos.entrypoints.api.project_pages import register_project_pages
from aos.entrypoints.api.social_api import register_social_api
from aos.entrypoints.api.workspace_api import SiteHealth, probe_site, register_workspace_api
from tests.unit.test_durable_jobs import MemoryJobs
from tests.unit.test_interface import Repo
from tests.unit.test_interface import Runtime as PageRuntime
from tests.unit.test_interface import client as page_client

KOLKATA = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)
SAME = {"Origin": "http://127.0.0.1:8765"}
PORT = 8765


class Projects:
    def __init__(self) -> None:
        self.rows = {p.key: p for p in default_projects()}

    def all(self) -> list[Project]:
        return list(self.rows.values())

    def get(self, key: str) -> Project | None:
        return self.rows.get(resolve_key(key))


class Accounts:
    def __init__(self) -> None:
        self.rows = default_accounts()
        # railzy and bazaar have no seeded account; give bazaar one so a business row exists
        self.rows.append(
            SocialAccount(
                "bazaar", "facebook", "bazaar", "https://fb/bazaar", False, "meta_token_bazaar"
            )
        )

    def all(self) -> list[SocialAccount]:
        return list(self.rows)

    def for_project(self, project: str) -> list[SocialAccount]:
        return [a for a in self.rows if a.workspace == resolve_key(project)]

    def get(self, project: str, platform: str) -> SocialAccount | None:
        return next((a for a in self.for_project(project) if a.platform == platform), None)

    def add_missing(self, accounts: list[SocialAccount]) -> int:
        return 0

    def set_connected(self, project: str, platform: str, *, connected: bool) -> None:
        self.rows = [
            SocialAccount(a.workspace, a.platform, a.handle, a.url, connected, a.credential)
            if (a.workspace, a.platform) == (resolve_key(project), platform)
            else a
            for a in self.rows
        ]


class Collection:
    def __init__(self, rows: list) -> None:  # type: ignore[type-arg]
        self.rows = rows

    def recent(self, limit: int = 20, brand: str = "") -> list:  # type: ignore[type-arg]
        return [r for r in self.rows if not brand or r.brand == brand][:limit]

    def get(self, key: str) -> object:
        return next((r for r in self.rows if r.id == key), None)


def stored_numbers(
    runtime: SimpleNamespace, metrics: dict[str, int | None], reason: str = ""
) -> None:
    """One live Instagram post of a1 with one stored reading, as the daily run leaves it."""
    post = Publication(
        "p1",
        "a1",
        "v1",
        "instagram",
        LIVE,
        NOW,
        NOW,
        status=PublicationStatus.PUBLISHED,
        platform_post_id="ig1",
        published_at=NOW,
    )
    reading = SocialInsight("p1", FIRST, NOW, metrics, reason)
    runtime.studio.results = SimpleNamespace(
        insights=SimpleNamespace(
            publications=SimpleNamespace(recent=lambda limit=50: [post]),
            readings=lambda ids: {"p1": [reading]} if "p1" in ids else {},
        )
    )


class Reels:
    def __init__(self, items: list[ContentItem], readings: list[Performance]) -> None:
        self._items, self._readings = items, readings

    def all(self) -> list[ContentItem]:
        return list(self._items)

    def readings(self) -> list[Performance]:
        return list(self._readings)


class Secrets:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def set(self, name: str, value: str) -> None:
        self.store[name] = value

    def delete(self, name: str) -> None:
        self.store.pop(name, None)


def asset(
    asset_id: str,
    brand: str,
    *,
    kind: AssetKind = AssetKind.IMAGE,
    status: AssetStatus = AssetStatus.DRAFT,
    caption: str = "",
) -> Asset:
    return Asset(
        id=asset_id,
        brand=brand,
        kind=kind,
        path=f"{brand}/{asset_id}.png",
        created_at=NOW,
        title=f"{brand} {asset_id}",
        status=status,
        caption=caption,
    )


def make_runtime(probe: object | None = None) -> SimpleNamespace:
    jobs = MemoryJobs()
    jobs.save(
        Job(
            "g1",
            "manager",
            "GHUMR launch post",
            "b",
            NOW,
            project="ghumr",
            deadline=datetime(2026, 11, 30, 4, 0, tzinfo=UTC),
        )
    )
    jobs.save(
        Job(
            "r1",
            "engineer",
            "Railzy fix signup",
            "b",
            NOW,
            project="railzy",
            deadline=datetime(2026, 12, 2, 4, 0, tzinfo=UTC),
        )
    )
    jobs.save(Job("e1", "producer", "Cut the Jaipur vlog", "b", NOW, project="etu"))
    jobs.save(
        Job(
            "x1",
            "chief",
            "Unassigned errand",
            "b",
            NOW,
            deadline=datetime(2026, 11, 30, 5, 0, tzinfo=UTC),
        )
    )
    plan = Plan(
        id="p1",
        brand="ghumr",
        title="GHUMR week",
        created_at=NOW,
        strategy="Festive push",
        items=(
            PlanItem(
                day=date(2026, 11, 30),
                format="image",
                platforms=("instagram",),
                angle="Anarkali launch",
            ),
            PlanItem(
                day=date(2026, 12, 1),
                format="video",
                platforms=("facebook",),
                angle="Kurta reel",
                asset_id="a2",
            ),
        ),
    )
    bazaar_plan = Plan(
        id="p2",
        brand="bazaar",
        title="Bazaar week",
        created_at=NOW,
        strategy="Bundles",
        items=(
            PlanItem(
                day=date(2026, 12, 3), format="image", platforms=("facebook",), angle="Bundle deal"
            ),
        ),
    )
    studio = SimpleNamespace(
        plans=Collection([plan, bazaar_plan]),
        assets=Collection(
            [
                asset("a1", "ghumr", caption="Festive Anarkali"),
                asset("a2", "ghumr", kind=AssetKind.VIDEO, status=AssetStatus.QUEUED),
                asset("a3", "bazaar", status=AssetStatus.PUBLISHED),
            ]
        ),
        insights=lambda asset_id: {},
        publishers={},
    )
    items = [
        ContentItem(
            "r1",
            "Jaipur street food walk",
            NOW,
            Stage.SCHEDULED,
            Format.TRAVEL,
            footage_ref="clip-1",
            publish_on=date(2026, 11, 29),
            platforms=(Platform.YOUTUBE, Platform.INSTAGRAM),
            thumbnail_idea="Close-up of the chai",
            copy=(
                Copy(
                    Platform.YOUTUBE,
                    "Jaipur in a day",
                    "You will not believe",
                    "A day in Jaipur",
                    ("jaipur", "food"),
                ),
            ),
        ),
        ContentItem("r2", "Desk setup tour", NOW, Stage.IDEA, Format.TALKING_HEAD),
    ]
    readings = [
        Performance(
            "r1", Platform.YOUTUBE, date(2026, 11, 20), views=1200, likes=90, followers_gained=14
        )
    ]
    triggers = [Trigger("morning", "Morning brief", "b", Recurrence(time(6, 0), EVERY_DAY))]
    runtime = SimpleNamespace(
        settings=SimpleNamespace(server=SimpleNamespace(port=PORT), agent_name="Assistant"),
        zone=KOLKATA,
        clock=SimpleNamespace(now_local=lambda: datetime(2026, 11, 28, 14, 30, tzinfo=KOLKATA)),
        projects=Projects(),
        social_accounts=Accounts(),
        studio=studio,
        reels=Reels(items, readings),
        footage=SimpleNamespace(get=lambda: FootageReserve(clips_available=2)),
        triggers=SimpleNamespace(all=lambda: triggers),
        team=SimpleNamespace(wiring=SimpleNamespace(jobs=jobs)),
        secrets=Secrets(),
        project_memory=None,
        bus=None,
        site_probe=probe
        or (lambda url: {"url": url, "ok": True, "status": 200, "ms": 12, "error": ""}),
    )
    return runtime


def api(runtime: SimpleNamespace | None = None) -> TestClient:
    runtime = runtime or make_runtime()
    app = FastAPI()
    register_project_pages(app, runtime)  # type: ignore[arg-type]
    register_workspace_api(app, runtime)  # type: ignore[arg-type]
    register_social_api(app, runtime)  # type: ignore[arg-type]
    register_creator_api(app, runtime)  # type: ignore[arg-type]
    register_calendar_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url=f"http://127.0.0.1:{PORT}")


class TestWorkspaces:
    def test_the_overview_lists_the_four_workspaces_in_order_with_their_work(self) -> None:
        body = api().get("/api/workspaces").json()["workspaces"]
        assert [w["key"] for w in body] == ["ghumr", "bazaar", "railzy", "etu", "personal"]
        ghumr = body[0]
        assert ghumr["counts"] == {"open": 1, "in_progress": 0, "completed": 0}
        assert ghumr["health"]["ok"] is True
        assert [a["platform"] for a in ghumr["social_accounts"]] == [
            "youtube",
            "facebook",
            "instagram",
        ]

    def test_a_down_site_shows_the_http_error_and_the_time(self) -> None:
        def probe(url: str) -> dict[str, object]:
            if "railzy" in url:
                return {"url": url, "ok": False, "status": 503, "ms": 840, "error": "HTTP 503"}
            return {"url": url, "ok": True, "status": 200, "ms": 20, "error": ""}

        body = {
            w["key"]: w
            for w in api(make_runtime(probe)).get("/api/workspaces").json()["workspaces"]
        }
        assert body["railzy"]["health"]["ok"] is False
        assert (body["railzy"]["health"]["error"], body["railzy"]["health"]["ms"]) == (
            "HTTP 503",
            840,
        )
        assert body["ghumr"]["health"]["ok"] is True
        assert body["etu"]["health"]["ok"] is None  # no site to check

    def test_probe_reports_http_errors_and_unreachable_sites(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*_: object, **__: object) -> object:
            raise urllib.error.HTTPError("https://railzy.in", 503, "down", {}, None)  # type: ignore[arg-type]

        monkeypatch.setattr("urllib.request.urlopen", refuse)
        down = probe_site("https://railzy.in")
        assert (down["ok"], down["status"], down["error"]) == (False, 503, "HTTP 503")

        def unreachable(*_: object, **__: object) -> object:
            raise urllib.error.URLError(TimeoutError())

        monkeypatch.setattr("urllib.request.urlopen", unreachable)
        gone = probe_site("https://railzy.in")
        assert gone["ok"] is False
        assert "could not reach" in gone["error"]
        assert probe_site("ftp://x")["error"].startswith("the site address")

    def test_probe_results_are_kept_for_a_minute(self) -> None:
        calls: list[str] = []

        def probe(url: str) -> dict[str, object]:
            calls.append(url)
            return {"url": url, "ok": True, "status": 200, "ms": 1, "error": ""}

        health = SiteHealth(probe)
        health.check("https://ghumr.in")
        health.check("https://ghumr.in")
        assert calls == ["https://ghumr.in"]

    def test_one_workspace_document_has_its_tabs_and_nothing_of_another(self) -> None:
        body = api().get("/api/workspaces/etu").json()
        assert body["project"]["division"] == "personal"
        assert [j["id"] for j in body["jobs"]["open"]] == ["e1"]
        assert body["assets"] == []
        assert api().get("/api/workspaces/freelance").status_code == 404  # a plain project
        assert api().get("/api/workspaces/content").json()["project"]["key"] == "etu"  # old key

    def test_every_project_is_listed_for_the_projects_page(self) -> None:
        keys = [p["key"] for p in api().get("/api/projects?all=1").json()["projects"]]
        assert keys[:4] == ["ghumr", "bazaar", "railzy", "etu"]
        assert {"freelance", "naxova", "personal"} <= set(keys)
        assert len(api().get("/api/projects").json()["projects"]) == 5


class TestAnalytics:
    def test_an_unconnected_platform_says_so_and_no_number_is_invented(self) -> None:
        body = api().get("/api/workspaces/ghumr/analytics").json()
        assert body["jobs"]["total"] == 1
        for platform in body["platforms"]:
            assert platform["connected"] is False
            assert platform["stats"] is None
            assert "not connected" in platform["note"]
        assert body["content"] is None  # a business workspace has no personal pipeline

    def test_a_connected_platform_adds_only_what_the_platform_reports(self) -> None:
        runtime = make_runtime()
        runtime.social_accounts.set_connected("ghumr", "instagram", connected=True)
        runtime.studio.assets.rows[0] = Asset(
            "a1",
            "ghumr",
            AssetKind.IMAGE,
            "p.png",
            NOW,
            status=AssetStatus.PUBLISHED,
            published={"instagram": "https://i/x"},
        )
        stored_numbers(runtime, {"likes": 7, "reach": 100})
        rows = {
            p["platform"]: p
            for p in api(runtime).get("/api/workspaces/ghumr/analytics").json()["platforms"]
        }
        assert rows["instagram"]["stats"] == {
            "posts_counted": 1,
            "metrics": {"likes": 7, "reach": 100},
            "unavailable": {},
        }
        assert rows["youtube"]["stats"] is None

        stored_numbers(runtime, {"likes": None, "reach": None}, "token lacks read_insights")
        again = {
            p["platform"]: p
            for p in api(runtime).get("/api/workspaces/ghumr/analytics").json()["platforms"]
        }
        assert again["instagram"]["stats"]["metrics"] == {}, "not available is never 0"
        assert again["instagram"]["stats"]["unavailable"] == {
            "likes": "token lacks read_insights",
            "reach": "token lacks read_insights",
        }

    def test_the_personal_workspace_reports_its_hand_entered_readings(self) -> None:
        content = api().get("/api/workspaces/etu/analytics").json()["content"]
        assert (content["items"], content["readings"], content["views"]) == (2, 1, 1200)


class TestCredentials:
    def test_a_token_goes_to_the_keychain_under_the_registry_name_and_never_comes_back(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        runtime = make_runtime()

        def refresh(studio: SimpleNamespace, settings: object) -> str:
            studio.publishers = (
                {("ghumr", "facebook"): object()}
                if "meta_token_ghumr" in runtime.secrets.store
                else {}
            )
            return "reloaded"

        monkeypatch.setattr("aos.entrypoints.api.workspace_api.refresh", refresh)
        c = api(runtime)
        stored = c.post(
            "/api/workspaces/ghumr/accounts/facebook/credential",
            json={"value": " TOP-SECRET "},
            headers=SAME,
        )
        assert stored.json()["ok"] is True
        assert stored.json()["connected"] is True
        assert runtime.secrets.store == {"meta_token_ghumr": "TOP-SECRET"}
        assert "TOP-SECRET" not in stored.text
        assert "TOP-SECRET" not in c.get("/api/workspaces/ghumr").text
        assert "TOP-SECRET" not in c.get("/api/workspaces").text
        forgotten = c.delete("/api/workspaces/ghumr/accounts/facebook/credential", headers=SAME)
        assert forgotten.json()["connected"] is False
        assert runtime.secrets.store == {}

    def test_a_business_token_can_never_be_stored_for_a_personal_account(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        runtime = make_runtime()
        monkeypatch.setattr("aos.entrypoints.api.workspace_api.refresh", lambda *a: "ok")
        c = api(runtime)
        c.post(
            "/api/workspaces/etu/accounts/instagram/credential", json={"value": "tok"}, headers=SAME
        )
        assert list(runtime.secrets.store) == ["meta_token_etu"]  # its own key, not ghumr's
        assert (
            c.post(
                "/api/workspaces/ghumr/accounts/tiktok/credential",
                json={"value": "t"},
                headers=SAME,
            ).status_code
            == 404
        )

    def test_refused_from_another_site_or_empty(self) -> None:
        runtime = make_runtime()
        c = api(runtime)
        url = "/api/workspaces/ghumr/accounts/facebook/credential"
        assert (
            c.post(url, json={"value": "x"}, headers={"Origin": "http://evil.example"}).status_code
            == 403
        )
        assert c.delete(url, headers={"Origin": "http://evil.example"}).status_code == 403
        assert c.post(url, json={"value": "  "}, headers=SAME).status_code == 400
        assert runtime.secrets.store == {}


class TestBusinessSocialMedia:
    def test_only_business_workspaces_are_listed_and_the_personal_one_never(self) -> None:
        response = api().get("/api/social")
        body = response.json()["workspaces"]
        assert [w["key"] for w in body] == ["ghumr", "bazaar", "railzy"]
        text = response.text.lower()
        assert "explore" not in text
        assert "etu" not in [w["key"] for w in body]
        assert "jaipur" not in text  # none of the personal channel's reels

    def test_asking_for_the_personal_workspace_by_name_is_refused(self) -> None:
        assert api().get("/api/social?workspace=etu").status_code == 404
        assert api().get("/api/social?workspace=content").status_code == 404
        assert api().get("/api/social?workspace=freelance").status_code == 404
        only = api().get("/api/social?workspace=bazaar").json()["workspaces"]
        assert [w["key"] for w in only] == ["bazaar"]

    def test_posts_campaigns_videos_and_captions_are_kept_per_workspace(self) -> None:
        body = {w["key"]: w for w in api().get("/api/social").json()["workspaces"]}
        ghumr = body["ghumr"]
        assert ghumr["counts"] == {
            "planned": 1,
            "created": 1,
            "waiting_approval": 1,
            "published": 0,
        }
        assert [p["angle"] for p in ghumr["planned"]] == [
            "Anarkali launch"
        ]  # a2's item has its asset
        assert [v["id"] for v in ghumr["videos"]] == ["a2"]
        assert [c["asset_id"] for c in ghumr["captions"]] == ["a1"]
        assert [c["title"] for c in ghumr["campaigns"]] == ["GHUMR week"]
        assert all(p["id"] != "a3" for p in ghumr["posts"])  # a bazaar post
        assert body["bazaar"]["counts"]["published"] == 1
        posts = {p["id"]: p for p in ghumr["posts"]}
        assert posts["a1"]["can_publish"] is True
        assert posts["a2"]["stage"] == "waiting_approval"
        assert body["bazaar"]["posts"][0]["can_publish"] is False


class TestPersonalCreatorStudio:
    def test_only_explore_the_unmapped_is_shown(self) -> None:
        response = api().get("/api/creator")
        body = response.json()
        assert body["workspace"]["key"] == "etu"
        assert {a["platform"] for a in body["accounts"]} == {"youtube", "facebook", "instagram"}
        assert all("ghumr" not in a["url"].lower() for a in body["accounts"])
        text = response.text
        assert "GHUMR launch post" not in text  # a business job
        assert "Railzy fix signup" not in text
        assert [j["id"] for j in body["tasks"]] == ["e1"]

    def test_it_carries_the_reel_calendar_footage_pipeline_and_copy(self) -> None:
        body = api().get("/api/creator").json()
        assert body["footage"]["clips"] == 2
        assert [i["idea"] for i in body["pipeline"]] == [
            "Jaipur street food walk",
            "Desk setup tour",
        ]
        assert [i["idea"] for i in body["ideas"]] == ["Desk setup tour"]
        assert body["seo"][0]["title"] == "Jaipur in a day"
        assert body["seo"][0]["tags"] == ["jaipur", "food"]
        assert body["thumbnails"][0]["thumbnail_idea"] == "Close-up of the chai"
        assert [i["id"] for i in body["shorts"]] == ["r1"]
        assert body["performance"]["readings"][0]["views"] == 1200
        assert all(c["connected"] is False and c["stats"] is None for c in body["channels"])
        assert len(body["calendar"]["days"]) == 7

    def test_without_a_personal_workspace_there_is_nothing_to_show(self) -> None:
        runtime = make_runtime()
        del runtime.projects.rows["etu"]
        assert api(runtime).get("/api/creator").status_code == 404


class TestUnifiedCalendar:
    URL = "/api/calendar?from=2026-11-01&to=2026-12-31&workspace="

    def kinds(self, workspace: str) -> list[tuple[str, str]]:
        body = api().get(self.URL + workspace).json()
        return sorted({(i["kind"], i["workspace"]) for i in body["items"]})

    def test_all_workspaces_shows_every_kind_coloured_by_its_workspace(self) -> None:
        body = api().get(self.URL + "all").json()
        got = {(i["kind"], i["workspace"]) for i in body["items"]}
        assert {
            ("post", "ghumr"),
            ("post", "bazaar"),
            ("reel", "etu"),
            ("deadline", "ghumr"),
            ("deadline", "railzy"),
            ("deadline", ""),
            ("trigger", ""),
        } <= got
        keys = [w["key"] for w in body["workspaces"]]
        assert keys == ["ghumr", "bazaar", "railzy", "etu", "personal"]

    def test_the_personal_filter_shows_only_vlog_and_reel_items(self) -> None:
        assert self.kinds("etu") == [("reel", "etu")]

    def test_a_business_filter_shows_only_that_workspace(self) -> None:
        assert self.kinds("railzy") == [("deadline", "railzy")]
        assert self.kinds("ghumr") == [("deadline", "ghumr"), ("post", "ghumr")]
        assert ("trigger", "") not in self.kinds("ghumr")

    def test_the_range_bounds_what_is_returned(self) -> None:
        body = api().get("/api/calendar?from=2026-11-29&to=2026-11-29&workspace=all").json()
        assert {i["day"] for i in body["items"]} == {"2026-11-29"}
        assert any(i["kind"] == "reel" for i in body["items"])

    def test_the_default_range_is_the_current_month(self) -> None:
        body = api().get("/api/calendar").json()
        assert (body["from"], body["to"]) == ("2026-11-01", "2026-11-30")
        assert all(body["from"] <= i["day"] <= body["to"] for i in body["items"])

    def test_triggers_recur_on_each_day(self) -> None:
        body = api().get("/api/calendar?from=2026-11-29&to=2026-12-01&workspace=all").json()
        days = [i["day"] for i in body["items"] if i["kind"] == "trigger"]
        assert days == ["2026-11-29", "2026-11-30", "2026-12-01"]

    @pytest.mark.parametrize(
        ("query", "status"),
        [
            ("from=nope&to=2026-12-01", 400),
            ("from=2026-12-02&to=2026-12-01", 400),
            ("from=2026-01-01&to=2026-12-31", 400),
            ("workspace=nowhere", 404),
            ("workspace=freelance", 404),
        ],
    )
    def test_bad_requests_are_refused(self, query: str, status: int) -> None:
        assert api().get(f"/api/calendar?{query}").status_code == status


class TestOldPagesAreGone:
    @pytest.mark.parametrize("path", ["projects", "marketing", "content", "today", "ranking"])
    def test_the_replaced_pages_answer_not_found(self, path: str) -> None:
        assert page_client(PageRuntime(Repo())).get(f"/legacy/{path}").status_code == 404

    def test_publishing_from_the_interface_is_refused_from_another_site(self) -> None:
        c = page_client(PageRuntime(Repo()))
        assert (
            c.post("/api/assets/a1/publish", headers={"Origin": "http://evil.example"}).status_code
            == 403
        )


class TestReviewFixes:
    def test_a_malformed_site_address_is_an_answer_not_a_crash(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def bad(*_: object, **__: object) -> object:
            raise ValueError("bad url")

        monkeypatch.setattr("urllib.request.urlopen", bad)
        found = probe_site("https://exa mple.in")
        assert (found["ok"], found["status"]) == (False, 0)
        assert "not a valid URL" in found["error"]
        monkeypatch.undo()
        assert probe_site("http://[bad")["ok"] is False  # the real Request/urlopen path

    def test_a_metric_that_was_not_given_is_listed_as_unavailable_not_counted(self) -> None:
        runtime = make_runtime()
        runtime.social_accounts.set_connected("ghumr", "instagram", connected=True)
        runtime.studio.assets.rows[0] = Asset(
            "a1",
            "ghumr",
            AssetKind.IMAGE,
            "p.png",
            NOW,
            status=AssetStatus.PUBLISHED,
            published={"instagram": "u"},
        )
        stored_numbers(runtime, {"likes": 7, "reach": None}, "token lacks read_insights")
        rows = {
            p["platform"]: p
            for p in api(runtime).get("/api/workspaces/ghumr/analytics").json()["platforms"]
        }
        assert rows["instagram"]["stats"]["unavailable"] == {"reach": "token lacks read_insights"}
        assert rows["instagram"]["stats"]["metrics"] == {"likes": 7}

    def test_a_failed_reconnect_still_says_the_token_is_stored(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        runtime = make_runtime()

        def boom(*_: object) -> str:
            raise RuntimeError("studio down")

        monkeypatch.setattr("aos.entrypoints.api.workspace_api.refresh", boom)
        response = api(runtime).post(
            "/api/workspaces/ghumr/accounts/facebook/credential",
            json={"value": "tok"},
            headers=SAME,
        )
        assert response.status_code == 500
        assert response.json()["message"].startswith("Stored, reconnect failed")
        assert "tok" not in response.text
        assert runtime.secrets.store == {"meta_token_ghumr": "tok"}

    def test_without_a_registry_a_credential_change_is_unavailable(self) -> None:
        runtime = make_runtime()
        del runtime.social_accounts
        response = api(runtime).post(
            "/api/workspaces/ghumr/accounts/facebook/credential", json={"value": "x"}, headers=SAME
        )
        assert response.status_code == 503

    def test_one_of_from_and_to_is_refused(self) -> None:
        assert api().get("/api/calendar?from=2026-11-01").status_code == 400
        assert api().get("/api/calendar?to=2026-11-30").status_code == 400

    def test_a_scan_that_hit_its_limit_is_flagged(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("aos.entrypoints.api.calendar_api.PLAN_SCAN", 2)
        assert api().get("/api/calendar").json()["truncated"] == ["plans"]
        assert api().get("/api/calendar").json()["items"] is not None

    def test_a_partly_published_post_cannot_be_published_again(self) -> None:
        runtime = make_runtime()
        runtime.studio.assets.rows[0] = Asset(
            "a1",
            "ghumr",
            AssetKind.IMAGE,
            "p.png",
            NOW,
            status=AssetStatus.PARTIAL,
            published={"instagram": "u"},
            errors={"facebook": "denied"},
        )
        post = api(runtime).get("/api/social?workspace=ghumr").json()["workspaces"][0]["posts"][0]
        assert post["can_publish"] is False
        assert "instagram" in post["blocked"]
        assert "twice" in post["blocked"]


class TestTriggerKinds:
    def triggers(self, *rules: tuple[str, Recurrence]) -> SimpleNamespace:
        runtime = make_runtime()
        found = [Trigger(key, key, "b", rule) for key, rule in rules]
        runtime.triggers = SimpleNamespace(all=lambda: found)
        return runtime

    def days(self, runtime: SimpleNamespace, start: str, end: str) -> list[str]:
        body = api(runtime).get(f"/api/calendar?from={start}&to={end}&workspace=all").json()
        return [i["day"] for i in body["items"] if i["kind"] == "trigger"]

    def test_a_one_time_trigger_appears_once_on_its_day_only_when_in_range(self) -> None:
        runtime = self.triggers(("once", Recurrence(time(9, 0), on=date(2026, 12, 5))))
        assert self.days(runtime, "2026-11-28", "2026-12-10") == ["2026-12-05"]
        assert self.days(runtime, "2026-11-01", "2026-11-30") == []
        assert self.days(runtime, "2026-12-06", "2026-12-20") == []

    def test_a_day_31_monthly_trigger_lands_once_on_each_months_last_valid_day(self) -> None:
        runtime = self.triggers(("monthly", Recurrence(time(9, 0), month_day=31)))
        assert self.days(runtime, "2026-11-01", "2026-12-31") == ["2026-11-30", "2026-12-31"]
        assert self.days(runtime, "2026-12-01", "2026-12-30") == []
