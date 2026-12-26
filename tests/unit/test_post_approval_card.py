"""The post approval rules: edit voids an approval, IG only is IG only, expiry, owner only,
the schedule's lateness rule, and the brand's own link host.

Nothing here posts anywhere: test mode, dry-run publishers and a temp folder.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from aos.adapters.channel.telegram_channel import TelegramChannel
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.intake.post_commands import PostCommands
from aos.app.marketing.destinations import as_owner
from aos.app.marketing.package import link_for, on_brand, package_changes
from aos.app.marketing.post_card import approved_platforms
from aos.app.marketing.post_schedule import ScheduledPosts
from aos.app.marketing.post_snapshot import PostSnapshots
from aos.app.marketing.qa import ContentQa
from aos.app.marketing.studio import Brand
from aos.app.marketing.tools import studio_tools
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import Channel as Via
from aos.domain.execution.approval import Request
from aos.domain.marketing.asset import Asset, AssetKind
from aos.domain.marketing.qa import QaResult
from aos.ports.media import BrandKit, Product
from tests.unit.test_approvals_api import Approvals
from tests.unit.test_exact_publish_approval import Log
from tests.unit.test_four_workspaces import NOW, studio_with

PUBLISH = "marketing.publish"
PRODUCT = "https://ghumr.in/product/red-anarkali"
BOTH = {("ghumr", "instagram"), ("ghumr", "facebook")}


class Catalogue:
    def product(self, url: str) -> Product:
        return Product(url, "Red Anarkali", price="₹ 1,925")


class Site:
    def text(self, url: str) -> str:
        return "<html>ok</html>"


class QaRows:
    def __init__(self) -> None:
        self.rows: list[QaResult] = []

    def save(self, result: QaResult) -> None:
        self.rows.append(result)

    def latest(self, asset_id: str, content_version: str = "") -> QaResult | None:
        found = [
            r
            for r in self.rows
            if r.asset_id == asset_id
            and (not content_version or r.content_version == content_version)
        ]
        return found[-1] if found else None


def kit(key: str, site: str) -> Brand:
    return Brand(BrandKit(key, key.upper(), site, "#851e20", "#0a4446", "#fff", "#111"), "", "", ())


def world(tmp_path: Path) -> Any:
    studio, dry, _ = studio_with(BOTH, tmp_path)
    studio.brands = {"ghumr": kit("ghumr", "https://ghumr.in")}
    studio.catalogue = Catalogue()  # type: ignore[assignment]
    studio.fetcher = Site()  # type: ignore[assignment]
    image = tmp_path / "ghumr" / "post.jpg"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"a poster")
    studio.assets.save(
        Asset(
            "a1b2c3d4",
            "ghumr",
            AssetKind.IMAGE,
            "ghumr/post.jpg",
            NOW,
            product_url=PRODUCT,
            product_title="Red Anarkali",
            caption="Festive red anarkali, hand finished for the wedding season.",
            link=PRODUCT,
            platforms=("instagram", "facebook"),
            hashtags=("#ghumr",),
        )
    )
    qa = ContentQa(studio, QaRows(), lambda: NOW)  # type: ignore[arg-type]
    tools = {t.name: t for t in studio_tools(studio, lambda: ("", ""))}
    clock = {"now": NOW}
    executor = Executor(
        registry=build_registry(),
        tools=tools,  # type: ignore[arg-type]
        approvals=Approvals(),  # type: ignore[arg-type]
        actions=Log(),
        now=lambda: clock["now"],
    )
    executor.snapshots[PUBLISH] = PostSnapshots(studio)
    executor.gates[PUBLISH] = qa.gate
    sent: list[tuple[str, Any]] = []
    schedule = ScheduledPosts(studio, lambda t, r: sent.append((t, r)), ZoneInfo("Asia/Kolkata"))
    posts = PostCommands(
        executor, studio, qa, schedule, lambda t, r: sent.append((t, r)), lambda: clock["now"]
    )
    return SimpleNamespace(
        studio=studio, dry=dry, qa=qa, executor=executor, posts=posts, sent=sent, clock=clock
    )


def card(w: Any) -> Request:
    asked = w.executor.ask(
        PUBLISH, {"asset_id": "a1b2c3d4", "platforms": "instagram,facebook"}, "a1b2c3d4"
    )
    assert not isinstance(asked, Action), asked.error
    return asked.request  # type: ignore[no-any-return]


def test_an_edit_after_approval_voids_it(tmp_path: Path) -> None:
    w = world(tmp_path)
    request = card(w)
    w.executor.decide(request.id, granted=True, via=Via.TELEGRAM)  # granted on the old version
    caption = w.executor.tools["marketing.caption"]
    assert caption.invoke({"asset_id": "a1b2c3d4", "cta": "Shop Now"}).ok  # a new version
    with as_owner():
        done = w.executor.run(
            PUBLISH,
            {"asset_id": "a1b2c3d4", "platforms": "instagram,facebook"},
            target="a1b2c3d4",
            approval_id=request.id,
        )
    assert isinstance(done, Action) and done.result is Result.REFUSED
    assert "changed after approval" in done.error
    assert not w.dry[("ghumr", "instagram")].sent and not w.dry[("ghumr", "facebook")].sent


def test_a_card_tap_after_an_edit_is_refused(tmp_path: Path) -> None:
    w = world(tmp_path)
    request = card(w)
    w.executor.tools["marketing.caption"].invoke({"asset_id": "a1b2c3d4", "cta": "Shop Now"})
    said = w.posts.handle(f"post {request.id} both", "telegram", str, lambda *_: "")
    assert "void" in said
    assert not w.dry[("ghumr", "instagram")].sent


def test_instagram_only_publishes_instagram_only(tmp_path: Path) -> None:
    w = world(tmp_path)
    request = card(w)
    assert approved_platforms(request) == ("facebook", "instagram")
    said = w.posts.handle(f"post {request.id} ig", "telegram", str, lambda *_: "")
    assert "Approved for Instagram" in said
    assert len(w.dry[("ghumr", "instagram")].sent) == 1
    assert w.dry[("ghumr", "facebook")].sent == []
    rows = w.studio.publishing.for_asset("a1b2c3d4")
    assert [(r.platform, r.mode, r.approval_id) for r in rows] == [
        ("instagram", "test", request.id)
    ]


def test_an_expired_post_approval_is_refused(tmp_path: Path) -> None:
    w = world(tmp_path)
    request = card(w)
    w.clock["now"] = NOW + timedelta(hours=23)
    assert "expired" not in w.executor.approvals.get(request.id).prompt()
    w.clock["now"] = NOW + timedelta(hours=24, minutes=1)
    said = w.posts.handle(f"post {request.id} both", "telegram", str, lambda *_: "")
    assert "expired" in said
    assert not w.dry[("ghumr", "instagram")].sent


def test_qa_failure_never_reaches_the_owner(tmp_path: Path) -> None:
    w = world(tmp_path)
    asset = w.studio.assets.get("a1b2c3d4")
    w.studio.assets.save(asset.with_package(link="https://bazaar.ghumr.in/product/x"))
    asked = w.executor.ask(PUBLISH, {"asset_id": "a1b2c3d4"}, "a1b2c3d4")
    assert isinstance(asked, Action) and asked.result is Result.REFUSED
    assert "QA failed" in asked.error and "not on this brand's site" in asked.error
    assert w.executor.approvals.pending() == []


def test_the_link_host_follows_the_brand() -> None:
    assert on_brand("https://ghumr.in/product/x", "https://ghumr.in")
    assert not on_brand("https://ghumr.in/product/x", "https://bazaar.ghumr.in")
    assert not on_brand("https://bazaar.ghumr.in/product/x", "https://ghumr.in")
    shoes = Product(
        "https://bazaar.ghumr.in/product/a",
        "A",
        category_url="https://bazaar.ghumr.in/category/shoes",
    )
    bags = Product(
        "https://bazaar.ghumr.in/product/b",
        "B",
        category_url="https://bazaar.ghumr.in/category/bags",
    )
    same = Product("https://bazaar.ghumr.in/product/c", "C", category_url=shoes.category_url)
    assert link_for([shoes], "https://bazaar.ghumr.in") == shoes.url
    assert link_for([shoes, same], "https://bazaar.ghumr.in") == shoes.category_url
    assert link_for([shoes, bags], "https://bazaar.ghumr.in") == "https://bazaar.ghumr.in"
    try:
        package_changes({"link": "https://ghumr.in/x"}, "https://bazaar.ghumr.in", NOW)
    except ValueError as refused:
        assert "bazaar.ghumr.in" in str(refused)
    else:
        raise AssertionError("an off-brand link was accepted")


def test_another_telegram_users_tap_is_refused() -> None:
    channel = TelegramChannel("fake-token", "42")
    heard: list[str] = []
    channel._handler = lambda inbound: heard.append(inbound.text)  # type: ignore[assignment,misc]

    def tap(user_id: int, *, bot: bool = False) -> None:
        async def answer(*_: object) -> None:
            return None

        query = SimpleNamespace(
            id="1",
            data="post a1b2c3d4 both",
            message=SimpleNamespace(chat=SimpleNamespace(id=42)),
            from_user=SimpleNamespace(id=user_id, is_bot=bot),
            answer=answer,
        )
        asyncio.run(channel._on_button(SimpleNamespace(callback_query=query), None))  # type: ignore[arg-type]

    tap(99)
    tap(42, bot=True)
    assert heard == []
    tap(42)
    assert heard == ["post a1b2c3d4 both"]


def scheduled(w: Any, hours: float) -> str:
    request = card(w)
    when = (NOW + timedelta(hours=1)).astimezone(w.posts.schedule.zone)
    w.posts.handle(f"post {request.id} at {when:%Y%m%d%H%M}", "telegram", str, lambda *_: "")
    assert w.dry[("ghumr", "instagram")].sent == []  # only recorded, waiting for its time
    w.clock["now"] = NOW + timedelta(hours=1 + hours)
    w.studio.now = lambda: w.clock["now"]
    return request.id


def test_a_schedule_under_two_hours_late_publishes_once(tmp_path: Path) -> None:
    w = world(tmp_path)
    scheduled(w, hours=1.5)
    assert w.posts.schedule.run_due(w.clock["now"]) == 1
    assert len(w.dry[("ghumr", "instagram")].sent) == 1
    assert len(w.dry[("ghumr", "facebook")].sent) == 1
    assert w.posts.schedule.run_due(w.clock["now"]) == 0  # a duplicate trigger does nothing
    assert len(w.dry[("ghumr", "instagram")].sent) == 1


def test_a_schedule_over_two_hours_late_asks_him(tmp_path: Path) -> None:
    w = world(tmp_path)
    scheduled(w, hours=3)
    before = len(w.sent)
    assert w.posts.schedule.run_due(w.clock["now"]) == 0
    assert w.dry[("ghumr", "instagram")].sent == []
    asked = w.sent[before:]
    assert len(asked) == 1 and asked[0][0].startswith("Missed")
    assert any("now" in data for row in asked[0][1] for _, data in row)
    w.posts.schedule.run_due(w.clock["now"])
    assert len(w.sent) == before + 1  # asked once, not every minute


def test_instagram_only_holds_when_the_managers_job_resumes(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.posts.decided = lambda _ref, _granted: True  # a parked job carries on with its own call
    request = card(w)
    w.posts.handle(f"post {request.id} ig", "telegram", str, lambda *_: "")
    with as_owner():  # the manager's original call, both platforms, now approved for IG only
        done = w.executor.run(
            PUBLISH,
            {"asset_id": "a1b2c3d4", "platforms": "instagram,facebook"},
            target="a1b2c3d4",
            approval_id=request.id,
        )
    assert isinstance(done, Action) and done.result is Result.SUCCEEDED, done.error
    assert len(w.dry[("ghumr", "instagram")].sent) == 1
    assert w.dry[("ghumr", "facebook")].sent == []
