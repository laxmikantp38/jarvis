"""Chiku bridge inbox: blocked honestly, music chosen and mixed, ONE card, test mode stops there."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import pytest

from aos.app.intake.post_commands import PostCommands, is_post_command
from tests.unit.chiku_support import NOW, World, job, make_world


@pytest.fixture
def world(tmp_path: Path) -> World:
    made = make_world(tmp_path)
    made.tracks("festive/shaadi-romantic.mp3", "pop/other-song.mp3")
    return made


def test_ready_job_gets_music_a_final_reel_and_one_card(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    result = world.result(folder)
    assert result["status"] == "awaiting_approval"
    assert result["mode"] == "test"
    assert result["music"]["track"] == "festive/shaadi-romantic.mp3"
    assert result["music"]["reason"].startswith("matched subfolder")
    assert result["music"]["candidates"] == 2
    assert (folder / "reel-final.mp4").is_file()
    assert (folder / "reel-muted.mp4").read_bytes() == b"fake-mp4"  # never touched
    assert result["approval_id"] and result["asset_id"]
    assert len(world.notified) == 1
    assert "shaadi-romantic" in world.notified[0][0]
    assert world.stored(folder)["status"] == "awaiting_approval"


def test_a_restart_makes_no_second_card_no_remix_and_no_new_asset(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    first = world.result(folder)
    again = world.restart()
    again.run_once()
    again.run_once()
    assert len(world.notified) == 1
    assert len(world.mixes) == 1
    assert world.studio.imports == 1  # a known job is never imported again
    assert len(world.studio.assets.by_id) == 1
    assert world.result(folder)["approval_id"] == first["approval_id"]
    assert len(world.executor.requests) == 1


def test_a_card_lost_after_its_claim_is_never_sent_twice(world: World) -> None:
    sent: list[str] = []

    def lost(text: str, ids: tuple[str, ...], files: tuple[str, ...]) -> None:
        sent.append(text)
        raise RuntimeError("telegram dropped it")

    folder = world.drop(job())
    world.restart(notify=lost)
    world.inbox().run_once()  # the send fails after the claim; the loop survives
    world.restart(notify=lost).run_once()
    assert len(sent) == 1
    assert world.stored(folder)["studio"]["card"]["approval_id"]


def test_a_crash_between_the_request_and_the_card_still_sends_the_card_once(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    data = world.stored(folder)
    data["studio"]["card"] = None  # as if the process died before the claim was written
    (folder / "job.json").write_text(json.dumps(data), encoding="utf-8")
    world.notified.clear()
    world.restart().run_once()
    world.restart().run_once()
    assert len(world.notified) == 1


def test_the_pick_is_the_same_after_a_restart_with_the_job_id_as_seed(world: World) -> None:
    world.tracks(*(f"misc/song-{i}.mp3" for i in range(8)))
    folder = world.drop(job(music={"mode": "local_mp3_random", "type": "x"}))
    world.inbox().run_once()
    chosen = world.result(folder)["music"]["track"]
    (folder / "reel-final.mp4").unlink()  # even with the file gone, the recorded plan wins
    data = world.stored(folder)
    data["studio"].update({"approval_id": "", "asset_id": "", "card": None})
    (folder / "job.json").write_text(json.dumps(data), encoding="utf-8")
    world.restart().run_once()
    assert world.result(folder)["music"]["track"] == chosen


def test_exact_licensed_song_without_local_mode_is_blocked_honestly(world: World) -> None:
    folder = world.drop(job(
        music={"mode": "licensed_instagram_audio", "title": "Sajna Se Milne Jaana"},
        song={"title": "Sajna Se Milne Jaana", "artist": "Sunidhi Chauhan",
              "rule": "Attach from Instagram licensed audio (audio_id). Exact song only."},
    ))
    world.inbox().run_once()
    result = world.result(folder)
    assert result["status"] == "blocked"
    assert "licensed Instagram audio" in result["error"]
    assert "Not posted muted" in result["error"]
    assert world.studio.imports == 0 and world.notified == [] and world.mixes == []


def test_licensed_song_with_a_local_mode_is_allowed(world: World) -> None:
    folder = world.drop(job(song={"title": "Sajna", "artist": "X", "rule": "exact song only"}))
    world.inbox().run_once()
    assert world.result(folder)["status"] == "awaiting_approval"


def test_a_silent_final_reel_is_not_offered(world: World) -> None:
    world.loudness[0] = -80.0
    folder = world.drop(job())
    world.inbox().run_once()
    result = world.result(folder)
    assert result["status"] == "blocked"
    assert "silent" in result["error"]
    assert not (folder / "reel-final.mp4").exists()
    assert world.notified == [] and world.studio.imports == 0


def test_a_reel_with_no_audio_stream_at_all_is_not_offered(world: World) -> None:
    world.loudness[0] = None
    folder = world.drop(job())
    world.inbox().run_once()
    assert world.result(folder)["status"] == "blocked"


def test_no_tracks_blocks_instead_of_posting_muted(world: World) -> None:
    for path in world.music.rglob("*.mp3"):
        path.unlink()
    folder = world.drop(job())
    world.inbox().run_once()
    assert "no audio files" in world.result(folder)["error"]
    assert world.studio.imports == 0


@pytest.mark.parametrize("words", [
    "Pay on COD today", "Cash on delivery available", "Flat 20% off", "Big discount",
    "Free shipping on all", "End of season sale", "Special offer for you",
])
def test_captions_with_forbidden_claims_are_refused(world: World, words: str) -> None:
    folder = world.drop(job(caption_instagram=f"Festive look {words} #GHUMR"))
    world.inbox().run_once()
    result = world.result(folder)
    assert result["status"] == "failed"
    assert "does not offer" in result["error"]
    assert world.studio.imports == 0


def test_a_first_comment_from_chiku_is_checked_too(world: World) -> None:
    folder = world.drop(job(first_comment="Order now, free shipping!"))
    world.inbox().run_once()
    assert world.result(folder)["status"] == "failed"


def test_the_price_is_required(world: World) -> None:
    data = job()
    del data["product"]["price_inr"]
    folder = world.drop(data)
    world.inbox().run_once()
    assert "price_inr" in world.result(folder)["error"]


def test_auto_publish_on_blocks_every_chiku_job(world: World) -> None:
    folder = world.drop(job())
    world.restart(approval_required=False).run_once()
    assert world.result(folder)["status"] == "blocked"
    assert "auto_publish" in world.result(folder)["error"]


def test_youtube_is_marked_synthetic_and_the_asset_says_ai(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    asset = world.studio.assets.by_id[world.result(folder)["asset_id"]]
    assert asset.youtube["synthetic"] == "yes"
    assert asset.generator == "chiku-ai"
    assert asset.made_by == "chiku"


def test_awaiting_video_and_connection_tests_are_left_alone(world: World) -> None:
    waiting = world.drop(job(job_id="ghumr-waiting", status="awaiting_video"))
    ping = world.drop({"job_id": "chiku-ping-1", "status": "awaiting_video",
                       "type": "connection_test"})
    world.inbox().run_once()
    assert not (waiting / "result.json").exists() and not (ping / "result.json").exists()


def test_approved_in_test_mode_is_test_approved_and_nothing_is_sent(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    world.decide(folder, granted=True)
    world.inbox().run_once()
    result = world.result(folder)
    assert result["status"] == "test_approved"
    assert result["mode"] == "test"
    assert result["urls"] == {}
    assert all(c.sent == [] for c in world.commenters.values())
    assert world.studio.publishing.calls == []
    assert result["platforms"]["instagram"]["comment"]["status"] == "skipped_test_mode"
    assert "pin_comment" not in result  # nothing was posted, so nothing to pin
    assert world.stored(folder)["status"] == "test_approved"


def test_reject_publishes_nothing_and_says_rejected(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    world.decide(folder, granted=False)
    world.inbox().run_once()
    result = world.result(folder)
    assert result["status"] == "rejected"
    assert result["urls"] == {}
    assert world.studio.publishing.calls == []


def test_an_unanswered_card_expires(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    late = NOW.replace(day=25)
    subject = world.restart()
    subject.now = lambda: late
    subject.asking.now = lambda: late
    subject.run_once()
    assert world.result(folder)["status"] == "expired"


def test_the_token_never_reaches_a_log_a_file_or_a_card(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "sentinel-bridge-token-0f3c9a"
    monkeypatch.setenv("CHIKU_BRIDGE_TOKEN", secret)
    caplog.set_level(logging.DEBUG)
    folder = world.drop(job())
    world.inbox().run_once()
    world.decide(folder, granted=True)
    world.inbox().run_once()
    blob = caplog.text + (folder / "job.json").read_text("utf-8") + (
        folder / "result.json").read_text("utf-8") + " ".join(t for t, _ in world.notified)
    assert secret not in blob


def test_the_kit_callback_maps_onto_the_same_guarded_path() -> None:
    assert is_post_command("ghumr:ghumr-romansilk-test-2026-12-23:approve")
    assert is_post_command("post 1234abcd both")
    assert not is_post_command("ghumr:x:delete")
    calls: list[tuple[str, str]] = []
    posts = PostCommands(None, None, None, None, lambda *_: None, lambda: NOW)  # type: ignore[arg-type]
    posts.chiku_approval = lambda job_id: "abcd1234" if job_id == "job-1" else ""
    posts.approve = lambda ref, platforms, channel, when=None: calls.append(("approve", ref)) or "ok"  # type: ignore[method-assign]
    posts.reject = lambda ref, channel: calls.append(("reject", ref)) or "no"  # type: ignore[method-assign]
    assert posts.ghumr_button("ghumr:job-1:approve", "telegram") == "ok"
    assert posts.ghumr_button("ghumr:job-1:reject", "telegram") == "no"
    assert "no Chiku job" in posts.ghumr_button("ghumr:other-job:approve", "telegram")
    assert calls == [("approve", "abcd1234"), ("reject", "abcd1234")]


def test_the_card_text_is_short_and_shows_what_the_owner_decides_on(world: World) -> None:
    from aos.app.marketing.chiku.card import Facts, card_html

    html = card_html(Facts(
        name="Romansilk Anarkali Set with Dupatta in Maroon and Teal", price="1,979",
        sizes="XS\u2013XXL", caption="Festive Anarkali look " * 40,
        accounts="Instagram @ghumr.in / Facebook Ghumr / YouTube", music="shaadi (festive)",
        why="matched subfolder 'festive'", live=False, approval_id="abcd1234", version="1a2b3c4d"))
    assert len(html) <= 760  # 700 of text plus Telegram's markup
    for needed in ("Romansilk", "1,979", "XS", "TEST MODE", "shaadi", "abcd1234", "Instagram"):
        assert needed in html
    assert hashlib.sha256(html.encode()).hexdigest()  # renders without error

