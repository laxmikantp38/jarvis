"""Google Merchant Center as a read-only source for Kabir: client, feed summary, report, rules."""

from __future__ import annotations

import json
import urllib.parse
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from aos.adapters.persistence.growth_store import FileGrowthStore
from aos.adapters.system.settings import GrowthSettings
from aos.adapters.web import google_reporting as adapter
from aos.adapters.web.business_api import FixtureBusinessApi
from aos.adapters.web.google_reporting import FixtureGoogleReporting, HttpGoogleReporting
from aos.app.growth import merchant as collect_module
from aos.app.growth.merchant import check_merchant, collect_merchant
from aos.app.growth.service import GrowthService
from aos.domain.growth import budget
from aos.ports.reporting import NotConnected, Refused, ReportingError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "growth"
ZONE = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=ZONE).astimezone(UTC)
END = date(2026, 12, 13)
_PEM = (
    rsa.generate_private_key(public_exponent=65537, key_size=2048)
    .private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    .decode()
)
KEY = json.dumps({"client_email": "kabir@x.iam.gserviceaccount.com", "private_key": _PEM})
TOKEN = (200, b'{"access_token": "tok-123", "expires_in": 3600}')


class Wire:
    """A fake transport: records requests, answers the token call, then `reply(url)`."""

    def __init__(self, reply=lambda url: (200, b"{}")):  # type: ignore[no-untyped-def]
        self.seen: list[tuple[str, str, bytes]] = []
        self.reply = reply

    def __call__(self, request, timeout):  # type: ignore[no-untyped-def]
        self.seen.append((request.get_method(), request.full_url, request.data or b""))
        return TOKEN if "oauth2" in request.full_url else self.reply(request.full_url)

    def merchant(self) -> list[tuple[str, str, bytes]]:
        return [r for r in self.seen if "merchantapi" in r[1]]


def client(wire: Wire, account: str = "5871681161") -> HttpGoogleReporting:
    return HttpGoogleReporting(lambda: KEY, "1", "s", merchant_account=account, transport=wire)


# --- the client: read only ---------------------------------------------------------------------


def test_merchant_calls_are_gets_and_the_one_read_only_search() -> None:
    wire = Wire()
    api = client(wire)
    api.merchant("merchant_account", {})
    api.merchant("merchant_products", {"pageSize": "250", "pageToken": "abc"})
    api.merchant_query("merchant_perf_total", "SELECT clicks FROM product_performance_view", 1)
    calls = wire.merchant()
    assert [m for m, _, _ in calls] == ["GET", "GET", "POST"]
    assert calls[0][1] == "https://merchantapi.googleapis.com/accounts/v1/accounts/5871681161"
    assert calls[1][1].startswith(
        "https://merchantapi.googleapis.com/products/v1/accounts/5871681161/products?"
    )
    assert "pageToken=abc" in calls[1][1] and "pageSize=250" in calls[1][1]
    assert calls[2][1].endswith("/reports/v1/accounts/5871681161/reports:search")
    assert json.loads(calls[2][2])["query"].startswith("SELECT")
    assert {urllib.parse.urlsplit(u).hostname for _, u, _ in calls} == {"merchantapi.googleapis.com"}
    assert adapter.SCOPE_MERCHANT == "https://www.googleapis.com/auth/content"


def test_no_write_call_or_url_exists() -> None:
    """The client offers no insert/update/delete, and the Merchant host cannot be POSTed except to search."""
    public = {n for n in dir(HttpGoogleReporting) if not n.startswith("_")}
    assert public == {"ga4", "search", "merchant", "merchant_query"}
    source = Path(adapter.__file__).read_text(encoding="utf-8")
    for verb in ("PUT", "PATCH", "DELETE", "insert", "delete", "patch"):
        assert f'"{verb}"' not in source
    wire = Wire()
    api = client(wire)
    with pytest.raises(ReportingError, match="read-only"):
        api._send("x", "https://merchantapi.googleapis.com/products/v1/accounts/1/products", b"{}", {})
    with pytest.raises(ReportingError):
        api.merchant("merchant_insert", {})
    with pytest.raises(ReportingError):
        api.merchant_query("anything", "SELECT 1", 1)
    assert wire.merchant() == []  # nothing was sent


def test_only_page_parameters_reach_the_url() -> None:
    wire = Wire()
    client(wire).merchant("merchant_products", {"pageSize": "5", "filter": "x", "pageToken": ""})
    assert wire.merchant()[0][1].endswith("/products?pageSize=5")


def test_not_connected_without_account_or_key_and_errors_hold_no_secret() -> None:
    wire = Wire()
    with pytest.raises(NotConnected):
        client(wire, account="").merchant("merchant_account", {})
    assert wire.seen == []
    bad = Wire(reply=lambda url: (403, b'{"error": "secret-detail"}'))
    with pytest.raises(Refused) as caught:
        client(bad).merchant("merchant_products", {})
    assert "secret-detail" not in str(caught.value) and "tok-123" not in str(caught.value)


