"""After a live publish: the first comment, the stories, YouTube's manual steps; test mode stops."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aos.app.marketing.chiku.comments import TEMPLATES, comment_for, template_for, utm_link
from aos.app.marketing.chiku.jobspec import validate
from aos.ports.comment import Commented
from tests.unit.chiku_support import World, job, make_world

LIVE = {
    "instagram": "https://www.instagram.com/reel/AAA/|17900001",
    "facebook": "https://www.facebook.com/reel/222|222",
    "youtube": "https://www.youtube.com/watch?v=vid1|vid1",
}


@pytest.fixture
def world(tmp_path: Path) -> World:
    made = make_world(tmp_path)
    made.tracks("festive/shaadi-romantic.mp3")
    made.studio.mode = "live"
    return made


def live_job(world: World, **over: object) -> Path:
    folder = world.drop(job(**over))
    world.inbox().run_once()
    world.decide(folder, granted=True, live_urls=LIVE)
    world.inbox().run_once()
    return folder


def test_a_live_publish_gets_one_first_comment_per_platform_with_its_own_utm(world: World) -> None:
    folder = live_job(world)
    result = world.result(folder)
    assert result["status"] == "published" and result["mode"] == "live"
    for platform, post_id in (("instagram", "17900001"), ("facebook", "222"), ("youtube", "vid1")):
        (sent_id, text), = world.commenters[platform].sent
        assert sent_id == post_id
        assert "Romansilk Anarkali Set" in text and "\u20b91,979" in text and "XS\u2013XXL" in text
        assert f"utm_source={platform}" in text
        assert "utm_medium=reel" in text and "utm_campaign=ghumr-test-1" in text
        row = result["platforms"][platform]
        assert row["url"] == LIVE[platform].split("|")[0] and row["post_id"] == post_id
        assert row["comment"]["status"] == "posted"
        assert row["comment"]["comment_id"] == "c-1"
        assert row["comment"]["comment_text"] == text
        assert row["pin_comment"] == "manual_required"  # never claimed as pinned
    assert result["pin_comment"] == "manual_required"
    assert result["urls"]["instagram"].startswith("https://www.instagram.com/")


def test_a_comment_is_never_posted_twice_across_ticks_and_restarts(world: World) -> None:
    folder = live_job(world)
    world.inbox().run_once()
    world.restart().run_once()
    world.restart().run_once()
    assert all(len(c.sent) == 1 for c in world.commenters.values())
    assert len(world.stories) == 1  # one picture; both platforms published it once each
    assert [call[1] for call in world.studio.publishing.calls] == [["instagram"], ["facebook"]]
    assert world.result(folder)["status"] == "published"


def test_a_claimed_comment_that_never_finished_is_not_retried(world: World) -> None:
    folder = world.drop(job())
    world.inbox().run_once()
    world.decide(folder, granted=True, live_urls=LIVE)
    data = world.stored(folder)
    data["studio"]["followups"] = {"instagram": {"comment": {"status": "claimed"}}}
    (folder / "job.json").write_text(json.dumps(data), encoding="utf-8")
    world.restart().run_once()
    assert world.commenters["instagram"].sent == []  # outcome unknown: not repeated
    assert len(world.commenters["facebook"].sent) == 1


def test_a_failed_comment_never_hides_or_undoes_the_publish(world: World) -> None:
    world.commenters["instagram"].reply = Commented(False, error="(#10) permission denied")
    world.commenters["facebook"].reply = Commented(False, error="boom", uncertain=True)
    folder = live_job(world)
    result = world.result(folder)
    assert result["status"] == "published"
    assert result["platforms"]["instagram"]["url"]
    assert result["platforms"]["instagram"]["comment"]["status"] == "failed"
    assert result["platforms"]["facebook"]["comment"]["status"] == "uncertain"
    assert "NOT sent again" in result["platforms"]["facebook"]["comment"]["reason"]


def test_an_exception_in_a_comment_is_a_failed_step_not_a_failed_job(world: World) -> None:
    class Boom:
        def comment(self, post_id: str, text: str) -> Commented:
            raise RuntimeError("network down")

    world.restart()
    world.studio.publishers[("ghumr", "instagram")] = Boom()
    folder = live_job(world)
    assert world.result(folder)["platforms"]["instagram"]["comment"]["status"] == "failed"
    assert world.result(folder)["status"] == "published"


def test_youtube_without_the_comment_scope_is_manual_required_with_the_reason(world: World) -> None:
    world.commenters["youtube"].reply = Commented(
        False, error="HTTP 403: insufficient scope (needs youtube.force-ssl)", manual=True)
    folder = live_job(world)
    youtube = world.result(folder)["platforms"]["youtube"]
    assert youtube["comment"]["status"] == "manual_required"
    assert "force-ssl" in youtube["comment"]["reason"]
    assert youtube["comment"]["comment_text"] and youtube["pin_comment"] == "manual_required"
    assert youtube["story"]["status"] == "not_supported"
    assert youtube["community_post"]["status"] == "manual_required"


def test_a_publisher_that_cannot_comment_is_manual_required(world: World) -> None:
    world.restart()
    world.studio.publishers[("ghumr", "facebook")] = object()
    folder = live_job(world)
    assert world.result(folder)["platforms"]["facebook"]["comment"]["status"] == "manual_required"


def test_stories_go_to_instagram_and_facebook_only_through_the_guarded_path(world: World) -> None:
    folder = live_job(world)
    result = world.result(folder)
    assert world.stories == [("Romansilk Anarkali Set", "1,979")]
    assert result["platforms"]["instagram"]["story"]["status"] == "posted"
    assert result["platforms"]["facebook"]["story"]["status"] == "posted"
    assert "link sticker" in result["platforms"]["instagram"]["story"]["link_sticker"]
    story_assets = [a for a in world.studio.assets.by_id.values() if a.format == "story"]
    assert len(story_assets) == 1 and story_assets[0].path.endswith("-story.jpg")


def test_a_story_that_fails_is_recorded_and_the_publish_stands(world: World) -> None:
    world.studio.publishing.fail = True
    folder = live_job(world)
    result = world.result(folder)
    assert result["status"] == "published"
    assert result["platforms"]["instagram"]["story"]["status"] == "failed"
    assert "story refused" in result["platforms"]["instagram"]["story"]["reason"]


def test_test_mode_sends_no_comment_and_no_story_at_all(world: World) -> None:
    world.studio.mode = "test"
    folder = world.drop(job())
    world.inbox().run_once()
    world.decide(folder, granted=True, live_urls=LIVE)
    world.inbox().run_once()
    assert world.result(folder)["status"] == "test_approved"
    assert all(c.sent == [] for c in world.commenters.values())
    assert world.stories == [] and world.studio.publishing.calls == []


def test_chiku_may_send_the_first_comment_its_link_gets_this_platforms_utm(world: World) -> None:
    given = f"Maroon + teal magic {LINK}?colour=Maroon&utm_source=instagram\nTap to shop"
    folder = live_job(world, first_comment=given)
    (_, text), = world.commenters["facebook"].sent
    assert text.startswith("Maroon + teal magic") and "utm_source=facebook" in text
    assert "utm_source=instagram" not in text and "colour=Maroon" in text
    assert world.result(folder)["platforms"]["facebook"]["comment"]["comment_text"] == text


LINK = "https://ghumr.in/product/romansilk-anarkali-set-with-dupatta-in-maroon-and-teal"


def test_a_given_comment_without_a_link_gets_one_and_a_placeholder_is_filled(world: World) -> None:
    folder = world.drop(job())
    spec = validate(folder, world.stored(folder))
    bare = comment_for(type(spec)(**{**spec.__dict__, "first_comment": "Love it"}), "youtube")
    assert bare.text.startswith("Love it") and "utm_source=youtube" in bare.text
    held = comment_for(type(spec)(**{**spec.__dict__, "first_comment": "Shop {link} now"}), "facebook")
    assert held.text.startswith("Shop https://ghumr.in/") and "{link}" not in held.text


@pytest.mark.parametrize("claim", ["COD available", "20% off today", "free shipping", "on sale",
                                   "special offer", "cash on delivery", "big discount"])
def test_a_comment_with_a_forbidden_claim_is_blocked_and_says_why(world: World, claim: str) -> None:
    folder = world.drop(job())
    spec = validate(folder, world.stored(folder))
    bad = type(spec)(**{**spec.__dict__, "first_comment": f"Lovely {claim}"})
    made = comment_for(bad, "instagram")
    assert made.blocked and "does not offer" in made.blocked


def test_the_templates_keep_price_sizes_and_link_exact_and_never_claim_offers() -> None:
    assert len(TEMPLATES) == 4
    from aos.app.marketing.chiku.claims import forbidden_claim

    for template in TEMPLATES:
        filled = template.format(product="P", price="1,979", sizes="XS\u2013XXL", link="L")
        assert not forbidden_claim(filled)
        assert "\u20b91,979" in filled and "XS\u2013XXL" in filled and "L" in filled


def test_templates_rotate_by_job_id_and_are_stable(world: World) -> None:
    chosen = {template_for(f"job-{i}") for i in range(60)}
    assert chosen == set(TEMPLATES)
    assert template_for("same") == template_for("same")


def test_utm_replaces_old_tags_and_keeps_the_rest() -> None:
    url = utm_link(f"{LINK}?colour=Maroon&utm_source=old&utm_campaign=old", "youtube", "job-9")
    assert url == f"{LINK}?colour=Maroon&utm_source=youtube&utm_medium=reel&utm_campaign=job-9"
