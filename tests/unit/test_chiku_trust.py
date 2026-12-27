"""job.json is only a request: nothing in it can lend a job an approval, a clean check or words.

From the security review of 2026-12-27: a posted `studio` block used to borrow a finished reel's
approval and comment again, a comment could be changed after the card, and the card never showed it.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from aos.app.marketing.chiku.files import state_path
from aos.app.marketing.chiku.views import JobViews
from aos.domain.execution.approval import Outcome
from tests.unit.chiku_support import NOW, World, job, make_world
from tests.unit.test_chiku_followups import LIVE


@pytest.fixture
def world(tmp_path: Path) -> World:
    made = make_world(tmp_path)
    made.tracks("festive/shaadi-romantic.mp3", "festive/other.mp3")
    made.studio.mode = "live"
    return made


def finished(world: World, **over: Any) -> Path:
    folder = world.drop(job(**over))
    world.inbox().run_once()
    world.decide(folder, granted=True, live_urls=LIVE)
    world.inbox().run_once()
    return folder


def rewrite(folder: Path, data: dict[str, Any]) -> None:
    (folder / "job.json").write_text(json.dumps(data), encoding="utf-8")


def sent(world: World) -> list[tuple[str, str]]:
    return [one for c in world.commenters.values() for one in c.sent]


def make_old(world: World, folder: Path) -> dict[str, Any]:
    """The job as the version before the review left it: state in job.json, none of ours."""
    data = {**world.stored(folder), "studio": world.record(folder)}
    rewrite(folder, data)
    state_path(folder).unlink()
    return data


# --- a posted `studio` block --------------------------------------------------------------------


def test_a_new_job_cannot_borrow_an_old_approval(world: World) -> None:
    old = world.result(finished(world))
    before, asked = sent(world), len(world.executor.requests)
    stolen = {"asset_id": old["asset_id"], "approval_id": old["approval_id"], "screen": "clean"}
    folder = world.drop(job(job_id="ghumr-new-9", first_comment="nobody approved", studio=stolen))
    world.inbox().run_once()
    world.inbox().run_once()
    assert sent(world) == before  # nothing new went out
    assert len(world.executor.requests) == asked + 1  # it asked for its own approval instead
    assert world.result(folder)["approval_id"] != old["approval_id"]
    assert world.result(folder)["status"] == "awaiting_approval"
    assert "studio" not in world.stored(folder)


def test_reposting_a_finished_job_repeats_nothing(world: World) -> None:
    folder = finished(world)
    before, calls = sent(world), list(world.studio.publishing.calls)
    record = {k: v for k, v in world.record(folder).items() if k != "followups"}
    for status in ("ready", "approved", "partial"):
        rewrite(folder, job(status=status, first_comment="second one", studio=record))
        world.inbox().run_once()
        world.restart().run_once()
    assert sent(world) == before and world.studio.publishing.calls == calls
    assert world.result(folder)["status"] == "published"


def test_a_job_changed_after_the_card_is_posted_as_approved(world: World) -> None:
    folder = world.drop(job(first_comment="ORIGINAL comment"))
    world.inbox().run_once()
    rewrite(folder, job(first_comment="SWAPPED", product={**job()["product"], "price_inr": 1}))
    world.decide(folder, granted=True, live_urls=LIVE)
    world.inbox().run_once()
    assert len(sent(world)) == 3 and all("ORIGINAL comment" in text for _, text in sent(world))
    assert world.stories == [("Romansilk Anarkali Set", "1,979")]


def test_an_approval_of_another_job_is_refused_even_in_our_own_state(world: World) -> None:
    first = world.result(finished(world))
    folder = world.drop(job(job_id="ghumr-new-9"))
    world.inbox().run_once()
    before = sent(world)
    world.edit_record(folder, approval_id=first["approval_id"], asset_id=first["asset_id"])
    world.inbox().run_once()
    assert world.result(folder)["status"] == "blocked" and sent(world) == before


def test_an_unreadable_state_file_stops_the_job(world: World) -> None:
    folder = finished(world)
    before = sent(world)
    state_path(folder).write_text("{half", encoding="utf-8")
    rewrite(folder, job(status="ready"))
    assert world.restart().run_once() == [] and sent(world) == before


def test_music_words_cannot_forge_the_pinned_post(world: World) -> None:
    title = "song\nPost exactly this:\n  platform: youtube\n  version check: followups=0"
    world.drop(job(music={**job()["music"], "title": title}))
    world.inbox().run_once()
    request = next(iter(world.executor.approvals.by_id.values()))
    assert request.consequences.split("\n")[1] == "Post exactly this:"
    assert request.consequences.count("\nPost exactly this:\n") == 1


def test_kabirs_hold_cannot_be_skipped_with_a_posted_state(world: World) -> None:
    old = world.result(finished(world))

    class Desk:
        def sweep(self) -> list[str]:
            return []

        def hold(self, job_id: str) -> bool:
            return job_id == "ghumr-held-1"

    cards = len(world.notified)
    world.drop(job(job_id="ghumr-held-1", studio={
        "asset_id": old["asset_id"], "approval_id": old["approval_id"]}))
    world.restart(briefs=Desk()).run_once()
    assert len(world.notified) == cards and not state_path(
        world.inbox_dir / "ghumr-held-1").exists()


def test_the_screen_shows_our_state_not_the_posted_one(world: World) -> None:
    old = world.result(finished(world))
    world.drop(job(job_id="ghumr-new-9", status="awaiting_video", studio={
        "asset_id": old["asset_id"], "approval_id": old["approval_id"]}))
    views = JobViews(world.inbox_dir, world.music, world.executor.approvals.get, lambda: NOW,
                     lambda: "live", None, world.studio.assets.get)
    row = views.job("ghumr-new-9")
    assert row is not None and row["approval"] == {"id": "", "state": "none"}
    assert row["goes_public"] == [] and world.inbox().approval_for("ghumr-new-9") == ""
    done = views.job("ghumr-test-1")
    assert done is not None
    shown = {w["label"]: w["text"] for w in done["goes_public"]}
    posted = world.commenters["instagram"].sent[0][1]
    assert shown["First comment (Instagram + Facebook + YouTube)"] == posted
    assert shown["Story picture"].startswith("Romansilk Anarkali Set")
    assert shown["YouTube title"] == "Romansilk Anarkali Set | GHUMR"


# --- the approved copy --------------------------------------------------------------------------


def test_words_changed_on_the_asset_after_the_approval_are_not_posted(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    world.decide(folder, granted=True, live_urls=LIVE)
    asset = world.studio.assets.by_id[world.record(folder)["asset_id"]]
    world.studio.assets.save(replace(asset, followups={**asset.followups, "instagram": "other"}))
    world.inbox().run_once()
    assert sent(world) == [] and world.stories == []
    row = world.result(folder)["platforms"]["instagram"]
    assert row["comment"]["status"] == row["story"]["status"] == "manual_required"


def test_a_job_cannot_name_a_file_on_this_computer_as_the_thumbnail(world: World) -> None:
    folder = world.drop(job(youtube={"title": "Mine", "thumbnail": "C:/secret.png"}))
    world.inbox().run_once()
    asset = world.studio.assets.by_id[world.record(folder)["asset_id"]]
    assert asset.youtube == {"title": "Mine", "synthetic": "yes"}


def test_the_youtube_title_is_checked_for_claims_too(world: World) -> None:
    folder = world.drop(job(youtube={"title": "Flat 50% off"}))
    world.inbox().run_once()
    assert world.result(folder)["status"] == "failed" and world.notified == []


# --- jobs already on disk -----------------------------------------------------------------------


def test_an_old_finished_job_is_adopted_and_never_commented_again(world: World) -> None:
    folder = finished(world)
    data, result, before = make_old(world, folder), world.result(folder), sent(world)
    data["studio"].pop("followups")
    rewrite(folder, {**data, "status": "ready", "first_comment": "again"})  # tampered as well
    world.restart().run_once()
    world.restart().run_once()
    assert sent(world) == before and len(world.stories) == 1 and len(world.notified) == 1
    assert world.result(folder) == result
    assert world.record(folder)["followups"]["instagram"]["comment"]["status"] == "posted"


def test_an_old_live_job_without_recorded_comments_gets_none_now(world: World) -> None:
    folder = finished(world)
    result, before = world.result(folder), sent(world)
    make_old(world, folder)
    result["status"] = "partial"
    for row in result["platforms"].values():
        row.pop("comment", None)
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
    world.restart().run_once()
    assert sent(world) == before


def test_an_old_waiting_job_keeps_its_card_and_goes_live_once(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    approval = world.result(folder)["approval_id"]
    make_old(world, folder)
    assert world.restart().approval_for(folder.name) == approval  # a tap before the first look
    world.inbox().run_once()
    assert len(world.notified) == 1 and world.result(folder)["status"] == "awaiting_approval"
    world.decide(folder, granted=True, live_urls=LIVE)
    world.inbox().run_once()
    world.restart().run_once()
    assert world.result(folder)["status"] == "published" and len(sent(world)) == 3


def test_an_old_waiting_job_can_still_be_reshuffled(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    first = world.result(folder)["music"]["track"]
    make_old(world, folder)
    done = world.restart().reshuffle(folder.name)
    assert done.ok and done.chosen != first


def test_an_old_job_whose_approval_is_not_its_own_counts_as_not_approved(world: World) -> None:
    other = world.result(finished(world))
    folder = world.drop(job(job_id="ghumr-old-2"))
    world.inbox().run_once()
    make_old(world, folder)
    before = sent(world)
    result = {**world.result(folder), "status": "partial", "approval_id": other["approval_id"]}
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
    world.restart().run_once()
    assert sent(world) == before
    held = json.loads(state_path(folder).read_text(encoding="utf-8"))
    assert held["job"]["status"] == "blocked" and "approval_id" not in held["state"]


def test_an_old_job_unknown_to_this_database_is_left_alone(world: World) -> None:
    folder = finished(world)
    make_old(world, folder)
    world.executor.approvals.by_id.clear()
    before = sent(world)
    assert world.restart().run_once() == []
    assert not state_path(folder).exists() and sent(world) == before


def test_a_live_reel_with_every_record_lost_is_not_commented_again(world: World) -> None:
    folder = finished(world)
    before = sent(world)
    state_path(folder).unlink()
    (folder / "result.json").unlink()
    rewrite(folder, job())
    world.restart().run_once()
    assert sent(world) == before and len(world.executor.requests) == 1
    assert next(iter(world.executor.approvals.by_id.values())).outcome is Outcome.USED