def test_a_dropped_get_is_retried_but_a_post_is_not() -> None:
    drops: list[str] = []

    def flaky(request, timeout):  # type: ignore[no-untyped-def]
        if "oauth2" in request.full_url:
            return TOKEN
        drops.append(request.get_method())
        if len(drops) in {1, 2}:
            raise OSError("reset")
        return 200, b"{}"

    api = HttpGoogleReporting(lambda: KEY, "1", "s", merchant_account="5", transport=flaky)
    assert api.merchant("merchant_account", {}) == {}
    assert drops == ["GET", "GET", "GET"]
    drops.clear()
    with pytest.raises(ReportingError, match="could not be reached"):
        api.merchant_query("merchant_perf_total", "SELECT clicks", 1)
    assert drops == ["POST"]


# --- the feed summary --------------------------------------------------------------------------


def test_fixture_feed_counts_issues_and_other_sites() -> None:
    reporting = FixtureGoogleReporting(FIXTURES)
    m = collect_merchant(reporting, 10, END, "ghumr.in")
    assert m.ok and m.products == 6 and m.other_feeds == 1 and m.complete
    ads, free = m.destinations["SHOPPING_ADS"], m.destinations["FREE_LISTINGS"]
    assert (ads.approved, ads.pending, ads.disapproved, ads.not_listed) == (3, 1, 1, 1)
    assert (free.approved, free.pending, free.disapproved) == (4, 1, 1)
    assert m.vs_published == -4
    first = m.issues[0]  # disapproved issues come first
    assert (first.severity, first.count, first.examples) == ("DISAPPROVED", 1, ("c3",))
    mismatch = next(i for i in m.issues if i.code == "availability_updated")
    assert mismatch.count == 3 and mismatch.examples == ("a1", "b2", "f6")
    assert m.mismatch_products == 3 and str(m.mismatch_pct) == "50.0"


def test_without_a_shop_address_every_product_counts() -> None:
    m = collect_merchant(FixtureGoogleReporting(FIXTURES), None, END)
    assert m.products == 7 and m.other_feeds == 0 and m.vs_published is None


class Paged:
    """A reporting stand-in serving `pages` pages of two products each, never ending by itself."""

    def __init__(self, pages: int) -> None:
        self.pages, self.calls = pages, 0

    def merchant(self, name: str, params: dict[str, str]) -> dict[str, Any]:
        if name == "merchant_account":
            return {"accountName": "x"}
        self.calls += 1
        assert params["pageSize"] == str(collect_module.PAGE_SIZE)
        n = self.calls
        reply: dict[str, Any] = {
            "products": [
                {"offerId": f"p{n}-{i}", "productAttributes": {"link": "https://ghumr.in/p"}}
                for i in range(2)
            ]
        }
        if n < self.pages:
            reply["nextPageToken"] = f"t{n}"
        return reply

    def merchant_query(self, name: str, query: str, page_size: int) -> dict[str, Any]:
        raise Refused("no")


def test_paging_follows_tokens_to_the_end() -> None:
    reporting = Paged(3)
    m = collect_merchant(reporting, None, END, "ghumr.in")  # type: ignore[arg-type]
    assert reporting.calls == 3 and m.products == 6 and m.complete


def test_paging_has_a_hard_cap_and_says_the_count_is_partial() -> None:
    reporting = Paged(10_000)
    m = collect_merchant(reporting, None, END, "ghumr.in")  # type: ignore[arg-type]
    assert reporting.calls == collect_module.MAX_PAGES
    assert m.products == collect_module.MAX_PAGES * 2 and m.complete is False
    assert any("page cap" in g for g in m.gaps)
    assert "merchant.mismatch_products" not in m.metrics()  # no whole-feed figure from a partial read


def test_a_failure_on_the_first_page_is_a_clean_not_read() -> None:
    wire = Wire(reply=lambda url: (500, b"{}") if "/products" in url else (200, b"{}"))
    m = collect_merchant(client(wire), None, END)
    assert not m.ok and m.metrics() == {} and any("server error" in g for g in m.gaps)


def test_not_connected_is_reported_as_such() -> None:
    m = collect_merchant(client(Wire(), account=""), None, END)
    assert not m.ok and "not connected" in m.gaps[0]


# --- performance degrades, never invents --------------------------------------------------------


def test_performance_from_fixtures() -> None:
    m = collect_merchant(FixtureGoogleReporting(FIXTURES), 10, END, "ghumr.in")
    perf = m.performance
    assert perf is not None and perf.impressions == 60941 and perf.clicks == 91
    assert str(perf.ctr_pct) == "0.15" and perf.top[0].offer_id == "a1"
    assert str(perf.top[0].ctr_pct) == "0.29" and perf.period == "2026-11-14 to 2026-12-11"


def test_performance_refused_says_not_available_and_keeps_the_feed() -> None:
    def reply(url: str) -> tuple[int, bytes]:
        if "reports:search" in url:
            return 403, b"{}"
        if "/products" in url:
            return 200, b'{"products": []}'
        return 200, b"{}"

    m = collect_merchant(client(Wire(reply)), None, END)
    assert m.ok and m.performance is None and "not available" in m.performance_note
    assert not any(k.startswith("merchant.impressions") for k in m.metrics())


