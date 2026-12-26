"""The festive-poster style reaches the agents, QA checks the words, and publishing is forgiving.

Covers: the copy helper and its safety rules, the style guide loader and where it is injected,
QA's poster checks, retries of a flaky page fetch, YouTube accepting the local screen's approval,
and the approve button sending only to the platforms still missing.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from aos.app.marketing import reel_copy, reel_qa, reel_words, style_guide
from aos.app.marketing.daily_run import ReelsToday, lead_brief, produce_brief
from aos.app.marketing.fetch_retry import transient, with_retries
from aos.app.marketing.youtube_post import refusal
from aos.app.team.team import Team
from aos.domain.marketing.asset import MOTION_EDIT, Asset, AssetKind
from aos.domain.team.members import roster
from aos.ports.media import PosterLine, Product, Scene, VideoBrief
from aos.ports.web import WebError
from tests.unit.test_post_approval_card import card, world

IST = ZoneInfo("Asia/Kolkata")
DEC = date(2026, 12, 18)
NOW = datetime(2026, 12, 18, 12, tzinfo=IST)


def _reel(notes: tuple[str, ...], when: datetime = NOW, ident: str = "r1") -> Asset:
    return Asset(
        ident, "ghumr", AssetKind.VIDEO, "r.mp4", when, product_title="Red Anarkali",
        generator=MOTION_EDIT, notes=notes,
    )  # fmt: skip


GOOD = ("poster-logo: yes", "poster-text: Party Pink | Playful, Festive & Chic")


# --- the copy helper ---------------------------------------------------------------------------


def test_suggestions_are_short_safe_and_festive() -> None:
    out = reel_copy.suggest("Anarkali Set in Pink", "", "", DEC, count=5)
    assert len(out) >= 4
    for pair in out:
        assert 1 <= len(pair.headline.split()) <= reel_copy.HEADLINE_WORDS
        assert len(pair.tagline.split()) <= reel_copy.TAGLINE_WORDS
        assert not reel_copy.unsafe_reason(f"{pair.headline} {pair.tagline}")
        assert "diwali" not in pair.line().lower()
    assert len({p.headline for p in out}) == len(out)  # several different candidates
    assert any("Pink" in p.headline for p in out)  # led by the product's colour


def test_the_season_leads_the_words() -> None:
    assert reel_copy.season(date(2026, 12, 18)) == reel_copy.CHRISTMAS
    assert reel_copy.season(date(2026, 12, 30)) == reel_copy.NEW_YEAR
    assert reel_copy.season(date(2027, 1, 3)) == reel_copy.NEW_YEAR
    assert reel_copy.season(date(2026, 8, 10)) == reel_copy.FESTIVE
    year = reel_copy.suggest("Green Kurta", "", "", date(2026, 12, 29), count=6)
    assert any("New Year" in p.headline or "Midnight" in p.headline for p in year)


@pytest.mark.parametrize(
    "words",
    [
        "Flat 40% off", "Rs 999 only", "Only 3 left", "Hurry, last chance",
        "AI made look", "UGC style", "Sale", "₹1,299", "Pure silk",
    ],
)  # fmt: skip
def test_unsafe_words_are_refused(words: str) -> None:
    assert reel_copy.unsafe_reason(words)


def test_a_material_claim_is_fine_only_when_the_product_says_it() -> None:
    assert reel_copy.unsafe_reason("Silk Edit", "an art silk saree") == ""
    assert reel_copy.unsafe_reason("Silk Edit", "a cotton kurta")


def test_generic_filler_limits_and_repeats_are_caught() -> None:
    assert reel_copy.is_generic("Beautiful Dress") and reel_copy.is_generic("New Collection")
    assert not reel_copy.is_generic("Party Pink")
    assert reel_copy.limit_problems("One Two Three Four", "a b c d e f g")
    assert not reel_copy.limit_problems("Party Pink", "Playful, Festive & Chic")
    assert reel_copy.repeats("Party Green", ["Party Pink"]) == "Party Pink"
    assert reel_copy.repeats("Christmas Red", ["Party Pink"]) == ""
    assert reel_copy.suggest("Pink Kurta", "", "", DEC, count=8, avoid=["Pink Twirl"]) != []


def test_the_reel_words_replace_unsafe_lines_and_keep_good_ones() -> None:
    product = Product("https://ghumr.in/p/x", "Red Anarkali Set", "festive set", "999", ())
    brief = VideoBrief(
        "t",
        (
            Scene("Flat 40% off", 3),
            Scene("x", 3, headline="Party Red", tagline="Made for Merry Nights"),
        ),
    )
    lines = reel_words.beats(product, brief, [], DEC)
    assert lines[1] == PosterLine("Party Red", "Made for Merry Nights")
    assert lines[0].headline != "Flat 40% off" and len(lines) == 3
    plain = reel_words.beats(product, VideoBrief("t", (Scene("Red Anarkali", 3),)), [], DEC)
    assert plain[0].headline == "Red Anarkali"  # a plain caption stands in as the headline
    assert reel_words.parse_lines("A B | C D; E") == (PosterLine("A B", "C D"), PosterLine("E", ""))


def test_the_daily_brief_tells_the_team_the_words_rules() -> None:
    text = lead_brief(DEC, "ghumr", IST, reels=2, posts=0, plan_required=False)
    assert "headlines" in text and "max 6 words" in text and "never Diwali" in text
    assert "GHUMR POSTER STYLE" in text and "caption MUST exist before" in text
    again = produce_brief(DEC, IST, ReelsToday(2, 0, 0, 0), plan="", posts=0, now=NOW)
    assert "GHUMR POSTER STYLE" in again


# --- the style guide -----------------------------------------------------------------------------


def test_the_condensed_guide_is_short_and_has_the_rules() -> None:
    text = style_guide.condensed("producer")
    block = text.split("\n")[0]
    assert len(block) <= style_guide.MAX_CHARS
    for needle in ("logo", "headline", "tagline", "CATCHY", "Diwali", "headlines"):
        assert needle in text, needle
    assert "catchy headline and tagline" in text  # the editor's own line


def test_the_guide_file_and_posters_are_where_the_code_says() -> None:
    root = Path(__file__).resolve().parents[2]
    assert (root / style_guide.STYLE_FILE).is_file()
    assert len(list((root / style_guide.REFERENCE_DIR).glob("poster-*.png"))) == 10
    full = (root / style_guide.STYLE_FILE).read_text("utf-8")
    assert "Christmas Red" in full and "Good headlines" in full


def test_a_missing_guide_file_falls_back(tmp_path: Path) -> None:
    assert style_guide.condensed("qa", tmp_path).startswith("GHUMR POSTER STYLE")


def test_the_style_is_in_front_of_the_video_content_growth_and_qa_members() -> None:
    members = {m.key: m for m in roster("Chief")}
    for key in ("producer", "manager", "growth", "qa"):
        assert "POSTER STYLE" in Team._style_for(members[key])
    assert Team._style_for(members["engineer"]) == ""


# --- QA of the words -----------------------------------------------------------------------------


def test_a_good_reel_passes_the_poster_checks() -> None:
    assert reel_qa.poster_checks(_reel(GOOD), []) == ([], [])


def test_qa_fails_a_reel_without_logo_headline_or_with_prices() -> None:
    problems, _ = reel_qa.poster_checks(_reel(("poster-logo: no", GOOD[1])), [])
    assert any("logo" in p for p in problems)
    problems, _ = reel_qa.poster_checks(_reel(("poster-logo: yes",)), [])
    assert any("no headline" in p for p in problems)
    problems, _ = reel_qa.poster_checks(_reel((GOOD[0], "poster-text: Flat 40% off | Hurry")), [])
    assert problems
    assert reel_qa.poster_checks(
        _reel(
            (),
        ),
        [],
    )[0]  # no notes at all: no logo mark, no words
    other = Asset("i", "ghumr", AssetKind.IMAGE, "a.jpg", NOW)
    assert reel_qa.poster_checks(other, []) == ([], [])  # only motion-edit reels are judged


def test_qa_warns_on_generic_long_or_repeated_headlines_and_face_overlap() -> None:
    notes = (
        GOOD[0],
        "poster-text: Beautiful Dress | Nice",
        "poster-text: One Two Three Four | a b c d e f g",
        "poster-text: Party Green | Festive",
        "poster-warning: words dropped: the model's face (Party)",
    )
    problems, warnings = reel_qa.poster_checks(_reel(notes), ["Party Pink"])
    assert problems == []
    text = " ".join(warnings)
    for needle in ("generic", "over 3 words", "over 6 words", "repeats 'Party Pink'", "face"):
        assert needle in text, needle


def test_recent_headlines_come_from_the_asset_store(tmp_path: Path) -> None:
    from aos.app.marketing.qa import ContentQa

    w = world(tmp_path)
    saved = [_reel(GOOD, NOW - timedelta(days=2), "old1"), _reel(GOOD, NOW, "new1")]
    w.studio.assets = SimpleNamespace(recent=lambda _limit, _brand: saved)  # type: ignore[assignment]
    qa = ContentQa(w.studio, w.qa.results, lambda: NOW)
    assert qa._recent_headlines(_reel(GOOD, NOW, "new1")) == ["Party Pink"]
    saved[:] = [saved[1]]
    assert qa._recent_headlines(_reel(GOOD, NOW, "new1")) == []  # never itself


# --- publishing fixes ----------------------------------------------------------------------------


def test_youtube_accepts_telegram_and_the_local_screen_only() -> None:
    video = Asset("v", "ghumr", AssetKind.VIDEO, "v.mp4", NOW)
    assert refusal(video, "telegram") == ""
    assert refusal(video, "local-ui") == ""
    for other in ("", "cli", "whatsapp", "voice", "agent"):
        assert refusal(video, other)


def test_a_flaky_fetch_is_retried_but_a_404_fails_at_once() -> None:
    waits: list[float] = []
    calls = {"n": 0}

    def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise WebError("could not fetch https://ghumr.in/x: [SSL: DECRYPTION_FAILED]")
        return "page"

    assert with_retries(flaky, waits.append) == "page" and calls["n"] == 3 and len(waits) == 2
    missing = {"n": 0}

    def gone() -> str:
        missing["n"] += 1
        raise WebError("could not fetch https://ghumr.in/x: HTTP 404 Not Found")

    with pytest.raises(WebError):
        with_retries(gone, waits.append)
    assert missing["n"] == 1
    always = {"n": 0}

    def down() -> str:
        always["n"] += 1
        raise WebError("HTTP 503 Service Unavailable")

    with pytest.raises(WebError):
        with_retries(down, lambda _s: None)
    assert (
        always["n"] == 3
        and transient(WebError("timed out"))
        and not transient(WebError("HTTP 410 Gone"))
    )


def test_the_approve_button_sends_only_where_the_post_is_not_yet_live(tmp_path: Path) -> None:
    w = world(tmp_path)
    first = card(w)
    w.posts.handle(f"post {first.id} ig", "telegram", str, lambda *_: "")
    assert len(w.dry[("ghumr", "instagram")].sent) == 1
    second = card(w)  # a second card for both platforms: Instagram is already live
    said = w.posts.handle(f"post {second.id} both", "telegram", str, lambda *_: "")
    assert "Approved for Facebook" in said and "Instagram" not in said
    assert len(w.dry[("ghumr", "instagram")].sent) == 1  # never twice
    assert len(w.dry[("ghumr", "facebook")].sent) == 1
    third = card(w)
    done = w.posts.handle(f"post {third.id} both", "telegram", str, lambda *_: "")
    assert "Already live everywhere" in done
    assert len(w.dry[("ghumr", "instagram")].sent) == 1
    assert len(w.dry[("ghumr", "facebook")].sent) == 1


def test_a_missing_caption_tells_the_agent_what_to_call() -> None:
    from aos.app.marketing.qa_checks import caption_problems

    bare = Asset("c", "ghumr", AssetKind.VIDEO, "c.mp4", NOW, platforms=("instagram",))
    assert "marketing.caption" in " ".join(caption_problems(bare))
