"""Kabir, the Chief Growth Officer: the Business API client, the report, the decision records,
the budget ledger and the hard paid-advertising switch."""

from __future__ import annotations

import json
import urllib.request
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from aos.adapters.persistence.growth_store import FileGrowthStore
from aos.adapters.system.settings import GrowthSettings, Settings
from aos.adapters.web.business_api import FixtureBusinessApi, HttpBusinessApi
from aos.app.execution.approval_context import running_under
from aos.app.growth.service import GrowthError, GrowthService
from aos.app.growth.tools import SPECS, SPEND, growth_tools
from aos.domain.execution.approval import Request
from aos.domain.execution.permission import Level
from aos.domain.growth import budget
from aos.domain.growth.recommendation import (
    Evidence,
    InvalidRecommendation,
    Kind,
    Recommendation,
    Status,
)
from aos.domain.team.members import roster
from aos.ports.business import NotConfigured, Refused, Unavailable

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "growth"
ZONE = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=ZONE).astimezone(UTC)
KEY = "s3cret-bi-key-value"


def make(tmp_path: Path, api=None, told=None, assign=None, **kw) -> GrowthService:  # type: ignore[no-untyped-def]
    return GrowthService(
        api=api or FixtureBusinessApi(FIXTURES),
        store=FileGrowthStore(tmp_path),
        now=lambda: NOW,
        zone=ZONE,
        tell=(told.append if told is not None else lambda _t: None),
        assign=assign,
        **kw,
    )


