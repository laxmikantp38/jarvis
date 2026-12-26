"""The publishing safety rules (Phase A): a post goes out once, a retry touches only what
failed, test mode never reaches Meta, and a publish where nothing went out says so.

Nothing here posts anywhere: test publishers, a temp folder, and SQLite migrated by alembic.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.publication_repository import SqlitePublicationRepository
from aos.adapters.social import meta_graph
from aos.adapters.system.settings import BrandSettings
from aos.app.marketing.destinations import as_owner
from aos.app.marketing.tools import studio_tools
from aos.domain.marketing.asset import Asset, AssetKind
from aos.domain.marketing.publication import PublicationStatus
from aos.entrypoints.service import team_wiring
from aos.ports.media import Insight, Published
from tests.unit.test_four_workspaces import NOW, studio_with

ROOT = Path(__file__).resolve().parents[2]
BOTH = {("ghumr", "instagram"), ("ghumr", "facebook")}


@pytest.fixture
def sessions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker[Session]]:
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    yield session_factory(create_sqlite_engine(database))


def ready(tmp_path: Path, sessions: sessionmaker[Session] | None = None) -> Any:
    studio, dry, _ = studio_with(BOTH, tmp_path)
    if sessions is not None:
        studio.publications = SqlitePublicationRepository(sessions)
    media = tmp_path / "ghumr" / "post.jpg"
    media.parent.mkdir(parents=True, exist_ok=True)
    media.write_bytes(b"poster")
    studio.assets.save(
        Asset("post", "ghumr", AssetKind.IMAGE, "ghumr/post.jpg", NOW, caption="Red anarkali")
    )
    return studio, dry


def publish(studio: Any, platforms: list[str]) -> Any:
    with as_owner():
        return studio.publishing.publish("post", platforms, "appr1", member="owner")


def test_a_published_post_is_never_sent_again(
    tmp_path: Path, sessions: sessionmaker[Session]
) -> None:
    studio, dry = ready(tmp_path, sessions)
    first = publish(studio, ["instagram"])
    again = publish(studio, ["instagram"])
    assert [r.state for r in first] == ["published"]
    assert [r.state for r in again] == ["already published"]
    assert len(dry[("ghumr", "instagram")].sent) == 1
    (row,) = studio.publications.for_asset("post")
    assert row.status is PublicationStatus.PUBLISHED
    assert (row.mode, row.approval_id, row.attempts) == ("test", "appr1", 1)
    assert row.url.startswith("test://")


def test_a_partial_failure_retries_only_the_failed_platform(
    tmp_path: Path, sessions: sessionmaker[Session]
) -> None:
    studio, dry = ready(tmp_path, sessions)
    dry[("ghumr", "facebook")].fail_with = "simulated outage"
    first = {r.platform: r for r in publish(studio, ["instagram", "facebook"])}
    assert first["instagram"].ok and not first["facebook"].ok
    assert "simulated outage" in first["facebook"].error

    dry[("ghumr", "facebook")].fail_with = ""
    retry = {r.platform: r for r in publish(studio, ["instagram", "facebook"])}
    assert retry["instagram"].state == "already published"
    assert retry["facebook"].state == "published"
    assert len(dry[("ghumr", "instagram")].sent) == 1
    assert len(dry[("ghumr", "facebook")].sent) == 1
    rows = {r.platform: r for r in studio.publications.for_asset("post")}
    assert rows["facebook"].attempts == 2


class LivePublisher:
    """Stands for a real Meta account: any call fails the test."""

    platform = "instagram"

    def publish_image(self, path: Path, caption: str) -> Published:
        raise AssertionError("test mode called a live account")

    def publish_video(self, path: Path, caption: str, title: str = "") -> Published:
        raise AssertionError("test mode called a live account")

    def insights(self, post_id: str) -> Insight:
        raise AssertionError("test mode called a live account")


def test_test_mode_never_calls_a_live_account(tmp_path: Path) -> None:
    studio, _ = ready(tmp_path)
    studio.publishers[("ghumr", "instagram")] = LivePublisher()
    (result,) = publish(studio, ["instagram"])
    assert not result.ok
    assert "test mode" in result.error


def test_test_mode_builds_no_meta_publisher_and_sends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[object] = []
    monkeypatch.setattr(meta_graph, "send", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(team_wiring, "secret", lambda name: "token" if "meta" in name else "")
    brand = BrandSettings(
        key="ghumr", name="GHUMR", site="https://ghumr.in",
        facebook_page_id="1", instagram_user_id="2",
    )  # fmt: skip
    assert brand.publish_mode == "test"
    publishers = team_wiring._publishers([brand])
    assert all(getattr(p, "is_test", False) for p in publishers.values())
    studio, _ = ready(tmp_path)
    studio.publishers = publishers
    results = publish(studio, ["instagram", "facebook"])
    assert all(r.ok and r.mode == "test" for r in results)
    assert all(r.line().startswith("TEST ") for r in results)
    assert calls == []


def test_the_tool_fails_when_nothing_was_published(tmp_path: Path) -> None:
    studio, dry = ready(tmp_path)
    for publisher in dry.values():
        publisher.fail_with = "refused"
    tool = {t.name: t for t in studio_tools(studio, lambda: ("", ""))}["marketing.publish"]
    with as_owner():
        outcome = tool.invoke({"asset_id": "post", "platforms": "instagram,facebook"})
    assert outcome.ok is False
    assert "nothing was published" in outcome.error
    assert len(outcome.not_landed) == 2
