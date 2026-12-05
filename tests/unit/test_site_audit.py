"""Website intelligence: the polite crawler, its measurements, and the CTO's site tools.

No real network anywhere: a fake HTTP answers from a dictionary.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from aos.adapters.web.site_audit import FileAuditStore, Polite, Reply, SiteAuditor
from aos.adapters.web.site_parse import parse_page
from aos.app.execution.catalogue import build_registry
from aos.app.execution.site_tools import SiteAudit, SiteCompare, compare
from aos.domain.execution.permission import Level
from aos.domain.team.members import roster
from aos.ports.web import AuditFailed, WebError

SITE = "https://ghumr.in"
HTML = {"content-type": "text/html; charset=utf-8"}

HOME = """<!doctype html><html><head>
<title>GHUMR - Wear Your Journey, ethnic fashion</title>
<meta name="description"
 content="Sarees, kurtis and lehengas inspired by Indian journeys, made with care.">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="canonical" href="/">
<link rel="alternate" hreflang="en-in" href="/">
<meta property="og:title" content="GHUMR"><meta name="twitter:card" content="summary">
<script src="/a.js"></script><script src="/b.js" defer></script>
<script type="module" src="/c.js"></script>
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
 {"@type":"Organization","name":"GHUMR"},{"@type":"WebSite"}]}</script>
