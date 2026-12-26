"""Reshuffle: another song while the job still waits for the tap; never a publish."""

from __future__ import annotations

from pathlib import Path

import pytest

from aos.domain.execution.approval import Outcome
from tests.unit.chiku_support import World, job, make_world


@pytest.fixture
def world(tmp_path: Path) -> World:
    made = make_world(tmp_path)
    made.tracks(*(f"misc/song-{i}.mp3" for i in range(6)))
    return made


def waiting(world: World) -> tuple[Path, str]:
    folder = world.drop(job(music={"mode": "local_mp3_random", "type": "zzz"}))
    world.inbox().run_once()
    return folder, world.result(folder)["music"]["track"]


def test_a_reshuffle_picks_another_track_makes_a_new_final_and_a_new_card(world: World) -> None:
    folder, first = waiting(world)
    old = world.result(folder)
    before = (folder / "reel-final.mp4").read_bytes()
    done = world.inbox().reshuffle("ghumr-test-1")
    assert done.ok and done.chosen != first and done.approval_id != old["approval_id"]
    assert (folder / "reel-final.mp4").read_bytes() != before
    assert (folder / "reel-muted.mp4").read_bytes() == b"fake-mp4"
    result = world.result(folder)
    assert result["status"] == "awaiting_approval" and result["version"] == 2
    assert result["music"]["track"] == done.chosen
    assert result["approval_id"] == done.approval_id and result["asset_id"] != old["asset_id"]
    assert len(world.notified) == 2  # the old card, and exactly one new one


def test_the_old_approval_is_refused_and_its_asset_can_never_publish(world: World) -> None:
    folder, _ = waiting(world)
    old = world.result(folder)
    world.inbox().reshuffle("ghumr-test-1")
    request = world.executor.approvals.get(old["approval_id"])
    assert request is not None and request.outcome is Outcome.REFUSED
    assert world.studio.assets.by_id[old["asset_id"]].status.value == "rejected"
    assert world.studio.publishing.calls == []  # a reshuffle never publishes


def test_repeated_reshuffles_never_repeat_a_pick_and_then_say_so(world: World) -> None:
    folder, first = waiting(world)
    seen = {first}
    for _ in range(5):
        done = world.inbox().reshuffle("ghumr-test-1")
        assert done.ok and done.chosen not in seen
        seen.add(done.chosen)
    last = world.inbox().reshuffle("ghumr-test-1")
    assert not last.ok and "no other one" in last.message
    assert world.result(folder)["music"]["track"] == done.chosen  # unchanged by the refusal
    assert world.stored(folder)["studio"]["music"]["track_path"] == done.chosen


def test_a_restart_after_a_reshuffle_keeps_the_new_version_and_sends_no_card(world: World) -> None:
    folder, _ = waiting(world)
    done = world.inbox().reshuffle("ghumr-test-1")
    cards = len(world.notified)
    world.restart().run_once()
    world.restart().run_once()
    assert len(world.notified) == cards
    assert world.result(folder)["music"]["track"] == done.chosen
    assert len(world.mixes) == 2


@pytest.mark.parametrize("how", ["approved", "rejected"])
def test_it_is_refused_once_the_owner_has_decided(world: World, how: str) -> None:
    folder, first = waiting(world)
    world.decide(folder, granted=how == "approved")
    world.inbox().run_once()
    done = world.inbox().reshuffle("ghumr-test-1")
    assert not done.ok and "awaiting approval" in done.message
    assert world.result(folder)["music"]["track"] == first
    assert len(world.mixes) == 1


def test_it_is_refused_after_publish_and_for_exact_music_and_unknown_jobs(world: World) -> None:
    folder, _ = waiting(world)
    world.studio.mode = "live"
    world.decide(folder, granted=True, live_urls={"instagram": "u|1", "facebook": "u|2",
                                                  "youtube": "u|3"})
    world.inbox().run_once()
    assert not world.inbox().reshuffle("ghumr-test-1").ok
    world.tracks("Exact Song.mp3")
    exact = world.drop(job(job_id="ghumr-exact-1",
                           music={"mode": "local_mp3", "track": "Exact Song"}))
    world.inbox().run_once()
    refused = world.inbox().reshuffle("ghumr-exact-1")
    assert not refused.ok and "exact track" in refused.message
    assert not world.inbox().reshuffle("nope-nope").ok
    assert not world.inbox().reshuffle("../etc").ok and exact.is_dir()


def test_a_failed_mix_changes_nothing(world: World) -> None:
    folder, first = waiting(world)
    before = (folder / "reel-final.mp4").read_bytes()
    world.loudness[0] = -90.0  # the new mix would be silent
    done = world.inbox().reshuffle("ghumr-test-1")
    assert not done.ok and "silent" in done.message
    assert (folder / "reel-final.mp4").read_bytes() == before
    assert world.stored(folder)["studio"]["music"]["track_path"] == first
    assert world.result(folder)["status"] == "awaiting_approval"
    world.restart().run_once()
    assert len(world.notified) == 1