def test_performance_with_no_data_says_so() -> None:
    def reply(url: str) -> tuple[int, bytes]:
        if "reports:search" in url:
            return 200, b'{"results": [{"productPerformanceView": {}}]}'
        return 200, (b'{"products": []}' if "/products" in url else b"{}")

    m = collect_merchant(client(Wire(reply)), None, END)
    assert m.performance is None and "no performance data" in m.performance_note


# --- the report --------------------------------------------------------------------------------


def make(tmp_path: Path, reporting: Any, host: str = "ghumr.in") -> GrowthService:
    return GrowthService(
        api=FixtureBusinessApi(FIXTURES),
        store=FileGrowthStore(tmp_path),
        now=lambda: NOW,
        zone=ZONE,
        tell=lambda _t: None,
        reporting=reporting,
        shop_host=host,
    )


def test_weekly_report_has_a_shopping_section_with_evidence_and_caveats(tmp_path: Path) -> None:
    report = make(tmp_path, FixtureGoogleReporting(FIXTURES)).run("weekly", send=False)
    text, block = report["text"], report["merchant"]
    assert "Google Shopping (Merchant Center feed):" in text
    assert "Products in the feed: 6; the shop says 10 are published (-4 difference)" in text
    assert "Shopping ads: 3 approved, 1 pending, 1 disapproved" in text
    assert "What the data cannot say:" in text and "lags the shop" in text
    assert "not for the shop" in text and "not visits or orders" in text
    assert block["ok"] and block["destinations"][0]["disapproved"] == 1
    assert block["issues"][0]["examples"] == ["c3"]
    assert report["metrics"]["merchant.shopping_ads.disapproved"] == "1"


def test_shopping_recommendations_are_evidenced_free_and_link_the_stale_supplier_fact(
    tmp_path: Path,
) -> None:
    report = make(tmp_path, FixtureGoogleReporting(FIXTURES)).run("weekly", send=False)
    recs = {r["title"][:30]: r for r in report["recommendations"] if r["kind"] == "merchant"}
    assert len(recs) == 2
    for rec in recs.values():
        assert rec["evidence"] and rec["cost"] == "0" and rec["status"] == "proposed"
        assert rec["expected_effect"] and rec["risk"]
        assert all(e["value"] == report["metrics"][e["metric"]] for e in rec["evidence"])
    stale = next(r for r in recs.values() if "availability" in r["title"])
    assert any(e["metric"] == "products.unbuyable_range" for e in stale["evidence"])
    assert "not a proven one" in " ".join(stale["data_gaps"])
    assert "not for Kabir" in stale["action"]
    assert budget.PAID_ADVERTISING_ENABLED is False


def test_daily_report_has_no_shopping_section_and_keeps_open_shopping_proposals(
    tmp_path: Path,
) -> None:
    service = make(tmp_path, FixtureGoogleReporting(FIXTURES))
    service.run("weekly", send=False)
    daily = service.run("daily", send=False)
    assert daily["merchant"] is None and "Google Shopping" not in daily["text"]
    stored = [r for r in service.recommendations() if r.kind.value == "merchant"]
    assert stored and all(r.status.open for r in stored)


def test_merchant_not_connected_report_says_so_and_invents_nothing(tmp_path: Path) -> None:
    report = make(tmp_path, client(Wire(), account="")).run("weekly", send=False)
    assert report["merchant"]["ok"] is False
    assert "Google Shopping: Google Merchant Center is not connected" in report["text"]
    assert not any(k.startswith("merchant.") for k in report["metrics"])
    assert not [r for r in report["recommendations"] if r["kind"] == "merchant"]


def test_a_clean_feed_makes_no_recommendation(tmp_path: Path) -> None:
    class Clean(FixtureGoogleReporting):
        def merchant(self, name: str, params: dict[str, str]) -> dict[str, Any]:
            if name == "merchant_products":
                return {
                    "products": [
                        {
                            "offerId": "ok1",
                            "productStatus": {
                                "destinationStatuses": [
                                    {"reportingContext": "SHOPPING_ADS", "approvedCountries": ["IN"]}
                                ]
                            },
                            "productAttributes": {"link": "https://ghumr.in/p"},
                        }
                    ]
                }
            return super().merchant(name, params)

    report = make(tmp_path, Clean(FIXTURES)).run("weekly", send=False)
    assert not [r for r in report["recommendations"] if r["kind"] == "merchant"]


# --- check-google ------------------------------------------------------------------------------


def test_check_merchant_prints_status_and_count_only() -> None:
    assert check_merchant(FixtureGoogleReporting(FIXTURES)) == ["Merchant Center: OK (7 products)"]
    out = check_merchant(client(Wire(reply=lambda url: (403, b'{"x": "secret-detail"}'))))
    assert out[0].startswith("Merchant Center: failed") and "secret-detail" not in out[0]
    assert "tok-123" not in out[0]
    assert check_merchant(client(Wire(), account=""))[0].startswith(
        "Merchant Center: failed - not connected"
    )


def test_the_account_id_is_a_setting_that_defaults_to_not_connected() -> None:
    assert GrowthSettings().merchant_account_id == ""
