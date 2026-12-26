"""GA4 and Search Console as read-only sources for Kabir: the client, the report, the rules."""

from __future__ import annotations

import base64
import json
import urllib.parse
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from aos.adapters.persistence.growth_store import FileGrowthStore
from aos.adapters.web.business_api import FixtureBusinessApi
from aos.adapters.web.google_reporting import FixtureGoogleReporting, HttpGoogleReporting
from aos.app.growth.service import GrowthService
from aos.app.growth.web import check_google, collect_web
from aos.ports.reporting import NotConnected, RateLimited, Refused, ReportingError, ServerError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "growth"
ZONE = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=ZONE).astimezone(UTC)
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


class Wire:
    """A fake transport that records requests and answers by URL."""

    def __init__(self, ga=(200, b'{"rows": []}'), token=(200, b'{"access_token": "tok-123", "expires_in": 3600}')):
        self.seen: list[tuple[str, str, bytes]] = []
        self.ga, self.token = ga, token

    def __call__(self, request, timeout):  # type: ignore[no-untyped-def]
        self.seen.append((request.get_method(), request.full_url, request.data or b""))
        return self.token if "oauth2" in request.full_url else self.ga


def client(wire: Wire, key: str = KEY, prop: str = "123456", site: str = "sc-domain:ghumr.in"):  # type: ignore[no-untyped-def]
    return HttpGoogleReporting(lambda: key, prop, site, transport=wire)


def test_signs_and_posts_read_only_to_google_only() -> None:
    wire = Wire()
    client(wire).ga4("ga4_channels", {"limit": 1})
    client(wire).search("gsc_queries", {"rowLimit": 1})
    methods = {m for m, _, _ in wire.seen}
    hosts = {urllib.parse.urlsplit(u).hostname for _, u, _ in wire.seen}
    assert methods == {"POST"}
    assert hosts <= {"oauth2.googleapis.com", "analyticsdata.googleapis.com", "www.googleapis.com"}
    assert all(u.startswith("https://") for _, u, _ in wire.seen)
    scopes = set()
    for _, url, data in wire.seen:
        if "oauth2" in url:
            jwt = urllib.parse.parse_qs(data.decode())["assertion"][0]
            claims = jwt.split(".")[1]
            scopes.add(json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))["scope"])
    assert scopes == {
        "https://www.googleapis.com/auth/analytics.readonly",
        "https://www.googleapis.com/auth/webmasters.readonly",
    }
    assert "sc-domain%3Aghumr.in" in " ".join(u for _, u, _ in wire.seen)


def test_token_is_cached_per_scope() -> None:
    wire = Wire()
    api = client(wire)
    api.ga4("ga4_landing", {})
    api.ga4("ga4_events", {})
    assert sum("oauth2" in u for _, u, _ in wire.seen) == 1


@pytest.mark.parametrize(
    ("status", "error"),
    [(401, Refused), (403, Refused), (429, RateLimited), (500, ServerError), (503, ServerError)],
)
def test_each_failure_is_its_own_error_without_secrets(status: int, error: type[Exception]) -> None:
    wire = Wire(ga=(status, b'{"error": "details-with-secret-text"}'))
    with pytest.raises(error) as caught:
        client(wire).ga4("ga4_channels", {})
    assert "details-with-secret-text" not in str(caught.value)
    assert "tok-123" not in str(caught.value) and _PEM[:40] not in str(caught.value)


def test_key_refused_at_sign_in_and_network_down() -> None:
    with pytest.raises(Refused):
        client(Wire(token=(400, b"{}"))).ga4("ga4_channels", {})

    def down(request, timeout):  # type: ignore[no-untyped-def]
        raise OSError("no route")

    with pytest.raises(ReportingError, match="could not be reached"):
        HttpGoogleReporting(lambda: KEY, "1", "s", transport=down).ga4("ga4_channels", {})


def test_missing_key_or_config_is_not_connected() -> None:
    wire = Wire()
    for api, call in (
        (client(wire, key=""), lambda a: a.ga4("ga4_channels", {})),
        (client(wire, key="not json"), lambda a: a.ga4("ga4_channels", {})),
        (client(wire, prop=""), lambda a: a.ga4("ga4_channels", {})),
        (client(wire, site=""), lambda a: a.search("gsc_queries", {})),
    ):
        with pytest.raises(NotConnected):
            call(api)
    assert wire.seen == []  # nothing was sent


def test_unknown_report_refused() -> None:
    with pytest.raises(ReportingError):
        client(Wire()).ga4("anything_else", {})


def test_fixture_report_numbers_and_rules() -> None:
    web = collect_web(FixtureGoogleReporting(FIXTURES), FixtureBusinessApi(FIXTURES), date(2026, 12, 13))
    assert web.sessions == 1210 and web.orders_same_period == 5
    assert web.conversion_pct is not None and web.conversion_thin  # 5 orders < 30
    drops = {s.event: s.drop_pct for s in web.funnel()}
    assert drops["view_item"] is None and web.events["purchase"] == 9
    assert [p.key for p in web.low_ctr_pages()] == [
        "https://ghumr.in/collections/anarkali",
        "https://ghumr.in/collections/kurta-sets",
    ]
    assert {q.key for q in web.opportunity_queries()} == {
        "anarkali set online",
        "cotton kurta set for women",
        "blue anarkali suit",
    }


def test_not_connected_report_names_it_and_invents_nothing(tmp_path: Path) -> None:
    service = GrowthService(
        api=FixtureBusinessApi(FIXTURES),
        store=FileGrowthStore(tmp_path),
        now=lambda: NOW,
        zone=ZONE,
        tell=lambda _t: None,
        reporting=client(Wire(), key=""),
    )
    report = service.run("daily", send=False)
    assert report["web"]["connected"] is False
    assert "not connected" in report["text"].lower()
    assert "web.sessions" not in report["metrics"]


def test_report_with_google_carries_evidence_and_caveats(tmp_path: Path) -> None:
    service = GrowthService(
        api=FixtureBusinessApi(FIXTURES),
        store=FileGrowthStore(tmp_path),
        now=lambda: NOW,
        zone=ZONE,
        tell=lambda _t: None,
        reporting=FixtureGoogleReporting(FIXTURES),
    )
    report = service.run("weekly", send=False)
    assert "estimated" in report["text"] and "never staff or localhost" in report["text"]
    assert report["web"]["conversion"]["thin"] is True
    seo = [r for r in report["recommendations"] if r["kind"] == "seo"]
    assert seo and all(r["evidence"] for r in seo)
    assert all(e["value"] == report["metrics"][e["metric"]] for r in seo for e in r["evidence"])


def test_check_google_prints_only_status_and_counts() -> None:
    lines = check_google(FixtureGoogleReporting(FIXTURES), date(2026, 12, 14))
    assert lines == ["Google Analytics 4: OK (5 rows returned)", "Search Console: OK (5 rows returned)"]
    wire = Wire(ga=(403, b"{}"))
    found = check_google(client(wire), date(2026, 12, 14))
    assert found[0].startswith("Google Analytics 4: failed") and "tok-123" not in "".join(found)