<script type="application/ld+json">{not json</script>
</head><body>
<header><nav><a href="/collections/sarees">Sarees</a><a href="/about">About</a></nav></header>
<h1>Wear your journey</h1>
<a href="/products/red-anarkali">Red Anarkali</a>
<a href="/old-page">Old</a>
<a href="/private/x">Hidden</a>
<a href="/cart">Cart</a>
<a href="https://instagram.com/ghumr">Instagram</a>
<a href="mailto:hi@ghumr.in">Mail</a>
<img src="/img/hero.jpg" alt="Hero" width="10" height="10">
<img src="/img/one.jpg">
<img src="/img/two.webp" alt="">
<img src="http://ghumr.in/img/insecure.png" alt="x">
<img src="https://cdn.example.com/x.jpg" alt="cdn">
</body></html>"""

CATEGORY = """<html><head><title>Sarees collection at GHUMR online</title>
<meta name="viewport" content="width=device-width"></head><body><h1>Sarees</h1>
<a href="/products/blue-saree">Blue saree</a></body></html>"""

PRODUCT = """<html><head><title>Red Anarkali</title>
<meta name="viewport" content="width=device-width"></head><body><h1>Red Anarkali</h1>
<img src="/img/big1.jpg" alt="a"><img src="/img/big2.jpg" alt="b"><img src="/img/big3.jpg" alt="c">
</body></html>"""

ROBOTS = "User-agent: *\nDisallow: /private/\nSitemap: https://ghumr.in/sitemap-main.xml\n"
SITEMAP = "<urlset><url><loc>https://ghumr.in/</loc></url><url><loc>x</loc></url></urlset>"
BIG = {"content-length": str(400 * 1024)}


class FakeHttp:
    def __init__(self, routes: dict[str, Reply | Exception]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, str]] = []

    def request(self, method: str, url: str, timeout: float) -> Reply:
        assert timeout > 0
        self.calls.append((method, url))
        found = self.routes.get(url)
        if isinstance(found, Exception):
            raise found
        if found is None:
            return Reply(404, url, {})
        return found


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def page(body: str, status: int = 200) -> Reply:
    return Reply(status, "", HTML, body.encode(), 0.2)


def site_routes() -> dict[str, Reply | Exception]:
    return {
        f"{SITE}/robots.txt": Reply(200, "", {}, ROBOTS.encode()),
        f"{SITE}/sitemap-main.xml": Reply(200, "", {}, SITEMAP.encode()),
        SITE: Reply(301, "", {"location": f"{SITE}/"}),
        f"{SITE}/": page(HOME),
        f"{SITE}/collections/sarees": page(CATEGORY),
        f"{SITE}/products/red-anarkali": page(PRODUCT),
        f"{SITE}/products/blue-saree": page(PRODUCT),
        f"{SITE}/about": page(CATEGORY),
        f"{SITE}/old-page": Reply(404, "", {}),
        f"{SITE}/img/hero.jpg": Reply(200, "", {"content-length": "1000"}),
        f"{SITE}/img/big1.jpg": Reply(200, "", BIG),
        f"{SITE}/img/big2.jpg": Reply(200, "", BIG),
        f"{SITE}/img/big3.jpg": Reply(200, "", BIG),
    }


def auditor(http: FakeHttp, clock: FakeTime, **limits: int) -> SiteAuditor:
    def polite(h: object) -> Polite:
        return Polite(h, clock=clock.clock, sleep=clock.sleep, **limits)  # type: ignore[arg-type]

    return SiteAuditor(http, now=lambda: datetime(2026, 12, 5, tzinfo=UTC), polite=polite)


class TestParsing:
    def test_tags_structured_data_images_and_links(self) -> None:
        facts = parse_page(HOME, f"{SITE}/")
        assert facts.title == "GHUMR - Wear Your Journey, ethnic fashion"
        assert facts.description and facts.description.startswith("Sarees")
        assert facts.canonical == f"{SITE}/"
        assert facts.viewport and facts.h1 == 1
        assert facts.open_graph == ["og:title"] and facts.twitter == ["twitter:card"]
        assert facts.hreflang == ["en-in"]
        assert set(facts.jsonld_types) == {"Organization", "WebSite"}
        assert facts.jsonld_invalid == 1
        assert facts.blocking_scripts == 1  # deferred and module scripts do not block
        assert len(facts.images) == 5
        assert sum(not i.has_alt for i in facts.images) == 1
        assert sum(not i.has_size for i in facts.images) == 4
        assert facts.next_gen_images() == 1
        assert facts.insecure_resources == ["http://ghumr.in/img/insecure.png"]
        nav = [link.url for link in facts.links if link.in_nav]
        assert nav == [f"{SITE}/collections/sarees", f"{SITE}/about"]
        assert all(not link.url.startswith("mailto") for link in facts.links)

    def test_a_page_without_tags_reports_them_absent(self) -> None:
        facts = parse_page("<html><body><svg><title>icon</title></svg></body></html>", SITE)
        assert facts.title is None and facts.description is None and facts.canonical is None
        assert facts.viewport is None and facts.jsonld_types == []

    def test_next_js_images_count_as_optimised(self) -> None:
        facts = parse_page('<img src="/_next/image?url=%2Fa.jpg&w=640" alt="a">', SITE)
        assert facts.optimised_images() == 1


class TestAudit:
    def test_measures_pages_and_lists_findings_with_evidence(self) -> None:
        http, clock = FakeHttp(site_routes()), FakeTime()
        audit = auditor(http, clock).audit(SITE, 5)
        summary = audit["summary"]
        assert isinstance(summary, dict)
        assert summary["robots_txt"] is True and summary["sitemap_xml"] is True
        assert summary["sitemap_urls"] == 2
        pages = audit["pages"]
        assert isinstance(pages, list)
        kinds = [p["kind"] for p in pages]
        assert kinds[0] == "home" and "product" in kinds and "category" in kinds
        home = pages[0]
        assert home["redirects"] == [f"{SITE}/"] and home["status"] == 200
        findings = audit["findings"]
        assert isinstance(findings, list)
        text = json.dumps(findings)
        assert "/products/red-anarkali" in text and "no meta description" in text
        assert "JSON-LD types: none" in text
        broken = [f for f in findings if f["area"] == "links"]
        assert broken and broken[0]["evidence"] == "/old-page answers HTTP 404"
        assert broken[0]["page"] == "/"
        heavy = next(f for f in findings if "Compress" in f["recommendation"])
        assert (
            "/img/big1.jpg 400 KB" in heavy["evidence"] and "big3.jpg 400 KB" in heavy["evidence"]
        )
        priorities = [f["priority"] for f in findings]
        assert priorities == sorted(priorities)
        for row in findings:
            assert set(row) == {
                "area", "page", "evidence", "recommendation", "benefit", "risk", "effort",
                "priority",
            }  # fmt: skip

    def test_polite_read_only_and_same_host(self) -> None:
        http, clock = FakeHttp(site_routes()), FakeTime()
        audit = auditor(http, clock).audit(SITE, 5)
        assert {m for m, _ in http.calls} <= {"GET", "HEAD"}
        assert {urlsplit(url).hostname for _, url in http.calls} == {"ghumr.in"}
        assert not any("/private/" in url or url.endswith("/cart") for _, url in http.calls)
        assert f"{SITE}/private/x" in audit["summary"]["skipped_by_robots"]  # type: ignore[index]
        assert len(clock.slept) >= len(http.calls) - 1 - 1  # spaced a second apart
        assert all(s <= 1.0 for s in clock.slept)
        assert len(http.calls) <= 60

    def test_the_request_cap_stops_the_audit_and_says_so(self) -> None:
        http, clock = FakeHttp(site_routes()), FakeTime()
        audit = auditor(http, clock, max_requests=4).audit(SITE, 10)
        assert len(http.calls) == 4
        summary = audit["summary"]
        assert summary["requests_used"] == 4  # type: ignore[index]
        assert any("request cap" in n for n in summary["notes"])  # type: ignore[index]

    def test_an_unreachable_homepage_fails_with_the_reason(self) -> None:
        routes = site_routes()
        routes[SITE] = WebError("https://ghumr.in: timed out")
        with pytest.raises(AuditFailed, match="timed out"):
            auditor(FakeHttp(routes), FakeTime()).audit(SITE, 5)

    def test_a_robots_server_error_means_stay_out(self) -> None:
        routes = site_routes()
        routes[f"{SITE}/robots.txt"] = Reply(503, "", {})
        http = FakeHttp(routes)
        with pytest.raises(AuditFailed, match="503"):
            auditor(http, FakeTime()).audit(SITE, 5)
        assert len(http.calls) == 1


class Store:
    def __init__(self) -> None:
        self.saved: dict[str, list[dict[str, object]]] = {}

    def save(self, workspace: str, audit: dict[str, object]) -> Path:
        self.saved.setdefault(workspace, []).append(audit)
        return Path(f"sites/{workspace}/{len(self.saved[workspace])}.json")

    def latest(self, workspace: str, count: int) -> list[tuple[Path, dict[str, object]]]:
        rows = self.saved.get(workspace, [])
        return [(Path(f"{i}.json"), a) for i, a in reversed(list(enumerate(rows)))][:count]


class CannedAuditor:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def audit(self, url: str, pages: int) -> dict[str, object]:
        self.urls.append(url)
        return {
            "summary": {"site": url, "broken_links": 1},
            "pages": [{"url": url, "kind": "home", "status": 200, "ms": 120, "bytes": 2048}],
            "findings": [
                {"area": "seo", "page": "/", "evidence": "no meta description",
                 "recommendation": "Write one", "benefit": "clicks", "risk": "Low.",
                 "effort": "S", "priority": 2}
            ],
        }  # fmt: skip


def tool(project: str = "", member: str = "", works: bool = True) -> tuple[SiteAudit, Store]:
    store = Store()
    return SiteAudit(
        CannedAuditor(), store, lambda: (project, member), lambda m, p: works, lambda: {}
    ), store


class TestSiteTools:
    @pytest.mark.parametrize(
        ("url", "workspace"),
        [
            ("https://ghumr.in", "ghumr"),
            ("ghumr.in", "ghumr"),
            ("https://www.ghumr.in/", "ghumr"),
            ("https://bazaar.ghumr.in", "bazaar"),
            ("https://railzy.in", "railzy"),
        ],
    )
    def test_the_workspace_comes_from_the_host(self, url: str, workspace: str) -> None:
        audit, store = tool()
        result = audit.invoke({"url": url})
        assert result.ok and result.outputs["status"] == "done"
        assert result.outputs["workspace"] == workspace and workspace in store.saved

    def test_output_shape(self) -> None:
        audit, _ = tool(project="ghumr", member="engineer")
        out = audit.invoke({"url": SITE, "pages": "10"}).outputs
        assert set(out) == {"status", "workspace", "saved", "summary", "pages", "findings"}
        assert json.loads(out["summary"])["workspace"] == "ghumr"
        assert "P2 [seo] / | evidence: no meta description" in out["findings"]
        assert out["pages"].splitlines()[1].startswith("home | / | 200 | 120 | 2")

    def test_an_unmapped_host_uses_the_jobs_project(self) -> None:
        audit, store = tool(project="railzy")
        assert audit.invoke({"url": "https://staging.example.com"}).ok
        assert "railzy" in store.saved
        refused = tool()[0].invoke({"url": "https://example.com"})
        assert not refused.ok and refused.outputs["status"] == "failed"

    def test_a_job_never_audits_another_workspaces_site(self) -> None:
        result = tool(project="bazaar")[0].invoke({"url": SITE})
        assert not result.ok and "bazaar" in result.error and result.stage == "scope"

    def test_personal_work_is_never_audited(self) -> None:
        result = tool(project="etu")[0].invoke({"url": "https://example.com"})
        assert not result.ok and "personal" in result.error

    def test_a_member_outside_the_workspace_is_refused(self) -> None:
        result = tool(member="producer", works=False)[0].invoke({"url": SITE})
        assert not result.ok and "producer" in result.error

    def test_a_failed_audit_makes_no_claims(self) -> None:
        class Down:
            def audit(self, url: str, pages: int) -> dict[str, object]:
                raise AuditFailed("homepage not measurable: timed out")

        store = Store()
        result = SiteAudit(Down(), store, lambda: ("", ""), lambda m, p: True).invoke({"url": SITE})
        assert not result.ok and result.outputs == {
            "status": "failed",
            "reason": "homepage not measurable: timed out",
        }
        assert not store.saved

    def test_compare_needs_two_audits(self) -> None:
        store = Store()
        compare_tool = SiteCompare(store, lambda: ("", ""), lambda m, p: True)
        assert (
            compare_tool.invoke({"workspace": "ghumr"})
            .outputs["result"]
            .startswith("nothing to compare yet")
        )
        store.save("ghumr", {"summary": {"avg_response_ms": 900, "broken_links": 2,
                                         "sitemap_xml": False, "heavy_images": None},
                             "broken_links": [{"url": "/a"}, {"url": "/b"}]})  # fmt: skip
        store.save("ghumr", {"summary": {"avg_response_ms": 400, "broken_links": 3,
                                         "sitemap_xml": True, "heavy_images": 2},
                             "broken_links": [{"url": u} for u in ("/a", "/b", "/c")]})  # fmt: skip
        out = compare_tool.invoke({"workspace": "ghumr"}).outputs
        assert "avg_response_ms: 900 -> 400" in out["better"]
        assert "sitemap_xml: False -> True" in out["better"]
        assert "broken_links: 2 -> 3" in out["worse"] and "new broken link /c" in out["worse"]
        assert "heavy_images: ? -> 2" in out["unknown"]

    def test_compare_respects_the_jobs_workspace(self) -> None:
        refused = SiteCompare(Store(), lambda: ("bazaar", ""), lambda m, p: True)
        assert not refused.invoke({"workspace": "ghumr"}).ok
        assert (
            not SiteCompare(Store(), lambda: ("", ""), lambda m, p: True)
            .invoke({"workspace": "etu"})
            .ok
        )

    def test_compare_function_on_identical_audits(self) -> None:
        same: dict[str, object] = {"summary": {"broken_links": 0}}
        better, worse, unchanged, unknown = compare(same, same)
        assert not better and not worse and not unknown and "broken_links" in unchanged


class TestStoreAndTeam:
    def test_audits_are_saved_per_workspace_newest_first(self, tmp_path: Path) -> None:
        moments = iter([datetime(2026, 12, 5, 9, tzinfo=UTC) + timedelta(hours=h) for h in (0, 1)])
        store = FileAuditStore(tmp_path / "sites", now=lambda: next(moments))
        first = store.save("ghumr", {"summary": {"n": 1}})
        second = store.save("ghumr", {"summary": {"n": 2}})
        assert first.parent == tmp_path / "sites" / "ghumr" and first.name.startswith("2026-12-05")
        assert [p for p, _ in store.latest("ghumr", 2)] == [second, first]
        assert store.latest("bazaar", 2) == []

    def test_only_the_cto_and_the_chief_hold_the_site_tools(self) -> None:
        team = {m.key: m for m in roster("Chief")}
        for key in ("engineer", "chief"):
            assert team[key].holds("site.audit") and team[key].holds("site.compare")
        for key in ("qa", "manager", "producer"):
            assert not team[key].holds("site.audit") and not team[key].holds("site.compare")
        assert team["engineer"].holds("marketing.products")
        assert "site.audit" in team["engineer"].brief

    def test_the_site_tools_are_catalogued_read_only(self) -> None:
        registry = build_registry()
        for name in ("site.audit", "site.compare"):
            spec = registry.get(name)
            assert spec is not None and spec.level is Level.OBSERVE and spec.idempotent
        audit = registry.get("site.audit")
        assert audit is not None and audit.inputs == ("url",)