def http(status: int, body: bytes = b"{}", key: str = KEY) -> HttpBusinessApi:
    def transport(request: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
        assert request.get_method() == "GET"
        assert request.get_header("X-bi-key") == KEY
        return status, body

    return HttpBusinessApi("https://ghumr.in/api/bi/v1", lambda: key, transport)


# --- who he is --------------------------------------------------------------------------------


def test_kabir_is_a_business_peer_with_growth_and_team_tools() -> None:
    team = {m.key: m for m in roster("Chief", "Kabir")}
    kabir = team["growth"]
    assert (kabir.name, kabir.title) == ("Kabir", "Chief Growth Officer")
    assert kabir.workspaces == ("ghumr",) and kabir.delegates  # he hands work to the team
    assert kabir.holds("growth.spend") and kabir.holds("team.delegate")
    assert not kabir.holds("shell.run") and not kabir.holds("marketing.make_video")
    # he leads the daily run: he sends each finished reel for approval, and proposes the plan
    assert kabir.holds("marketing.publish") and kabir.holds("growth.propose_plan")
    assert roster("Chief", "Someone")[-1].name == "Someone"  # the name is configuration


# --- the Business API client ------------------------------------------------------------------


def test_no_key_and_503_are_clean_not_configured_answers() -> None:
    with pytest.raises(NotConfigured):
        http(200, key="").get("summary")
    with pytest.raises(NotConfigured):
        http(503).get("summary")


def test_refusals_never_echo_the_key() -> None:
    for status, kind in ((401, Refused), (403, Refused), (429, Unavailable), (500, Unavailable)):
        with pytest.raises(kind) as caught:
            http(status).get("summary")
        assert KEY not in str(caught.value)


def test_only_the_six_known_endpoints_are_readable() -> None:
    with pytest.raises(Exception, match="not a Business API endpoint"):
        http(200).get("customers")


def test_a_503_gives_a_data_unavailable_report_and_no_number(tmp_path: Path) -> None:
    told: list[str] = []
    service = make(tmp_path, http(503), told)
    report = service.run("daily")
    assert report["available"] is False and "not configured" in report["reason"]
    assert "Data unavailable" in report["text"] and "Revenue" not in report["text"]
    assert report["recommendations"][0]["kind"] == "data"
    service.run("daily")  # the same news again is not sent twice
    assert len(told) == 1
    assert KEY not in json.dumps(report)


def test_stock_is_a_readable_endpoint_and_is_read_once_per_report(tmp_path: Path) -> None:
    seen: list[str] = []

    class Spy(FixtureBusinessApi):
        def get(self, endpoint, params=None):  # type: ignore[no-untyped-def]
            seen.append(endpoint)
            return super().get(endpoint, params)

    make(tmp_path, Spy(FIXTURES)).run("weekly")
    assert seen.count("stock") == 1


# --- the report on fixtures -------------------------------------------------------------------


def test_the_report_from_fixtures_names_gaps_and_tags_margin(tmp_path: Path) -> None:
    told: list[str] = []
    report = make(tmp_path, told=told).run("weekly")
    text = report["text"]
    assert "Revenue (test orders excluded): Rs 6,372.00" in text
    assert "Visit-to-order conversion: not available" in text
    assert "[estimated]" in text and "Too few orders to judge" in text
    assert report["metrics"]["orders.counted"] == "5"
    assert told and told[0] == text and "Paid advertising: disabled" in text
    # too thin for a price recommendation, but the checkout leak is stated with its evidence
    kinds = {r["kind"] for r in report["recommendations"]}
    assert "checkout" in kinds and "margin" not in kinds
    assert (tmp_path / "reports" / "weekly-latest.json").is_file()


def test_run_if_due_runs_once_a_day_after_the_time(tmp_path: Path) -> None:
    service = make(tmp_path, daily_at=time(8, 30), weekly_day="mon")
    early = datetime(2026, 12, 14, 8, 0, tzinfo=ZONE)
    assert service.run_if_due(early) == []
    late = datetime(2026, 12, 14, 9, 0, tzinfo=ZONE)  # a Monday
    assert service.run_if_due(late) == ["daily", "weekly"]
    assert service.run_if_due(late) == []
    off = make(tmp_path / "x", enabled=False)
    assert off.run_if_due(late) == []


# --- recommendations: evidence, never invented numbers ----------------------------------------


def _rec(**over) -> Recommendation:  # type: ignore[no-untyped-def]
    base = dict(
        id="r1", kind=Kind.CHECKOUT, title="t", action="a", risk="low",
        evidence=(Evidence("funnel.placed_pct", "rate", "35.7%"),),
        expected_effect="more orders", created_at=NOW,
    )  # fmt: skip
    return Recommendation(**{**base, **over})


def test_a_recommendation_needs_evidence_risk_and_no_made_up_number() -> None:
    with pytest.raises(InvalidRecommendation, match="no evidence"):
        _rec(evidence=())
    with pytest.raises(InvalidRecommendation, match="risk"):
        _rec(risk=" ")
    with pytest.raises(InvalidRecommendation, match="not evidence"):
        _rec(expected_effect="orders rise 40%")
    assert _rec(expected_effect="rate stays 35.7%").evidence  # a quoted evidence number is fine
    assert _rec(evidence=(), data_gaps=("no key",)).data_gaps  # a named gap is evidence


def test_recommend_copies_evidence_from_the_report_and_refuses_unknown_metrics(
    tmp_path: Path,
) -> None:
    service = make(tmp_path)
    with pytest.raises(GrowthError, match="no readable report"):
        service.recommend(title="x", action="y", metrics=["orders.counted"], expected_effect="e", risk="r")
    service.run("daily")
    with pytest.raises(GrowthError, match="not in the latest report"):
        service.recommend(title="x", action="y", metrics=["made.up"], expected_effect="e", risk="r")
    rec = service.recommend(
        title="Look at checkout copy", action="read it", metrics=["orders.counted"],
        expected_effect="clearer", risk="low",
    )  # fmt: skip
    assert rec.evidence[0].value == "5"


def test_approving_a_delegated_recommendation_hands_over_a_plan_job_only_then(
    tmp_path: Path,
) -> None:
    jobs: list[tuple] = []

    def assign(member, brief, **kw):  # type: ignore[no-untyped-def]
        jobs.append((member, kw))
        return type("Job", (), {"id": "job1"})()

    api = FixtureBusinessApi(_fixtures_with(tmp_path, _stock(10, 10)))
    service = make(tmp_path / "s", api, assign=assign)
    service.run("daily")
    content = next(r for r in service.recommendations() if r.kind is Kind.CONTENT)
    assert content.delegate_to == "manager" and not jobs  # proposed, nothing assigned
    done = service.decide(content.id, Status.APPROVED)
    assert jobs == [("manager", {"title": content.title[:80], "origin": "growth", "project": "ghumr"})]
    assert done.job_id == "job1"
    with pytest.raises(GrowthError, match="content side|manager or producer"):
        service.propose_delegation(content.id, "engineer")
    service.run("daily")  # a decided recommendation stays decided
    assert next(r for r in service.recommendations() if r.id == content.id).status is Status.APPROVED


# --- the budget and the paid-advertising switch -----------------------------------------------


def test_paid_advertising_is_hard_off_and_not_a_setting() -> None:
    assert budget.PAID_ADVERTISING_ENABLED is False
    assert "paid" not in " ".join(GrowthSettings.model_fields) and "ads" not in " ".join(
        GrowthSettings.model_fields
    )
    assert Settings().growth.monthly_ceiling <= 1000
    with pytest.raises(ValueError):
        GrowthSettings(monthly_ceiling=5000)
    assert budget.category_of("other", "boost my Instagram post") is budget.Category.PAID_ADS


def test_every_spend_is_an_approval_card_and_paid_ads_are_refused_with_one(tmp_path: Path) -> None:
    spec = next(s for s in SPECS if s.name == SPEND)
    assert spec.level is Level.APPROVAL
    service = make(tmp_path)
    ads = {"amount": "100", "purpose": "Instagram ads for the Anarkali", "category": "paid_ads"}
    assert "switched off" in (service.spend_gate(ads) or "")  # refused before any card
    approval = Request(id="ap1", tool=SPEND, level=Level.APPROVAL, action="a", target="t",
                       consequences="c", requested_at=NOW, fingerprint="f")  # fmt: skip
    tool = growth_tools(service)[SPEND]
    with running_under(approval):  # even approved, it is refused again at run time
        result = tool.invoke(ads)
    assert not result.ok and "switched off" in result.error
    assert service.budget().entries == ()


def test_ceiling_and_ledger_only_record_under_an_approval(tmp_path: Path) -> None:
    service = make(tmp_path)
    ok = {"amount": "600", "purpose": "a font licence", "category": "tools"}
    assert service.spend_gate(ok) is None
    with pytest.raises(GrowthError, match="approval"):
        service.record_spend(ok, "")
    service.record_spend(ok, "ap1")
    over = {"amount": "500", "purpose": "stock photos", "category": "content"}
    assert "over what is left" in (service.spend_gate(over) or "")
    assert service.budget_status(NOW)["remaining"] == "400.00"
    assert service.spend_gate({"amount": "x", "purpose": "p"})  # not a number: refused in words
    lowered = make(tmp_path / "low", ceiling=Decimal(100))
    assert "over what is left" in (lowered.spend_gate(ok) or "")
    raised = make(tmp_path / "hi", ceiling=Decimal(5000))
    assert raised.budget().cap == Decimal(1000)  # the cap is hard


# --- stock: the freshness rule ----------------------------------------------------------------


def _fixtures_with(
    tmp_path: Path, stock: dict | None, products: str = "products.json"  # type: ignore[type-arg]
) -> Path:
    folder = tmp_path / "fx"
    folder.mkdir()
    for f in FIXTURES.glob("*.json"):
        if f.name not in {"stock.json", "products_with_freshness.json"}:
            (folder / f.name).write_bytes(f.read_bytes())
    (folder / "products.json").write_bytes((FIXTURES / products).read_bytes())
    if stock is not None:
        (folder / "stock.json").write_text(json.dumps(stock), encoding="utf-8")
    return folder


def _stock(low: int, high: int, total: int = 10) -> dict:  # type: ignore[type-arg]
    return {"ok": True, "data": {"published": {"total": total, "on_sale": high,
                                               "sellable_min": low, "sellable_max": high}}}


def test_the_report_states_the_unbuyable_share_as_a_range_with_the_raw_line_labelled(
    tmp_path: Path,
) -> None:
    report = make(tmp_path / "s").run("weekly")
    text = report["text"]
    assert "between 60.0% and 70.0% of published products because supplier data is stale" in text
    assert "By supplier stock count, before the freshness rule: 50.0% have nothing in stock" in text
    assert report["metrics"]["products.unbuyable_range"] == "between 60.0% and 70.0%"
    assert "Published products with nothing in stock" not in text


def test_a_range_with_equal_ends_is_one_number() -> None:
    from aos.domain.growth.snapshot import StockRange

    assert StockRange(1292, 1186, 370, 370).unavailable_range() == (Decimal("71.4"), Decimal("71.4"))


def test_the_catalogue_recommendation_rests_on_the_range_not_raw_stock(tmp_path: Path) -> None:
    report = make(tmp_path / "s").run("weekly")
    rec = next(r for r in report["recommendations"] if r["kind"] == "catalogue")
    labels = " ".join(e["label"] for e in rec["evidence"])
    assert "cannot be bought" in labels and "nothing in stock" not in labels
    values = [e["value"] for e in rec["evidence"]]
    assert "between 60.0% and 70.0%" in values


def test_products_are_not_picked_when_buyability_is_unknown(tmp_path: Path) -> None:
    report = make(tmp_path / "s").run("weekly")
    assert not [r for r in report["recommendations"] if r["kind"] == "content"]
    cautions = " ".join(report["cautions"])
    assert "Cannot pick products to feature yet" in cautions
    assert "sellable_variants_min" in cautions and "oldest_mapping_synced_at" in cautions


def test_products_are_picked_only_when_stock_proves_all_are_buyable(tmp_path: Path) -> None:
    api = FixtureBusinessApi(_fixtures_with(tmp_path, _stock(10, 10)))
    report = make(tmp_path / "s", api).run("weekly")
    assert [r for r in report["recommendations"] if r["kind"] == "content"]
    assert "Cannot pick products" not in " ".join(report["cautions"])


def test_an_unreadable_stock_is_a_gap_and_nothing_is_recommended_from_raw_counts(
    tmp_path: Path,
) -> None:
    api = FixtureBusinessApi(_fixtures_with(tmp_path, None))
    report = make(tmp_path / "s", api).run("weekly")
    assert any("stock" in g for g in report["gaps"])
    assert "not available (the stock counts could not be read)" in report["text"]
    kinds = {r["kind"] for r in report["recommendations"]}
    assert "catalogue" not in kinds and "content" not in kinds
    assert "no catalogue recommendation is made from raw stock" in " ".join(report["cautions"])


# --- per-product freshness from /products ------------------------------------------------------


def _fresh_report(tmp_path: Path) -> dict:  # type: ignore[type-arg]
    api = FixtureBusinessApi(_fixtures_with(tmp_path, _stock(3, 4), "products_with_freshness.json"))
    return make(tmp_path / "s", api).run("weekly")


def test_only_certainly_buyable_products_are_ranked(tmp_path: Path) -> None:
    report = _fresh_report(tmp_path)
    rec = next(r for r in report["recommendations"] if r["kind"] == "content")
    picked = [e["metric"] for e in rec["evidence"] if e["metric"].startswith("product:")]
    # item-8 earns Rs 500 but only has a variant inside the 7 day window, so it is not picked
    assert picked == ["product:item-5"]
    assert "Cannot pick products" not in " ".join(report["cautions"])


def test_the_excluded_count_is_evidence_and_explained(tmp_path: Path) -> None:
    report = _fresh_report(tmp_path)
    rec = next(r for r in report["recommendations"] if r["kind"] == "content")
    left_out = next(e for e in rec["evidence"] if e["metric"] == "products.excluded_not_certain")
    assert left_out["value"] == "1 of 2"
    why = " ".join(report["cautions"])
    assert "1 in-stock, unsold products were left out" in why and "1 only inside the 7 day" in why


def test_absent_freshness_fields_degrade_to_the_caution_and_no_recommendation(
    tmp_path: Path,
) -> None:
    report = make(tmp_path / "s").run("weekly")  # products.json has none of the three fields
    assert not [r for r in report["recommendations"] if r["kind"] == "content"]
    cautions = " ".join(report["cautions"])
    assert "Cannot pick products to feature yet" in cautions
    assert "sellable_variants_min" in cautions and "oldest_mapping_synced_at" in cautions
